"""Relevé mensuel des indicateurs (EF-91 CA3, CA6 ; RM-15)."""

import datetime

from django.db import IntegrityError, transaction
from django.utils import timezone
from django.utils.translation import gettext as _

from apps.audit_log.models import AuditAction
from apps.audit_log.services import record_event
from apps.organizations.models import Membership, Organization
from apps.organizations.permissions import Perm, require_permission

from . import collect
from .models import IndicatorSnapshot
from .rules import month_of


class SnapshotError(Exception):
    """Relevé refusé ; le message est destiné à l'utilisateur."""


def _already_recorded(period: datetime.date) -> str:
    return _("Le relevé de %(period)s existe déjà : un seul relevé par mois.") % {
        "period": f"{period:%m/%Y}"
    }


def _record(organization: Organization, today: datetime.date, user) -> IndicatorSnapshot:
    period = month_of(today)
    if IndicatorSnapshot.objects.filter(organization=organization, period=period).exists():
        raise SnapshotError(_already_recorded(period))
    try:
        # Point de sauvegarde : si deux relevés arrivent en même temps, la contrainte
        # d'unicité refuse le second sans annuler la transaction de l'appelant.
        with transaction.atomic():
            snapshot = IndicatorSnapshot.objects.create(
                organization=organization,
                period=period,
                values=collect.compute(organization, today),
                taken_by=user,
            )
    except IntegrityError as error:
        raise SnapshotError(_already_recorded(period)) from error
    record_event(
        action=AuditAction.INDICATORS_RECORDED,
        actor=user,
        organization=organization,
        target=snapshot,
        target_repr=str(snapshot),
        changes={"mois": f"{period:%m/%Y}", "mode": "manuel" if user else "automatique"},
    )
    return snapshot


@transaction.atomic
def record_snapshot(*, actor: Membership) -> IndicatorSnapshot:
    """Relevé du mois en cours, par le RSSI ou le risk manager."""
    require_permission(actor, Perm.INDICATORS_RECORD)
    return _record(actor.organization, timezone.localdate(), actor.user)


def capture_all(today: datetime.date) -> tuple[int, int]:
    """
    Commande planifiable : relevé du mois pour chaque organisation qui n'en a pas.
    Retourne (créés, déjà présents). Une transaction par organisation : un échec isolé
    n'empêche pas les autres relevés.
    """
    created = skipped = 0
    for organization in Organization.objects.order_by("name"):
        try:
            with transaction.atomic():
                _record(organization, today, None)
            created += 1
        except SnapshotError:
            skipped += 1
    return created, skipped
