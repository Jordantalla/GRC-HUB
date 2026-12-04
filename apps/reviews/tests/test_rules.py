"""Règles pures de la revue périodique (EF-90 CA2, CA5 ; RM-14)."""

import datetime

import pytest

from apps.reviews import rules
from apps.reviews.rules import ReviewRuleError, ReviewState

D = datetime.date
TODAY = D(2027, 6, 15)


@pytest.mark.parametrize(
    ("day", "months", "expected"),
    [
        (D(2027, 1, 15), 12, D(2028, 1, 15)),
        (D(2027, 1, 31), 1, D(2027, 2, 28)),  # fin de mois : dernier jour de février
        (D(2028, 1, 31), 1, D(2028, 2, 29)),  # année bissextile
        (D(2027, 11, 30), 3, D(2028, 2, 29)),
        (D(2027, 12, 1), 36, D(2030, 12, 1)),
    ],
)
def test_add_months(day, months, expected):
    assert rules.add_months(day, months) == expected


def test_echeance_sans_revue_12_mois_apres_validation():
    assert rules.next_due(D(2027, 3, 10), None) == D(2028, 3, 10)


def test_echeance_fixee_par_la_derniere_revue():
    assert rules.next_due(D(2027, 3, 10), D(2027, 9, 1)) == D(2027, 9, 1)


@pytest.mark.parametrize(
    ("due", "state"),
    [
        (TODAY - datetime.timedelta(days=1), ReviewState.OVERDUE),
        (TODAY, ReviewState.DUE_SOON),  # le jour même : pas encore en retard
        (TODAY + datetime.timedelta(days=30), ReviewState.DUE_SOON),
        (TODAY + datetime.timedelta(days=31), ReviewState.UP_TO_DATE),
    ],
)
def test_etat_de_l_echeance(due, state):
    assert rules.review_state(due, TODAY) == state


NEXT = D(2028, 6, 15)
VALIDATED_ON = D(2027, 1, 1)


def check(review_date=TODAY, next_review_date=NEXT, validated_on=VALIDATED_ON):
    rules.check_dates(
        review_date=review_date,
        next_review_date=next_review_date,
        validated_on=validated_on,
        today=TODAY,
    )


def test_dates_valides():
    check()
    check(review_date=D(2027, 1, 1))  # le jour de la validation
    check(next_review_date=D(2030, 6, 15))  # exactement 3 ans


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"review_date": None}, "date de la revue"),
        ({"next_review_date": "2028-01-01"}, "prochaine revue"),
        ({"review_date": TODAY + datetime.timedelta(days=1)}, "futur"),
        ({"review_date": D(2026, 12, 31)}, "précéder la validation"),
        ({"next_review_date": TODAY}, "postérieure"),
        ({"next_review_date": D(2030, 6, 16)}, "3 ans"),
    ],
)
def test_dates_refusees(kwargs, message):
    with pytest.raises(ReviewRuleError, match=message):
        check(**kwargs)


@pytest.mark.parametrize("value", ["", "   ", None, 12])
def test_texte_obligatoire(value):
    with pytest.raises(ReviewRuleError, match="obligatoire"):
        rules.check_text(value, "Participants")


def test_texte_nettoye():
    assert rules.check_text("  RSSI, DSI  ", "Participants") == "RSSI, DSI"
