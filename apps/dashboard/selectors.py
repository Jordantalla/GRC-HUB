"""
Lectures du tableau de bord : TOUJOURS filtrées par organisation (anti-IDOR).
Nombre de requêtes fixe, quel que soit le volume (pas de requête par ligne).
"""

import datetime

from apps.audit_log.models import AuditEvent
from apps.audits.models import AuditCampaign, CampaignStatus
from apps.compliance import rates
from apps.compliance import selectors as compliance_selectors
from apps.compliance.models import SoAVersion
from apps.compliance.soa import has_soa
from apps.indicators.models import IndicatorSnapshot
from apps.organizations.models import Organization
from apps.risk_core import risks as risk_rules
from apps.risk_core.models import Risk, RiskStudy
from apps.risk_core.scales import is_acceptable
from apps.treatment import rules as treatment_rules
from apps.treatment import selectors as treatment_selectors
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


# --------------------------------------------------------------------------- #
# Étape 18b : chiffres clés, « À traiter », échéancier, activité récente       #
# --------------------------------------------------------------------------- #

ACTIVITY_SHOWN = 6
# Connexions et double authentification : utiles au journal, pas au fil d'activité.
ACCOUNT_ACTIONS = ("auth.", "mfa.")


def snapshots(organization: Organization, count: int) -> list:
    """Derniers relevés d'indicateurs, du plus ancien au plus récent."""
    latest = IndicatorSnapshot.objects.filter(organization=organization).order_by("-period")
    return list(latest[:count])[::-1]


def acceptance_situation(organization: Organization, today: datetime.date) -> tuple[list, list]:
    """
    Acceptations des risques actifs (mêmes risques que la page « Acceptation ») :
    - à réexaminer : couples (risque, état) ;
    - en vigueur : couples (risque, date de revue), pour l'échéancier.
    Nombre de requêtes fixe (préchargement).
    """
    to_review, valid = [], []
    for risk in treatment_selectors.acceptance_overview(organization):
        history = list(risk.acceptances.all())  # préchargé, la plus récente d'abord
        latest = history[0] if history else None
        state = treatment_rules.acceptance_state(
            latest, treatment_rules.evaluation_to_accept(risk), today
        )
        if state in (
            treatment_rules.AcceptanceState.CHANGED,
            treatment_rules.AcceptanceState.REVIEW_DUE,
        ):
            to_review.append((risk, state))
        elif state == treatment_rules.AcceptanceState.VALID:
            valid.append((risk, latest.review_date))
    return to_review, valid


def upcoming_measures(organization: Organization, today: datetime.date, days: int, count: int):
    """Mesures ouvertes dont l'échéance tombe dans les `days` prochains jours."""
    return list(
        SecurityMeasure.objects.filter(
            organization=organization,
            is_archived=False,
            status__in=OPEN_STATUSES,
            due_date__gte=today,
            due_date__lte=today + datetime.timedelta(days=days),
        ).order_by("due_date", "number")[:count]
    )


def active_campaigns(organization: Organization) -> list:
    """Campagnes d'audit non archivées et non clôturées (dates prévues)."""
    return list(
        AuditCampaign.objects.filter(organization=organization, is_archived=False)
        .exclude(status=CampaignStatus.CLOSED)
        .only("id", "name", "status", "planned_start", "planned_end")
    )


def recent_activity(organization: Organization) -> list:
    """
    Derniers événements du journal d'audit DE CETTE organisation, sans les événements
    de connexion. Appelé seulement pour les rôles autorisés à consulter le journal.
    """
    events = AuditEvent.objects.filter(organization=organization)
    for prefix in ACCOUNT_ACTIONS:
        events = events.exclude(action__startswith=prefix)
    return list(
        events.select_related("actor")
        .only(
            "sequence",
            "occurred_at",
            "action",
            "target_repr",
            "actor_email",
            "actor__full_name",
            "actor__email",
        )
        .order_by("-sequence")[:ACTIVITY_SHOWN]
    )
