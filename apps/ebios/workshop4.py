"""
Lecture de l'atelier 4 : scénarios opérationnels regroupés par scénario stratégique.
"""

from django.db.models import Prefetch
from django.utils.translation import gettext as _

from apps.risk_core.models import RiskStudy

from .models import OperationalScenario, StrategicScenario, SupportingAsset
from .workshop1 import Check


def evaluate_completeness(
    *, strategic_with_operational: list[bool], operational_with_assets: list[bool]
) -> list[Check]:
    """FONCTION PURE : points à vérifier pour l'atelier 4 (guide, pas blocage)."""
    has_strategic = bool(strategic_with_operational)
    has_operational = bool(operational_with_assets)
    return [
        Check(_("Au moins un scénario opérationnel est décrit"), has_operational),
        Check(
            _("Chaque scénario stratégique a au moins un scénario opérationnel"),
            has_strategic and all(strategic_with_operational),
        ),
        Check(
            _("Chaque scénario opérationnel vise au moins un bien support"),
            has_operational and all(operational_with_assets),
        ),
    ]


def workshop4_content(study: RiskStudy) -> dict:
    labels = study.scales.likelihood_levels
    operational = OperationalScenario.objects.filter(study=study).prefetch_related(
        "supporting_assets"
    )
    strategic = list(
        StrategicScenario.objects.filter(study=study)
        .select_related("feared_event")
        .prefetch_related(Prefetch("operational_scenarios", queryset=operational))
    )
    all_operational = []
    for scenario in strategic:
        scenario.operational = list(scenario.operational_scenarios.all())
        for op in scenario.operational:
            op.likelihood_label = labels[op.likelihood - 1]["label"]
        all_operational.extend(scenario.operational)
    checks = evaluate_completeness(
        strategic_with_operational=[bool(s.operational) for s in strategic],
        operational_with_assets=[bool(op.supporting_assets.all()) for op in all_operational],
    )
    return {
        "strategic_scenarios": strategic,
        # Biens supports de l'étude : l'assistant signale ceux qu'aucun mode opératoire ne vise.
        "supporting_assets": list(SupportingAsset.objects.filter(study=study)),
        "operational_count": len(all_operational),
        "checks": checks,
        "complete": all(check.ok for check in checks),
        "done_count": sum(check.ok for check in checks),
    }
