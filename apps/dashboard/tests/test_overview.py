"""
Tests de la refonte du tableau de bord (étape 18b) : chiffres clés et tendance,
« À traiter », échéancier, fil d'activité (réservé aux rôles qui voient le journal).
"""

import datetime
import re
from types import SimpleNamespace

import pytest
from django.urls import reverse

from apps.audits.models import CampaignStatus, NcStatus
from apps.dashboard import attention, kpis, selectors
from apps.indicators.models import IndicatorSnapshot
from apps.organizations.models import Role
from apps.reviews.rules import ReviewState
from apps.treatment import services as treatment_services
from apps.treatment.rules import AcceptanceState

from .test_dashboard import TODAY, dashboard_url, login, new_measure

pytestmark = pytest.mark.django_db

ORG = SimpleNamespace(id="08f57b46-ae24-40ca-a31a-66ee4a032ff1")
NO_DATA = {
    "overdue_measures": [], "overdue_count": 0, "nonconformities": [], "nonconformity_count": 0,
    "reviews": [], "acceptances": [], "assessments": [],
}  # fmt: skip


def days(n):
    return TODAY + datetime.timedelta(days=n)


def snapshot(period, **values):
    return SimpleNamespace(period=period, values=values)


def current(**values):
    base = dict.fromkeys(kpis.CODES)
    base.update(values)
    return base


# =========================================================================== #
# Chiffres clés (fonctions pures)                                             #
# =========================================================================== #


class TestSparkline:
    def test_moins_de_deux_valeurs_pas_de_courbe(self):
        assert kpis.sparkline([]) is None
        assert kpis.sparkline([3]) is None
        assert kpis.sparkline([None, 3, None]) is None  # valeurs absentes ignorées

    def test_valeur_haute_en_haut(self):
        spark = kpis.sparkline([0, 10])
        # x de la marge à la largeur moins la marge ; y : 10 (le maximum) tout en haut.
        assert spark.points == "3,29 93,3"
        assert (spark.last_x, spark.last_y) == ("93", "3")

    def test_serie_constante_au_milieu(self):
        assert kpis.sparkline([2, 2, 2]).points == "3,16 48,16 93,16"

    def test_coordonnees_au_format_svg_meme_en_francais(self):
        # Chaînes avec un point décimal : le gabarit ne les écrira pas « 92,5 ».
        spark = kpis.sparkline([1, 2, 4])
        assert "," in spark.points and all(isinstance(v, str) for v in (spark.last_x, spark.last_y))
        assert re.fullmatch(r"[\d.]+,[\d.]+( [\d.]+,[\d.]+)*", spark.points)


class TestChiffresCles:
    def test_evolution_par_rapport_au_dernier_releve(self):
        snaps = [
            snapshot(datetime.date(2026, 10, 1), measures_overdue=4),
            snapshot(datetime.date(2026, 11, 1), measures_overdue=1),
        ]
        result = {
            k.indicator.code: k for k in kpis.build(current(measures_overdue=3), snaps, "Auj.")
        }
        overdue = result["measures_overdue"]
        assert overdue.value == "3" and overdue.delta == "+2"
        assert overdue.tone == "bad"  # moins de retard est mieux : +2 est défavorable
        assert overdue.since == "11/2026"
        assert overdue.history == [("10/2026", "4"), ("11/2026", "1"), ("Auj.", "3")]
        assert overdue.spark is not None

    def test_pourcentage_favorable(self):
        snaps = [snapshot(datetime.date(2026, 11, 1), compliance_iso27001=50.0)]
        result = {
            k.indicator.code: k for k in kpis.build(current(compliance_iso27001=62.5), snaps, "")
        }
        iso = result["compliance_iso27001"]
        assert iso.tone == "ok" and iso.delta == "+12,5 pt"

    def test_sans_releve_pas_de_comparaison(self):
        result = kpis.build(current(measures_overdue=2), [], "Auj.")
        assert [k.indicator.code for k in result] == list(kpis.CODES)
        assert all(k.tone == "flat" and k.since == "" and k.spark is None for k in result)

    def test_indicateur_indisponible(self):
        result = {k.indicator.code: k for k in kpis.build(current(), [], "")}
        assert result["compliance_iso27001"].value == "Non disponible"


# =========================================================================== #
# « À traiter » et échéancier (fonctions pures)                               #
# =========================================================================== #


def measure(number, due, overdue_days=0):
    return SimpleNamespace(
        id=f"00000000-0000-0000-0000-00000000000{number}", number=number,
        reference=f"M{number}", title=f"Mesure {number}", due_date=due, overdue_days=overdue_days,
        owner=SimpleNamespace(user=SimpleNamespace(get_full_name=lambda: "Dominique")),
    )  # fmt: skip


def finding(number, status):
    return SimpleNamespace(
        id=f"00000000-0000-0000-0000-0000000000a{number}", reference=f"C{number}",
        title=f"Constat {number}", nc_status=status, campaign_id=ORG.id,
        campaign=SimpleNamespace(name="Audit 2026", planned_start=days(-30)),
    )  # fmt: skip


def review(state, due):
    return SimpleNamespace(
        study=SimpleNamespace(id=ORG.id),
        state=state, due=due, state_label=ReviewState.LABELS[state],
    )  # fmt: skip


class TestATraiter:
    def test_rien_a_traiter(self):
        result = attention.attention(ORG, today=TODAY, **NO_DATA)
        assert result.total == 0 and result.items == [] and result.hidden == 0

    def test_le_plus_urgent_d_abord(self):
        assessment = SimpleNamespace(
            id=ORG.id, name="NIS2 2026", summary=SimpleNamespace(assessed=7, total=19)
        )
        risk = SimpleNamespace(id=ORG.id, reference="R3", name="Fuite", study="SI clinique")
        result = attention.attention(
            ORG,
            today=TODAY,
            **{
                **NO_DATA,
                "overdue_measures": [measure(2, days(-21), 21)],
                "overdue_count": 1,
                "nonconformities": [
                    finding(1, NcStatus.ACTION_DEFINED),
                    finding(3, NcStatus.OPEN),
                ],
                "nonconformity_count": 2,
                "reviews": [review(ReviewState.UP_TO_DATE, days(200))],
                "acceptances": [(risk, AcceptanceState.REVIEW_DUE)],
                "assessments": [assessment],
            },
        )
        assert [(i.tone, i.reference or i.context) for i in result.items] == [
            ("bad", "M2"),
            ("warn", "C3"),
            ("warn", "R3"),
            ("info", "C1"),
            ("info", "NIS2 2026"),
        ]
        assert result.items[0].status == "En retard de 21 jours"
        assert result.items[1].title == "Définir l'action corrective"
        assert result.items[3].title == "Vérifier l'efficacité de l'action corrective"
        assert result.items[4].title == "12 exigences restent à évaluer"
        assert result.total == 5  # la revue à jour n'est pas un point à traiter

    def test_total_reel_quand_la_liste_est_tronquee(self):
        result = attention.attention(
            ORG,
            today=TODAY,
            **{
                **NO_DATA,
                "overdue_measures": [measure(i, days(-i), i) for i in range(1, 6)],
                "overdue_count": 12,  # seules les 5 plus anciennes sont lues
            },
        )
        assert result.total == 12 and len(result.items) == 5 and result.hidden == 7

    def test_au_plus_huit_elements(self):
        result = attention.attention(
            ORG,
            today=TODAY,
            **{**NO_DATA, "reviews": [review(ReviewState.OVERDUE, days(-i)) for i in range(10)]},
        )
        assert len(result.items) == attention.SHOWN and result.total == 10

    def test_liens_vers_les_pages_de_l_organisation(self):
        result = attention.attention(
            ORG,
            today=TODAY,
            **{**NO_DATA, "overdue_measures": [measure(2, days(-1), 1)], "overdue_count": 1},
        )
        assert result.items[0].url == reverse(
            "treatment:detail", kwargs={"org_id": ORG.id, "measure_id": measure(2, None).id}
        )


class TestEcheancier:
    def test_fenetre_de_90_jours_triee(self):
        campaign = SimpleNamespace(
            id=ORG.id, name="Audit interne", status=CampaignStatus.PLANNED,
            planned_start=days(20), planned_end=days(120),
        )  # fmt: skip
        risk = SimpleNamespace(id=ORG.id, reference="R3", name="Fuite")
        result = attention.deadlines(
            ORG,
            today=TODAY,
            measures=[measure(5, days(10)), measure(6, days(91))],
            reviews=[review(ReviewState.DUE_SOON, days(45))],
            acceptances=[(risk, days(0)), (risk, days(-1))],
            campaigns=[campaign],
        )
        assert [(d.date, d.title) for d in result] == [
            (days(0), "Réexamen de l'acceptation de R3"),  # aujourd'hui compris
            (days(10), "Échéance de M5"),
            (days(20), "Début de l'audit"),
            (days(45), "Revue périodique"),
        ]  # M6 (91 j), fin d'audit (120 j) et date passée : hors fenêtre

    def test_audit_en_cours_seulement_sa_fin(self):
        campaign = SimpleNamespace(
            id=ORG.id, name="Audit", status=CampaignStatus.IN_PROGRESS,
            planned_start=days(1), planned_end=days(5),
        )  # fmt: skip
        result = attention.deadlines(
            ORG, today=TODAY, measures=[], reviews=[], acceptances=[], campaigns=[campaign]
        )
        assert [d.title for d in result] == ["Fin prévue de l'audit"]


# =========================================================================== #
# Lectures                                                                    #
# =========================================================================== #


class TestLectures:
    def test_mesures_a_venir(self, manager, contributor, org_b):
        new_measure(manager, contributor, "Passée", days=-1)
        new_measure(manager, contributor, "Bientôt", days=3)
        new_measure(manager, contributor, "Lointaine", days=100)
        done = new_measure(manager, contributor, "Terminée", days=4)
        treatment_services.update_measure(
            actor=manager, measure=done, data={"status": "DONE", "progress": 100}
        )
        upcoming = selectors.upcoming_measures(manager.organization, TODAY, 90, 6)
        assert [m.title for m in upcoming] == ["Bientôt"]
        assert selectors.upcoming_measures(org_b[0], TODAY, 90, 6) == []

    def test_activite_de_l_organisation_sans_connexions(
        self, client, org_a, org_b, manager, contributor
    ):
        new_measure(manager, contributor, "Chiffrement des sauvegardes")
        login(client, org_a, Role.RSSI)  # crée un événement de connexion
        events = selectors.recent_activity(org_a[0])
        assert events and all(not e.action.startswith(("auth.", "mfa.")) for e in events)
        assert any("Chiffrement des sauvegardes" in e.target_repr for e in events)
        assert all("Chiffrement" not in e.target_repr for e in selectors.recent_activity(org_b[0]))

    def test_releves_du_plus_ancien_au_plus_recent(self, org_a):
        for month in (9, 10, 11):
            IndicatorSnapshot.objects.create(
                organization=org_a[0], period=datetime.date(2026, month, 1), values={}
            )
        periods = [s.period.month for s in selectors.snapshots(org_a[0], 2)]
        assert periods == [10, 11]


# =========================================================================== #
# Page                                                                        #
# =========================================================================== #


class TestPageRefondue:
    def test_a_traiter_et_echeances(self, client, org_a, manager, contributor):
        new_measure(manager, contributor, "Sauvegardes hors ligne", days=-3)
        new_measure(manager, contributor, "Durcissement des postes", days=10)
        login(client, org_a, Role.READER)
        html = client.get(dashboard_url(org_a[0])).content.decode()
        assert "1 point demande l&#x27;attention" in html or "1 point demande l'attention" in html
        inbox = html[html.index('id="titre-a-traiter"') : html.index('id="titre-echeances"')]
        assert "Sauvegardes hors ligne" in inbox and "En retard de 3 jours" in inbox
        timeline = html[html.index('id="titre-echeances"') : html.index('id="titre-risques"')]
        assert "Durcissement des postes" in timeline and "Sauvegardes" not in timeline

    def test_ordre_de_lecture(self, client, org_a, manager, contributor):
        """Direction « Registre » : ce qui demande une action d'abord, les chiffres ensuite."""
        new_measure(manager, contributor, days=-1)
        login(client, org_a, Role.READER)
        html = client.get(dashboard_url(org_a[0])).content.decode()
        order = [
            'id="titre-a-traiter"',
            'id="titre-echeances"',
            'id="titre-chiffres"',
            'id="titre-risques"',
        ]
        positions = [html.index(marker) for marker in order]
        assert positions == sorted(positions)
        figures = html[html.index('id="titre-chiffres"') : html.index('id="titre-risques"')]
        assert "<dl" in figures and "<article" not in figures

    def test_chiffres_cles_avec_alternative_textuelle(self, client, org_a, manager, contributor):
        new_measure(manager, contributor, days=-2)
        IndicatorSnapshot.objects.create(
            organization=org_a[0], period=datetime.date(2026, 11, 1), values={"measures_overdue": 0}
        )
        login(client, org_a, Role.READER)
        html = client.get(dashboard_url(org_a[0])).content.decode()
        assert "Mesures en retard" in html and "Évolution défavorable" in html
        # Courbe décorative, valeurs écrites pour les lecteurs d'écran.
        assert re.search(r'<svg class="spark"[^>]*aria-hidden="true"', html)
        assert (
            "11/2026 : 0 ; Aujourd&#x27;hui : 1" in html or "11/2026 : 0 ; Aujourd'hui : 1" in html
        )

    @pytest.mark.parametrize(
        ("role", "visible"),
        [(Role.RSSI, True), (Role.AUDITOR, True), (Role.RISK_MANAGER, False), (Role.READER, False)],
    )
    def test_activite_selon_le_droit_de_voir_le_journal(
        self, client, org_a, manager, contributor, role, visible
    ):
        new_measure(manager, contributor, "Chiffrement des sauvegardes")
        login(client, org_a, role)
        html = client.get(dashboard_url(org_a[0])).content.decode()
        assert ("Activité récente" in html) == visible
        assert ("Mesure créée" in html) == visible

    def test_avatar_avec_initiales(self, client, org_a):
        user = org_a[1][Role.READER].user
        user.full_name = "Camille Démo"
        user.save(update_fields=["full_name"])
        login(client, org_a, Role.READER)
        html = client.get(dashboard_url(org_a[0])).content.decode()
        assert '<span class="avatar" aria-hidden="true">CD</span>' in html


class TestInitiales:
    @pytest.mark.parametrize(
        ("full_name", "email", "expected"),
        [
            ("Camille Démo", "c@example.test", "CD"),
            ("Jean Pierre Martin", "j@example.test", "JM"),
            ("Alex", "a@example.test", "AL"),
            ("", "dominique@example.test", "DO"),
        ],
    )
    def test_initiales(self, full_name, email, expected):
        from apps.accounts.models import User

        assert User(full_name=full_name, email=email).initials == expected
