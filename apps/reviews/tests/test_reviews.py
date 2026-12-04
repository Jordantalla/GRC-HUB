"""Revue périodique des études (EF-90, RM-13, RM-14) : service, ajout seul, pages, droits."""

import datetime

import pytest
from django.core.exceptions import PermissionDenied
from django.db import DatabaseError, connection, transaction
from django.urls import reverse
from django.utils import timezone

from apps.audit_log.models import AuditAction, AuditEvent
from apps.mehari import services as mehari_services
from apps.organizations.models import Role
from apps.reviews import selectors, services
from apps.reviews.models import ReviewConclusion, StudyReview
from apps.reviews.rules import ReviewState
from apps.risk_core import services as study_services
from apps.risk_core.models import RiskStudy
from apps.treatment import services as treatment_services

pytestmark = pytest.mark.django_db

DAY = datetime.timedelta(days=1)


@pytest.fixture
def manager(org_a):
    return org_a[1][Role.RISK_MANAGER]


@pytest.fixture
def rssi(org_a):
    return org_a[1][Role.RSSI]


def scenario(name, exposure=4, impact=4):
    return {
        "name": name,
        "asset": "Serveur",
        "criterion": "AVAILABILITY",
        "description": "",
        "natural_exposure": exposure,
        "intrinsic_impact": impact,
        "dissuasion": None,
        "prevention": None,
        "confinement": None,
        "palliation": None,
        "recovery": None,
        "existing_measures": "",
    }


def validated_study(manager, rssi, name="SI clinique"):
    study = study_services.create_study(actor=manager, name=name, scope="", method="MEHARI")
    mehari_services.create_scenario(actor=manager, study=study, data=scenario("Rançongiciel"))
    mehari_services.create_scenario(
        actor=manager, study=study, data=scenario("Erreur de saisie", exposure=1, impact=1)
    )
    study_services.start_study(actor=manager, study=study)
    return study_services.validate_study(actor=rssi, study=study)


@pytest.fixture
def study(manager, rssi):
    return validated_study(manager, rssi)


def data(**extra):
    today = timezone.localdate()
    return {
        "review_date": today,
        "participants": "RSSI, DSI, directrice des soins",
        "context_changes": "Nouvel hébergeur des sauvegardes",
        "conclusion": ReviewConclusion.UNCHANGED,
        "summary": "Appréciation toujours valable ; plan de traitement suivi.",
        "next_review_date": today + 180 * DAY,
        **extra,
    }


def review(rssi, study, **extra):
    return services.record_review(actor=rssi, study=study, data=data(**extra))


def backdate_validation(study, days):
    RiskStudy.objects.filter(pk=study.pk).update(
        validated_at=timezone.now() - datetime.timedelta(days=days)
    )
    study.refresh_from_db()
    return study


# --------------------------------------------------------------------------- #
# Service                                                                     #
# --------------------------------------------------------------------------- #


class TestEnregistrement:
    def test_revue_enregistree_avec_instantane(self, rssi, study):
        r = review(rssi, study)
        assert r.recorded_by == rssi.user and r.organization == study.organization
        assert r.snapshot == {
            "risques": 2,
            "par_niveau": {"Critique": 1, "Élevé": 0, "Modéré": 0, "Faible": 1},
            "au_dessus_du_seuil": 1,
            "seuil": study.scales.get_acceptance_threshold_display(),
            "acceptations_a_reexaminer": 0,
        }

    def test_trace_au_journal(self, rssi, study):
        review(rssi, study, conclusion=ReviewConclusion.UPDATE_REQUIRED)
        event = AuditEvent.objects.get(action=AuditAction.STUDY_REVIEWED)
        assert event.target_repr == str(study)
        assert event.changes["conclusion"] == "Mise à jour nécessaire (nouvelle version)"

    def test_mise_a_jour_necessaire_ne_modifie_pas_l_etude(self, rssi, study):
        review(rssi, study, conclusion=ReviewConclusion.UPDATE_REQUIRED)
        assert RiskStudy.objects.filter(organization=study.organization).count() == 1  # CA7

    @pytest.mark.parametrize(
        "role", [Role.RISK_MANAGER, Role.CONTRIBUTOR, Role.AUDITOR, Role.READER]
    )
    def test_seul_le_rssi_enregistre(self, org_a, study, role):
        with pytest.raises(PermissionDenied):
            services.record_review(actor=org_a[1][role], study=study, data=data())
        assert not StudyReview.objects.exists()

    def test_rssi_d_une_autre_organisation(self, org_b, study):
        with pytest.raises(PermissionDenied):
            services.record_review(actor=org_b[1][Role.RSSI], study=study, data=data())

    @pytest.mark.parametrize(
        ("extra", "message"),
        [
            ({"participants": "  "}, "Participants"),
            ({"summary": ""}, "Synthèse"),
            ({"conclusion": "PEUT-ETRE"}, "conclusion"),
            ({"review_date": timezone.localdate() + DAY}, "futur"),
            ({"next_review_date": timezone.localdate()}, "postérieure"),
            ({"context_changes": ["liste"]}, "texte attendu"),
        ],
    )
    def test_donnees_refusees(self, rssi, study, extra, message):
        with pytest.raises(services.ReviewError, match=message):
            review(rssi, study, **extra)
        assert not StudyReview.objects.exists()
        assert not AuditEvent.objects.filter(action=AuditAction.STUDY_REVIEWED).exists()

    def test_revue_avant_la_validation_refusee(self, rssi, study):
        with pytest.raises(services.ReviewError, match="précéder la validation"):
            review(rssi, study, review_date=timezone.localdate() - DAY)

    def test_champs_hors_liste_blanche_ignores(self, rssi, study, org_b):
        r = services.record_review(
            actor=rssi,
            study=study,
            data={**data(), "organization_id": org_b[0].id, "snapshot": {"faux": 1}},
        )
        assert r.organization == study.organization and "faux" not in r.snapshot


class TestEtudeDeReference:
    """RM-13 : validée, non archivée, sans version suivante validée."""

    def test_etude_en_cours_refusee(self, manager, rssi):
        study = study_services.create_study(actor=manager, name="Brouillon", scope="")
        with pytest.raises(services.ReviewError, match="référence"):
            review(rssi, study)

    def test_etude_archivee_refusee(self, manager, rssi, study):
        study_services.archive_study(actor=manager, study=study)
        with pytest.raises(services.ReviewError, match="référence"):
            review(rssi, study)

    def test_version_suivante_en_travail_l_ancienne_reste_de_reference(self, manager, rssi, study):
        study_services.create_new_version(actor=manager, study=study)
        assert review(rssi, study)

    def test_version_suivante_validee_remplace_l_ancienne(self, manager, rssi, study):
        v2 = study_services.create_new_version(actor=manager, study=study)
        study_services.start_study(actor=manager, study=v2)
        study_services.validate_study(actor=rssi, study=v2)
        with pytest.raises(services.ReviewError, match="référence"):
            review(rssi, study)
        assert review(rssi, v2)


# --------------------------------------------------------------------------- #
# Ajout seul (RM-14, CA4)                                                     #
# --------------------------------------------------------------------------- #


class TestAjoutSeul:
    def test_modification_interdite_par_le_code(self, rssi, study):
        r = review(rssi, study)
        r.summary = "Réécrite"
        with pytest.raises(PermissionError):
            r.save()
        with pytest.raises(PermissionError):
            r.delete()
        with pytest.raises(PermissionError):
            StudyReview.objects.filter(pk=r.pk).update(summary="Réécrite")
        with pytest.raises(PermissionError):
            StudyReview.objects.filter(pk=r.pk).delete()

    @pytest.mark.parametrize(
        "sql",
        [
            "UPDATE reviews_studyreview SET summary = 'Réécrite'",
            "DELETE FROM reviews_studyreview",
        ],
    )
    def test_modification_interdite_par_la_base(self, rssi, study, sql):
        """Déclencheurs SQL : même une requête directe est refusée."""
        review(rssi, study)
        with pytest.raises(DatabaseError), transaction.atomic(), connection.cursor() as cursor:
            cursor.execute(sql)
        assert StudyReview.objects.get().summary.startswith("Appréciation")


# --------------------------------------------------------------------------- #
# Échéancier (CA5, CA9) et acceptations à réexaminer (CA6)                     #
# --------------------------------------------------------------------------- #


class TestEcheancier:
    def test_sans_revue_12_mois_apres_validation(self, study):
        row = selectors.schedule_for(study, timezone.localdate())
        assert row.last_review is None and row.state == ReviewState.UP_TO_DATE
        assert row.due.year == timezone.localdate().year + 1

    def test_en_retard(self, study):
        backdate_validation(study, 400)
        assert selectors.schedule_for(study, timezone.localdate()).state == ReviewState.OVERDUE

    def test_la_derniere_revue_fixe_l_echeance(self, rssi, study):
        backdate_validation(study, 400)
        review(rssi, study, review_date=timezone.localdate() - 2 * DAY)
        row = selectors.schedule_for(study, timezone.localdate())
        assert row.due == timezone.localdate() + 180 * DAY and row.state == ReviewState.UP_TO_DATE

    def test_tableau_de_bord_le_plus_urgent_d_abord(self, manager, rssi, study):
        other = validated_study(manager, rssi, name="Autre étude")
        backdate_validation(other, 400)
        draft = study_services.create_study(actor=manager, name="Brouillon", scope="")
        rows = selectors.schedule(study.organization, timezone.localdate())
        assert [r.study for r in rows] == [other, study]  # brouillon exclu
        assert draft not in [r.study for r in rows]

    def test_echeancier_cloisonne(self, org_b, study):
        assert selectors.schedule(org_b[0], timezone.localdate()) == []

    def test_acceptation_a_reexaminer(self, rssi, study):
        risk = study.risks.get(number=1)
        treatment_services.accept_risk(
            actor=rssi,
            risk=risk,
            data={"review_date": timezone.localdate() + 10 * DAY, "comment": "Assumé"},
        )
        later = timezone.localdate() + 10 * DAY
        assert [r.number for r in selectors.acceptances_to_review(study, later)] == [1]
        assert selectors.acceptances_to_review(study, timezone.localdate()) == []


# --------------------------------------------------------------------------- #
# Pages                                                                       #
# --------------------------------------------------------------------------- #


def list_url(study):
    return reverse("reviews:list", kwargs={"org_id": study.organization_id, "study_id": study.id})


def create_url(study):
    return reverse("reviews:create", kwargs={"org_id": study.organization_id, "study_id": study.id})


def login(client, org_fixture, role):
    client.force_login(org_fixture[1][role].user)


class TestPages:
    @pytest.mark.parametrize("role", list(Role))
    def test_historique_consultable_par_tous(self, client, org_a, rssi, study, role):
        review(rssi, study)
        login(client, org_a, role)
        content = client.get(list_url(study)).content.decode()
        assert "Appréciation toujours valable" in content
        assert ("Enregistrer une revue" in content) == (role == Role.RSSI)

    @pytest.mark.parametrize(
        ("role", "status"),
        [(Role.RSSI, 200), (Role.RISK_MANAGER, 403), (Role.AUDITOR, 403), (Role.READER, 403)],
    )
    def test_formulaire_reserve_au_rssi(self, client, org_a, study, role, status):
        login(client, org_a, role)
        assert client.get(create_url(study)).status_code == status

    def test_autre_organisation_404(self, client, org_b, study):
        login(client, org_b, Role.RSSI)
        assert client.get(list_url(study)).status_code == 404
        assert client.get(create_url(study)).status_code == 404

    def test_enregistrement(self, client, org_a, study):
        login(client, org_a, Role.RSSI)
        today = timezone.localdate()
        response = client.post(
            create_url(study),
            {
                "review_date": today.isoformat(),
                "participants": "RSSI",
                "context_changes": "",
                "conclusion": "UNCHANGED",
                "summary": "RAS",
                "next_review_date": (today + 365 * DAY).isoformat(),
            },
        )
        assert response.status_code == 302 and response["Location"] == list_url(study)
        assert StudyReview.objects.get().summary == "RAS"

    def test_erreur_affichee_et_saisie_conservee(self, client, org_a, study):
        login(client, org_a, Role.RSSI)
        today = timezone.localdate()
        response = client.post(
            create_url(study),
            {
                "review_date": today.isoformat(),
                "participants": "RSSI et DSI",
                "conclusion": "UNCHANGED",
                "summary": "RAS",
                "next_review_date": (today + 2000 * DAY).isoformat(),
            },
        )
        content = response.content.decode()
        assert response.status_code == 200 and "3 ans" in content and "RSSI et DSI" in content
        assert not StudyReview.objects.exists()

    def test_etude_non_validee_redirigee(self, client, org_a, manager):
        draft = study_services.create_study(actor=manager, name="Brouillon", scope="")
        login(client, org_a, Role.RSSI)
        response = client.get(create_url(draft))
        assert response.status_code == 302 and response["Location"] == list_url(draft)
        assert "pas encore validée" in client.get(list_url(draft)).content.decode()

    def test_valeurs_proposees(self, client, org_a, study):
        login(client, org_a, Role.RSSI)
        content = client.get(create_url(study)).content.decode()
        assert timezone.localdate().isoformat() in content

    def test_tableau_de_bord(self, client, org_a, study):
        backdate_validation(study, 400)
        login(client, org_a, Role.READER)
        content = client.get(
            reverse("dashboard:dashboard", kwargs={"org_id": study.organization_id})
        ).content.decode()
        assert "Revues des études" in content and "En retard" in content

    def test_lien_depuis_la_fiche_de_l_etude(self, client, org_a, study):
        login(client, org_a, Role.READER)
        page = reverse(
            "risk_core:detail", kwargs={"org_id": study.organization_id, "study_id": study.id}
        )
        assert list_url(study) in client.get(page).content.decode()
