"""Tests de l'atelier 4, de l'atelier 5 et du registre des risques (EF-12, EF-23, EF-24)."""

import re

import pytest
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.urls import reverse

from apps.audit_log.models import AuditAction, AuditEvent
from apps.audit_log.services import verify_chain
from apps.ebios import services
from apps.ebios.kinds import KINDS
from apps.ebios.models import OperationalScenario, StrategicScenario
from apps.ebios.workshop4 import workshop4_content
from apps.ebios.workshop5 import (
    RiskInput,
    ScenarioInput,
    plan_register_sync,
    workshop5_content,
)
from apps.organizations.models import Role
from apps.risk_core import services as core
from apps.risk_core.models import Risk
from apps.risk_core.scales import RiskLevel
from apps.risk_core.services import StudyError

from .conftest import add

pytestmark = pytest.mark.django_db


def op(manager, study, scenario, assets, likelihood=3, name="Hameçonnage", **extra):
    return add(
        manager,
        study,
        "scenarios-operationnels",
        name=name,
        strategic_scenario=scenario,
        operating_mode="Courriel piégé puis rebond",
        supporting_assets=assets,
        likelihood=likelihood,
        likelihood_justification="Hameçonnage très répandu",
        **extra,
    )


@pytest.fixture
def operational(manager, study, workshop, strategic):
    return [
        op(manager, study, strategic["scenario"], [workshop["asset"]], 3, "Hameçonnage"),
        op(manager, study, strategic["scenario"], [], 2, "Vulnérabilité logicielle"),
    ]


@pytest.fixture
def risk(manager, study, operational):
    services.sync_register(actor=manager, study=study)
    return Risk.objects.get(study=study)


def edit_risk(actor, study, risk, **data):
    return core.update_risk(actor=actor, study=study, risk=risk, data=data)


def url(study, name, **kwargs):
    namespace = "risk_core" if name in ("register", "risk_update") else "ebios"
    return reverse(
        f"{namespace}:{name}",
        kwargs={"org_id": study.organization_id, "study_id": study.id, **kwargs},
    )


def login(client, org_fixture, role):
    client.force_login(org_fixture[1][role].user)


# =========================================================================== #
# Atelier 4                                                                   #
# =========================================================================== #


class TestScenariosOperationnels:
    @pytest.mark.parametrize("bad", [0, 5, True, None])
    def test_vraisemblance_hors_echelle(self, manager, study, strategic, bad):
        with pytest.raises(StudyError, match="V1 à V4"):
            op(manager, study, strategic["scenario"], [], likelihood=bad)

    def test_justification_obligatoire(self, manager, study, strategic):
        with pytest.raises(StudyError, match="Justifiez"):
            add(
                manager, study, "scenarios-operationnels", name="X",
                strategic_scenario=strategic["scenario"], operating_mode="x",
                supporting_assets=[], likelihood=2, likelihood_justification="  ",
            )  # fmt: skip

    def test_contrainte_en_base(self, operational):
        with pytest.raises(IntegrityError), transaction.atomic():
            OperationalScenario.objects.filter(pk=operational[0].pk).update(
                likelihood_justification=""
            )

    def test_bien_support_d_une_autre_etude_refuse(self, manager, workshop, strategic):
        from apps.risk_core import services as study_services

        other = study_services.create_study(actor=manager, name="Autre")
        with pytest.raises(PermissionDenied):
            services.create_item(
                actor=manager,
                study=other,
                kind=KINDS["scenarios-operationnels"],
                data={
                    "name": "X",
                    "strategic_scenario": strategic["scenario"],
                    "operating_mode": "x",
                    "supporting_assets": [],
                    "likelihood": 2,
                    "likelihood_justification": "x",
                },
            )

    def test_scenario_strategique_utilise_non_supprimable(self, manager, study, operational):
        scenario = operational[0].strategic_scenario
        assert len(services.dependents_of(scenario)) == 2
        with pytest.raises(StudyError, match="encore utilisé"):
            services.delete_item(
                actor=manager, study=study, kind=KINDS["scenarios-strategiques"], item=scenario
            )

    def test_completude(self, study, operational):
        content = workshop4_content(study)
        # Le 2e scénario opérationnel ne vise aucun bien support.
        assert [c.ok for c in content["checks"]] == [True, True, False]
        assert content["operational_count"] == 2


# =========================================================================== #
# Plan de mise à jour (fonction pure)                                         #
# --------------------------------------------------------------------------- #


def scenario_input(**kw):
    return ScenarioInput(
        **{"scenario_id": 1, "name": "S", "gravity": 4, "computed_likelihood": 3,
           "risk_id": None, **kw}
    )  # fmt: skip


def risk_input(**kw):
    return RiskInput(
        **{"risk_id": 10, "reference": "R1", "name": "S", "gravity": 4,
           "computed_likelihood": 3, "likelihood_override": None,
           "residual_gravity": None, "residual_likelihood": None, **kw}
    )  # fmt: skip


class TestPlan:
    def test_creation(self):
        plan = plan_register_sync([scenario_input()], [])
        assert [c.details for c in plan.creations] == [("G4", "V3")]
        assert not plan.updates and not plan.removals

    def test_a_jour(self):
        assert not plan_register_sync([scenario_input(risk_id=10)], [risk_input()]).has_changes

    def test_mise_a_jour_detaillee(self):
        plan = plan_register_sync(
            [scenario_input(risk_id=10, gravity=2, computed_likelihood=None)], [risk_input()]
        )
        (change,) = plan.updates
        assert change.details[:2] == ("gravité G4 → G2", "vraisemblance calculée V3 → non évaluée")

    def test_residuel_a_refaire_signale(self):
        plan = plan_register_sync(
            [scenario_input(risk_id=10, gravity=2)],
            [risk_input(residual_gravity=3, residual_likelihood=1)],
        )
        assert "évaluation résiduelle à refaire" in plan.updates[0].details

    def test_residuel_conserve_si_toujours_valide(self):
        plan = plan_register_sync(
            [scenario_input(risk_id=10, gravity=3)],
            [risk_input(residual_gravity=2, residual_likelihood=1)],
        )
        assert "évaluation résiduelle à refaire" not in plan.updates[0].details

    def test_retrait_des_risques_orphelins(self):
        plan = plan_register_sync([], [risk_input()])
        assert [c.risk_id for c in plan.removals] == [10]


# =========================================================================== #
# Mise à jour du registre (service)                                           #
# =========================================================================== #


class TestMiseAJourDuRegistre:
    def test_creation_rm3_rm4(self, study, risk, strategic):
        """Gravité de l'événement (RM-3), plus forte vraisemblance (RM-4), matrice (RM-1)."""
        assert (risk.number, risk.gravity, risk.computed_likelihood, risk.likelihood) == (
            1, 4, 3, 3,
        )  # fmt: skip
        assert risk.level == RiskLevel.CRITICAL
        strategic["scenario"].refresh_from_db()
        assert strategic["scenario"].risk == risk
        event = AuditEvent.objects.order_by("-sequence").first()
        assert event.action == AuditAction.RISK_REGISTER_UPDATED
        assert event.changes["registre"] == "1 risque(s) créé(s), 0 mis à jour, 0 retiré(s)"
        assert verify_chain().ok

    def test_deja_a_jour(self, manager, study, risk):
        with pytest.raises(StudyError, match="déjà à jour"):
            services.sync_register(actor=manager, study=study)

    def test_decisions_conservees_lors_d_une_mise_a_jour(self, manager, study, risk, operational):
        edit_risk(manager, study, risk, owner="DSI", treatment_strategy="REDUCE")
        update_op(manager, study, operational[0], likelihood=4)
        services.sync_register(actor=manager, study=study)
        risk.refresh_from_db()
        assert (risk.likelihood, risk.owner, risk.treatment_strategy) == (4, "DSI", "REDUCE")
        assert risk.number == 1

    def test_residuel_efface_s_il_devient_incoherent(self, manager, study, risk, operational):
        edit_risk(
            manager, study, risk, residual_gravity=4, residual_likelihood=3,
            residual_justification="Mesures",
        )  # fmt: skip
        update_op(manager, study, operational[0], likelihood=1)  # max devient 2
        services.sync_register(actor=manager, study=study)
        risk.refresh_from_db()
        assert risk.residual_gravity is None and risk.residual_level == ""
        assert risk.residual_justification == "Mesures"  # conservée pour être revue

    def test_risque_retire_si_le_scenario_disparait(self, manager, study, risk, operational):
        for item in operational:
            services.delete_item(
                actor=manager, study=study, kind=KINDS["scenarios-operationnels"], item=item
            )
        scenario = StrategicScenario.objects.get(study=study)
        services.delete_item(
            actor=manager, study=study, kind=KINDS["scenarios-strategiques"], item=scenario
        )
        summary = services.sync_register(actor=manager, study=study)
        assert summary["retires"] == ["R1 — Rançongiciel via l'éditeur"]
        assert not Risk.objects.filter(study=study).exists()

    def test_numeros_jamais_reutilises_en_cours(self, manager, study, risk, workshop, strategic):
        add(
            manager, study, "scenarios-strategiques", name="Second scénario",
            risk_origin_pair=strategic["pair"], feared_event=workshop["event"],
            attack_path="x", stakeholders=[],
        )  # fmt: skip
        services.sync_register(actor=manager, study=study)
        second = Risk.objects.get(study=study, name="Second scénario")
        assert second.number == 2 and second.likelihood is None and second.level == ""

    @pytest.mark.parametrize("role", [Role.CONTRIBUTOR, Role.READER])
    def test_roles_sans_droit(self, org_a, study, operational, role):
        with pytest.raises(PermissionDenied):
            services.sync_register(actor=org_a[1][role], study=study)
        assert not Risk.objects.exists()

    def test_etude_figee(self, manager, rssi, study, operational):
        from apps.risk_core import services as study_services

        study_services.start_study(actor=manager, study=study)
        study_services.validate_study(actor=rssi, study=study)
        with pytest.raises(StudyError, match="figée"):
            services.sync_register(actor=manager, study=study)


def update_op(actor, study, item, **changes):
    kind = KINDS["scenarios-operationnels"]
    data = {f: getattr(item, f) for f in kind.fields if f not in kind.many_to_many}
    data["supporting_assets"] = list(item.supporting_assets.all())
    data.update(changes)
    return services.update_item(actor=actor, study=study, kind=kind, item=item, data=data)


# =========================================================================== #
# Décisions de l'analyste (service du noyau)                                  #
# =========================================================================== #


class TestDecisions:
    def test_vraisemblance_retenue(self, manager, study, risk):
        edit_risk(manager, study, risk, likelihood_override=1, override_justification="MFA")
        risk.refresh_from_db()
        assert (risk.computed_likelihood, risk.likelihood) == (3, 1)
        assert risk.level == RiskLevel.MODERATE  # G4 × V1 dans la matrice par défaut

    def test_evaluation_residuelle(self, manager, study, risk):
        edit_risk(
            manager, study, risk, treatment_strategy="REDUCE", residual_gravity=4,
            residual_likelihood=1, residual_justification="Sauvegardes hors ligne",
        )  # fmt: skip
        risk.refresh_from_db()
        assert risk.residual_level == RiskLevel.MODERATE
        event = AuditEvent.objects.order_by("-sequence").first()
        assert event.action == AuditAction.RISK_UPDATED
        assert "stratégie de traitement" in event.changes["champs"]

    def test_residuel_superieur_refuse(self, manager, study, risk):
        with pytest.raises(StudyError, match="ne peut pas être plus grave"):
            edit_risk(
                manager, study, risk, residual_gravity=4, residual_likelihood=4,
                residual_justification="x",
            )  # fmt: skip

    def test_acceptation_justifiee(self, manager, study, risk):
        with pytest.raises(StudyError, match="accepter"):
            edit_risk(manager, study, risk, treatment_strategy="ACCEPT")

    def test_champ_calcule_non_modifiable(self, manager, study, risk):
        """Affectation de masse : le niveau ou la gravité ne se saisissent pas."""
        with pytest.raises(PermissionDenied):
            edit_risk(manager, study, risk, level="LOW")
        with pytest.raises(PermissionDenied):
            edit_risk(manager, study, risk, gravity=1)

    def test_aucune_trace_sans_changement(self, manager, study, risk):
        before = AuditEvent.objects.count()
        edit_risk(manager, study, risk, owner="")
        assert AuditEvent.objects.count() == before

    def test_risque_d_une_autre_etude(self, manager, risk):
        from apps.risk_core import services as study_services

        other = study_services.create_study(actor=manager, name="Autre")
        with pytest.raises(PermissionDenied):
            edit_risk(manager, other, risk, owner="x")

    def test_changement_de_matrice_recalcule_les_niveaux(self, manager, study, risk):
        scales = study.scales
        matrix = [row[:] for row in scales.matrix]
        matrix[3] = ["MODERATE", "HIGH", "HIGH", "CRITICAL"]  # G4 × V3 : Élevé
        core.update_scales(
            actor=manager, study=study, gravity_levels=scales.gravity_levels,
            likelihood_levels=scales.likelihood_levels, matrix=matrix,
            acceptance_threshold=scales.acceptance_threshold,
        )  # fmt: skip
        risk.refresh_from_db()
        assert risk.level == RiskLevel.HIGH


# =========================================================================== #
# Nouvelle version                                                            #
# =========================================================================== #


def test_copie_du_registre_et_de_l_atelier_4(manager, rssi, study, risk, operational):
    from apps.risk_core import services as study_services

    edit_risk(manager, study, risk, owner="DSI", treatment_strategy="REDUCE")
    study_services.start_study(actor=manager, study=study)
    study_services.validate_study(actor=rssi, study=study)
    v2 = study_services.create_new_version(actor=manager, study=study)

    new_risk = Risk.objects.get(study=v2)
    assert new_risk.pk != risk.pk
    assert (new_risk.number, new_risk.level, new_risk.owner) == (1, risk.level, "DSI")
    scenario = StrategicScenario.objects.get(study=v2)
    assert scenario.risk == new_risk  # lien reconstruit vers le risque COPIÉ
    ops = OperationalScenario.objects.filter(study=v2)
    assert ops.count() == 2
    assert all(o.strategic_scenario == scenario for o in ops)
    assert all(a.study == v2 for o in ops for a in o.supporting_assets.all())
    # La copie est cohérente : rien à mettre à jour.
    assert not workshop5_content(v2)["plan"].has_changes


# =========================================================================== #
# Pages                                                                       #
# =========================================================================== #


class TestPages:
    @pytest.mark.parametrize("role", Role.values)
    @pytest.mark.parametrize("page", ["workshop4", "workshop5", "register"])
    def test_consultation(self, client, org_a, study, risk, role, page):
        login(client, org_a, role)
        assert client.get(url(study, page)).status_code == 200

    @pytest.mark.parametrize("page", ["workshop4", "workshop5", "register"])
    def test_autre_organisation_404(self, client, org_b, study, risk, page):
        login(client, org_b, Role.RSSI)
        assert client.get(url(study, page)).status_code == 404
        assert client.get(url(study, "risk_update", risk_id=risk.id)).status_code == 404
        assert client.post(url(study, "register_sync")).status_code == 404

    @pytest.mark.parametrize("role", [Role.CONTRIBUTOR, Role.READER])
    def test_modification_interdite(self, client, org_a, study, risk, role):
        login(client, org_a, role)
        assert client.get(url(study, "risk_update", risk_id=risk.id)).status_code == 403
        response = client.post(url(study, "risk_update", risk_id=risk.id), {"owner": "x"})
        assert response.status_code == 403
        assert client.post(url(study, "register_sync")).status_code == 403
        html = client.get(url(study, "register")).content.decode()
        assert url(study, "risk_update", risk_id=risk.id) not in html

    def test_mise_a_jour_en_get_refusee(self, client, org_a, study, operational):
        login(client, org_a, Role.RISK_MANAGER)
        assert client.get(url(study, "register_sync")).status_code == 405

    def test_plan_affiche_puis_applique(self, client, org_a, study, operational):
        login(client, org_a, Role.RISK_MANAGER)
        html = client.get(url(study, "workshop5")).content.decode()
        assert "Le registre n&#x27;est pas à jour" in html or "Le registre n'est pas à jour" in html
        assert "Rançongiciel via l&#x27;éditeur (G4, V3)" in html
        response = client.post(url(study, "register_sync"), follow=True)
        html = response.content.decode()
        assert "Registre mis à jour : 1 risque(s) créé(s)" in html
        assert '<span class="map-risks">R1</span>' in html

    def test_formulaire_de_risque(self, client, org_a, study, risk):
        login(client, org_a, Role.RISK_MANAGER)
        html = client.get(url(study, "risk_update", risk_id=risk.id)).content.decode()
        assert "— Calculée (V3) —" in html and "V2 — Vraisemblable" in html
        response = client.post(
            url(study, "risk_update", risk_id=risk.id),
            {"owner": "DSI", "treatment_strategy": "REDUCE", "residual_gravity": "4",
             "residual_likelihood": "1", "residual_justification": "MFA"},
        )  # fmt: skip
        assert response.status_code == 302 and response["Location"].endswith("#R1")
        risk.refresh_from_db()
        assert risk.residual_level == RiskLevel.MODERATE

    def test_erreurs_rattachees_aux_champs(self, client, org_a, study, risk):
        login(client, org_a, Role.RISK_MANAGER)
        response = client.post(
            url(study, "risk_update", risk_id=risk.id),
            {"treatment_strategy": "ACCEPT", "residual_gravity": "2", "likelihood_override": "1"},
        )
        html = response.content.decode()
        for field in ("treatment_justification", "residual_likelihood", "override_justification"):
            assert f'id="id_{field}_error"' in html, field

    def test_filtres_et_tri(self, client, org_a, manager, study, risk, workshop, strategic):
        add(
            manager, study, "scenarios-strategiques", name="Second scénario",
            risk_origin_pair=strategic["pair"], feared_event=workshop["event"],
            attack_path="x", stakeholders=[],
        )  # fmt: skip
        services.sync_register(actor=manager, study=study)
        edit_risk(manager, study, risk, owner="DSI")
        login(client, org_a, Role.READER)
        html = client.get(url(study, "register"), {"level": "CRITICAL"}).content.decode()
        assert "1 risque affiché sur 2" in html and 'id="R1"' in html
        html = client.get(url(study, "register"), {"owner": "DSI"}).content.decode()
        assert 'id="R1"' in html and 'id="R2"' not in html
        html = client.get(url(study, "register"), {"strategy": "NONE"}).content.decode()
        assert "2 risques affichés" in html
        # Tri par niveau : le risque évalué (Critique) avant le risque non évalué.
        html = client.get(url(study, "register"), {"sort": "level"}).content.decode()
        assert html.index('id="R1"') < html.index('id="R2"')
        # Valeur de filtre inventée : ignorée, pas d'erreur.
        assert client.get(url(study, "register"), {"level": "<script>"}).status_code == 200

    def test_tri_non_evalue_apres_faible(
        self, client, org_a, manager, study, risk, workshop, strategic
    ):
        """Un risque non évalué ne doit pas se confondre avec un risque « Faible »."""
        add(
            manager, study, "scenarios-strategiques", name="Second scénario",
            risk_origin_pair=strategic["pair"], feared_event=workshop["event"],
            attack_path="x", stakeholders=[],
        )  # fmt: skip
        services.sync_register(actor=manager, study=study)
        Risk.objects.filter(number=1).update(level="")
        Risk.objects.filter(number=2).update(level=RiskLevel.LOW)
        login(client, org_a, Role.READER)
        html = client.get(url(study, "register"), {"sort": "level"}).content.decode()
        assert html.index('id="R2"') < html.index('id="R1"')

    def test_risque_d_une_autre_etude_de_la_meme_organisation(self, client, org_a, manager, risk):
        from apps.risk_core import services as study_services

        other = study_services.create_study(actor=manager, name="Autre")
        login(client, org_a, Role.RISK_MANAGER)
        assert client.get(url(other, "risk_update", risk_id=risk.id)).status_code == 404

    def test_niveau_ecrit_en_toutes_lettres(self, client, org_a, study, risk):
        login(client, org_a, Role.READER)
        html = client.get(url(study, "register")).content.decode()
        assert '<span class="risk risk-CRITICAL">Critique</span>' in html
        assert "Au-dessus du seuil" in html  # pas seulement une couleur

    def test_navigation_et_fiche(self, client, org_a, study):
        login(client, org_a, Role.READER)
        detail = reverse(
            "risk_core:detail", kwargs={"org_id": study.organization_id, "study_id": study.id}
        )
        html = client.get(detail).content.decode()
        for page in ("workshop4", "workshop5", "register"):
            assert url(study, page) in html

    def test_aucun_script_ni_commentaire(self, client, org_a, study, risk):
        login(client, org_a, Role.RISK_MANAGER)
        for page in [url(study, "workshop4"), url(study, "workshop5"), url(study, "register"),
                     url(study, "risk_update", risk_id=risk.id)]:  # fmt: skip
            html = client.get(page).content.decode()
            tags = re.findall(r"<script\b[^>]*>", html)
            assert all("src=" in tag for tag in tags) and "{#" not in html

    def test_requetes_en_nombre_fixe(
        self, client, org_a, study, risk, django_assert_max_num_queries
    ):
        login(client, org_a, Role.READER)
        for page in ("workshop4", "workshop5", "register"):
            client.get(url(study, page))
            with django_assert_max_num_queries(20):
                client.get(url(study, page))
