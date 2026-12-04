"""
Échelles de cotation et matrice de risque : FONCTIONS PURES.

« Pure » signifie : le résultat ne dépend que des paramètres, sans lecture ni
écriture en base de données. Avantages : faciles à comprendre, rapides et
exhaustivement testables (docs/ARCHITECTURE.md §7, règle RM-1).

Vocabulaire (EBIOS Risk Manager, ISO/IEC 27005) :
- GRAVITÉ (G1 à G4) : importance des conséquences si le risque se réalise ;
- VRAISEMBLANCE (V1 à V4) : probabilité qu'il se réalise ;
- MATRICE DE RISQUE : tableau qui associe à chaque couple (gravité, vraisemblance)
  un NIVEAU DE RISQUE (faible, modéré, élevé, critique) ;
- SEUIL D'ACCEPTATION : niveau maximal qu'un risque peut atteindre pour être
  accepté sans justification renforcée (EF-31 CA3).

Les libellés et descriptions par défaut ci-dessous sont rédigés par l'auteur du
projet (contrainte RM-PI-3) ; chaque étude peut les adapter.
"""

import copy

from django.db import models
from django.utils.translation import gettext_lazy as _

# Nombre de niveaux fixé à 4 en V1 (G1-G4, V1-V4), comme recommandé par EBIOS RM.
# Le rendre variable obligerait à recoter toutes les données existantes à chaque
# changement : complexité non justifiée à ce stade (YAGNI).
LEVEL_COUNT = 4
LABEL_MAX_LENGTH = 60
DESCRIPTION_MAX_LENGTH = 300


class RiskLevel(models.TextChoices):
    """Niveaux de risque, du plus faible au plus fort (l'ordre compte)."""

    LOW = "LOW", _("Faible")
    MODERATE = "MODERATE", _("Modéré")
    HIGH = "HIGH", _("Élevé")
    CRITICAL = "CRITICAL", _("Critique")


# Rang de chaque niveau : LOW=0, MODERATE=1, HIGH=2, CRITICAL=3.
RISK_LEVEL_RANK = {level: rank for rank, level in enumerate(RiskLevel.values)}

_L, _M, _H, _C = RiskLevel.LOW, RiskLevel.MODERATE, RiskLevel.HIGH, RiskLevel.CRITICAL

# matrice[gravité - 1][vraisemblance - 1] -> niveau de risque
DEFAULT_MATRIX = [
    [_L, _L, _L, _M],  # G1
    [_L, _M, _M, _H],  # G2
    [_M, _M, _H, _C],  # G3
    [_M, _H, _C, _C],  # G4
]

DEFAULT_GRAVITY_LEVELS = [
    {"label": "Mineure", "description": "Conséquences limitées, surmontées sans difficulté."},
    {"label": "Significative", "description": "Dégradation notable, surmontée avec des efforts."},
    {
        "label": "Grave",
        "description": "Forte dégradation, surmontée avec de sérieuses difficultés.",
    },
    {"label": "Critique", "description": "Conséquences très lourdes, voire irréversibles."},
]

DEFAULT_LIKELIHOOD_LEVELS = [
    {"label": "Peu vraisemblable", "description": "Le scénario a peu de chances de se produire."},
    {"label": "Vraisemblable", "description": "Le scénario peut se produire."},
    {"label": "Très vraisemblable", "description": "Le scénario se produira probablement."},
    {"label": "Quasi certain", "description": "Le scénario se produira très certainement."},
]

DEFAULT_ACCEPTANCE_THRESHOLD = RiskLevel.MODERATE


class ScaleError(ValueError):
    """Configuration invalide ; le message est destiné à l'utilisateur."""


def default_scales() -> dict:
    """
    Configuration par défaut d'une nouvelle étude.

    deepcopy : chaque étude reçoit SA copie ; modifier l'une ne modifie jamais
    les valeurs par défaut partagées (piège classique des listes en Python).
    """
    return {
        "gravity_levels": copy.deepcopy(DEFAULT_GRAVITY_LEVELS),
        "likelihood_levels": copy.deepcopy(DEFAULT_LIKELIHOOD_LEVELS),
        "matrix": [[str(cell) for cell in row] for row in DEFAULT_MATRIX],
        "acceptance_threshold": str(DEFAULT_ACCEPTANCE_THRESHOLD),
    }


def validate_levels(levels, *, scale_name: str) -> list[dict]:
    """
    Vérifie et normalise une échelle (liste de 4 niveaux {label, description}).
    Renvoie une copie nettoyée (espaces superflus retirés).
    """
    if not isinstance(levels, list) or len(levels) != LEVEL_COUNT:
        raise ScaleError(
            _("L'échelle de %(scale)s doit comporter %(count)s niveaux.")
            % {"scale": scale_name, "count": LEVEL_COUNT}
        )
    cleaned = []
    for number, level in enumerate(levels, start=1):
        if not isinstance(level, dict):
            raise ScaleError(
                _("Échelle de %(scale)s : niveau %(number)s invalide.")
                % {"scale": scale_name, "number": number}
            )
        label = str(level.get("label", "")).strip()
        description = str(level.get("description", "")).strip()
        if not label:
            raise ScaleError(
                _("Échelle de %(scale)s : le niveau %(number)s n'a pas de libellé.")
                % {"scale": scale_name, "number": number}
            )
        if len(label) > LABEL_MAX_LENGTH or len(description) > DESCRIPTION_MAX_LENGTH:
            raise ScaleError(
                _("Échelle de %(scale)s : le niveau %(number)s est trop long.")
                % {"scale": scale_name, "number": number}
            )
        cleaned.append({"label": label, "description": description})
    labels = [level["label"].casefold() for level in cleaned]
    if len(set(labels)) != LEVEL_COUNT:
        raise ScaleError(
            _("Échelle de %(scale)s : deux niveaux portent le même libellé.")
            % {"scale": scale_name}
        )
    return cleaned


def validate_matrix(matrix) -> list[list[str]]:
    """
    Vérifie la matrice de risque :
    1. format : 4 lignes de 4 niveaux connus ;
    2. COHÉRENCE (monotonie) : augmenter la gravité ou la vraisemblance ne peut
       jamais DIMINUER le niveau de risque. Sinon, la matrice produirait des
       résultats absurdes (un risque plus grave jugé moins important).
    """
    if not isinstance(matrix, list) or len(matrix) != LEVEL_COUNT:
        raise ScaleError(_("La matrice de risque doit comporter 4 lignes."))
    for row in matrix:
        if not isinstance(row, list) or len(row) != LEVEL_COUNT:
            raise ScaleError(_("Chaque ligne de la matrice de risque doit comporter 4 cases."))
        for cell in row:
            if cell not in RISK_LEVEL_RANK:
                raise ScaleError(_("La matrice contient un niveau de risque inconnu."))

    for g in range(LEVEL_COUNT):
        for v in range(LEVEL_COUNT):
            rank = RISK_LEVEL_RANK[matrix[g][v]]
            if v + 1 < LEVEL_COUNT and RISK_LEVEL_RANK[matrix[g][v + 1]] < rank:
                raise ScaleError(
                    _(
                        "Matrice incohérente : avec la gravité G%(g)s, le risque baisse "
                        "quand la vraisemblance passe de V%(v1)s à V%(v2)s."
                    )
                    % {"g": g + 1, "v1": v + 1, "v2": v + 2}
                )
            if g + 1 < LEVEL_COUNT and RISK_LEVEL_RANK[matrix[g + 1][v]] < rank:
                raise ScaleError(
                    _(
                        "Matrice incohérente : avec la vraisemblance V%(v)s, le risque baisse "
                        "quand la gravité passe de G%(g1)s à G%(g2)s."
                    )
                    % {"v": v + 1, "g1": g + 1, "g2": g + 2}
                )
    return [list(row) for row in matrix]


def validate_threshold(threshold) -> str:
    if threshold not in RISK_LEVEL_RANK:
        raise ScaleError(_("Seuil d'acceptation inconnu."))
    return str(threshold)


def _check_rating(value, name: str) -> None:
    # bool est un sous-type de int en Python : True vaudrait 1 ; on l'exclut.
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= LEVEL_COUNT:
        raise ValueError(
            _("%(name)s doit être un entier entre 1 et %(max)s.")
            % {"name": name, "max": LEVEL_COUNT}
        )


def risk_level(matrix, gravity: int, likelihood: int) -> RiskLevel:
    """Règle RM-1 : niveau de risque = matrice(gravité, vraisemblance)."""
    _check_rating(gravity, _("La gravité"))
    _check_rating(likelihood, _("La vraisemblance"))
    return RiskLevel(matrix[gravity - 1][likelihood - 1])


def is_acceptable(level, threshold) -> bool:
    """Vrai si le niveau de risque ne dépasse pas le seuil d'acceptation."""
    return RISK_LEVEL_RANK[level] <= RISK_LEVEL_RANK[threshold]
