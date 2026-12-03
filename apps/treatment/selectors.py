"""
Lectures du plan de traitement : TOUJOURS filtrées par organisation (anti-IDOR).
"""

import datetime

from django.db.models import Prefetch, Q, QuerySet

from apps.organizations.models import Membership, Organization
from apps.risk_core.models import Risk

from .models import OPEN_STATUSES, SecurityMeasure

PLAN_SORTS = {
    "due_date": ("due_date", "number"),
    "number": ("number",),
    "progress": ("progress", "due_date"),
    "status": ("status", "due_date"),
}


def _overdue_q(today: datetime.date) -> Q:
    return Q(status__in=OPEN_STATUSES, due_date__lt=today)


def _with_relations(queryset: QuerySet) -> QuerySet:
    """Responsable et risques chargés en une requête chacun (pas de requête par ligne)."""
    return queryset.select_related("owner__user").prefetch_related(
        Prefetch(
            "risks",
            # Risques retirés du registre compris (signalés à l'affichage).
            queryset=Risk.all_objects.select_related("study").order_by("study__name", "number"),
        )
    )


def measures_of(
    organization: Organization,
    *,
    today: datetime.date,
    status: str = "",
    owner_id=None,
    measure_type: str = "",
    overdue: bool = False,
    archived: bool = False,
    sort: str = "due_date",
) -> QuerySet:
    measures = SecurityMeasure.objects.filter(organization=organization, is_archived=archived)
    if status:
        measures = measures.filter(status=status)
    if owner_id:
        measures = measures.filter(owner_id=owner_id)
    if measure_type:
        measures = measures.filter(measure_type=measure_type)
    if overdue:
        measures = measures.filter(_overdue_q(today))
    return _with_relations(measures).order_by(*PLAN_SORTS.get(sort, PLAN_SORTS["due_date"]))


def get_measure(organization: Organization, measure_id) -> SecurityMeasure | None:
    return _with_relations(
        SecurityMeasure.objects.filter(organization=organization, id=measure_id)
    ).first()


def assigned_to(membership: Membership) -> QuerySet:
    """« Mes actions » (EF-30 CA3) : mesures non archivées dont le membre est responsable."""
    return _with_relations(
        SecurityMeasure.objects.filter(
            organization_id=membership.organization_id, owner=membership, is_archived=False
        )
    ).order_by("due_date", "number")


def eligible_owners(organization: Organization) -> QuerySet:
    """Membres actifs pouvant être responsables (le lecteur ne met rien à jour)."""
    from apps.organizations.permissions import ROLE_PERMISSIONS, Perm

    roles = [r for r, perms in ROLE_PERMISSIONS.items() if Perm.ACTION_UPDATE_ASSIGNED in perms]
    return (
        Membership.objects.filter(organization=organization, is_active=True, role__in=roles)
        .select_related("user")
        .order_by("user__full_name", "user__email")
    )


def linkable_risks(organization: Organization) -> QuerySet:
    """Risques des études non archivées de l'organisation."""
    return (
        Risk.objects.filter(organization=organization, study__is_archived=False)
        .select_related("study")
        .order_by("study__name", "-study__version", "number")
    )


def plan_summary(organization: Organization, today: datetime.date) -> dict:
    measures = SecurityMeasure.objects.filter(organization=organization, is_archived=False)
    return {
        "total": measures.count(),
        "open": measures.filter(status__in=OPEN_STATUSES).count(),
        "overdue": measures.filter(_overdue_q(today)).count(),
    }


def acceptance_overview(organization: Organization):
    """
    Risques ACTIFS des études non archivées, avec leur historique d'acceptations
    (le plus récent en premier) et les échelles de leur étude : 4 requêtes au total.
    """
    from .models import RiskAcceptance

    return (
        Risk.objects.filter(organization=organization, study__is_archived=False)
        .select_related("study__scales")
        .prefetch_related(
            Prefetch(
                "acceptances",
                queryset=RiskAcceptance.objects.select_related("accepted_by").order_by(
                    "-accepted_at"
                ),
            )
        )
        .order_by("study__name", "-study__version", "number")
    )


def get_risk_for_acceptance(organization: Organization, risk_id) -> Risk | None:
    """Un risque actif d'une étude de l'organisation (404 sinon)."""
    return acceptance_overview(organization).filter(id=risk_id).first()
