"""
Revue périodique des études (EF-90) : FONCTIONS PURES, sans accès à la base.

ISO/IEC 27001 §8.2 : les risques sont réappréciés « à intervalles planifiés » ;
ISO/IEC 27005 §10 et ISO 31000 §6.6 : surveillance et revue continues.
"""

import calendar
import datetime

from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy

DEFAULT_INTERVAL_MONTHS = 12  # sans revue : 12 mois après la validation (CA5)
MAX_INTERVAL_MONTHS = 36  # prochaine revue au plus 3 ans plus tard (RM-14)
DUE_SOON_DAYS = 30  # « à prévoir » : échéance dans les 30 jours


class ReviewRuleError(ValueError):
    """Donnée de revue incohérente ; le message est destiné à l'utilisateur."""


def add_months(day: datetime.date, months: int) -> datetime.date:
    """Ajoute des mois ; le 31 janvier + 1 mois donne le dernier jour de février."""
    month_index = day.month - 1 + months
    year, month = day.year + month_index // 12, month_index % 12 + 1
    return day.replace(
        year=year, month=month, day=min(day.day, calendar.monthrange(year, month)[1])
    )


def next_due(validated_on: datetime.date, last_planned: datetime.date | None) -> datetime.date:
    """Échéance : celle fixée par la dernière revue, sinon 12 mois après la validation."""
    return last_planned or add_months(validated_on, DEFAULT_INTERVAL_MONTHS)


class ReviewState:
    UP_TO_DATE = "UP_TO_DATE"
    DUE_SOON = "DUE_SOON"
    OVERDUE = "OVERDUE"

    LABELS = {
        UP_TO_DATE: gettext_lazy("À jour"),
        DUE_SOON: gettext_lazy("À prévoir"),
        OVERDUE: gettext_lazy("En retard"),
    }
    ORDER = {OVERDUE: 0, DUE_SOON: 1, UP_TO_DATE: 2}  # le plus urgent d'abord


def review_state(due: datetime.date, today: datetime.date) -> str:
    if due < today:
        return ReviewState.OVERDUE
    if (due - today).days <= DUE_SOON_DAYS:
        return ReviewState.DUE_SOON
    return ReviewState.UP_TO_DATE


def check_dates(
    *,
    review_date,
    next_review_date,
    validated_on: datetime.date,
    today: datetime.date,
) -> None:
    """Revue ni future ni antérieure à la validation ; prochaine revue dans les 3 ans (RM-14)."""
    if not isinstance(review_date, datetime.date):
        raise ReviewRuleError(_("Indiquez la date de la revue."))
    if not isinstance(next_review_date, datetime.date):
        raise ReviewRuleError(_("Indiquez la date de la prochaine revue."))
    if review_date > today:
        raise ReviewRuleError(_("La date de la revue ne peut pas être dans le futur."))
    if review_date < validated_on:
        raise ReviewRuleError(
            _("La revue ne peut pas précéder la validation de l'étude (%(date)s).")
            % {"date": f"{validated_on:%d/%m/%Y}"}
        )
    if next_review_date <= review_date:
        raise ReviewRuleError(_("La prochaine revue doit être postérieure à cette revue."))
    if next_review_date > add_months(review_date, MAX_INTERVAL_MONTHS):
        raise ReviewRuleError(_("La prochaine revue doit avoir lieu au plus 3 ans après celle-ci."))


def check_text(value, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ReviewRuleError(_("%(label)s : champ obligatoire.") % {"label": label})
    return value.strip()
