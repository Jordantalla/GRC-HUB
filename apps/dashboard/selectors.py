"""
Lectures du tableau de bord : TOUJOURS filtrées par organisation (anti-IDOR).
Nombre de requêtes fixe, quel que soit le volume (pas de requête par ligne).
"""

import datetime

from apps.compliance import rates
from apps.compliance import selectors as compliance_selectors
from apps.compliance.models import SoAVersion
from apps.compliance.soa import has_soa
from apps.organizations.models import Organization
from apps.risk_core import risks as risk_rules
from apps.risk_core.models import Risk, RiskStudy
from apps.risk_core.scales import is_acceptable
from apps.treatment import rules as treatment_rules
from apps.treatment.models import OPEN_STATUSES, SecurityMeasure

from . import metrics

OVERDUE_SHOWN = 5


def studies(organization: Organization) -> list[RiskStudy]:
    """Études non archivées, la plus récemment modifiée en premier (choix par défaut)."""
    return list(
        RiskStudy.objects.filter(organization=organization, is_archived=False)
        .select_related("scales")
        .order_by("-updated_at", "name")
    )


def risk_section(study: RiskStudy) -> dict:
    """Matrices initiale et résiduelle côte à côte, répartition par niveau (EF-50 CA1)."""
    risks = list(Risk.objects.filter(study=study).order_by("number"))
    scales = study.scales
    rows = scales.matrix_rows()
    distribution, not_reassessed = metrics.level_distribution(risks)
    above = [
        risk.reference
        for risk in risks
        if (risk.residual_level or risk.level)
        and not is_acceptable(risk.residual_level or risk.level, scales.acceptance_threshold)
    ]
    return {
        "study": study,
        "total": len(risks),
        "initial_map": risk_rules.risk_map(rows, risks, residual=False),
        "residual_map": risk_rules.risk_map(rows, risks, residual=True, fallback_to_initial=True),
        "distribution": distribution,
        "not_reassessed": not_reassessed,
        "above_threshold": above,
        "threshold": scales.get_acceptance_threshold_display(),
    }


def compliance_section(organization: Organization) -> list:
    """Taux par évaluation (donc par référentiel, EF-50 CA2) et dernière SoA validée."""
    assessments = list(compliance_selectors.assessments_of(organization))
    summaries = compliance_selectors.summaries(assessments)
    latest_soa = {}
    for version in SoAVersion.objects.filter(
        assessment__in=assessments, organization=organization
    ).order_by("assessment_id", "-number"):
        latest_soa.setdefault(version.assessment_id, version)
    for assessment in assessments:
        assessment.summary = summaries[assessment.pk]
        assessment.rate_text = rates.format_rate(assessment.summary.rate)
        assessment.rate_percent = (
            round(assessment.summary.rate * 100) if assessment.summary.rate is not None else None
        )
        assessment.has_soa = has_soa(assessment.framework)
        assessment.latest_soa = latest_soa.get(assessment.pk)
    return assessments


def treatment_section(organization: Organization, today: datetime.date) -> dict:
    """Mesures par statut et mesures en retard (EF-50 CA3)."""
    measures = SecurityMeasure.objects.filter(organization=organization, is_archived=False)
    statuses = list(measures.values_list("status", flat=True))
    overdue = measures.filter(status__in=OPEN_STATUSES, due_date__lt=today)
    overdue_count = overdue.count()
    shown = list(
        overdue.select_related("owner__user").order_by("due_date", "number")[:OVERDUE_SHOWN]
    )
    for measure in shown:
        measure.overdue_days = treatment_rules.days_overdue(measure.status, measure.due_date, today)
    return {
        "total": len(statuses),
        "by_status": metrics.status_distribution(statuses),
        "overdue_count": overdue_count,
        "overdue": shown,
    }
