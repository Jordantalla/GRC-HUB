"""
Indicateurs du tableau de bord (EF-50) : FONCTIONS PURES (aucun accès à la base).

Chaque indicateur est renvoyé sous forme de LIGNES de tableau (libellé, valeur, total) :
le gabarit les affiche à la fois en barre (élément <progress>) et en texte, ce qui
fournit l'alternative textuelle exigée (EF-50 CA4, WCAG 1.1.1 et 1.4.1).
"""

from dataclasses import dataclass

from django.utils.translation import gettext_lazy as _

from apps.risk_core.scales import RiskLevel
from apps.treatment.models import MeasureStatus

NOT_EVALUATED = _("Non évalué")


@dataclass(frozen=True)
class LevelRow:
    level: str  # code RiskLevel, ou "" pour « non évalué »
    label: str
    initial: int
    residual: int


def level_distribution(risks) -> tuple[list[LevelRow], int]:
    """
    Répartition des risques par niveau, avant et après traitement (EF-50 CA1).

    Niveau « après traitement » = niveau résiduel s'il est évalué, sinon niveau initial
    (tant qu'aucun traitement n'est évalué, c'est le risque initial qui subsiste ; même
    règle que pour l'acceptation, RM-5). Renvoie aussi le nombre de risques non
    réévalués, signalé à l'écran.
    """
    initial = dict.fromkeys(RiskLevel.values, 0)
    residual = dict.fromkeys(RiskLevel.values, 0)
    initial_none = residual_none = not_reassessed = 0
    for risk in risks:
        if risk.level:
            initial[risk.level] += 1
        else:
            initial_none += 1
        effective = risk.residual_level or risk.level
        if not risk.residual_level:
            not_reassessed += 1
        if effective:
            residual[effective] += 1
        else:
            residual_none += 1
    rows = [
        LevelRow(level, RiskLevel(level).label, initial[level], residual[level])
        for level in reversed(RiskLevel.values)  # du plus grave au plus faible
    ]
    if initial_none or residual_none:
        rows.append(LevelRow("", NOT_EVALUATED, initial_none, residual_none))
    return rows, not_reassessed


@dataclass(frozen=True)
class StatusRow:
    status: str
    label: str
    count: int
    percent: int  # part de l'ensemble des mesures, arrondie


def status_distribution(statuses) -> list[StatusRow]:
    """Mesures du plan par statut (EF-50 CA3), dans l'ordre du cycle de vie."""
    counts = dict.fromkeys(MeasureStatus.values, 0)
    for status in statuses:
        if status not in counts:
            raise ValueError(f"Statut de mesure inconnu : {status!r}")
        counts[status] += 1
    total = sum(counts.values())
    return [
        StatusRow(value, label, counts[value], percent(counts[value], total))
        for value, label in MeasureStatus.choices
    ]


def percent(part: int, total: int) -> int:
    """Pourcentage entier arrondi au plus proche, 0 si le total est nul."""
    if total <= 0:
        return 0
    return (200 * part + total) // (2 * total)
