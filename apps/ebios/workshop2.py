"""
Lecture de l'atelier 2 : couples source de risque / objectif visé et complétude.
"""

from django.utils.translation import gettext as _

from apps.risk_core.models import RiskStudy

from . import threat
from .models import RiskOriginPair
from .workshop1 import Check


def evaluate_completeness(*, pairs: int, retained: int, categories: int) -> list[Check]:
    """FONCTION PURE : points à vérifier (guide, pas blocage : EBIOS RM est itératif)."""
    return [
        Check(_("Au moins un couple source de risque / objectif visé est identifié"), pairs > 0),
        Check(_("Plusieurs catégories de sources de risque ont été envisagées"), categories >= 2),
        Check(_("Au moins un couple est retenu pour les ateliers suivants"), retained > 0),
    ]


def workshop2_content(study: RiskStudy) -> dict:
    pairs = list(RiskOriginPair.objects.filter(study=study))
    for pair in pairs:
        pair.relevance = threat.relevance(pair.motivation, pair.resources, pair.activity)
    checks = evaluate_completeness(
        pairs=len(pairs),
        retained=sum(pair.retained for pair in pairs),
        categories=len({pair.source_category for pair in pairs}),
    )
    return {
        "pairs": pairs,
        "checks": checks,
        "complete": all(check.ok for check in checks),
        "done_count": sum(check.ok for check in checks),
    }
