"""Tests des règles pures du registre des risques (RM-1, RM-4, EF-31 CA1)."""

import pytest

from apps.risk_core import risks as rules
from apps.risk_core.scales import DEFAULT_MATRIX, RiskLevel


class TestVraisemblance:
    def test_plus_forte_vraisemblance_des_scenarios_operationnels(self):
        assert rules.computed_likelihood([2, 3, 1]) == 3

    def test_sans_scenario_operationnel(self):
        assert rules.computed_likelihood([]) is None

    @pytest.mark.parametrize("bad", [0, 5, True, None, "2"])
    def test_cotation_invalide(self, bad):
        with pytest.raises(rules.RiskRuleError):
            rules.computed_likelihood([2, bad])

    def test_valeur_retenue_prioritaire(self):
        assert rules.effective_likelihood(3, 1) == 1
        assert rules.effective_likelihood(3, None) == 3
        assert rules.effective_likelihood(None, None) is None

    def test_valeur_retenue_justifiee(self):
        rules.check_override(None, "")
        rules.check_override(2, "Correctifs déployés")
        with pytest.raises(rules.RiskRuleError, match="Justifiez"):
            rules.check_override(2, "   ")
        with pytest.raises(rules.RiskRuleError):
            rules.check_override(7, "x")


class TestNiveau:
    def test_rm1_lecture_de_la_matrice(self):
        assert rules.level_or_none(DEFAULT_MATRIX, 4, 3) == RiskLevel.CRITICAL
        assert rules.level_or_none(DEFAULT_MATRIX, 1, 1) == RiskLevel.LOW

    def test_non_evalue_sans_vraisemblance(self):
        assert rules.level_or_none(DEFAULT_MATRIX, 4, None) is None


class TestResiduel:
    BASE = {"gravity": 4, "likelihood": 3}

    def test_aucune_evaluation_residuelle(self):
        rules.check_residual(
            **self.BASE, residual_gravity=None, residual_likelihood=None, justification=""
        )

    def test_evaluation_valide(self):
        rules.check_residual(
            **self.BASE, residual_gravity=4, residual_likelihood=1, justification="MFA"
        )
        # Égal à l'initial : autorisé (traitement sans effet sur la cotation).
        rules.check_residual(
            **self.BASE, residual_gravity=4, residual_likelihood=3, justification="x"
        )

    @pytest.mark.parametrize(("g", "v"), [(4, None), (None, 2)])
    def test_incomplete(self, g, v):
        with pytest.raises(rules.RiskRuleError, match="incomplète"):
            rules.check_residual(
                **self.BASE, residual_gravity=g, residual_likelihood=v, justification="x"
            )

    @pytest.mark.parametrize(("g", "v"), [(4, 4), (5, 1), (3, 4)])
    def test_jamais_pire_que_l_initial(self, g, v):
        with pytest.raises(rules.RiskRuleError):
            rules.check_residual(
                **self.BASE, residual_gravity=g, residual_likelihood=v, justification="x"
            )

    def test_justification_obligatoire(self):
        with pytest.raises(rules.RiskRuleError, match="Justifiez"):
            rules.check_residual(
                **self.BASE, residual_gravity=2, residual_likelihood=1, justification=" "
            )

    def test_vraisemblance_initiale_requise(self):
        with pytest.raises(rules.RiskRuleError, match="vraisemblance initiale"):
            rules.check_residual(
                gravity=4, likelihood=None, residual_gravity=2, residual_likelihood=1,
                justification="x",
            )  # fmt: skip


class TestStrategie:
    ALLOWED = ["REDUCE", "TRANSFER", "AVOID", "ACCEPT"]

    def test_acceptation_justifiee(self):
        with pytest.raises(rules.RiskRuleError, match="accepter"):
            rules.check_strategy("ACCEPT", " ", self.ALLOWED)
        rules.check_strategy("ACCEPT", "Coût disproportionné", self.ALLOWED)
        rules.check_strategy("REDUCE", "", self.ALLOWED)
        rules.check_strategy("", "", self.ALLOWED)

    def test_strategie_inconnue(self):
        with pytest.raises(rules.RiskRuleError):
            rules.check_strategy("IGNORE", "x", self.ALLOWED)
