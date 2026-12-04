"""Règles pures des indicateurs (EF-91 CA4, CA5 ; RM-15)."""

import datetime
from fractions import Fraction

import pytest

from apps.indicators import rules
from apps.indicators.definitions import BY_CODE, INDICATORS, LOWER_IS_BETTER, PERCENT
from apps.indicators.rules import Trend

OVERDUE = BY_CODE["measures_overdue"]  # nombre, à la baisse
COMPLETION = BY_CODE["plan_completion"]  # pourcentage, à la hausse


def test_dix_indicateurs_aux_codes_uniques():
    assert len(INDICATORS) == 10 == len(BY_CODE)


def test_chaque_fiche_est_complete():
    for indicator in INDICATORS:
        assert indicator.label and indicator.formula and indicator.section
        assert indicator.unit in ("count", PERCENT)
        assert indicator.better in (LOWER_IS_BETTER, "up")


def test_periode_premier_jour_du_mois():
    assert rules.month_of(datetime.date(2027, 2, 28)) == datetime.date(2027, 2, 1)


@pytest.mark.parametrize(
    ("value", "expected"),
    [(None, None), (Fraction(1, 3), 33.3), (Fraction(2, 3), 66.7), (Fraction(1), 100.0)],
)
def test_pourcentage(value, expected):
    assert rules.percent(value) == expected


def test_ratio_sans_denominateur():
    assert rules.ratio(0, 0) is None  # « non disponible », jamais 0 (CA5)
    assert rules.ratio(1, 4) == Fraction(1, 4)


@pytest.mark.parametrize(
    ("indicator", "value", "text"),
    [
        (OVERDUE, None, "Non disponible"),
        (OVERDUE, 3, "3"),
        (COMPLETION, 62.5, "62,5 %"),  # espace insécable avant %
        (COMPLETION, None, "Non disponible"),
    ],
)
def test_affichage(indicator, value, text):
    assert rules.display(indicator, value) == text


@pytest.mark.parametrize(
    ("indicator", "previous", "current", "state", "delta"),
    [
        (OVERDUE, 3, 1, Trend.FAVORABLE, -2),  # moins de retard : favorable
        (OVERDUE, 1, 3, Trend.UNFAVORABLE, 2),
        (OVERDUE, 2, 2, Trend.STABLE, 0),
        (COMPLETION, 40.0, 62.5, Trend.FAVORABLE, 22.5),  # plus de réalisation : favorable
        (COMPLETION, 62.5, 40.0, Trend.UNFAVORABLE, -22.5),
        (COMPLETION, None, 40.0, Trend.UNKNOWN, None),
        (COMPLETION, 40.0, None, Trend.UNKNOWN, None),
    ],
)
def test_evolution_selon_le_sens_souhaite(indicator, previous, current, state, delta):
    evolution = rules.evolution(indicator, previous, current)
    assert (evolution.state, evolution.delta) == (state, delta)
    assert evolution.label == Trend.LABELS[state]


def test_ecart_de_pourcentages_sans_erreur_d_arrondi():
    assert rules.evolution(COMPLETION, 33.3, 33.4).delta == 0.1


@pytest.mark.parametrize(
    ("indicator", "delta", "text"),
    [
        (OVERDUE, -2, "−2"),
        (OVERDUE, 2, "+2"),
        (OVERDUE, 0, "0"),
        (COMPLETION, 22.5, "+22,5 pt"),
        (COMPLETION, None, ""),
    ],
)
def test_ecart_affiche(indicator, delta, text):
    assert rules.format_delta(indicator, delta) == text
