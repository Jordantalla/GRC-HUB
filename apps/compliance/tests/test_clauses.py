"""
Clauses 4 à 10 de l'ISO/IEC 27001 (EF-43) : exigences OBLIGATOIRES du système de
management, évaluées avec l'annexe A, jamais « non applicables », hors SoA.
"""

import importlib

import pytest
from django.apps import apps as django_apps
from django.urls import reverse

from apps.compliance import selectors, services, soa
from apps.compliance.forms import RequirementAssessmentForm
from apps.compliance.models import ComplianceStatus as S
from apps.compliance.models import Framework, RequirementAssessment
from apps.organizations.models import Role

pytestmark = pytest.mark.django_db


@pytest.fixture
def manager(org_a):
    return org_a[1][Role.RISK_MANAGER]


@pytest.fixture
def evaluation(manager):
    iso = Framework.objects.get(code="ISO27001")
    return services.create_assessment(actor=manager, data={"framework": iso, "name": "ISO"})


def item_of(evaluation, ref):
    return RequirementAssessment.objects.select_related("requirement").get(
        assessment=evaluation, requirement__ref=ref
    )


def page(org, name, evaluation, item=None):
    kwargs = {"org_id": org.id, "assessment_id": evaluation.id}
    if item is not None:
        kwargs["item_id"] = item.id
    return reverse(f"compliance:{name}", kwargs=kwargs)


class TestRegle:
    def test_une_clause_n_est_jamais_non_applicable(self, manager, evaluation):
        """EF-43 CA2 : refusé par le service, même avec une justification."""
        with pytest.raises(services.ComplianceError, match="obligatoire"):
            services.assess_requirement(
                actor=manager,
                item=item_of(evaluation, "9.3.1"),
                data={"status": S.NOT_APPLICABLE, "justification": "Pas de direction"},
            )
        assert item_of(evaluation, "9.3.1").status == S.NOT_ASSESSED

    @pytest.mark.parametrize("status", [S.COMPLIANT, S.PARTIAL, S.NON_COMPLIANT])
    def test_les_autres_statuts_sont_acceptes(self, manager, evaluation, status):
        item = services.assess_requirement(
            actor=manager, item=item_of(evaluation, "6.2"), data={"status": status}
        )
        assert item.status == status

    def test_une_mesure_de_l_annexe_a_reste_excluable(self, manager, evaluation):
        item = services.assess_requirement(
            actor=manager,
            item=item_of(evaluation, "A.7.1"),
            data={"status": S.NOT_APPLICABLE, "justification": "Hébergement externalisé"},
        )
        assert item.status == S.NOT_APPLICABLE

    def test_mesure_en_un_clic_depuis_une_clause(self, manager, evaluation):
        """Une clause non conforme se traite comme une mesure : création en un clic."""
        item = services.assess_requirement(
            actor=manager, item=item_of(evaluation, "9.3.1"), data={"status": S.NON_COMPLIANT}
        )
        measure = services.create_measure_for(actor=manager, item=item)
        assert measure.title.startswith("9.3.1 — ")


class TestSoA:
    def test_la_soa_ne_contient_que_l_annexe_a(self, evaluation):
        """EF-43 CA3."""
        refs = [row["ref"] for row in selectors.soa_rows(evaluation)]
        assert len(refs) == 93
        assert all(ref.startswith("A.") for ref in refs)

    def test_une_clause_ne_bloque_pas_et_ne_change_pas_la_soa(self, org_a, manager, evaluation):
        RequirementAssessment.objects.filter(
            assessment=evaluation, requirement__mandatory=False
        ).update(status=S.COMPLIANT, justification="Risque R1")
        rows = selectors.soa_rows(evaluation)
        assert soa.blockers(rows) == []  # clauses « non évaluées » : sans effet sur la SoA
        version = services.validate_soa(actor=org_a[1][Role.RSSI], assessment=evaluation, data={})
        services.assess_requirement(
            actor=manager, item=item_of(evaluation, "5.2"), data={"status": S.PARTIAL}
        )
        assert soa.state(version, selectors.soa_rows(evaluation)) == soa.SoAState.VALID


class TestMigration:
    def test_les_evaluations_existantes_recoivent_les_clauses(self, evaluation):
        """EF-43 CA5 : la migration ajoute les lignes manquantes sans toucher aux autres."""
        RequirementAssessment.objects.filter(
            assessment=evaluation, requirement__ref="A.5.1"
        ).update(status=S.COMPLIANT)
        # État d'une évaluation créée avant l'étape 10 : aucune ligne de clause.
        RequirementAssessment.objects.filter(
            assessment=evaluation, requirement__mandatory=True
        ).delete()
        migration = importlib.import_module("apps.compliance.migrations.0006_clauses_4_a_10")
        migration.load_clauses(django_apps, None)
        migration.load_clauses(django_apps, None)  # relancée : rien en double
        assert evaluation.items.count() == 123
        assert evaluation.items.filter(requirement__mandatory=True).count() == 30
        assert set(
            evaluation.items.filter(requirement__mandatory=True).values_list("status", flat=True)
        ) == {S.NOT_ASSESSED}
        assert item_of(evaluation, "A.5.1").status == S.COMPLIANT


class TestFormulaire:
    def test_pas_de_non_applicable_ni_de_justification(self, org_a, evaluation):
        form = RequirementAssessmentForm(organization=org_a[0], item=item_of(evaluation, "4.1"))
        assert S.NOT_APPLICABLE not in dict(form.fields["status"].choices)
        assert "justification" not in form.fields

    def test_annexe_a_inchangee(self, org_a, evaluation):
        form = RequirementAssessmentForm(organization=org_a[0], item=item_of(evaluation, "A.5.1"))
        assert S.NOT_APPLICABLE in dict(form.fields["status"].choices)
        assert "justification" in form.fields


class TestPages:
    def test_evaluer_une_clause(self, client, org_a, evaluation):
        client.force_login(org_a[1][Role.RISK_MANAGER].user)
        item = item_of(evaluation, "9.2.1")
        form_page = client.get(page(org_a[0], "item", evaluation, item)).content.decode()
        assert "Non applicable" not in form_page and "Justification" not in form_page
        response = client.post(
            page(org_a[0], "item", evaluation, item), {"status": "PARTIAL", "comment": "Audit"}
        )
        assert response.status_code == 302
        assert item_of(evaluation, "9.2.1").status == S.PARTIAL

    def test_non_applicable_force_refuse(self, client, org_a, evaluation):
        """Valeur forgée hors des choix proposés : refusée par le formulaire."""
        client.force_login(org_a[1][Role.RISK_MANAGER].user)
        item = item_of(evaluation, "9.2.1")
        response = client.post(
            page(org_a[0], "item", evaluation, item), {"status": "NOT_APPLICABLE"}
        )
        assert response.status_code == 200
        assert item_of(evaluation, "9.2.1").status == S.NOT_ASSESSED

    def test_taux_separes_et_badge(self, client, org_a, manager, evaluation):
        """EF-43 CA4 : taux du système de management et de l'annexe A affichés à part."""
        services.assess_requirement(
            actor=manager, item=item_of(evaluation, "4.1"), data={"status": S.COMPLIANT}
        )
        client.force_login(org_a[1][Role.READER].user)
        response = client.get(page(org_a[0], "detail", evaluation))
        parts = response.context["parts"]
        assert [p.label for p in parts] == [
            "Système de management (clauses 4 à 10)",
            "Mesures de sécurité (annexe A)",
        ]
        assert parts[0].rate_text == "3,3 %"  # 1 / 30
        assert parts[1].rate_text == "0 %"
        html = response.content.decode()
        assert "Obligatoire" in html and "1 / 30 évaluées" in html

    def test_pas_de_taux_separes_pour_nis2(self, client, org_a, manager):
        nis2 = Framework.objects.get(code="NIS2")
        evaluation = services.create_assessment(
            actor=manager, data={"framework": nis2, "name": "N"}
        )
        client.force_login(org_a[1][Role.READER].user)
        response = client.get(page(org_a[0], "detail", evaluation))
        assert response.context["parts"] == []
        assert "Obligatoire" not in response.content.decode()
