"""
Assistant méthodologique : ce qu'est un constat (EF-101 CA1).

Un constat a un niveau, un code stable, un message court, une explication (le
« Pourquoi ? ») et, s'il porte sur un élément précis, de quoi construire le lien de
correction (kind, item_id, parent_id). Les règles produisent des constats ; elles ne
savent rien des pages ni des droits (voir links.py).
"""

from dataclasses import dataclass
from enum import IntEnum

from django.utils.translation import gettext_lazy


class Level(IntEnum):
    """Niveau d'un constat ; l'ordre sert au tri (le plus grave d'abord)."""

    FIX = 1
    REVIEW = 2
    TIP = 3

    @property
    def label(self) -> str:
        return str(LEVEL_LABELS[self])

    @property
    def css(self) -> str:
        return LEVEL_CSS[self]


LEVEL_LABELS = {
    Level.FIX: gettext_lazy("À corriger"),
    Level.REVIEW: gettext_lazy("À vérifier"),
    Level.TIP: gettext_lazy("Conseil"),
}
LEVEL_CSS = {Level.FIX: "fix", Level.REVIEW: "review", Level.TIP: "tip"}


@dataclass(frozen=True)
class Finding:
    """
    Un constat de l'assistant.
    kind : type de l'élément à corriger (slug d'EBIOS RM, « risque », « mesure »...) ;
    item_id : son identifiant ; parent_id : l'objet qui le contient, quand l'adresse de
    la page de modification en a besoin (évaluation d'une exigence). Vides quand le
    constat porte sur un ensemble (atelier, registre).
    """

    level: Level
    code: str
    message: str
    explanation: str
    kind: str = ""
    item_id: object = None
    item_label: str = ""
    parent_id: object = None


# Seuils communs (choix de conception, documentés dans ARCHITECTURE.md, étapes 19a et 19b).
SHORT_TEXT = 40  # caractères : en dessous, une justification ou une description est trop brève
