"""
Taux de conformité (EF-41 CA2, RM-7) : FONCTIONS PURES.

taux = (conformes + 0,5 × partiellement conformes) / exigences applicables

- « Non applicable » est EXCLU du calcul (RM-7).
- « Non évaluée » compte pour 0 (choix prudent) : une évaluation incomplète ne peut pas
  afficher un taux flatteur. Le nombre d'exigences évaluées est affiché à côté.
- Calcul exact en fractions (pas d'arrondi avant l'affichage).
"""

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from fractions import Fraction

from apps.i18n import percent_text

from .models import ComplianceStatus

WEIGHTS = {
    ComplianceStatus.COMPLIANT: Fraction(1),
    ComplianceStatus.PARTIAL: Fraction(1, 2),
    ComplianceStatus.NON_COMPLIANT: Fraction(0),
    ComplianceStatus.NOT_ASSESSED: Fraction(0),
}


@dataclass(frozen=True)
class Summary:
    total: int
    applicable: int
    assessed: int  # statut renseigné, « non applicable » compris
    rate: Fraction | None  # None si aucune exigence applicable
    counts: dict


def summarize(statuses) -> Summary:
    statuses = list(statuses)
    counts = dict.fromkeys(ComplianceStatus.values, 0)
    for status in statuses:
        if status not in counts:
            raise ValueError(f"Statut de conformité inconnu : {status!r}")
        counts[status] += 1
    applicable = [s for s in statuses if s != ComplianceStatus.NOT_APPLICABLE]
    rate = None
    if applicable:
        rate = sum((WEIGHTS[s] for s in applicable), Fraction(0)) / len(applicable)
    return Summary(
        total=len(statuses),
        applicable=len(applicable),
        assessed=len(statuses) - counts[ComplianceStatus.NOT_ASSESSED],
        rate=rate,
        counts=counts,
    )


def format_rate(rate: Fraction | None) -> str:
    """« 62,5 % » (fr), « 62.5% » (en), une décimale ; « — » sans exigence applicable."""
    if rate is None:
        return "—"
    percent = rate * 100
    # Arrondi exact « au plus proche » (pas d'erreur de virgule flottante).
    value = (Decimal(percent.numerator) / Decimal(percent.denominator)).quantize(
        Decimal("0.1"), rounding=ROUND_HALF_UP
    )
    if value == value.to_integral_value():
        value = value.quantize(Decimal(1))
    return percent_text(value)
