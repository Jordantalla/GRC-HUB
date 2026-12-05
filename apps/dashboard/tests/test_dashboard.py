"""Tests du tableau de bord (EF-50) : indicateurs, lectures, page."""

import datetime
import re
from types import SimpleNamespace

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from apps.compliance import services as compliance_services
from apps.compliance.models import Framework, RequirementAssessment
from apps.dashboard import metrics, selectors
from apps.organizations.models import Role
from apps.risk_core import risks as risk_rules
from apps.risk_core import services as study_services
from apps.risk_core.models import Risk
from apps.risk_core.scales import is_acceptable
from apps.treatment import services as treatment_services

pytestmark = pytest.mark.django_db

TODAY = timezone.localdate()


def fake_risk(number, level="", residual_level="", g=None, v=None, rg=None, rv=None):
    return SimpleNamespace(
        reference=f"R{number}", level=level, residual_level=residual_level,
        gravity=g, likelihood=v, residual_gravity=rg, residual_likelihood=rv,
    )  # fmt: skip


def new_measure(actor, owner, title="Mesure", days=30, **extra):
    return treatment_services.create_measure(
        actor=actor,
        data={
            "title": title,
            "measure_type": "PROTECTION",
            "owner": owner,
            "due_date": TODAY + datetime.timedelta(days=days),
            **extra,
        },
    )


def dashboard_url(org):
    return reverse("dashboard:dashboard", kwargs={"org_id": org.id})


def login(client, org_fixture, role):
    client.force_login(org_fixture[1][role].user)


# =========================================================================== #
# Indicateurs (fonctions pures)                                               #
# =========================================================================== #


class TestIndicateurs:
    def test_repartition_par_niveau(self):
        rows, not_reassessed = metrics.level_distribution(
            [fake_risk(1, "CRITICAL", "MODERATE"), fake_risk(2, "CRITICAL"),
             fake_risk(3, "HIGH", "LOW"), fake_risk(4, "LOW")]
        )  # fmt: skip
        assert [(r.level, r.initial, r.residual) for r in rows] == [
            ("CRITICAL", 2, 1), ("HIGH", 1, 0), ("MODERATE", 0, 1), ("LOW", 1, 2),
        ]  # fmt: skip
        assert [r.label for r in rows] == ["Critique", "Élevé", "Modéré", "Faible"]
        # R2 et R4 n'ont pas d'évaluation résiduelle : niveau initial retenu.
        assert not_reassessed == 2

    def test_risque_non_evalue(self):
        rows, not_reassessed = metrics.level_distribution([fake_risk(1), fake_risk(2, "LOW")])
        assert (rows[-1].level, rows[-1].label, rows[-1].initial, rows[-1].residual) == (
            "", "Non évalué", 1, 1,
        )  # fmt: skip
        assert not_reassessed == 2
        rows, _ = metrics.level_distribution([fake_risk(1, "LOW")])
        assert len(rows) == 4  # pas de ligne « non évalué » inutile

    def test_repartition_par_statut(self):
        rows = metrics.status_distribution(["TODO", "TODO", "DONE", "IN_PROGRESS"])
        assert [(r.status, r.count, r.percent) for r in rows] == [
            ("TODO", 2, 50), ("IN_PROGRESS", 1, 25), ("DONE", 1, 25), ("ABANDONED", 0, 0),
        ]  # fmt: skip
        assert rows[0].label == "À faire"
        assert [r.count for r in metrics.status_distribution([])] == [0, 0, 0, 0]
        with pytest.raises(ValueError, match="inconnu"):
            metrics.status_distribution(["LATE"])

    @pytest.mark.parametrize(
        ("part", "total", "expected"),
        [(1, 3, 33), (2, 3, 67), (1, 2, 50), (1, 8, 13), (3, 3, 100), (0, 5, 0), (0, 0, 0),
         (2, 0, 0)],
    )  # fmt: skip
    def test_pourcentage_arrondi_au_plus_proche(self, part, total, expected):
        assert metrics.percent(part, total) == expected


class TestCarteDesRisques:
    ROWS = [{"gravity": g, "label": "", "cells": [{"likelihood": v} for v in (1, 2)]}
            for g in (2, 1)]  # fmt: skip

    def cell(self, matrix, g, v):
        row = next(r for r in matrix if r["gravity"] == g)
        return row["cells"][v - 1]["risks"]

    def test_initiale_et_residuelle(self):
        risks = [fake_risk(1, g=2, v=2, rg=1, rv=1), fake_risk(2, g=2, v=1), fake_risk(3, g=1)]
        initial = risk_rules.risk_map(self.ROWS, risks, residual=False)
        assert self.cell(initial, 2, 2) == ["R1"] and self.cell(initial, 2, 1) == ["R2"]
        residual = risk_rules.risk_map(self.ROWS, risks, residual=True)
        assert self.cell(residual, 1, 1) == ["R1"] and self.cell(residual, 2, 1) == []

    def test_repli_sur_le_niveau_initial(self):
        risks = [fake_risk(1, g=2, v=2, rg=1, rv=1), fake_risk(2, g=2, v=1)]
        residual = risk_rules.risk_map(self.ROWS, risks, residual=True, fallback_to_initial=True)
        assert self.cell(residual, 1, 1) == ["R1"]
        assert self.cell(residual, 2, 1) == ["R2*"]  # non réévalué : signalé


# =========================================================================== #
# Lectures                                                                    #
# =========================================================================== #


class TestLectures:
    def test_section_risques(self, manager, study, risk):
        section = selectors.risk_section(selectors.studies(risk.organization)[0])
        assert section["total"] == 1 and section["not_reassessed"] == 1
        level = next(r for r in section["distribution"] if r.level == risk.level)
        assert (level.initial, level.residual) == (1, 1)
        threshold = study.scales.acceptance_threshold
        expected = [] if is_acceptable(risk.level, threshold) else [risk.reference]
        assert section["above_threshold"] == expected
        study_services.update_risk(
            actor=manager, study=study, risk=risk,
            data={"treatment_strategy": "REDUCE", "treatment_justification": "Sauvegardes",
                  "residual_gravity": 1, "residual_likelihood": 1,
                  "residual_justification": "Sauvegardes hors ligne"},
        )  # fmt: skip
        section = selectors.risk_section(selectors.studies(risk.organization)[0])
        assert section["not_reassessed"] == 0 and section["above_threshold"] == []
        low = next(r for r in section["distribution"] if r.level == "LOW")
        assert low.residual == 1

    def test_risque_retire_exclu(self, study, risk):
        Risk.all_objects.filter(pk=risk.pk).update(is_archived=True)
        assert selectors.risk_section(study)["total"] == 0

    def test_etudes_de_l_organisation_seulement(self, manager, org_b, study):
        other = study_services.create_study(actor=manager, name="Autre")
        study_services.archive_study(actor=manager, study=other)
        assert [s.pk for s in selectors.studies(manager.organization)] == [study.pk]
        assert selectors.studies(org_b[0]) == []

    def test_etude_la_plus_recente_en_premier(self, manager, study):
        newer = study_services.create_study(actor=manager, name="Récente")
        assert selectors.studies(manager.organization)[0] == newer
        study_services.update_study(actor=manager, study=study, name="Renommée", scope="")
        assert selectors.studies(manager.organization)[0].pk == study.pk

    def test_section_plan(self, manager, contributor, org_b):
        for i in range(7):
            new_measure(manager, contributor, f"Retard {i}", days=-10 + i)
        done = new_measure(manager, contributor, "Faite", days=-30)
        treatment_services.update_progress(actor=manager, measure=done, data={"status": "DONE"})
        archived = new_measure(manager, contributor, "Archivée", days=-30)
        treatment_services.set_archived(actor=manager, measure=archived, archived=True)
        rssi_b = org_b[1][Role.RSSI]
        new_measure(rssi_b, rssi_b, "Autre organisation", days=-30)
        section = selectors.treatment_section(manager.organization, TODAY)
        assert section["total"] == 8  # archivée et autre organisation exclues
        counts = {r.status: r.count for r in section["by_status"]}
        assert counts == {"TODO": 7, "IN_PROGRESS": 0, "DONE": 1, "ABANDONED": 0}
        assert section["overdue_count"] == 7  # la mesure terminée n'est pas en retard
        assert [m.title for m in section["overdue"]] == [f"Retard {i}" for i in range(5)]
        assert [m.overdue_days for m in section["overdue"]] == [10, 9, 8, 7, 6]

    def test_section_conformite(self, rssi, org_b):
        iso = Framework.objects.get(code="ISO27001")
        nis2 = Framework.objects.get(code="NIS2")
        evaluation = compliance_services.create_assessment(
            actor=rssi, data={"framework": iso, "name": "ISO"}
        )
        compliance_services.create_assessment(actor=rssi, data={"framework": nis2, "name": "N"})
        compliance_services.create_assessment(
            actor=org_b[1][Role.RSSI], data={"framework": nis2, "name": "B"}
        )
        RequirementAssessment.objects.filter(assessment=evaluation).update(
            status="COMPLIANT", justification="J"
        )
        first = compliance_services.validate_soa(actor=rssi, assessment=evaluation, data={})
        assert first.number == 1
        RequirementAssessment.objects.filter(
            assessment=evaluation, requirement__ref="A.5.1"
        ).update(status="PARTIAL")
        compliance_services.validate_soa(actor=rssi, assessment=evaluation, data={})
        section = {a.name: a for a in selectors.compliance_section(rssi.organization)}
        assert set(section) == {"ISO", "N"}
        assert section["ISO"].latest_soa.number == 2  # la plus récente
        assert section["ISO"].rate_text == "99,6 %"  # (122 + ½) / 123 (clauses comprises)
        assert section["ISO"].rate_percent == 100  # largeur de barre arrondie ; le texte garde 99,6
        assert not section["N"].has_soa and section["N"].latest_soa is None
        assert section["N"].rate_percent == 0


# =========================================================================== #
# Page                                                                        #
# =========================================================================== #


class TestPage:
    @pytest.mark.parametrize("role", list(Role.values))
    def test_consultable_par_tous_les_membres(self, client, org_a, role):
        login(client, org_a, role)
        response = client.get(dashboard_url(org_a[0]))
        assert response.status_code == 200
        html = response.content.decode()
        assert "Aucune étude de risques" in html and "Aucune mesure" in html
        assert "Aucune évaluation de conformité" in html

    def test_cloisonnement(self, client, org_a, org_b):
        login(client, org_b, Role.RSSI)
        assert client.get(dashboard_url(org_a[0])).status_code == 404
        client.logout()
        response = client.get(dashboard_url(org_a[0]))
        assert response.status_code == 302 and "/comptes/" in response.url

    def test_contenu(self, client, org_a, manager, contributor, study, risk):
        new_measure(manager, contributor, "Sauvegardes", days=-3, risks=[risk])
        login(client, org_a, Role.READER)
        html = client.get(dashboard_url(org_a[0])).content.decode()
        assert "Risques initiaux (avant traitement)" in html
        assert "Risques résiduels (après traitement)" in html
        assert f"{risk.reference}*" in html  # non réévalué
        assert "Nombre de risques par niveau" in html
        assert "En retard de 3 jours" in html and "Sauvegardes" in html
        # Alternative textuelle (EF-50 CA4) : chaque barre a sa valeur écrite à côté.
        assert re.search(
            r'<progress max="100" value="100" aria-hidden="true"></progress> 1 \(100 %\)', html
        )

    def test_choix_de_l_etude(self, client, org_a, manager, org_b, study, risk):
        other = study_services.create_study(actor=manager, name="Étude vide")
        login(client, org_a, Role.READER)
        html = client.get(dashboard_url(org_a[0])).content.decode()
        assert "Étude vide" in html and "Le registre de cette étude est vide" in html
        html = client.get(dashboard_url(org_a[0]), {"etude": study.id}).content.decode()
        assert "1 risque au registre" in html
        # Identifiant invalide ou d'une autre organisation : ignoré (étude par défaut).
        foreign = study_services.create_study(actor=org_b[1][Role.RSSI], name="Étude de B")
        for value in ("pas-un-uuid", foreign.id):
            html = client.get(dashboard_url(org_a[0]), {"etude": value}).content.decode()
            assert "Le registre de cette étude est vide" in html and "Étude de B" not in html
        assert other  # la plus récente est affichée par défaut

    def test_navigation(self, client, org_a):
        login(client, org_a, Role.READER)
        home = reverse("organizations:home", kwargs={"org_id": org_a[0].id})
        assert dashboard_url(org_a[0]) in client.get(home).content.decode()

    def test_aucun_script_en_ligne(self, client, org_a, manager, contributor, risk):
        new_measure(manager, contributor, days=-3)
        login(client, org_a, Role.READER)
        html = client.get(dashboard_url(org_a[0])).content.decode()
        assert all("src=" in tag for tag in re.findall(r"<script\b[^>]*>", html))
        assert "{#" not in html and " style=" not in html

    @pytest.mark.parametrize("role", [Role.READER, Role.RSSI])  # RSSI : fil d'activité en plus
    def test_requetes_en_nombre_fixe(self, client, org_a, manager, contributor, rssi, risk, role):
        """Le nombre de requêtes ne dépend pas du volume : aucune requête par ligne."""
        iso = Framework.objects.get(code="ISO27001")

        def add(i):
            new_measure(manager, contributor, f"Retard {i}", days=-i - 1)
            new_measure(manager, contributor, f"Prochaine {i}", days=i + 5)
            compliance_services.create_assessment(
                actor=rssi, data={"framework": iso, "name": f"ISO {i}"}
            )

        def queries():
            with CaptureQueriesContext(connection) as context:
                assert client.get(dashboard_url(org_a[0])).status_code == 200
            return len(context)

        login(client, org_a, role)
        add(0)
        small = queries()
        for i in range(1, 4):
            add(i)
        assert queries() == small
        # Plafond : les chiffres clés reprennent le calcul des indicateurs (source unique).
        assert small <= 35
