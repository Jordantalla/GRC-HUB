"""Tests du module d'audit, étape 8a (EF-70 à EF-72, RM-9 à RM-11)."""

import datetime

import pytest
from django.contrib.messages import get_messages
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.urls import reverse

from apps.audit_log.models import AuditAction, AuditEvent
from apps.audit_log.services import verify_chain
from apps.audit_log.views import describe_changes
from apps.audits import services
from apps.audits.forms import CampaignForm, FindingForm
from apps.audits.models import AuditCampaign, AuditFinding, CampaignStatus, FindingType
from apps.audits.services import AuditError
from apps.compliance import services as compliance_services
from apps.compliance.models import Framework, RequirementAssessment
from apps.organizations import services as org_services
from apps.organizations.models import Role
from tests.factories import MembershipFactory, UserFactory

pytestmark = pytest.mark.django_db

START = datetime.date(2027, 3, 1)
END = datetime.date(2027, 3, 5)
ONE_DAY = datetime.timedelta(days=1)


# --------------------------------------------------------------------------- #
# Fixtures et outils                                                          #
# --------------------------------------------------------------------------- #


@pytest.fixture
def auditor(org_a):
    return org_a[1][Role.AUDITOR]


@pytest.fixture
def rssi(org_a):
    return org_a[1][Role.RSSI]


@pytest.fixture
def manager(org_a):
    return org_a[1][Role.RISK_MANAGER]


def new_assessment(actor, name="Évaluation NIS2"):
    return compliance_services.create_assessment(
        actor=actor, data={"framework": Framework.objects.get(code="NIS2"), "name": name}
    )


@pytest.fixture
def assessment(manager):
    return new_assessment(manager)


def requirement(assessment, ref="21.2.a"):
    return RequirementAssessment.objects.get(assessment=assessment, requirement__ref=ref)


def campaign_data(lead, **extra):
    return {
        "name": "Audit interne 2027",
        "audit_type": "INTERNAL",
        "scope": "Système d'information",
        "objectives": "",
        "assessment": None,
        "lead_auditor": lead,
        "planned_start": START,
        "planned_end": END,
        **extra,
    }


def new_campaign(actor, **extra):
    return services.create_campaign(actor=actor, data=campaign_data(actor, **extra))


@pytest.fixture
def campaign(auditor, assessment):
    return new_campaign(auditor, assessment=assessment)


@pytest.fixture
def running(auditor, campaign):
    return services.start_campaign(actor=auditor, campaign=campaign)


def nc(**extra):
    return {
        "finding_type": FindingType.MAJOR_NC,
        "title": "Sauvegardes non isolées",
        "description": "Montées en permanence sur la production.",
        "criterion": "Politique de sauvegarde §2",
        **extra,
    }


def add_finding(actor, campaign, **extra):
    return services.create_finding(actor=actor, campaign=campaign, data=nc(**extra))


def close(actor, campaign, conclusion="Synthèse de l'audit"):
    return services.close_campaign(actor=actor, campaign=campaign, data={"conclusion": conclusion})


# --------------------------------------------------------------------------- #
# Rôle Auditeur (EF-70)                                                       #
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("role", [Role.RISK_MANAGER, Role.CONTRIBUTOR, Role.READER])
def test_seuls_auditeur_et_rssi_gerent_les_audits(org_a, auditor, role):
    actor = org_a[1][role]
    with pytest.raises(PermissionDenied):
        services.create_campaign(actor=actor, data=campaign_data(auditor))
    assert not AuditCampaign.objects.exists()


@pytest.mark.parametrize("role", [Role.AUDITOR, Role.RSSI])
def test_auditeur_et_rssi_creent_une_campagne(org_a, role):
    actor = org_a[1][role]
    campaign = new_campaign(actor)
    assert campaign.status == CampaignStatus.PLANNED
    assert campaign.organization == org_a[0]


def test_auditeur_en_lecture_seule_sur_le_reste(auditor, assessment):
    """EF-70 CA2 : l'auditeur ne modifie pas la conformité (ni le reste)."""
    with pytest.raises(PermissionDenied):
        compliance_services.assess_requirement(
            actor=auditor, item=requirement(assessment), data={"status": "COMPLIANT"}
        )


def test_auditeur_sans_double_authentification_redirige(client, org_a):
    """EF-70 CA3 : MFA obligatoire pour l'auditeur."""
    member = MembershipFactory(organization=org_a[0], role=Role.AUDITOR)
    client.force_login(member.user)
    response = client.get(reverse("audits:list", kwargs={"org_id": org_a[0].id}))
    assert response.status_code == 302
    assert reverse("mfa_activate_totp") in response["Location"]
    # Le message nomme le rôle réel (recette V2 : il citait toujours le RSSI).
    notice = [str(m) for m in get_messages(response.wsgi_request)]
    assert notice == [
        "Votre rôle (Auditeur) exige la double authentification. "
        "Activez-la pour accéder à cette organisation."
    ]


def test_le_rssi_attribue_le_role_auditeur(org_a):
    """EF-70 CA1 : à l'ajout d'un membre comme au changement de rôle."""
    rssi = org_a[1][Role.RSSI]
    added = org_services.add_member(actor=rssi, email=UserFactory().email, role=Role.AUDITOR)
    assert added.role == Role.AUDITOR
    reader = org_a[1][Role.READER]
    assert org_services.change_role(actor=rssi, target=reader, new_role=Role.AUDITOR).role == (
        Role.AUDITOR
    )
    with pytest.raises(PermissionDenied):
        org_services.change_role(actor=org_a[1][Role.AUDITOR], target=added, new_role=Role.READER)


def test_chaque_action_est_tracee(auditor, campaign):
    """EF-71 CA4 : toutes les actions sur campagnes et constats sont au journal chaîné."""
    services.update_campaign(actor=auditor, campaign=campaign, data={"objectives": "Nouveaux"})
    services.set_campaign_archived(actor=auditor, campaign=campaign, archived=True)
    services.set_campaign_archived(actor=auditor, campaign=campaign, archived=False)
    running = services.start_campaign(actor=auditor, campaign=campaign)
    finding = add_finding(auditor, running)
    services.update_finding(actor=auditor, finding=finding, data={"title": "Autre intitulé"})
    services.set_finding_archived(actor=auditor, finding=finding, archived=True)
    services.set_finding_archived(actor=auditor, finding=finding, archived=False)
    close(auditor, running)
    actions = list(
        AuditEvent.objects.filter(action__startswith="audits.")
        .order_by("sequence")
        .values_list("action", flat=True)
    )
    assert actions == [
        AuditAction.CAMPAIGN_CREATED,
        AuditAction.CAMPAIGN_UPDATED,
        AuditAction.CAMPAIGN_ARCHIVED,
        AuditAction.CAMPAIGN_RESTORED,
        AuditAction.CAMPAIGN_STARTED,
        AuditAction.FINDING_CREATED,
        AuditAction.FINDING_UPDATED,
        AuditAction.FINDING_ARCHIVED,
        AuditAction.FINDING_RESTORED,
        AuditAction.CAMPAIGN_CLOSED,
    ]
    assert all(e.actor == auditor.user for e in AuditEvent.objects.filter(action__in=actions))
    assert verify_chain().ok


# --------------------------------------------------------------------------- #
# Campagnes (EF-71)                                                           #
# --------------------------------------------------------------------------- #


class TestCampagne:
    def test_responsable_doit_pouvoir_auditer(self, auditor, manager):
        """RM-11 : un risk manager ne peut pas être auditeur responsable."""
        with pytest.raises(AuditError, match="auditeur responsable"):
            services.create_campaign(actor=auditor, data=campaign_data(manager))

    def test_responsable_inactif_refuse(self, auditor, org_a):
        inactive = MembershipFactory(organization=org_a[0], role=Role.AUDITOR, is_active=False)
        with pytest.raises(AuditError):
            services.create_campaign(actor=auditor, data=campaign_data(inactive))

    def test_responsable_d_une_autre_organisation_refuse(self, auditor, org_b):
        with pytest.raises(PermissionDenied):
            services.create_campaign(actor=auditor, data=campaign_data(org_b[1][Role.RSSI]))

    def test_evaluation_d_une_autre_organisation_refusee(self, auditor, org_b):
        foreign = new_assessment(org_b[1][Role.RSSI], name="Évaluation B")
        with pytest.raises(PermissionDenied):
            new_campaign(auditor, assessment=foreign)

    def test_evaluation_archivee_refusee(self, auditor, manager, assessment):
        compliance_services.set_archived(actor=manager, assessment=assessment, archived=True)
        with pytest.raises(AuditError, match="archivée"):
            new_campaign(auditor, assessment=assessment)

    def test_evaluation_archivee_depuis_conservee(self, auditor, manager, campaign, assessment):
        compliance_services.set_archived(actor=manager, assessment=assessment, archived=True)
        updated = services.update_campaign(
            actor=auditor,
            campaign=campaign,
            data=campaign_data(auditor, assessment=assessment, scope="Nouveau périmètre"),
        )
        assert updated.assessment == assessment and updated.scope == "Nouveau périmètre"

    def test_dates_dans_l_ordre(self, auditor):
        with pytest.raises(AuditError, match="précéder"):
            new_campaign(auditor, planned_start=END, planned_end=START)

    def test_meme_jour_accepte(self, auditor):
        assert new_campaign(auditor, planned_end=START).planned_end == START

    def test_nom_unique_dans_l_organisation(self, auditor, campaign, org_b):
        with pytest.raises(AuditError, match="déjà ce nom"):
            new_campaign(auditor)
        other = org_b[1][Role.RSSI]
        assert new_campaign(other).name == campaign.name  # autre organisation : permis

    def test_renommage_vers_un_nom_existant_refuse(self, auditor, campaign):
        other = new_campaign(auditor, name="Autre audit")
        with pytest.raises(AuditError, match="déjà ce nom"):
            services.update_campaign(actor=auditor, campaign=other, data={"name": campaign.name})

    def test_perimetre_obligatoire(self, auditor):
        with pytest.raises(AuditError, match="périmètre"):
            new_campaign(auditor, scope="   ")

    def test_champ_hors_liste_blanche_refuse(self, auditor):
        with pytest.raises(PermissionDenied):
            new_campaign(auditor, status=CampaignStatus.CLOSED)

    def test_cycle_de_vie(self, auditor, campaign):
        campaign = services.start_campaign(actor=auditor, campaign=campaign)
        assert campaign.status == CampaignStatus.IN_PROGRESS
        with pytest.raises(AuditError, match="déjà démarrée"):
            services.start_campaign(actor=auditor, campaign=campaign)
        campaign = close(auditor, campaign)
        assert campaign.status == CampaignStatus.CLOSED
        assert campaign.closed_by == auditor.user and campaign.closed_at is not None

    def test_cloture_exige_une_campagne_en_cours(self, auditor, campaign):
        with pytest.raises(AuditError, match="en cours"):
            close(auditor, campaign)

    def test_cloture_exige_une_conclusion(self, auditor, running):
        with pytest.raises(AuditError, match="conclusion"):
            close(auditor, running, conclusion="  ")
        running.refresh_from_db()
        assert running.status == CampaignStatus.IN_PROGRESS

    def test_campagne_cloturee_figee(self, auditor, running):
        """RM-9 / EF-71 CA3."""
        finding = add_finding(auditor, running)
        close(auditor, running)
        with pytest.raises(AuditError, match="clôturée"):
            services.update_campaign(
                actor=auditor, campaign=running, data={"scope": "Autre périmètre"}
            )
        with pytest.raises(AuditError, match="clôturée"):
            add_finding(auditor, running)
        with pytest.raises(AuditError, match="clôturée"):
            services.update_finding(actor=auditor, finding=finding, data={"title": "Autre"})
        with pytest.raises(AuditError, match="clôturée"):
            services.set_finding_archived(actor=auditor, finding=finding, archived=True)

    def test_archivage_et_restauration(self, auditor, campaign):
        services.set_campaign_archived(actor=auditor, campaign=campaign, archived=True)
        with pytest.raises(AuditError, match="archivée"):
            services.update_campaign(actor=auditor, campaign=campaign, data={"scope": "X"})
        with pytest.raises(AuditError, match="déjà archivée"):
            services.set_campaign_archived(actor=auditor, campaign=campaign, archived=True)
        services.set_campaign_archived(actor=auditor, campaign=campaign, archived=False)
        assert (
            services.update_campaign(actor=auditor, campaign=campaign, data={"scope": "X"}).scope
            == "X"
        )

    def test_evaluation_figee_des_qu_un_constat_la_cite(
        self, auditor, running, assessment, manager
    ):
        add_finding(auditor, running, requirement=requirement(assessment), criterion="")
        other = new_assessment(manager, name="Autre évaluation")
        with pytest.raises(AuditError, match="ne peut plus être changée"):
            services.update_campaign(actor=auditor, campaign=running, data={"assessment": other})

    def test_evaluation_modifiable_sans_constat_la_citant(self, auditor, running, manager):
        add_finding(auditor, running)  # critère libre uniquement
        other = new_assessment(manager, name="Autre évaluation")
        updated = services.update_campaign(
            actor=auditor, campaign=running, data={"assessment": other}
        )
        assert updated.assessment == other

    def test_campagne_d_une_autre_organisation(self, campaign, org_b):
        with pytest.raises(PermissionDenied):
            services.start_campaign(actor=org_b[1][Role.RSSI], campaign=campaign)


# --------------------------------------------------------------------------- #
# Constats (EF-72)                                                            #
# --------------------------------------------------------------------------- #


class TestConstat:
    def test_campagne_planifiee_refuse_les_constats(self, auditor, campaign):
        with pytest.raises(AuditError, match="Démarrez"):
            add_finding(auditor, campaign)

    def test_numerotation_par_campagne(self, auditor, running):
        first = add_finding(auditor, running)
        second = add_finding(auditor, running, title="Autre")
        services.set_finding_archived(actor=auditor, finding=second, archived=True)
        third = add_finding(auditor, running, title="Encore")
        assert [f.reference for f in (first, second, third)] == ["C1", "C2", "C3"]
        other = services.start_campaign(
            actor=auditor, campaign=new_campaign(auditor, name="Autre audit")
        )
        assert add_finding(auditor, other).reference == "C1"

    def test_numerotation_apres_un_trou(self, auditor, running):
        """Repartir du plus grand numéro, pas du nombre de constats (pas de doublon)."""
        first = add_finding(auditor, running)
        add_finding(auditor, running, title="Autre")
        AuditFinding.objects.filter(pk=first.pk).delete()  # trou (ex. : base restaurée)
        assert add_finding(auditor, running, title="Encore").reference == "C3"

    def test_non_conformite_exige_une_description(self, auditor, running):
        """RM-10."""
        with pytest.raises(AuditError, match="Décrivez"):
            add_finding(auditor, running, description="")

    @pytest.mark.parametrize("finding_type", [FindingType.MAJOR_NC, FindingType.MINOR_NC])
    def test_non_conformite_exige_un_critere(self, auditor, running, finding_type):
        with pytest.raises(AuditError, match="critère"):
            add_finding(auditor, running, finding_type=finding_type, criterion="")

    def test_non_conformite_avec_exigence_suffit(self, auditor, running, assessment):
        finding = add_finding(auditor, running, criterion="", requirement=requirement(assessment))
        assert finding.requirement.requirement.ref == "21.2.a"

    @pytest.mark.parametrize(
        "finding_type",
        [FindingType.OBSERVATION, FindingType.IMPROVEMENT, FindingType.CONFORMITY],
    )
    def test_autres_constats_sans_critere_ni_description(self, auditor, running, finding_type):
        finding = add_finding(
            auditor, running, finding_type=finding_type, description="", criterion=""
        )
        assert not finding.is_nonconformity

    def test_exigence_d_une_autre_evaluation_refusee(self, auditor, running, manager):
        other = new_assessment(manager, name="Autre évaluation")
        with pytest.raises(PermissionDenied):
            add_finding(auditor, running, requirement=requirement(other))

    def test_exigence_sans_evaluation_auditee_refusee(self, auditor, assessment):
        free = services.start_campaign(
            actor=auditor, campaign=new_campaign(auditor, name="Audit libre")
        )
        with pytest.raises(AuditError, match="critère libre"):
            add_finding(auditor, free, requirement=requirement(assessment))

    def test_modification_tracee(self, auditor, running):
        finding = add_finding(auditor, running)
        services.update_finding(
            actor=auditor, finding=finding, data={"finding_type": FindingType.MINOR_NC}
        )
        finding.refresh_from_db()
        assert finding.finding_type == FindingType.MINOR_NC
        event = AuditEvent.objects.filter(action=AuditAction.FINDING_UPDATED).get()
        assert "type de constat" in describe_changes(event)

    def test_modification_qui_casserait_la_regle_refusee(self, auditor, running):
        finding = add_finding(auditor, running)
        with pytest.raises(AuditError, match="Décrivez"):
            services.update_finding(actor=auditor, finding=finding, data={"description": ""})

    def test_constat_archive_non_modifiable(self, auditor, running):
        finding = add_finding(auditor, running)
        services.set_finding_archived(actor=auditor, finding=finding, archived=True)
        with pytest.raises(AuditError, match="archivé"):
            services.update_finding(actor=auditor, finding=finding, data={"title": "X"})

    def test_journal_lisible_et_integre(self, auditor, running):
        add_finding(auditor, running)
        event = AuditEvent.objects.filter(action=AuditAction.FINDING_CREATED).get()
        assert describe_changes(event) == "Constat d'audit — C1 : Non-conformité majeure"
        assert verify_chain().ok


# --------------------------------------------------------------------------- #
# Contraintes en base (défense en profondeur)                                 #
# --------------------------------------------------------------------------- #


class TestContraintes:
    def test_campagne_cloturee_sans_conclusion(self, campaign):
        with pytest.raises(IntegrityError), transaction.atomic():
            AuditCampaign.objects.filter(pk=campaign.pk).update(status=CampaignStatus.CLOSED)

    def test_dates_inversees(self, campaign):
        with pytest.raises(IntegrityError), transaction.atomic():
            AuditCampaign.objects.filter(pk=campaign.pk).update(planned_end=START - ONE_DAY)

    def test_non_conformite_sans_critere(self, auditor, running):
        finding = add_finding(auditor, running)
        with pytest.raises(IntegrityError), transaction.atomic():
            AuditFinding.objects.filter(pk=finding.pk).update(criterion="")


# --------------------------------------------------------------------------- #
# Formulaires                                                                 #
# --------------------------------------------------------------------------- #


def test_formulaire_campagne_limite_a_l_organisation(org_a, org_b, auditor, assessment, manager):
    new_assessment(org_b[1][Role.RSSI], name="Évaluation B")
    archived = new_assessment(manager, name="Ancienne")
    compliance_services.set_archived(actor=manager, assessment=archived, archived=True)
    form = CampaignForm(organization=org_a[0])
    assert list(form.fields["assessment"].queryset) == [assessment]
    leads = set(form.fields["lead_auditor"].queryset)
    assert leads == {auditor, org_a[1][Role.RSSI]}


def test_formulaire_campagne_dates_inversees(org_a, auditor):
    form = CampaignForm(
        data={
            "name": "Audit",
            "audit_type": "INTERNAL",
            "scope": "SI",
            "lead_auditor": str(auditor.pk),
            "planned_start": "2027-03-05",
            "planned_end": "2027-03-01",
        },
        organization=org_a[0],
    )
    assert not form.is_valid()
    assert "planned_end" in form.errors


def test_formulaire_constat_sans_evaluation(auditor):
    free = new_campaign(auditor, name="Audit libre")
    assert "requirement" not in FindingForm(campaign=free).fields


def test_formulaire_constat_exigences_de_l_evaluation(campaign, assessment, manager):
    other = new_assessment(manager, name="Autre évaluation")
    queryset = FindingForm(campaign=campaign).fields["requirement"].queryset
    assert set(queryset) == set(RequirementAssessment.objects.filter(assessment=assessment))
    assert not set(queryset) & set(RequirementAssessment.objects.filter(assessment=other))


# --------------------------------------------------------------------------- #
# Vues                                                                        #
# --------------------------------------------------------------------------- #


def url(org, name, campaign=None, finding=None):
    kwargs = {"org_id": org.id}
    if campaign is not None:
        kwargs["campaign_id"] = campaign.id
    if finding is not None:
        kwargs["finding_id"] = finding.id
    return reverse(f"audits:{name}", kwargs=kwargs)


def login(client, org_fixture, role):
    client.force_login(org_fixture[1][role].user)


class TestVues:
    @pytest.mark.parametrize("role", Role.values)
    def test_consultation_par_tous_les_membres(self, client, org_a, campaign, role):
        login(client, org_a, role)
        org = org_a[0]
        assert client.get(url(org, "list")).status_code == 200
        html = client.get(url(org, "detail", campaign)).content.decode()
        assert campaign.name in html
        can_manage = role in (Role.AUDITOR, Role.RSSI)
        assert ("Démarrer la campagne" in html) == can_manage

    @pytest.mark.parametrize("role", [Role.RISK_MANAGER, Role.CONTRIBUTOR, Role.READER])
    def test_gestion_interdite(self, client, org_a, running, role):
        login(client, org_a, role)
        org = org_a[0]
        assert client.get(url(org, "create")).status_code == 403
        assert client.post(url(org, "start", running)).status_code == 403
        assert client.get(url(org, "finding_create", running)).status_code == 403
        assert client.post(url(org, "archive", running)).status_code == 403
        running.refresh_from_db()
        assert not running.is_archived

    def test_campagne_d_une_autre_organisation_404(self, client, org_b, campaign):
        login(client, org_b, Role.RSSI)
        assert client.get(url(org_b[0], "detail", campaign)).status_code == 404

    def test_creation(self, client, org_a, auditor):
        login(client, org_a, Role.AUDITOR)
        response = client.post(
            url(org_a[0], "create"),
            {
                "name": "Audit 2027",
                "audit_type": "INTERNAL",
                "scope": "SI",
                "lead_auditor": str(auditor.pk),
                "planned_start": "2027-03-01",
                "planned_end": "2027-03-05",
            },
        )
        campaign = AuditCampaign.objects.get(name="Audit 2027")
        assert response["Location"] == url(org_a[0], "detail", campaign)

    def test_constat_avec_exigence_forgee_refuse(self, client, org_a, running, manager):
        other = new_assessment(manager, name="Autre évaluation")
        login(client, org_a, Role.AUDITOR)
        response = client.post(
            url(org_a[0], "finding_create", running),
            {**nc(), "requirement": str(requirement(other).pk)},
        )
        assert response.status_code == 200  # formulaire réaffiché avec une erreur
        assert not AuditFinding.objects.exists()

    def test_cloture_demande_confirmation(self, client, org_a, running):
        login(client, org_a, Role.AUDITOR)
        response = client.post(url(org_a[0], "close", running), {"conclusion": "Synthèse"})
        assert response.status_code == 200
        running.refresh_from_db()
        assert running.status == CampaignStatus.IN_PROGRESS
        client.post(url(org_a[0], "close", running), {"conclusion": "Synthèse", "confirm": "on"})
        running.refresh_from_db()
        assert running.status == CampaignStatus.CLOSED

    def test_compteurs_et_filtre(self, client, org_a, auditor, running):
        add_finding(auditor, running)
        add_finding(auditor, running, finding_type=FindingType.OBSERVATION, title="Remarque")
        login(client, org_a, Role.READER)
        html = client.get(url(org_a[0], "detail", running) + "?type=OBSERVATION").content.decode()
        assert "Constats par type (2 au total)" in html
        assert "Remarque" in html and "Sauvegardes non isolées" not in html

    def test_compteurs_ignorent_les_constats_archives(self, client, org_a, auditor, running):
        add_finding(auditor, running)
        archived = add_finding(auditor, running, title="Erreur de saisie")
        services.set_finding_archived(actor=auditor, finding=archived, archived=True)
        login(client, org_a, Role.READER)
        html = client.get(url(org_a[0], "detail", running)).content.decode()
        assert "Constats par type (1 au total)" in html

    def test_constat_d_une_autre_campagne_404(self, client, org_a, auditor, running):
        finding = add_finding(auditor, running)
        other = new_campaign(auditor, name="Autre audit")
        login(client, org_a, Role.AUDITOR)
        response = client.get(url(org_a[0], "finding_update", other, finding))
        assert response.status_code == 404

    def test_bouton_nouveau_constat_reserve_aux_gestionnaires(self, client, org_a, running):
        login(client, org_a, Role.READER)
        html = client.get(url(org_a[0], "detail", running)).content.decode()
        assert "Nouveau constat" not in html
        login(client, org_a, Role.AUDITOR)
        html = client.get(url(org_a[0], "detail", running)).content.decode()
        assert "Nouveau constat" in html

    def test_campagne_en_cours_archivee_sans_saisie(self, client, org_a, auditor, running):
        finding = add_finding(auditor, running)
        services.set_campaign_archived(actor=auditor, campaign=running, archived=True)
        login(client, org_a, Role.AUDITOR)
        html = client.get(url(org_a[0], "detail", running)).content.decode()
        assert "Nouveau constat" not in html
        assert url(org_a[0], "finding_update", running, finding) not in html

    def test_modification_d_une_campagne_cloturee_redirigee(self, client, org_a, auditor, running):
        close(auditor, running)
        login(client, org_a, Role.AUDITOR)
        response = client.get(url(org_a[0], "update", running))
        assert response.status_code == 302
        assert response["Location"] == url(org_a[0], "detail", running)

    def test_constats_figes_apres_cloture_sans_lien_de_modification(
        self, client, org_a, auditor, running
    ):
        finding = add_finding(auditor, running)
        close(auditor, running)
        login(client, org_a, Role.AUDITOR)
        html = client.get(url(org_a[0], "detail", running)).content.decode()
        assert url(org_a[0], "finding_update", running, finding) not in html
        assert "Nouveau constat" not in html

    def test_lien_de_modification_pendant_l_audit(self, client, org_a, auditor, running):
        finding = add_finding(auditor, running)
        login(client, org_a, Role.AUDITOR)
        html = client.get(url(org_a[0], "detail", running)).content.decode()
        assert url(org_a[0], "finding_update", running, finding) in html

    def test_lien_audits_dans_la_navigation(self, client, org_a):
        login(client, org_a, Role.READER)
        html = client.get(url(org_a[0], "list")).content.decode()
        assert f'href="{url(org_a[0], "list")}"' in html

    def test_nombre_de_requetes_fixe(self, client, org_a, auditor, django_assert_max_num_queries):
        for number in range(4):
            campaign = services.start_campaign(
                actor=auditor, campaign=new_campaign(auditor, name=f"Audit {number}")
            )
            add_finding(auditor, campaign)
        login(client, org_a, Role.READER)
        with django_assert_max_num_queries(15):
            assert client.get(url(org_a[0], "list")).status_code == 200
