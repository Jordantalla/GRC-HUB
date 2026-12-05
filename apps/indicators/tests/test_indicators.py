"""Indicateurs de pilotage (EF-91, RM-15) : calcul, relevé mensuel, commande, page, droits."""

import datetime

import pytest
from django.core.exceptions import PermissionDenied
from django.core.management import call_command
from django.urls import reverse
from django.utils import timezone

from apps.audit_log.models import AuditAction, AuditEvent
from apps.compliance import services as compliance_services
from apps.compliance.models import Framework
from apps.indicators import collect, services
from apps.indicators.models import IndicatorSnapshot
from apps.indicators.views import SnapshotCreateView
from apps.mehari import services as mehari_services
from apps.organizations.access import OrganizationAccessMixin
from apps.organizations.models import Role
from apps.reviews.tests.test_reviews import backdate_validation, scenario, validated_study
from apps.risk_core import services as study_services
from apps.treatment import services as treatment_services
from apps.treatment.models import SecurityMeasure

pytestmark = pytest.mark.django_db

DAY = datetime.timedelta(days=1)


@pytest.fixture
def manager(org_a):
    return org_a[1][Role.RISK_MANAGER]


@pytest.fixture
def rssi(org_a):
    return org_a[1][Role.RSSI]


@pytest.fixture
def study(manager, rssi):
    """Étude de référence : R1 critique (au-dessus du seuil « modéré »), R2 faible."""
    return validated_study(manager, rssi)


def measure(manager, title, status=None, note=""):
    m = treatment_services.create_measure(
        actor=manager,
        data={
            "title": title,
            "measure_type": "PROTECTION",
            "owner": manager,
            "due_date": timezone.localdate() + 30 * DAY,
        },
    )
    if status:
        m = treatment_services.update_progress(
            actor=manager, measure=m, data={"status": status, "progress_note": note}
        )
    return m


def values(org_fixture, today=None):
    return collect.compute(org_fixture[0], today or timezone.localdate())


# --------------------------------------------------------------------------- #
# Calcul (CA1, CA2, CA5)                                                      #
# --------------------------------------------------------------------------- #


class TestCalcul:
    def test_organisation_vide(self, org_a):
        assert values(org_a) == {
            "risks_total": 0,
            "risks_high": 0,
            "risks_above_unaccepted": 0,
            "acceptances_to_review": 0,
            "plan_completion": None,  # aucune mesure : non disponible, pas 0 (CA5)
            "measures_overdue": 0,
            "compliance_iso27001": None,
            "compliance_nis2": None,
            "nonconformities_open": 0,
            "reviews_overdue": 0,
        }

    def test_risques_des_etudes_de_reference_seulement(self, org_a, manager, study):
        draft = study_services.create_study(
            actor=manager, name="En travail", scope="", method="MEHARI"
        )
        mehari_services.create_scenario(actor=manager, study=draft, data=scenario("Panne"))
        assert draft.risks.count() == 1  # étude non validée : ses risques ne comptent pas (CA2)
        v = values(org_a)
        assert (v["risks_total"], v["risks_high"], v["risks_above_unaccepted"]) == (2, 1, 1)

    def test_acceptation_valide_puis_a_reexaminer(self, org_a, rssi, study):
        treatment_services.accept_risk(
            actor=rssi,
            risk=study.risks.get(number=1),
            data={"review_date": timezone.localdate() + 10 * DAY, "comment": "Assumé"},
        )
        now = values(org_a)
        assert (now["risks_above_unaccepted"], now["acceptances_to_review"]) == (0, 0)
        later = values(org_a, timezone.localdate() + 10 * DAY)
        assert (later["risks_above_unaccepted"], later["acceptances_to_review"]) == (1, 1)

    def test_plan_de_traitement(self, org_a, manager):
        measure(manager, "Terminée", "DONE")
        measure(manager, "Abandonnée", "ABANDONED", note="Remplacée")
        late = measure(manager, "En retard")
        SecurityMeasure.objects.filter(pk=late.pk).update(due_date=timezone.localdate() - DAY)
        archived = measure(manager, "Archivée")
        treatment_services.set_archived(actor=manager, measure=archived, archived=True)
        v = values(org_a)
        # 1 terminée sur 2 comptées (abandonnée et archivée exclues).
        assert (v["plan_completion"], v["measures_overdue"]) == (50.0, 1)

    def test_conformite_evaluation_la_plus_recente(self, org_a, manager):
        compliance_services.create_assessment(
            actor=manager, data={"framework": Framework.objects.get(code="NIS2"), "name": "NIS2"}
        )
        v = values(org_a)
        assert v["compliance_nis2"] == 0.0  # rien d'évalué : 0 %, prudent (RM-7)
        assert v["compliance_iso27001"] is None  # aucune évaluation : non disponible

    def test_revues_en_retard(self, org_a, study):
        backdate_validation(study, 400)
        assert values(org_a)["reviews_overdue"] == 1

    def test_cloisonnement(self, org_b, study):
        assert values(org_b)["risks_total"] == 0


# --------------------------------------------------------------------------- #
# Relevé mensuel (CA3, CA6, RM-15)                                            #
# --------------------------------------------------------------------------- #


class TestReleve:
    def test_releve_fige_les_valeurs(self, org_a, manager, study):
        snapshot = services.record_snapshot(actor=manager)
        assert snapshot.period == timezone.localdate().replace(day=1)
        assert snapshot.values["risks_total"] == 2 and snapshot.taken_by == manager.user
        event = AuditEvent.objects.get(action=AuditAction.INDICATORS_RECORDED)
        assert event.changes["mode"] == "manuel"

    def test_un_seul_releve_par_mois(self, manager, rssi):
        services.record_snapshot(actor=manager)
        with pytest.raises(services.SnapshotError, match="existe déjà"):
            services.record_snapshot(actor=rssi)
        assert IndicatorSnapshot.objects.count() == 1

    @pytest.mark.parametrize("role", [Role.CONTRIBUTOR, Role.AUDITOR, Role.READER])
    def test_droits(self, org_a, role):
        with pytest.raises(PermissionDenied):
            services.record_snapshot(actor=org_a[1][role])

    def test_releve_definitif(self, manager):
        snapshot = services.record_snapshot(actor=manager)
        with pytest.raises(PermissionError):
            snapshot.save()
        with pytest.raises(PermissionError):
            snapshot.delete()
        with pytest.raises(PermissionError):
            IndicatorSnapshot.objects.update(values={})
        with pytest.raises(PermissionError):
            IndicatorSnapshot.objects.all().delete()

    def test_commande_pour_toutes_les_organisations(self, org_a, org_b, manager, capsys):
        services.record_snapshot(actor=manager)  # A a déjà son relevé
        call_command("capture_indicators")
        assert "1 relevé(s) créé(s), 1 déjà présent(s)." in capsys.readouterr().out
        auto = IndicatorSnapshot.objects.get(organization=org_b[0])
        assert auto.taken_by is None
        assert (
            AuditEvent.objects.filter(
                action=AuditAction.INDICATORS_RECORDED, changes__mode="automatique"
            ).count()
            == 1
        )


# --------------------------------------------------------------------------- #
# Page (CA1, CA4)                                                             #
# --------------------------------------------------------------------------- #


def page_url(org):
    return reverse("indicators:index", kwargs={"org_id": org.id})


def record_url(org):
    return reverse("indicators:record", kwargs={"org_id": org.id})


def login(client, org_fixture, role):
    client.force_login(org_fixture[1][role].user)


class TestPage:
    @pytest.mark.parametrize("role", list(Role))
    def test_consultable_par_tous(self, client, org_a, role):
        login(client, org_a, role)
        response = client.get(page_url(org_a[0]))
        assert response.status_code == 200
        content = response.content.decode()
        assert "Réalisation du plan de traitement" in content and "Non disponible" in content
        assert ("Enregistrer le relevé" in content) == (role in (Role.RSSI, Role.RISK_MANAGER))

    def test_historique_des_six_derniers_releves(self, client, org_a, manager):
        """CA4 : seuls les 6 relevés les plus récents sont affichés, du plus ancien au dernier."""
        for month in range(1, 8):  # janvier à juillet 2026
            IndicatorSnapshot.objects.create(
                organization=org_a[0],
                period=datetime.date(2026, month, 1),
                values={},
                taken_by=manager.user,
            )
        login(client, org_a, Role.READER)
        response = client.get(page_url(org_a[0]))
        periods = [s.period.month for s in response.context["snapshots"]]
        assert periods == [2, 3, 4, 5, 6, 7]  # janvier, le plus ancien, n'est plus affiché
        assert "01/2026" not in response.content.decode()

    def test_evolution_depuis_le_dernier_releve(self, client, org_a, manager):
        services.record_snapshot(actor=manager)
        late = measure(manager, "En retard")
        SecurityMeasure.objects.filter(pk=late.pk).update(due_date=timezone.localdate() - DAY)
        login(client, org_a, Role.READER)
        content = client.get(page_url(org_a[0])).content.decode()
        assert "+1 · Évolution défavorable" in content  # une mesure en retard de plus
        assert "Relevé du mois enregistré" not in content  # réservé aux rôles autorisés

    def test_enregistrement_par_le_bouton(self, client, org_a):
        login(client, org_a, Role.RISK_MANAGER)
        response = client.post(record_url(org_a[0]))
        assert response.status_code == 302 and response["Location"] == page_url(org_a[0])
        assert IndicatorSnapshot.objects.count() == 1
        client.post(record_url(org_a[0]))  # second relevé du mois : message d'erreur
        assert IndicatorSnapshot.objects.count() == 1
        assert "Relevé du mois enregistré" in client.get(page_url(org_a[0])).content.decode()

    @pytest.mark.parametrize(("role", "status"), [(Role.READER, 403), (Role.AUDITOR, 403)])
    def test_enregistrement_refuse(self, client, org_a, role, status):
        login(client, org_a, role)
        assert client.post(record_url(org_a[0])).status_code == status
        assert not IndicatorSnapshot.objects.exists()

    def test_get_refuse_sur_l_enregistrement(self, client, org_a):
        login(client, org_a, Role.RSSI)
        assert client.get(record_url(org_a[0])).status_code == 405

    def test_autre_organisation(self, client, org_b, org_a):
        login(client, org_b, Role.RSSI)
        assert client.get(page_url(org_a[0])).status_code == 404
        assert client.post(record_url(org_a[0])).status_code == 404

    def test_lien_dans_la_navigation(self, client, org_a):
        login(client, org_a, Role.CONTRIBUTOR)
        page = reverse("organizations:home", kwargs={"org_id": org_a[0].id})
        assert page_url(org_a[0]) in client.get(page).content.decode()


def test_le_controle_d_acces_passe_avant_la_vue():
    from django.views import View

    mro = SnapshotCreateView.__mro__
    assert mro.index(OrganizationAccessMixin) < mro.index(View)
