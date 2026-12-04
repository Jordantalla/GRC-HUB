"""
Règles du plan de traitement : FONCTIONS PURES (aucun accès à la base).

- Statut et avancement restent cohérents : « À faire » = 0 %, « Terminée » = 100 %.
- Abandonner une mesure exige une explication.
- Une mesure ouverte dont l'échéance est passée est EN RETARD (EF-30 CA4).
"""

import datetime
from dataclasses import dataclass
from decimal import Decimal

from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy

from .models import OPEN_STATUSES, MeasureStatus

# Choix de conception (EF-31) : une acceptation se réexamine au plus tard 3 ans après.
MAX_REVIEW_DELAY = datetime.timedelta(days=3 * 365)


class MeasureRuleError(ValueError):
    """Donnée de mesure incohérente ; le message est destiné à l'utilisateur."""


def normalize_progress(status: str, progress) -> int:
    """
    Avancement cohérent avec le statut. « À faire » et « Terminée » imposent leur
    valeur (0 et 100) : l'utilisateur n'a pas à la saisir.
    """
    if status not in MeasureStatus.values:
        raise MeasureRuleError(_("Statut inconnu."))
    if status == MeasureStatus.TODO:
        return 0
    if status == MeasureStatus.DONE:
        return 100
    if isinstance(progress, bool) or not isinstance(progress, int) or not 0 <= progress <= 100:
        raise MeasureRuleError(_("L'avancement doit être un nombre entier de 0 à 100 %."))
    return progress


def check_abandon(status: str, note: str) -> None:
    if status == MeasureStatus.ABANDONED and not note.strip():
        raise MeasureRuleError(_("Expliquez pourquoi la mesure est abandonnée."))


def check_cost(cost) -> None:
    if cost is not None and (not isinstance(cost, (int, Decimal)) or cost < 0):
        raise MeasureRuleError(_("Le coût estimé doit être un montant positif ou nul."))


def days_overdue(status: str, due_date: datetime.date, today: datetime.date) -> int:
    """Nombre de jours de retard (0 si la mesure n'est pas en retard)."""
    if status not in OPEN_STATUSES or due_date >= today:
        return 0
    return (today - due_date).days


# --------------------------------------------------------------------------- #
# Acceptation formelle des risques (EF-31 CA2-CA3, RM-5)                       #
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class Evaluation:
    """Évaluation d'un risque à accepter : résiduelle si elle existe, sinon initiale."""

    residual: bool
    gravity: int
    likelihood: int
    level: str


def evaluation_to_accept(risk) -> Evaluation | None:
    """None tant que le risque n'est pas évalué (vraisemblance inconnue)."""
    if risk.residual_level:
        return Evaluation(
            True, risk.residual_gravity, risk.residual_likelihood, risk.residual_level
        )
    if risk.level:
        return Evaluation(False, risk.gravity, risk.likelihood, risk.level)
    return None


def check_review_date(review_date, today: datetime.date) -> None:
    if not isinstance(review_date, datetime.date):
        raise MeasureRuleError(_("Indiquez une date de revue."))
    if review_date <= today:
        raise MeasureRuleError(_("La date de revue doit être postérieure à aujourd'hui."))
    if review_date > today + MAX_REVIEW_DELAY:
        raise MeasureRuleError(_("La date de revue ne peut pas dépasser 3 ans."))


def check_acceptance_comment(above_threshold: bool, comment: str) -> None:
    """CA3 : accepter un risque AU-DESSUS du seuil exige un commentaire."""
    if above_threshold and not comment.strip():
        raise MeasureRuleError(
            _(
                "Ce risque dépasse le seuil d'acceptation de l'étude : un commentaire est "
                "obligatoire pour l'accepter."
            )
        )


class AcceptanceState:
    NONE = "NONE"
    VALID = "VALID"
    CHANGED = "CHANGED"
    REVIEW_DUE = "REVIEW_DUE"

    LABELS = {
        NONE: gettext_lazy("Non accepté"),
        VALID: gettext_lazy("Accepté"),
        CHANGED: gettext_lazy("À réexaminer : évaluation modifiée"),
        REVIEW_DUE: gettext_lazy("À réexaminer : revue à faire"),
    }


def acceptance_state(latest, current: Evaluation | None, today: datetime.date) -> str:
    """
    État de l'acceptation d'un risque, à partir de la DERNIÈRE acceptation :
    - aucune : non accepté ;
    - évaluation différente de celle acceptée (réévaluation) : à réexaminer ;
    - date de revue atteinte : à réexaminer ;
    - sinon : accepté.
    """
    if latest is None:
        return AcceptanceState.NONE
    accepted = Evaluation(latest.residual, latest.gravity, latest.likelihood, latest.level)
    if current != accepted:
        return AcceptanceState.CHANGED
    if today >= latest.review_date:
        return AcceptanceState.REVIEW_DUE
    return AcceptanceState.VALID
