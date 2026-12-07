"""
Lecture de l'atelier 5 : synthèse des risques sur la matrice, état du registre.

La mise à jour du registre est d'abord PLANIFIÉE par une fonction pure
(plan_register_sync) : l'utilisateur voit exactement ce qui va changer avant de
confirmer, et le service applique ce même plan.
"""

from dataclasses import dataclass, field

from django.db.models import Max, OuterRef, Prefetch, Subquery
from django.utils.translation import gettext as _

from apps.risk_core import risks as rules
from apps.risk_core.models import Risk, RiskStudy, TreatmentStrategy
from apps.risk_core.scales import is_acceptable
from apps.treatment.models import SecurityMeasure

from .models import OperationalScenario, StrategicScenario
from .workshop1 import Check

# --------------------------------------------------------------------------- #
# Plan de mise à jour du registre (fonction pure)                             #
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class ScenarioInput:
    """Ce que la méthode sait d'un scénario stratégique."""

    scenario_id: object
    name: str
    gravity: int
    computed_likelihood: int | None
    risk_id: object | None


@dataclass(frozen=True)
class RiskInput:
    """État actuel d'un risque du registre."""

    risk_id: object
    reference: str
    name: str
    gravity: int
    computed_likelihood: int | None
    likelihood_override: int | None
    residual_gravity: int | None
    residual_likelihood: int | None


@dataclass(frozen=True)
class Change:
    label: str
    details: tuple[str, ...] = ()
    scenario_id: object = None
    risk_id: object = None


@dataclass(frozen=True)
class RegisterPlan:
    creations: list[Change] = field(default_factory=list)
    updates: list[Change] = field(default_factory=list)
    removals: list[Change] = field(default_factory=list)

    @property
    def has_changes(self) -> bool:
        return bool(self.creations or self.updates or self.removals)


def _rating(prefix: str, value) -> str:
    return f"{prefix}{value}" if value is not None else _("non évaluée")


def plan_register_sync(scenarios: list[ScenarioInput], risks: list[RiskInput]) -> RegisterPlan:
    """
    FONCTION PURE : compare les scénarios aux risques et liste les changements.
    - scénario sans risque -> création ;
    - risque dont l'intitulé, la gravité ou la vraisemblance calculée a changé -> mise à jour ;
    - risque qui ne correspond plus à aucun scénario -> retrait.
    """
    by_id = {risk.risk_id: risk for risk in risks}
    plan = RegisterPlan()
    linked = set()
    for scenario in scenarios:
        risk = by_id.get(scenario.risk_id)
        if risk is None:
            plan.creations.append(
                Change(
                    label=scenario.name,
                    details=(
                        f"G{scenario.gravity}",
                        _rating("V", scenario.computed_likelihood),
                    ),
                    scenario_id=scenario.scenario_id,
                )
            )
            continue
        linked.add(risk.risk_id)
        details = []
        if risk.name != scenario.name:
            details.append(_("intitulé : « %(name)s »") % {"name": scenario.name})
        if risk.gravity != scenario.gravity:
            details.append(
                _("gravité G%(before)s → G%(after)s")
                % {"before": risk.gravity, "after": scenario.gravity}
            )
        if risk.computed_likelihood != scenario.computed_likelihood:
            details.append(
                _("vraisemblance calculée %(before)s → %(after)s")
                % {
                    "before": _rating("V", risk.computed_likelihood),
                    "after": _rating("V", scenario.computed_likelihood),
                }
            )
        if details:
            likelihood = rules.effective_likelihood(
                scenario.computed_likelihood, risk.likelihood_override
            )
            if risk.residual_gravity is not None and (
                likelihood is None
                or risk.residual_gravity > scenario.gravity
                or risk.residual_likelihood > likelihood
            ):
                details.append(_("évaluation résiduelle à refaire"))
            plan.updates.append(
                Change(
                    label=f"{risk.reference} — {risk.name}",
                    details=tuple(details),
                    scenario_id=scenario.scenario_id,
                    risk_id=risk.risk_id,
                )
            )
    for risk in risks:
        if risk.risk_id not in linked:
            plan.removals.append(
                Change(
                    label=f"{risk.reference} — {risk.name}",
                    details=(_("le scénario stratégique d'origine n'existe plus"),),
                    risk_id=risk.risk_id,
                )
            )
    return plan


def register_inputs(study: RiskStudy):
    """
    Lit les scénarios (avec leur vraisemblance calculée, RM-4) et les risques.
    Renvoie les objets StrategicScenario enrichis et les RiskInput.

    Pas de verrou ligne à ligne ici : PostgreSQL refuse « FOR UPDATE » avec un
    agrégat (GROUP BY). C'est inutile : toute écriture dans une étude verrouille
    d'abord la ligne de l'ÉTUDE (lock_editable_study), ce qui sérialise les écrivains.

    Le maximum est calculé par une SOUS-REQUÊTE et non par un regroupement de la
    requête principale : Oracle refuse de regrouper des lignes contenant de longs
    textes (NCLOB), or un scénario en contient.
    """
    likeliest = (
        OperationalScenario.objects.filter(strategic_scenario=OuterRef("pk"))
        .order_by()
        .values("strategic_scenario")
        .annotate(likelihood_max=Max("likelihood"))
        .values("likelihood_max")
    )
    scenarios = (
        StrategicScenario.objects.filter(study=study)
        .select_related("feared_event", "risk")
        .annotate(max_likelihood=Subquery(likeliest))
        .order_by("name", "pk")
    )
    risks_qs = Risk.objects.filter(study=study).order_by("number")
    scenarios = list(scenarios)
    for scenario in scenarios:
        scenario.computed_likelihood = scenario.max_likelihood  # RM-4 (None si aucun)
    risks = [
        RiskInput(
            risk_id=r.pk,
            reference=r.reference,
            name=r.name,
            gravity=r.gravity,
            computed_likelihood=r.computed_likelihood,
            likelihood_override=r.likelihood_override,
            residual_gravity=r.residual_gravity,
            residual_likelihood=r.residual_likelihood,
        )
        for r in risks_qs
    ]
    return scenarios, risks


def scenario_inputs(scenarios) -> list[ScenarioInput]:
    return [
        ScenarioInput(
            scenario_id=s.pk,
            name=s.name,
            gravity=s.gravity,
            computed_likelihood=s.computed_likelihood,
            risk_id=s.risk_id,
        )
        for s in scenarios
    ]


# --------------------------------------------------------------------------- #
# Synthèse                                                                    #
# --------------------------------------------------------------------------- #

TREATED = {TreatmentStrategy.REDUCE, TreatmentStrategy.TRANSFER, TreatmentStrategy.AVOID}


def evaluate_completeness(
    *, risks: int, up_to_date: bool, evaluated: list[bool], with_strategy: list[bool],
    treated_with_residual: list[bool],
) -> list[Check]:  # fmt: skip
    """FONCTION PURE : points à vérifier pour l'atelier 5 (guide, pas blocage)."""
    return [
        Check(_("Le registre des risques est à jour avec les scénarios"), risks > 0 and up_to_date),
        Check(_("Chaque risque a une vraisemblance évaluée"), risks > 0 and all(evaluated)),
        Check(_("Chaque risque a une stratégie de traitement"), risks > 0 and all(with_strategy)),
        Check(
            _("Chaque risque réduit, transféré ou évité a une évaluation résiduelle"),
            risks > 0 and all(treated_with_residual),
        ),
    ]


def workshop5_content(study: RiskStudy) -> dict:
    scenarios, risk_inputs = register_inputs(study)
    plan = plan_register_sync(scenario_inputs(scenarios), risk_inputs)
    risks = list(
        Risk.objects.filter(study=study)
        .select_related("strategic_scenario")
        .prefetch_related(
            Prefetch(
                "strategic_scenario__operational_scenarios",
                queryset=OperationalScenario.objects.only("id", "strategic_scenario_id"),
            ),
            # Mesures du plan de traitement qui couvrent chaque risque (EF-24 CA3).
            Prefetch(
                "measures",
                # Responsable chargé en même temps (jointure) : l'assistant vérifie qu'il est
                # toujours membre (EF-101 CA5) sans requête de plus.
                queryset=SecurityMeasure.objects.filter(is_archived=False)
                .select_related("owner")
                .order_by("number"),
            ),
        )
        .order_by("number")
    )
    scales = study.scales
    for risk in risks:
        risk.acceptable = bool(risk.level) and is_acceptable(
            risk.level, scales.acceptance_threshold
        )
    rows = scales.matrix_rows()
    checks = evaluate_completeness(
        risks=len(risks),
        up_to_date=not plan.has_changes,
        evaluated=[risk.likelihood is not None for risk in risks],
        with_strategy=[bool(risk.treatment_strategy) for risk in risks],
        treated_with_residual=[
            risk.residual_gravity is not None
            for risk in risks
            if risk.treatment_strategy in TREATED
        ],
    )
    return {
        "plan": plan,
        "risks": risks,
        "initial_map": rules.risk_map(rows, risks, residual=False),
        "residual_map": rules.risk_map(rows, risks, residual=True),
        "has_residual": any(risk.residual_gravity is not None for risk in risks),
        "checks": checks,
        "complete": all(check.ok for check in checks),
        "done_count": sum(check.ok for check in checks),
    }
