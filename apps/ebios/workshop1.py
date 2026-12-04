"""
Lecture de l'atelier 1 : contenu filtré par étude et état de complétude.
"""

from dataclasses import dataclass

from django.utils.translation import gettext as _

from apps.compliance import rates
from apps.compliance import selectors as compliance_selectors
from apps.compliance.models import ComplianceStatus
from apps.risk_core.models import RiskStudy

from .models import BusinessValue, FearedEvent, Mission, SecurityBaselineItem, SupportingAsset


@dataclass(frozen=True)
class Check:
    label: str
    ok: bool


def evaluate_completeness(
    *,
    missions: int,
    assets: int,
    baseline: int,
    values_with_assets: list[bool],
    values_with_events: list[bool],
) -> list[Check]:
    """
    FONCTION PURE : liste des points à vérifier pour considérer l'atelier 1 complet.
    Ce n'est pas un blocage (EBIOS RM est itératif) mais un guide pour l'utilisateur.
    """
    has_values = bool(values_with_assets)
    return [
        Check(_("Au moins une mission est décrite"), missions > 0),
        Check(_("Au moins une valeur métier est identifiée"), has_values),
        Check(_("Au moins un bien support est identifié"), assets > 0),
        Check(
            _("Chaque valeur métier repose sur au moins un bien support"),
            has_values and all(values_with_assets),
        ),
        Check(
            _("Chaque valeur métier a au moins un événement redouté"),
            has_values and all(values_with_events),
        ),
        Check(_("Le socle de sécurité contient au moins un référentiel"), baseline > 0),
    ]


GAP_STATUSES = (ComplianceStatus.NON_COMPLIANT, ComplianceStatus.PARTIAL)


def _baseline(study: RiskStudy) -> list[SecurityBaselineItem]:
    """
    Socle de sécurité, avec le taux et le nombre d'écarts de l'évaluation liée
    (EF-20 CA3), calculés en une requête pour toutes les évaluations.
    """
    items = list(
        SecurityBaselineItem.objects.filter(study=study).select_related("assessment__framework")
    )
    # Défense en profondeur : on n'affiche jamais une évaluation d'une autre organisation.
    linked = {
        item.assessment_id: item.assessment
        for item in items
        if item.assessment and item.assessment.organization_id == study.organization_id
    }
    summaries = compliance_selectors.summaries(list(linked.values()))
    for item in items:
        summary = summaries.get(item.assessment_id)
        item.compliance = summary
        if summary is not None:
            item.rate_text = rates.format_rate(summary.rate)
            item.gap_count = sum(summary.counts.get(status, 0) for status in GAP_STATUSES)
    return items


def workshop1_content(study: RiskStudy) -> dict:
    """
    Tout le contenu de l'atelier 1 d'une étude, en un nombre de requêtes FIXE
    (prefetch_related / select_related évitent le problème « N+1 requêtes » :
    une requête par ligne affichée).
    """
    values = list(
        BusinessValue.objects.filter(study=study)
        .select_related("mission")
        .prefetch_related("supporting_assets", "feared_events")
    )
    content = {
        "missions": list(Mission.objects.filter(study=study)),
        "business_values": values,
        "supporting_assets": list(
            SupportingAsset.objects.filter(study=study).prefetch_related("business_values")
        ),
        "feared_events": list(
            FearedEvent.objects.filter(study=study).select_related("business_value")
        ),
        "baseline": _baseline(study),
    }
    content["checks"] = evaluate_completeness(
        missions=len(content["missions"]),
        assets=len(content["supporting_assets"]),
        baseline=len(content["baseline"]),
        values_with_assets=[bool(v.supporting_assets.all()) for v in values],
        values_with_events=[bool(v.feared_events.all()) for v in values],
    )
    content["complete"] = all(check.ok for check in content["checks"])
    content["done_count"] = sum(check.ok for check in content["checks"])
    return content
