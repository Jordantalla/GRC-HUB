"""Règles des indicateurs (EF-91) : FONCTIONS PURES, sans accès à la base."""

import datetime
from dataclasses import dataclass
from fractions import Fraction

from .definitions import HIGHER_IS_BETTER, PERCENT, Indicator


def month_of(day: datetime.date) -> datetime.date:
    """Période d'un relevé : le premier jour du mois (RM-15 : un relevé par mois)."""
    return day.replace(day=1)


def percent(value: Fraction | None) -> float | None:
    """Fraction exacte → pourcentage à une décimale ; None reste None (CA5)."""
    if value is None:
        return None
    return round(float(value * 100), 1)


def ratio(part: int, total: int) -> Fraction | None:
    return Fraction(part, total) if total else None


def display(indicator: Indicator, value) -> str:
    if value is None:
        return "Non disponible"
    if indicator.unit == PERCENT:
        return f"{value:.1f} %".replace(".", ",")
    return str(value)


class Trend:
    FAVORABLE = "FAVORABLE"
    UNFAVORABLE = "UNFAVORABLE"
    STABLE = "STABLE"
    UNKNOWN = "UNKNOWN"

    LABELS = {
        FAVORABLE: "Évolution favorable",
        UNFAVORABLE: "Évolution défavorable",
        STABLE: "Stable",
        UNKNOWN: "Pas de comparaison",
    }


@dataclass(frozen=True)
class Evolution:
    state: str
    delta: float | int | None

    @property
    def label(self) -> str:
        return Trend.LABELS[self.state]


def evolution(indicator: Indicator, previous, current) -> Evolution:
    """Compare deux valeurs selon le sens souhaité de l'indicateur (CA4)."""
    if previous is None or current is None:
        return Evolution(Trend.UNKNOWN, None)
    delta = round(current - previous, 1) if indicator.unit == PERCENT else current - previous
    if delta == 0:
        return Evolution(Trend.STABLE, delta)
    improved = (delta > 0) == (indicator.better == HIGHER_IS_BETTER)
    return Evolution(Trend.FAVORABLE if improved else Trend.UNFAVORABLE, delta)


def format_delta(indicator: Indicator, delta) -> str:
    if delta is None:
        return ""
    sign = "+" if delta > 0 else ("−" if delta < 0 else "")
    value = abs(delta)
    if indicator.unit == PERCENT:
        return f"{sign}{value:.1f} pt".replace(".", ",")
    return f"{sign}{value}"
