"""
Règles du plan de traitement : FONCTIONS PURES (aucun accès à la base).

- Statut et avancement restent cohérents : « À faire » = 0 %, « Terminée » = 100 %.
- Abandonner une mesure exige une explication.
- Une mesure ouverte dont l'échéance est passée est EN RETARD (EF-30 CA4).
"""

import datetime
from decimal import Decimal

from .models import OPEN_STATUSES, MeasureStatus


class MeasureRuleError(ValueError):
    """Donnée de mesure incohérente ; le message est destiné à l'utilisateur."""


def normalize_progress(status: str, progress) -> int:
    """
    Avancement cohérent avec le statut. « À faire » et « Terminée » imposent leur
    valeur (0 et 100) : l'utilisateur n'a pas à la saisir.
    """
    if status not in MeasureStatus.values:
        raise MeasureRuleError("Statut inconnu.")
    if status == MeasureStatus.TODO:
        return 0
    if status == MeasureStatus.DONE:
        return 100
    if isinstance(progress, bool) or not isinstance(progress, int) or not 0 <= progress <= 100:
        raise MeasureRuleError("L'avancement doit être un nombre entier de 0 à 100 %.")
    return progress


def check_abandon(status: str, note: str) -> None:
    if status == MeasureStatus.ABANDONED and not note.strip():
        raise MeasureRuleError("Expliquez pourquoi la mesure est abandonnée.")


def check_cost(cost) -> None:
    if cost is not None and (not isinstance(cost, (int, Decimal)) or cost < 0):
        raise MeasureRuleError("Le coût estimé doit être un montant positif ou nul.")


def days_overdue(status: str, due_date: datetime.date, today: datetime.date) -> int:
    """Nombre de jours de retard (0 si la mesure n'est pas en retard)."""
    if status not in OPEN_STATUSES or due_date >= today:
        return 0
    return (today - due_date).days
