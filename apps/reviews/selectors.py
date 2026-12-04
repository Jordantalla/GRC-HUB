"""Lectures des revues : TOUJOURS filtrées par organisation (anti-IDOR)."""

import datetime
from collections import Counter
from dataclasses import dataclass

from django.db.models import OuterRef, Prefetch, Q, QuerySet, Subquery
from django.utils import timezone

from apps.organizations.models import Organization
from apps.risk_core.models import Risk, RiskStudy, StudyStatus
from apps.risk_core.scales import RiskLevel, is_acceptable
from apps.treatment import rules as treatment_rules
from apps.treatment.models import RiskAcceptance

from . import rules
from .models import StudyReview

REVIEW_ACCEPTANCE_STATES = (
    treatment_rules.AcceptanceState.CHANGED,
    treatment_rules.AcceptanceState.REVIEW_DUE,
)


def reference_filter() -> Q:
    """RM-13 : validée, non archivée, sans version suivante validée."""
    return Q(status=StudyStatus.VALIDATED, is_archived=False) & ~Q(
        next_version__status=StudyStatus.VALIDATED
    )


def is_reference(study: RiskStudy) -> bool:
    return RiskStudy.objects.filter(reference_filter(), pk=study.pk).exists()


def reviews_of(study: RiskStudy) -> QuerySet:
    return StudyReview.objects.filter(
        organization_id=study.organization_id, study=study
    ).select_related("recorded_by")


@dataclass(frozen=True)
class Schedule:
    study: RiskStudy
    last_review: datetime.date | None
    due: datetime.date
    state: str

    @property
    def state_label(self) -> str:
        return rules.ReviewState.LABELS[self.state]


def schedule_for(study: RiskStudy, today: datetime.date) -> Schedule:
    last = reviews_of(study).first()
    due = rules.next_due(
        timezone.localtime(study.validated_at).date(), last.next_review_date if last else None
    )
    return Schedule(study, last.review_date if last else None, due, rules.review_state(due, today))


def schedule(organization: Organization, today: datetime.date) -> list[Schedule]:
    """Échéancier des études de référence (CA9), le plus urgent d'abord : 1 requête."""
    latest = StudyReview.objects.filter(study=OuterRef("pk")).order_by(
        "-review_date", "-recorded_at"
    )
    studies = (
        RiskStudy.objects.filter(reference_filter(), organization=organization)
        .annotate(
            last_review_date=Subquery(latest.values("review_date")[:1]),
            last_next_review=Subquery(latest.values("next_review_date")[:1]),
        )
        .order_by("name")
    )
    rows = []
    for study in studies:
        due = rules.next_due(timezone.localtime(study.validated_at).date(), study.last_next_review)
        rows.append(Schedule(study, study.last_review_date, due, rules.review_state(due, today)))
    return sorted(rows, key=lambda r: (rules.ReviewState.ORDER[r.state], r.due))


def acceptances_to_review(study: RiskStudy, today: datetime.date) -> list[Risk]:
    """Risques de l'étude dont l'acceptation est à réexaminer (CA6) : 2 requêtes."""
    risks = (
        Risk.objects.filter(organization_id=study.organization_id, study=study)
        .prefetch_related(
            Prefetch(
                "acceptances",
                queryset=RiskAcceptance.objects.order_by("-accepted_at"),
                to_attr="history",
            )
        )
        .order_by("number")
    )
    result = []
    for risk in risks:
        latest = risk.history[0] if risk.history else None
        state = treatment_rules.acceptance_state(
            latest, treatment_rules.evaluation_to_accept(risk), today
        )
        if state in REVIEW_ACCEPTANCE_STATES:
            risk.acceptance_state_label = treatment_rules.AcceptanceState.LABELS[state]
            risk.latest_acceptance = latest
            result.append(risk)
    return result


def situation(study: RiskStudy, today: datetime.date) -> dict:
    """Instantané enregistré avec la revue (CA3) ; valeurs simples (JSON)."""
    risks = list(Risk.objects.filter(organization_id=study.organization_id, study=study))
    threshold = study.scales.acceptance_threshold
    levels = Counter(r.level for r in risks if r.level)
    current = [treatment_rules.evaluation_to_accept(r) for r in risks]
    return {
        "risques": len(risks),
        "par_niveau": {
            str(level.label): levels.get(level.value, 0) for level in reversed(RiskLevel)
        },
        "au_dessus_du_seuil": sum(
            1 for e in current if e is not None and not is_acceptable(e.level, threshold)
        ),
        "seuil": str(RiskLevel(threshold).label),
        "acceptations_a_reexaminer": len(acceptances_to_review(study, today)),
    }
