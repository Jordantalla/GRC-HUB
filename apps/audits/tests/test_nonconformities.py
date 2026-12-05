"""Tests du suivi des non-conformités, étape 8c (EF-74, RM-9, RM-12)."""

import datetime

import pytest
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.urls import reverse
from django.utils import timezone

from apps.audit_log.models import AuditAction, AuditEvent
from apps.audit_log.services import verify_chain
from apps.audit_log.views import describe_changes
from apps.audits import selectors, services
from apps.audits.forms import CorrectiveActionForm
from apps.audits.models import AuditFinding, FindingType, NcStatus
from apps.audits.services import AuditError
from apps.organizations.models import Role
from apps.treatment import services as treatment_services
from apps.treatment.models import MeasureStatus

from .test_audits import add_finding, close, login, new_campaign, url

pytestmark = pytest.mark.django_db


@pytest.fixture
def auditor(org_a):
    return org_a[1][Role.AUDITOR]


@pytest.fixture
def manager(org_a):
    return org_a[1][Role.RISK_MANAGER]


@pytest.fixture
def running(auditor):
    return services.start_campaign(actor=auditor, campaign=new_campaign(auditor))


@pytest.fixture
def nc(auditor, running):
    return add_finding(auditor, running)  # non-conformité majeure


def new_measure(manager, title="Isoler les sauvegardes"):
    return treatment_services.create_measure(
        actor=manager,
        data={
            "title": title,
            "measure_type": "RESILIENCE",
            "owner": manager,
            "due_date": timezone.localdate() + datetime.timedelta(days=30),
        },
    )


def set_status(manager, measure, status, note=""):
    return treatment_services.update_progress(
        actor=manager, measure=measure, data={"status": status, "progress_note": note}
    )


def define(actor, finding, measures, cause="Procédure de sauvegarde absente"):
    return services.define_corrective_action(
        actor=actor, finding=finding, data={"root_cause": cause, "measures": measures}
    )


def close_nc(actor, finding, comment="Restauration testée avec succès le 3 mars"):
    return services.close_nonconformity(actor=actor, finding=finding, data={"comment": comment})


@pytest.fixture
def defined(manager, nc):
    measure = new_measure(manager)
    return define(manager, nc, [measure]), measure


# --------------------------------------------------------------------------- #
# Entrée dans le suivi                                                        #
# --------------------------------------------------------------------------- #


class TestEntreeDansLeSuivi:
    def test_non_conformite_ouverte_a_la_creation(self, nc):
        assert nc.nc_status == NcStatus.OPEN

    @pytest.mark.parametrize(
        "finding_type", [FindingType.OBSERVATION, FindingType.IMPROVEMENT, FindingType.CONFORMITY]
    )
    def test_autres_constats_non_suivis(self, auditor, running, finding_type):
        assert add_finding(auditor, running, finding_type=finding_type).nc_status == ""

    def test_requalification_en_non_conformite(self, auditor, running):
        finding = add_finding(auditor, running, finding_type=FindingType.OBSERVATION)
        finding = services.update_finding(
            actor=auditor, finding=finding, data={"finding_type": FindingType.MINOR_NC}
        )
        assert finding.nc_status == NcStatus.OPEN

    def test_requalification_avant_traitement(self, auditor, nc):
        finding = services.update_finding(
            actor=auditor, finding=nc, data={"finding_type": FindingType.OBSERVATION}
        )
        assert finding.nc_status == ""

    def test_nc_mineure_reste_suivie(self, auditor, defined):
        finding, _ = defined
        finding = services.update_finding(
            actor=auditor, finding=finding, data={"finding_type": FindingType.MINOR_NC}
        )
        assert finding.nc_status == NcStatus.ACTION_DEFINED

    def test_requalification_refusee_une_fois_le_traitement_commence(self, auditor, defined):
        finding, _ = defined
        with pytest.raises(AuditError, match="requalifiée"):
            services.update_finding(
                actor=auditor, finding=finding, data={"finding_type": FindingType.OBSERVATION}
            )

    def test_requalification_refusee_si_une_mesure_est_associee(self, auditor, manager, nc):
        services.create_measure_for_nonconformity(actor=manager, finding=nc)
        with pytest.raises(AuditError, match="requalifiée"):
            services.update_finding(
                actor=auditor, finding=nc, data={"finding_type": FindingType.OBSERVATION}
            )


# --------------------------------------------------------------------------- #
# Action corrective (EF-74 CA2)                                               #
# --------------------------------------------------------------------------- #


class TestActionCorrective:
    def test_cause_et_mesures(self, defined):
        finding, measure = defined
        assert finding.nc_status == NcStatus.ACTION_DEFINED
        assert finding.root_cause == "Procédure de sauvegarde absente"
        assert list(finding.measures.all()) == [measure]
        event = AuditEvent.objects.get(action=AuditAction.NC_ACTION_DEFINED)
        assert describe_changes(event) == (
            f"Non-conformité — C1 — Ouverte → Action corrective définie — mesures : "
            f"{measure.reference}"
        )
        assert verify_chain().ok

    @pytest.mark.parametrize("role", [Role.AUDITOR, Role.CONTRIBUTOR, Role.READER])
    def test_reservee_au_plan_de_traitement(self, org_a, manager, nc, role):
        """Séparation des tâches : l'auditeur ne définit pas les actions qu'il vérifiera."""
        with pytest.raises(PermissionDenied):
            define(org_a[1][role], nc, [new_measure(manager)])

    def test_rssi_autorise(self, org_a, manager, nc):
        assert define(org_a[1][Role.RSSI], nc, [new_measure(manager)]).nc_status

    def test_cause_obligatoire(self, manager, nc):
        with pytest.raises(AuditError, match="cause"):
            define(manager, nc, [new_measure(manager)], cause="")

    def test_au_moins_une_mesure(self, manager, nc):
        with pytest.raises(AuditError, match="au moins une mesure"):
            define(manager, nc, [])

    def test_mesure_d_une_autre_organisation(self, manager, nc, org_b):
        foreign = new_measure(org_b[1][Role.RSSI])
        with pytest.raises(PermissionDenied):
            define(manager, nc, [foreign])

    def test_mesure_archivee_refusee(self, manager, nc):
        measure = new_measure(manager)
        treatment_services.set_archived(actor=manager, measure=measure, archived=True)
        with pytest.raises(AuditError, match="archivée"):
            define(manager, nc, [measure])

    def test_mesure_deja_associee_puis_archivee_conservee(self, manager, defined):
        finding, measure = defined
        treatment_services.set_archived(actor=manager, measure=measure, archived=True)
        other = new_measure(manager, "Autre")
        finding = define(manager, finding, [measure, other], cause="Cause précisée")
        assert set(finding.measures.all()) == {measure, other}

    def test_champ_hors_liste_blanche(self, manager, nc):
        with pytest.raises(PermissionDenied):
            services.define_corrective_action(
                actor=manager, finding=nc, data={"nc_status": NcStatus.CLOSED}
            )

    def test_constat_qui_n_est_pas_une_nc(self, auditor, manager, running):
        finding = add_finding(auditor, running, finding_type=FindingType.OBSERVATION)
        with pytest.raises(AuditError, match="Seule une non-conformité"):
            define(manager, finding, [new_measure(manager)])

    def test_suivi_continue_apres_cloture_de_campagne(self, auditor, manager, running, nc):
        """RM-9 : la campagne est figée, pas le suivi de ses non-conformités."""
        close(auditor, running)
        assert define(manager, nc, [new_measure(manager)]).nc_status == NcStatus.ACTION_DEFINED

    def test_campagne_archivee_suspend_le_suivi(self, auditor, manager, running, nc):
        services.set_campaign_archived(actor=auditor, campaign=running, archived=True)
        with pytest.raises(AuditError, match="archivée"):
            define(manager, nc, [new_measure(manager)])

    def test_constat_archive_suspend_le_suivi(self, auditor, manager, nc):
        services.set_finding_archived(actor=auditor, finding=nc, archived=True)
        with pytest.raises(AuditError, match="archivé"):
            define(manager, nc, [new_measure(manager)])

    def test_autre_organisation(self, nc, org_b):
        other = org_b[1][Role.RSSI]
        with pytest.raises(PermissionDenied):
            define(other, nc, [new_measure(other)])

    def test_mesure_creee_en_un_clic(self, manager, running, nc):
        measure = services.create_measure_for_nonconformity(actor=manager, finding=nc)
        assert measure.title == "C1 — Sauvegardes non isolées"
        assert measure.owner == manager
        assert measure.due_date == timezone.localdate() + datetime.timedelta(days=90)
        assert running.name in measure.description
        assert list(nc.measures.all()) == [measure]
        nc.refresh_from_db()
        assert nc.nc_status == NcStatus.OPEN  # la cause reste à analyser
        assert AuditEvent.objects.filter(action=AuditAction.NC_MEASURE_CREATED).exists()

    def test_mesure_en_un_clic_reservee(self, auditor, nc):
        with pytest.raises(PermissionDenied):
            services.create_measure_for_nonconformity(actor=auditor, finding=nc)


# --------------------------------------------------------------------------- #
# Clôture (EF-74 CA3, RM-12)                                                  #
# --------------------------------------------------------------------------- #


class TestCloture:
    def test_cloture_apres_realisation(self, auditor, manager, defined):
        finding, measure = defined
        set_status(manager, measure, MeasureStatus.DONE)
        finding = close_nc(auditor, finding)
        assert finding.nc_status == NcStatus.CLOSED
        assert finding.nc_closed_by == auditor.user
        assert finding.nc_closed_at is not None
        assert finding.nc_closure_comment.startswith("Restauration")
        assert AuditEvent.objects.filter(action=AuditAction.NC_CLOSED).exists()

    @pytest.mark.parametrize("role", [Role.RISK_MANAGER, Role.CONTRIBUTOR, Role.READER])
    def test_reservee_a_l_auditeur_et_au_rssi(self, org_a, manager, defined, role):
        finding, measure = defined
        set_status(manager, measure, MeasureStatus.DONE)
        with pytest.raises(PermissionDenied):
            close_nc(org_a[1][role], finding)

    def test_rssi_autorise(self, org_a, manager, defined):
        finding, measure = defined
        set_status(manager, measure, MeasureStatus.DONE)
        assert close_nc(org_a[1][Role.RSSI], finding).nc_status == NcStatus.CLOSED

    def test_action_corrective_d_abord(self, auditor, nc):
        with pytest.raises(AuditError, match="Définissez d'abord"):
            close_nc(auditor, nc)

    def test_mesure_non_terminee(self, auditor, defined):
        finding, measure = defined
        with pytest.raises(AuditError, match=f"non terminées : {measure.reference}"):
            close_nc(auditor, finding)

    def test_mesure_en_cours(self, auditor, manager, defined):
        finding, measure = defined
        set_status(manager, measure, MeasureStatus.IN_PROGRESS)
        with pytest.raises(AuditError, match="non terminées"):
            close_nc(auditor, finding)

    def test_une_terminee_une_en_cours(self, auditor, manager, defined):
        finding, measure = defined
        other = new_measure(manager, "Former l'équipe")
        define(manager, finding, [measure, other])
        set_status(manager, measure, MeasureStatus.DONE)
        with pytest.raises(AuditError, match=f"non terminées : {other.reference}"):
            close_nc(auditor, finding)

    def test_toutes_abandonnees(self, auditor, manager, defined):
        finding, measure = defined
        set_status(manager, measure, MeasureStatus.ABANDONED, note="Remplacée")
        with pytest.raises(AuditError, match="Aucune action corrective n'est terminée"):
            close_nc(auditor, finding)

    def test_terminee_et_abandonnee(self, auditor, manager, defined):
        finding, measure = defined
        other = new_measure(manager, "Autre piste")
        define(manager, finding, [measure, other])
        set_status(manager, measure, MeasureStatus.DONE)
        set_status(manager, other, MeasureStatus.ABANDONED, note="Inutile")
        assert close_nc(auditor, finding).nc_status == NcStatus.CLOSED

    def test_mesure_archivee_ignoree(self, auditor, manager, defined):
        finding, measure = defined
        other = new_measure(manager, "Doublon")
        define(manager, finding, [measure, other])
        set_status(manager, measure, MeasureStatus.DONE)
        treatment_services.set_archived(actor=manager, measure=other, archived=True)
        assert close_nc(auditor, finding).nc_status == NcStatus.CLOSED

    def test_commentaire_obligatoire(self, auditor, manager, defined):
        finding, measure = defined
        set_status(manager, measure, MeasureStatus.DONE)
        with pytest.raises(AuditError, match="efficacité"):
            close_nc(auditor, finding, comment="")

    def test_close_definitive(self, auditor, manager, defined):
        finding, measure = defined
        set_status(manager, measure, MeasureStatus.DONE)
        close_nc(auditor, finding)
        with pytest.raises(AuditError, match="close"):
            define(manager, finding, [measure])
        with pytest.raises(AuditError, match="close"):
            close_nc(auditor, finding)
        with pytest.raises(AuditError, match="close"):
            services.create_measure_for_nonconformity(actor=manager, finding=finding)

    def test_cloture_apres_cloture_de_campagne(self, auditor, manager, running, defined):
        finding, measure = defined
        close(auditor, running)
        set_status(manager, measure, MeasureStatus.DONE)
        assert close_nc(auditor, finding).nc_status == NcStatus.CLOSED


# --------------------------------------------------------------------------- #
# Contraintes en base                                                         #
# --------------------------------------------------------------------------- #


class TestContraintes:
    def _update(self, finding, **fields):
        with pytest.raises(IntegrityError), transaction.atomic():
            AuditFinding.objects.filter(pk=finding.pk).update(**fields)

    def test_nc_sans_statut(self, nc):
        self._update(nc, nc_status="")

    def test_observation_suivie(self, auditor, running):
        finding = add_finding(auditor, running, finding_type=FindingType.OBSERVATION)
        self._update(finding, nc_status=NcStatus.OPEN)

    def test_action_sans_cause(self, nc):
        self._update(nc, nc_status=NcStatus.ACTION_DEFINED)

    def test_close_incomplete(self, defined):
        finding, _ = defined
        self._update(finding, nc_status=NcStatus.CLOSED)


# --------------------------------------------------------------------------- #
# Sélecteurs et formulaire                                                    #
# --------------------------------------------------------------------------- #


def test_liste_et_synthese(org_a, auditor, manager, running, defined):
    finding, measure = defined
    second = add_finding(auditor, running, finding_type=FindingType.MINOR_NC, title="Mineure")
    add_finding(auditor, running, finding_type=FindingType.OBSERVATION, title="Remarque")
    archived = add_finding(auditor, running, title="Archivée")
    services.set_finding_archived(actor=auditor, finding=archived, archived=True)
    org = org_a[0]
    assert {f.pk for f in selectors.nonconformities_of(org)} == {finding.pk, second.pk}
    open_only = selectors.nonconformities_of(org, status=NcStatus.OPEN)
    assert [f.pk for f in open_only] == [second.pk]
    summary = selectors.nonconformity_summary(org)
    assert summary["total"] == 2
    assert [count for _, _, count in summary["by_status"]] == [1, 1]
    set_status(manager, measure, MeasureStatus.DONE)
    close_nc(auditor, finding)
    assert [f.pk for f in selectors.nonconformities_of(org)] == [second.pk]
    assert {f.pk for f in selectors.nonconformities_of(org, status="ALL")} == {
        finding.pk,
        second.pk,
    }
    assert selectors.nonconformities_of(org, status="ALL").get(pk=finding.pk).measure_count == 1


def test_nombre_de_mesures_actives(org_a, manager, nc):
    """Compté par sous-requête (compatible Oracle) : 0 sans mesure, archivées exclues."""
    org = org_a[0]
    assert selectors.nonconformities_of(org).get(pk=nc.pk).measure_count == 0
    kept, archived = new_measure(manager, "Mesure gardée"), new_measure(manager, "Mesure retirée")
    define(manager, nc, [kept, archived])
    treatment_services.set_archived(actor=manager, measure=archived, archived=True)
    assert selectors.nonconformities_of(org).get(pk=nc.pk).measure_count == 1


def test_synthese_ignore_les_campagnes_archivees(org_a, auditor, running, nc):
    services.set_campaign_archived(actor=auditor, campaign=running, archived=True)
    assert selectors.nonconformity_summary(org_a[0])["total"] == 0


def test_formulaire_limite_aux_mesures_de_l_organisation(org_a, org_b, manager, nc):
    mine = new_measure(manager)
    archived = new_measure(manager, "Archivée")
    treatment_services.set_archived(actor=manager, measure=archived, archived=True)
    new_measure(org_b[1][Role.RSSI], "Étrangère")
    form = CorrectiveActionForm(organization=org_a[0], finding=nc)
    assert list(form.fields["measures"].queryset) == [mine]


# --------------------------------------------------------------------------- #
# Vues                                                                        #
# --------------------------------------------------------------------------- #


def nc_url(org, finding, name="nc_detail"):
    return reverse(
        f"audits:{name}",
        kwargs={"org_id": org.id, "campaign_id": finding.campaign_id, "finding_id": finding.id},
    )


class TestVues:
    @pytest.mark.parametrize("role", Role.values)
    def test_consultation_par_tous(self, client, org_a, nc, role):
        login(client, org_a, role)
        assert client.get(url(org_a[0], "nc_list")).status_code == 200
        html = client.get(nc_url(org_a[0], nc)).content.decode()
        assert "Sauvegardes non isolées" in html
        can_define = role in (Role.RSSI, Role.RISK_MANAGER)
        assert ("Définir l'action corrective" in html) == can_define

    def test_constat_non_nc_404(self, client, org_a, auditor, running):
        finding = add_finding(auditor, running, finding_type=FindingType.OBSERVATION)
        login(client, org_a, Role.READER)
        assert client.get(nc_url(org_a[0], finding)).status_code == 404

    def test_autre_organisation_404(self, client, org_b, nc):
        login(client, org_b, Role.RSSI)
        assert client.get(nc_url(org_b[0], nc)).status_code == 404

    def test_definir_par_formulaire(self, client, org_a, manager, nc):
        measure = new_measure(manager)
        login(client, org_a, Role.RISK_MANAGER)
        response = client.post(
            nc_url(org_a[0], nc, "nc_action"),
            {"root_cause": "Pas de procédure", "measures": [str(measure.pk)]},
        )
        assert response["Location"] == nc_url(org_a[0], nc)
        nc.refresh_from_db()
        assert nc.nc_status == NcStatus.ACTION_DEFINED

    @pytest.mark.parametrize("role", [Role.AUDITOR, Role.CONTRIBUTOR, Role.READER])
    def test_definir_interdit(self, client, org_a, nc, role):
        login(client, org_a, role)
        assert client.get(nc_url(org_a[0], nc, "nc_action")).status_code == 403
        assert client.post(nc_url(org_a[0], nc, "nc_create_measure")).status_code == 403

    def test_mesure_en_un_clic(self, client, org_a, nc):
        login(client, org_a, Role.RISK_MANAGER)
        response = client.post(nc_url(org_a[0], nc, "nc_create_measure"))
        assert response["Location"] == nc_url(org_a[0], nc)
        assert nc.measures.count() == 1

    def test_clore_par_formulaire(self, client, org_a, manager, defined):
        finding, measure = defined
        set_status(manager, measure, MeasureStatus.DONE)
        login(client, org_a, Role.AUDITOR)
        detail = client.get(nc_url(org_a[0], finding)).content.decode()
        assert "Vérifier et clore" in detail
        response = client.post(nc_url(org_a[0], finding, "nc_close"), {"comment": "Vérifié"})
        assert response.status_code == 200  # confirmation manquante
        client.post(nc_url(org_a[0], finding, "nc_close"), {"comment": "Vérifié", "confirm": "on"})
        finding.refresh_from_db()
        assert finding.nc_status == NcStatus.CLOSED
        html = client.get(nc_url(org_a[0], finding)).content.decode()
        assert "Vérifié" in html and "Vérifier et clore" not in html

    def test_bouton_clore_reserve(self, client, org_a, manager, defined):
        finding, measure = defined
        set_status(manager, measure, MeasureStatus.DONE)
        login(client, org_a, Role.RISK_MANAGER)
        html = client.get(nc_url(org_a[0], finding)).content.decode()
        assert "Vérifier et clore" not in html
        assert "un auditeur ou le RSSI peut vérifier" in html

    def test_clore_interdit_au_risk_manager(self, client, org_a, manager, defined):
        finding, measure = defined
        set_status(manager, measure, MeasureStatus.DONE)
        login(client, org_a, Role.RISK_MANAGER)
        assert client.get(nc_url(org_a[0], finding, "nc_close")).status_code == 403

    def test_conditions_de_cloture_affichees(self, client, org_a, defined):
        finding, measure = defined
        login(client, org_a, Role.AUDITOR)
        html = client.get(nc_url(org_a[0], finding)).content.decode()
        assert f"non terminées : {measure.reference}" in html
        assert "Vérifier et clore" not in html
        html = client.get(nc_url(org_a[0], finding, "nc_close")).content.decode()
        main = html.split("<main")[1].split("</main>")[0]  # contenu (hors palette de recherche)
        assert "Clôture impossible" in html and "<form" not in main

    def test_formulaires_inaccessibles_une_fois_close(self, client, org_a, auditor, manager,
                                                      defined):  # fmt: skip
        finding, measure = defined
        set_status(manager, measure, MeasureStatus.DONE)
        close_nc(auditor, finding)
        login(client, org_a, Role.RSSI)
        assert client.get(nc_url(org_a[0], finding, "nc_action")).status_code == 302
        assert client.get(nc_url(org_a[0], finding, "nc_close")).status_code == 302

    def test_lien_de_suivi_depuis_la_campagne(self, client, org_a, running, nc):
        login(client, org_a, Role.READER)
        html = client.get(url(org_a[0], "detail", running)).content.decode()
        assert nc_url(org_a[0], nc) in html

    def test_filtre_de_la_liste(self, client, org_a, auditor, manager, running, defined):
        finding, _ = defined
        add_finding(auditor, running, title="Toujours ouverte")
        login(client, org_a, Role.READER)
        html = client.get(url(org_a[0], "nc_list") + "?statut=OPEN").content.decode()
        assert "Toujours ouverte" in html and finding.title not in html

    def test_tableau_de_bord(self, client, org_a, nc):
        login(client, org_a, Role.READER)
        html = client.get(reverse("dashboard:dashboard", kwargs={"org_id": org_a[0].id})).content
        html = html.decode()
        assert "Non-conformités non closes (1)" in html
        assert nc_url(org_a[0], nc) in html

    def test_nombre_de_requetes_de_la_liste(self, client, org_a, auditor, running,
                                            django_assert_max_num_queries):  # fmt: skip
        for number in range(6):
            add_finding(auditor, running, title=f"NC {number}")
        login(client, org_a, Role.READER)
        with django_assert_max_num_queries(12):
            assert client.get(url(org_a[0], "nc_list")).status_code == 200
