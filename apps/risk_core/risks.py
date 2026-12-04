"""
Règles du registre des risques : FONCTIONS PURES (aucun accès à la base).

- RM-1 : niveau de risque = matrice(gravité, vraisemblance) de l'étude.
- RM-4 : la vraisemblance d'un risque est celle de son scénario opérationnel le plus
  vraisemblable ; elle peut être remplacée par une valeur choisie, avec justification.
- EF-31 CA1 : l'évaluation résiduelle (après traitement) comporte gravité ET
  vraisemblance, avec justification, sans dépasser l'évaluation initiale.
"""

from django.utils.translation import gettext as _

from .scales import LEVEL_COUNT, RiskLevel, ScaleError, risk_level


class RiskRuleError(ValueError):
    """Donnée de risque incohérente ; le message est destiné à l'utilisateur."""


def _rating(value, name: str, *, optional: bool = False):
    if value is None and optional:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= LEVEL_COUNT:
        raise RiskRuleError(
            _("%(name)s doit être un niveau de 1 à %(max)s.") % {"name": name, "max": LEVEL_COUNT}
        )
    return value


def computed_likelihood(likelihoods) -> int | None:
    """RM-4 : la plus forte vraisemblance des scénarios opérationnels (None s'il n'y en a pas)."""
    values = [_rating(v, _("La vraisemblance")) for v in likelihoods]
    return max(values) if values else None


def effective_likelihood(computed: int | None, override: int | None) -> int | None:
    """La valeur choisie par l'analyste l'emporte sur la valeur calculée."""
    return override if override is not None else computed


def level_or_none(matrix, gravity, likelihood) -> RiskLevel | None:
    """Niveau de risque, ou None tant que la vraisemblance n'est pas connue."""
    if gravity is None or likelihood is None:
        return None
    try:
        return risk_level(matrix, gravity, likelihood)
    except ScaleError as error:
        raise RiskRuleError(str(error)) from error


def check_override(override, justification: str) -> None:
    _rating(override, _("La vraisemblance retenue"), optional=True)
    if override is not None and not justification.strip():
        raise RiskRuleError(
            _("Justifiez pourquoi la vraisemblance retenue diffère de la valeur calculée.")
        )


def check_residual(
    *, gravity, likelihood, residual_gravity, residual_likelihood, justification: str
) -> None:
    """Évaluation résiduelle complète, justifiée, et jamais pire que l'évaluation initiale."""
    _rating(residual_gravity, _("La gravité résiduelle"), optional=True)
    _rating(residual_likelihood, _("La vraisemblance résiduelle"), optional=True)
    if residual_gravity is None and residual_likelihood is None:
        return
    if residual_gravity is None or residual_likelihood is None:
        raise RiskRuleError(
            _("Évaluation résiduelle incomplète : renseignez la gravité ET la vraisemblance.")
        )
    if likelihood is None:
        raise RiskRuleError(
            _(
                "Évaluez d'abord la vraisemblance initiale "
                "(scénario opérationnel ou valeur retenue)."
            )
        )
    if residual_gravity > gravity or residual_likelihood > likelihood:
        raise RiskRuleError(
            _(
                "Le risque résiduel ne peut pas être plus grave ni plus vraisemblable que le "
                "risque initial : le traitement réduit le risque, il ne l'augmente pas."
            )
        )
    if not justification.strip():
        raise RiskRuleError(_("Justifiez l'évaluation résiduelle (mesures prises en compte)."))


def check_strategy(strategy: str, justification: str, allowed) -> None:
    if strategy and strategy not in allowed:
        raise RiskRuleError(_("Stratégie de traitement inconnue."))
    if strategy == "ACCEPT" and not justification.strip():
        raise RiskRuleError(_("Justifiez la décision d'accepter ce risque en l'état."))


def risk_map(
    matrix_rows: list[dict], risks, *, residual: bool, fallback_to_initial: bool = False
) -> list[dict]:
    """
    Matrice de synthèse : chaque case reçoit les références des risques qui s'y trouvent.

    residual=True place les risques selon leur évaluation résiduelle. Avec
    fallback_to_initial=True, un risque non réévalué est placé à son niveau INITIAL
    (c'est le risque qui subsiste tant qu'aucun traitement n'est évalué) et sa référence
    est suivie d'un astérisque.
    """
    positions = {}
    for risk in risks:
        g, v, reference = risk.gravity, risk.likelihood, risk.reference
        if residual:
            if risk.residual_gravity is not None and risk.residual_likelihood is not None:
                g, v = risk.residual_gravity, risk.residual_likelihood
            elif fallback_to_initial:
                reference += "*"
            else:
                continue
        if g is not None and v is not None:
            positions.setdefault((g, v), []).append(reference)
    return [
        {
            **row,
            "cells": [
                {**cell, "risks": positions.get((row["gravity"], cell["likelihood"]), [])}
                for cell in row["cells"]
            ],
        }
        for row in matrix_rows
    ]
