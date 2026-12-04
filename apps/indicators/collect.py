"""
Calcul des indicateurs d'une organisation (EF-91) : lectures TOUJOURS filtrées par
organisation (anti-IDOR), nombre de requêtes fixe quel que soit le volume.
Les règles métier réutilisées (acceptation, retard, taux) sont celles des écrans.
"""

import datetime

from django.db.models import Prefetch

from apps.audits import selectors as audit_selectors
from apps.compliance import selectors as compliance_selectors
from apps.compliance.models import Assessment
from apps.organizations.models import Organization
from apps.reviews import rules as review_rules
from apps.reviews import selectors as review_selectors
from apps.risk_core.models import Risk, RiskStudy
from apps.risk_core.scales import RiskLevel, is_acceptable
from apps.treatment import rules as treatment_rules
from apps.treatment.models import OPEN_STATUSES, MeasureStatus, RiskAcceptance, SecurityMeasure

from .rules import percent, ratio

HIGH_LEVELS = (RiskLevel.HIGH, RiskLevel.CRITICAL)
FRAMEWORKS = {"compliance_iso27001": "ISO27001", "compliance_nis2": "NIS2"}


def _risk_indicators(organization: Organization, today: datetime.date) -> dict:
    studies = RiskStudy.objects.filter(
        review_selectors.reference_filter(), organization=organization
    )
    risks = (
        Risk.objects.filter(organization=organization, study__in=studies)
        .select_related("study__scales")
        .prefetch_related(
            Prefetch(
                "acceptances",
                queryset=RiskAcceptance.objects.order_by("-accepted_at"),
                to_attr="history",
            )
        )
    )
    high = above_unaccepted = to_review = 0
    total = 0
    for risk in risks:
        total += 1
        evaluation = treatment_rules.evaluation_to_accept(risk)
        latest = risk.history[0] if risk.history else None
        state = treatment_rules.acceptance_state(latest, evaluation, today)
        if evaluation and evaluation.level in HIGH_LEVELS:
            high += 1
        threshold = risk.study.scales.acceptance_threshold
        if (
            evaluation
            and not is_acceptable(evaluation.level, threshold)
            and state != treatment_rules.AcceptanceState.VALID
        ):
            above_unaccepted += 1
        if state in (
            treatment_rules.AcceptanceState.CHANGED,
            treatment_rules.AcceptanceState.REVIEW_DUE,
        ):
            to_review += 1
    return {
        "risks_total": total,
        "risks_high": high,
        "risks_above_unaccepted": above_unaccepted,
        "acceptances_to_review": to_review,
    }


def _treatment_indicators(organization: Organization, today: datetime.date) -> dict:
    statuses = list(
        SecurityMeasure.objects.filter(organization=organization, is_archived=False).values_list(
            "status", flat=True
        )
    )
    counted = [s for s in statuses if s != MeasureStatus.ABANDONED]
    done = sum(1 for s in counted if s == MeasureStatus.DONE)
    overdue = SecurityMeasure.objects.filter(
        organization=organization, is_archived=False, status__in=OPEN_STATUSES, due_date__lt=today
    ).count()
    return {
        "plan_completion": percent(ratio(done, len(counted))),
        "measures_overdue": overdue,
    }


def _compliance_indicators(organization: Organization) -> dict:
    latest = {}
    for assessment in (
        Assessment.objects.filter(
            organization=organization,
            is_archived=False,
            framework__code__in=FRAMEWORKS.values(),
        )
        .select_related("framework")
        .order_by("-created_at")
    ):
        latest.setdefault(assessment.framework.code, assessment)
    summaries = compliance_selectors.summaries(list(latest.values()))
    result = {}
    for code, framework in FRAMEWORKS.items():
        assessment = latest.get(framework)
        rate = summaries[assessment.pk].rate if assessment else None
        result[code] = percent(rate)
    return result


def compute(organization: Organization, today: datetime.date) -> dict:
    """Valeurs actuelles des indicateurs : {code: nombre, pourcentage ou None}."""
    reviews = review_selectors.schedule(organization, today)
    return {
        **_risk_indicators(organization, today),
        **_treatment_indicators(organization, today),
        **_compliance_indicators(organization),
        "nonconformities_open": audit_selectors.nonconformity_summary(organization)["total"],
        "reviews_overdue": sum(1 for r in reviews if r.state == review_rules.ReviewState.OVERDUE),
    }
