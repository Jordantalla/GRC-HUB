"""Tests du plan de traitement (EF-30) : règles, services, autorisations et pages."""

import datetime
import re
from decimal import Decimal

import pytest
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.urls import reverse

from apps.audit_log.models import AuditAction, AuditEvent
from apps.audit_log.services import verify_chain
from apps.ebios import services as ebios_services
from apps.ebios.tests.conftest import add
from apps.organizations.models import Role
from apps.risk_core import services as study_services
from apps.risk_core.models import Risk
from apps.treatment import rules, services
from apps.treatment.models import SecurityMeasure
from tests.factories import MembershipFactory

pytestmark = pytest.mark.django_db

TODAY = datetime.date(2026, 12, 3)


@pytest.fixture
def contributor(org_a):
    return org_a[1][Role.CONTRIBUTOR]


@pytest.fixture
def risk(manager, study, strategic):
    add(
        manager, study, "scenarios-operationnels", name="Hameçonnage",
        strategic_scenario=strategic["scenario"], operating_mode="Courriel piégé",
        supporting_assets=[], likelihood=3, likelihood_justification="Fréquent",
    )  # fmt: skip
    ebios_services.sync_register(actor=manager, study=study)
    return Risk.objects.get(study=study)


def measure_data(owner, **extra):
    return {
        "title": "Sauvegardes hors ligne",
        "measure_type": "RESILIENCE",
        "owner": owner,
        "due_date": TODAY + datetime.timedelta(days=30),
        **extra,
    }


@pytest.fixture
def measure(manager, contributor, risk):
    return services.create_measure(actor=manager, data=measure_data(contributor, risks=[risk]))


def url(org, name, measure=None, **params):
    kwargs = {"org_id": org.id}
    if measure is not None:
        kwargs["measure_id"] = measure.id
    return reverse(f"treatment:{name}", kwargs=kwargs)


def login(client, org_fixture, role):
    client.force_login(org_fixture[1][role].user)


# =========================================================================== #
# Règles (fonctions pures)                                                    #
# =========================================================================== #


class TestRegles:
    @pytest.mark.parametrize(
        ("status", "progress", "expected"),
        [("TODO", 70, 0), ("DONE", 10, 100), ("IN_PROGRESS", 0, 0), ("IN_PROGRESS", 100, 100),
         ("ABANDONED", 30, 30)],
    )  # fmt: skip
    def test_avancement_normalise(self, status, progress, expected):
        assert rules.normalize_progress(status, progress) == expected

    @pytest.mark.parametrize("bad", [-1, 101, None, True, 4.5, "50"])
    def test_avancement_invalide(self, bad):
        with pytest.raises(rules.MeasureRuleError, match="0 à 100"):
            rules.normalize_progress("IN_PROGRESS", bad)

    def test_statut_inconnu(self):
        with pytest.raises(rules.MeasureRuleError, match="Statut"):
            rules.normalize_progress("FINI", 100)

    def test_abandon_justifie(self):
        with pytest.raises(rules.MeasureRuleError, match="abandonnée"):
            rules.check_abandon("ABANDONED", "   ")
        rules.check_abandon("ABANDONED", "Remplacée par M2")
        rules.check_abandon("DONE", "")

    @pytest.mark.parametrize("bad", [Decimal("-0.01"), -1, 1.5, "10"])
    def test_cout_invalide(self, bad):
        with pytest.raises(rules.MeasureRuleError, match="positif"):
            rules.check_cost(bad)

    @pytest.mark.parametrize(
        ("status", "due", "expected"),
        [("TODO", TODAY - datetime.timedelta(days=1), 1),
         ("IN_PROGRESS", TODAY - datetime.timedelta(days=10), 10),
         ("TODO", TODAY, 0),  # échéance AUJOURD'HUI : pas encore en retard
         ("DONE", TODAY - datetime.timedelta(days=5), 0),
         ("ABANDONED", TODAY - datetime.timedelta(days=5), 0)],
    )  # fmt: skip
    def test_retard(self, status, due, expected):
        assert rules.days_overdue(status, due, TODAY) == expected


# =========================================================================== #
# Services                                                                    #
# =========================================================================== #


class TestCreation:
    def test_creation_et_numerotation(self, manager, contributor, measure, risk):
        assert measure.reference == "M1" and list(measure.risks.all()) == [risk]
        second = services.create_measure(actor=manager, data=measure_data(contributor))
        assert second.number == 2
        event = AuditEvent.objects.order_by("-sequence").first()
        assert event.action == AuditAction.MEASURE_CREATED
        assert verify_chain().ok

    def test_avancement_force_par_le_statut(self, manager, contributor):
        measure = services.create_measure(
            actor=manager, data=measure_data(contributor, status="DONE", progress=0)
        )
        assert measure.progress == 100

    @pytest.mark.parametrize("role", [Role.CONTRIBUTOR, Role.READER])
    def test_roles_sans_droit(self, org_a, contributor, role):
        with pytest.raises(PermissionDenied):
            services.create_measure(actor=org_a[1][role], data=measure_data(contributor))

    def test_champ_hors_liste_blanche(self, manager, contributor):
        with pytest.raises(PermissionDenied):
            services.create_measure(actor=manager, data=measure_data(contributor, number=99))

    def test_lecteur_ne_peut_pas_etre_responsable(self, org_a, manager):
        with pytest.raises(services.MeasureError, match="responsable"):
            services.create_measure(actor=manager, data=measure_data(org_a[1][Role.READER]))

    def test_membre_inactif_refuse(self, org_a, manager):
        inactive = MembershipFactory(organization=org_a[0], role=Role.CONTRIBUTOR, is_active=False)
        with pytest.raises(services.MeasureError):
            services.create_measure(actor=manager, data=measure_data(inactive))

    def test_responsable_d_une_autre_organisation(self, manager, org_b):
        with pytest.raises(PermissionDenied):
            services.create_measure(actor=manager, data=measure_data(org_b[1][Role.RSSI]))

    def test_risque_d_une_autre_organisation(self, manager, contributor, org_b, risk):
        other_study = study_services.create_study(actor=org_b[1][Role.RSSI], name="Autre")
        foreign = Risk.objects.create(
            organization=org_b[0], study=other_study, number=1, name="X", gravity=2
        )
        with pytest.raises(PermissionDenied):
            services.create_measure(
                actor=manager, data=measure_data(contributor, risks=[risk, foreign])
            )

    def test_risque_d_une_etude_archivee(self, manager, contributor, study, risk):
        study_services.archive_study(actor=manager, study=study)
        with pytest.raises(services.MeasureError, match="archivée"):
            services.create_measure(actor=manager, data=measure_data(contributor, risks=[risk]))

    @pytest.mark.parametrize(
        ("extra", "message"),
        [({"title": "  "}, "intitulé"), ({"measure_type": "AUTRE"}, "Type"),
         ({"due_date": None}, "échéance"), ({"estimated_cost": Decimal("-5")}, "positif"),
         ({"status": "ABANDONED", "progress": 10}, "abandonnée")],
    )  # fmt: skip
    def test_regles(self, manager, contributor, extra, message):
        with pytest.raises(services.MeasureError, match=message):
            services.create_measure(actor=manager, data=measure_data(contributor, **extra))

    def test_contraintes_en_base(self, measure):
        for change in ({"progress": 101}, {"status": "DONE", "progress": 50},
                       {"status": "TODO", "progress": 10},
                       {"status": "ABANDONED", "progress_note": ""}):  # fmt: skip
            with pytest.raises(IntegrityError), transaction.atomic():
                SecurityMeasure.objects.filter(pk=measure.pk).update(**change)


class TestModification:
    def test_modification_tracee(self, manager, measure):
        services.update_measure(actor=manager, measure=measure, data={"risks": [], "title": "X"})
        measure.refresh_from_db()
        assert measure.title == "X" and not measure.risks.exists()
        event = AuditEvent.objects.order_by("-sequence").first()
        assert event.action == AuditAction.MEASURE_UPDATED
        assert event.changes["champs"] == ["intitulé", "risques couverts"]

    def test_aucune_trace_sans_changement(self, manager, measure):
        before = AuditEvent.objects.count()
        services.update_measure(actor=manager, measure=measure, data={"title": measure.title})
        assert AuditEvent.objects.count() == before

    def test_responsable_devenu_inactif_conserve(self, manager, measure, contributor):
        contributor.is_active = False
        contributor.save()
        services.update_measure(actor=manager, measure=measure, data={"title": "Renommée"})

    def test_mesure_d_une_autre_organisation(self, org_b, measure):
        """Le RSSI de B a tous les droits... dans B seulement (anti-IDOR)."""
        rssi_b = org_b[1][Role.RSSI]
        with pytest.raises(PermissionDenied):
            services.update_measure(actor=rssi_b, measure=measure, data={})
        with pytest.raises(PermissionDenied):
            services.update_progress(actor=rssi_b, measure=measure, data={"status": "DONE"})
        with pytest.raises(PermissionDenied):
            services.set_archived(actor=rssi_b, measure=measure, archived=True)
        measure.refresh_from_db()
        assert (measure.status, measure.is_archived) == ("TODO", False)

    def test_mesure_archivee(self, manager, measure):
        services.set_archived(actor=manager, measure=measure, archived=True)
        with pytest.raises(services.MeasureError, match="archivée"):
            services.update_measure(actor=manager, measure=measure, data={"title": "X"})
        with pytest.raises(services.MeasureError, match="déjà archivée"):
            services.set_archived(actor=manager, measure=measure, archived=True)
        services.set_archived(actor=manager, measure=measure, archived=False)
        measure.refresh_from_db()
        assert not measure.is_archived


class TestAvancement:
    def test_le_responsable_met_a_jour(self, contributor, measure):
        services.update_progress(
            actor=contributor, measure=measure, data={"status": "IN_PROGRESS", "progress": 40}
        )
        measure.refresh_from_db()
        assert (measure.status, measure.progress) == ("IN_PROGRESS", 40)
        event = AuditEvent.objects.order_by("-sequence").first()
        assert event.action == AuditAction.MEASURE_PROGRESS_UPDATED
        assert event.changes["avancement"] == 40

    def test_un_autre_contributeur_refuse(self, org_a, measure):
        other = MembershipFactory(organization=org_a[0], role=Role.CONTRIBUTOR)
        with pytest.raises(PermissionDenied):
            services.update_progress(actor=other, measure=measure, data={"progress": 10})

    def test_le_risk_manager_peut_tout_mettre_a_jour(self, manager, measure):
        services.update_progress(actor=manager, measure=measure, data={"status": "DONE"})
        measure.refresh_from_db()
        assert measure.progress == 100

    def test_le_lecteur_refuse(self, org_a, measure):
        with pytest.raises(PermissionDenied):
            services.update_progress(actor=org_a[1][Role.READER], measure=measure, data={})

    def test_pas_de_modification_de_la_definition(self, contributor, measure):
        """Le responsable met à jour l'avancement, pas l'échéance ni le titre."""
        with pytest.raises(PermissionDenied):
            services.update_progress(
                actor=contributor, measure=measure, data={"due_date": TODAY.replace(year=2030)}
            )

    def test_abandon_sans_explication(self, contributor, measure):
        with pytest.raises(services.MeasureError, match="abandonnée"):
            services.update_progress(
                actor=contributor, measure=measure, data={"status": "ABANDONED", "progress": 0}
            )


def test_nouvelle_version_conserve_la_couverture(manager, rssi, study, measure, risk):
    study_services.start_study(actor=manager, study=study)
    study_services.validate_study(actor=rssi, study=study)
    v2 = study_services.create_new_version(actor=manager, study=study)
    new_risk = Risk.objects.get(study=v2)
    assert set(measure.risks.all()) == {risk, new_risk}


# =========================================================================== #
# Pages                                                                       #
# =========================================================================== #


class TestPages:
    @pytest.mark.parametrize("role", Role.values)
    def test_plan_et_fiche_visibles_par_tous(self, client, org_a, measure, role):
        login(client, org_a, role)
        assert client.get(url(org_a[0], "plan")).status_code == 200
        assert client.get(url(org_a[0], "detail", measure)).status_code == 200

    def test_autre_organisation_404(self, client, org_a, org_b, measure):
        login(client, org_b, Role.RSSI)
        assert client.get(url(org_a[0], "plan")).status_code == 404
        # Mesure de A demandée sous l'adresse de B : introuvable (pas de fuite).
        for name in ("detail", "update", "progress"):
            assert client.get(url(org_b[0], name, measure)).status_code == 404
        assert client.post(url(org_b[0], "archive", measure)).status_code == 404

    @pytest.mark.parametrize("role", [Role.CONTRIBUTOR, Role.READER])
    def test_definition_interdite(self, client, org_a, measure, role):
        login(client, org_a, role)
        assert client.get(url(org_a[0], "create")).status_code == 403
        assert client.get(url(org_a[0], "update", measure)).status_code == 403
        assert client.post(url(org_a[0], "archive", measure)).status_code == 403
        html = client.get(url(org_a[0], "plan")).content.decode()
        assert url(org_a[0], "create") not in html

    def test_mes_actions(self, client, org_a, measure):
        login(client, org_a, Role.CONTRIBUTOR)
        html = client.get(url(org_a[0], "my_actions")).content.decode()
        assert "Sauvegardes hors ligne" in html
        login(client, org_a, Role.RISK_MANAGER)
        html = client.get(url(org_a[0], "my_actions")).content.decode()
        assert "Sauvegardes hors ligne" not in html  # pas responsable de cette mesure
        login(client, org_a, Role.READER)
        assert client.get(url(org_a[0], "my_actions")).status_code == 403

    def test_avancement_par_le_responsable(self, client, org_a, measure):
        login(client, org_a, Role.CONTRIBUTOR)
        response = client.post(
            url(org_a[0], "progress", measure),
            {"status": "IN_PROGRESS", "progress": "60", "progress_note": "Commande passée"},
        )
        assert response.status_code == 302
        measure.refresh_from_db()
        assert measure.progress == 60

    def test_avancement_d_une_mesure_d_un_autre(self, client, org_a, measure):
        other = MembershipFactory(organization=org_a[0], role=Role.CONTRIBUTOR)
        client.force_login(other.user)
        assert client.get(url(org_a[0], "progress", measure)).status_code == 403
        response = client.post(url(org_a[0], "progress", measure), {"status": "DONE"})
        assert response.status_code == 403
        html = client.get(url(org_a[0], "detail", measure)).content.decode()
        assert url(org_a[0], "progress", measure) not in html

    def test_erreurs_sous_les_champs(self, client, org_a, measure):
        login(client, org_a, Role.CONTRIBUTOR)
        html = client.post(
            url(org_a[0], "progress", measure), {"status": "ABANDONED"}
        ).content.decode()
        assert 'id="id_progress_error"' in html and 'id="id_progress_note_error"' in html

    def test_creation_depuis_l_atelier_5(self, client, org_a, study, risk, contributor):
        login(client, org_a, Role.RISK_MANAGER)
        workshop5 = reverse("ebios:workshop5", kwargs={"org_id": org_a[0].id, "study_id": study.id})
        link = f"{url(org_a[0], 'create')}?risque={risk.id}"
        assert link in client.get(workshop5).content.decode()
        html = client.get(link).content.decode()
        assert re.search(rf'value="{risk.id}"[^>]*checked', html)
        # Identifiant invalide ou inconnu : simplement ignoré.
        assert client.get(f"{url(org_a[0], 'create')}?risque=pas-un-uuid").status_code == 200
        response = client.post(
            url(org_a[0], "create"),
            {"title": "MFA télémaintenance", "measure_type": "PROTECTION",
             "owner": contributor.id, "due_date": "2027-01-15", "estimated_cost": "1 500,50",
             "status": "TODO", "risks": [risk.id]},
        )  # fmt: skip
        assert response.status_code == 302
        created = SecurityMeasure.objects.get(title="MFA télémaintenance")
        assert created.estimated_cost == Decimal("1500.50")
        assert "M1" in client.get(workshop5).content.decode()

    def test_choix_forges_refuses(self, client, org_a, org_b, contributor):
        login(client, org_a, Role.RISK_MANAGER)
        response = client.post(
            url(org_a[0], "create"),
            {"title": "X", "measure_type": "PROTECTION", "owner": org_b[1][Role.RSSI].id,
             "due_date": "2027-01-15", "status": "TODO"},
        )  # fmt: skip
        assert response.status_code == 200 and 'id="id_owner_error"' in response.content.decode()
        assert not SecurityMeasure.objects.exists()

    def test_retard_ecrit_en_toutes_lettres(self, client, org_a, manager, measure):
        SecurityMeasure.objects.filter(pk=measure.pk).update(due_date=datetime.date(2000, 1, 1))
        login(client, org_a, Role.READER)
        html = client.get(url(org_a[0], "plan")).content.decode()
        assert "En retard de" in html and "1 en retard" in html
        html = client.get(url(org_a[0], "plan"), {"overdue": "on"}).content.decode()
        assert 'id="M1"' in html
        SecurityMeasure.objects.filter(pk=measure.pk).update(due_date=datetime.date(2100, 1, 1))
        html = client.get(url(org_a[0], "plan"), {"overdue": "on"}).content.decode()
        assert 'id="M1"' not in html

    def test_filtres(self, client, org_a, manager, measure, contributor):
        services.create_measure(
            actor=manager, data=measure_data(manager, title="Supervision", measure_type="DEFENSE")
        )
        login(client, org_a, Role.READER)
        html = client.get(url(org_a[0], "plan"), {"measure_type": "DEFENSE"}).content.decode()
        assert "Supervision" in html and "Sauvegardes hors ligne" not in html
        html = client.get(url(org_a[0], "plan"), {"owner": contributor.id}).content.decode()
        assert "Sauvegardes hors ligne" in html and "Supervision" not in html
        services.set_archived(actor=manager, measure=measure, archived=True)
        html = client.get(url(org_a[0], "plan")).content.decode()
        assert "Sauvegardes hors ligne" not in html
        html = client.get(url(org_a[0], "plan"), {"archived": "on"}).content.decode()
        assert "Sauvegardes hors ligne" in html and "Supervision" not in html

    def test_archivage_par_post_uniquement(self, client, org_a, measure):
        login(client, org_a, Role.RISK_MANAGER)
        assert client.get(url(org_a[0], "archive", measure)).status_code == 405
        client.post(url(org_a[0], "archive", measure))
        measure.refresh_from_db()
        assert measure.is_archived
        response = client.get(url(org_a[0], "update", measure))
        assert response.status_code == 302  # archivée : restaurer d'abord

    def test_navigation(self, client, org_a):
        login(client, org_a, Role.CONTRIBUTOR)
        html = client.get(reverse("organizations:home", kwargs={"org_id": org_a[0].id})).content
        html = html.decode()
        assert url(org_a[0], "plan") in html and url(org_a[0], "my_actions") in html
        login(client, org_a, Role.READER)
        html = client.get(url(org_a[0], "plan")).content.decode()
        assert url(org_a[0], "my_actions") not in html

    def test_aucun_script_en_ligne(self, client, org_a, measure):
        login(client, org_a, Role.RISK_MANAGER)
        pages = [("plan", None), ("my_actions", None), ("create", None),
                 ("detail", measure), ("update", measure), ("progress", measure)]  # fmt: skip
        for name, target in pages:
            html = client.get(url(org_a[0], name, target)).content.decode()
            assert all("src=" in tag for tag in re.findall(r"<script\b[^>]*>", html))
            assert "{#" not in html and " style=" not in html

    def test_requetes_en_nombre_fixe(
        self, client, org_a, manager, contributor, risk, django_assert_max_num_queries
    ):
        for i in range(5):
            services.create_measure(
                actor=manager, data=measure_data(contributor, title=f"M{i}", risks=[risk])
            )
        login(client, org_a, Role.READER)
        with django_assert_max_num_queries(15):
            client.get(url(org_a[0], "plan"))


def test_journal_d_audit_lisible(client, org_a, contributor, measure):
    services.update_progress(
        actor=contributor, measure=measure, data={"status": "IN_PROGRESS", "progress": 40}
    )
    login(client, org_a, Role.RSSI)
    html = client.get(reverse("audit_log:organization", kwargs={"org_id": org_a[0].id})).content
    html = html.decode()
    assert "Avancement d&#x27;une mesure mis à jour" in html or "Avancement d'une mesure" in html
    assert "Mesure — Statut : En cours, avancement 40 %" in html
    assert "Mesure — Risques couverts : Étude urgences (v1) — R1" in html
