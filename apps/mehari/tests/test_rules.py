"""Règles de cotation MEHARI (fonctions pures, sans base de données)."""

import pytest

from apps.mehari import rules


@pytest.mark.parametrize(
    ("efficacies", "expected"),
    [
        ((), 0),
        ((None, None), 0),
        ((1,), 0),
        ((2, 1), 0),
        ((3,), 1),
        ((4,), 2),
        ((1, 4, 3), 2),  # seule la meilleure mesure compte
    ],
)
def test_reduction(efficacies, expected):
    assert rules.reduction(efficacies) == expected


@pytest.mark.parametrize(
    ("exposure", "dissuasion", "prevention", "expected"),
    [
        (4, None, None, 4),  # sans mesure : la potentialité est l'exposition naturelle
        (4, 3, None, 3),
        (4, None, 4, 2),
        (2, 4, 4, 1),  # jamais sous 1 : le risque zéro n'existe pas
        (1, None, 4, 1),
    ],
)
def test_potentialite(exposure, dissuasion, prevention, expected):
    assert rules.potentiality(exposure, dissuasion, prevention) == expected


def test_impact_reduit_par_confinement_palliation_recuperation():
    assert rules.impact(4) == 4
    assert rules.impact(4, confinement=3) == 3
    assert rules.impact(4, palliation=2, recovery=4) == 2
    assert rules.impact(3, 4, 4, 4) == 1


@pytest.mark.parametrize("bad", [0, 5, True, "3", 2.0, None])
def test_cotation_invalide(bad):
    with pytest.raises(rules.MehariRuleError):
        rules.potentiality(bad)


@pytest.mark.parametrize("bad", [0, 5, True, "4"])
def test_efficacite_invalide(bad):
    with pytest.raises(rules.MehariRuleError):
        rules.reduction([bad])


class TestCheckScenario:
    base = {"natural_exposure": 3, "intrinsic_impact": 3, "existing_measures": ""}

    def test_sans_mesure(self):
        rules.check_scenario(self.base)

    def test_mesure_insuffisante_sans_description(self):
        """Une mesure qui ne réduit rien n'a pas besoin d'être justifiée."""
        rules.check_scenario({**self.base, "prevention": 2})

    @pytest.mark.parametrize("field", rules.MEASURE_FIELDS)
    def test_mesure_efficace_a_justifier(self, field):
        with pytest.raises(rules.MehariRuleError, match="Décrivez les mesures"):
            rules.check_scenario({**self.base, field: 3, "existing_measures": "   "})
        rules.check_scenario({**self.base, field: 3, "existing_measures": "Pare-feu"})

    def test_cotation_obligatoire(self):
        with pytest.raises(rules.MehariRuleError, match="exposition"):
            rules.check_scenario({"intrinsic_impact": 2})
