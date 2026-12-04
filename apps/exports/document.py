"""
Modèle de document NEUTRE, commun aux exports PDF et Word.

Les livrables (deliverables.py) décrivent QUOI imprimer : titre, informations,
paragraphes, tableaux. Les moteurs de rendu (pdf.py, word.py) décident COMMENT. Ainsi :
- un livrable s'écrit une fois pour les deux formats (DRY) ;
- un nouveau format (tableur...) n'oblige pas à réécrire les livrables ;
- les livrables se testent sans ouvrir de PDF.
"""

import datetime
import re
from dataclasses import dataclass, field

from django.utils import dateformat, translation
from django.utils.translation import gettext as _

# Caractères interdits dans un document XML (Word) : les caractères de contrôle, sauf
# tabulation et retours à la ligne. Un texte saisi peut en contenir (copier-coller) :
# python-docx refuserait alors tout le document.
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")

LANGUAGE_TAGS = {"fr": "fr-FR", "en": "en-GB"}


def clean(value) -> str:
    """Texte prêt à imprimer : jamais None, sans caractère de contrôle."""
    return _CONTROL.sub("", "" if value is None else str(value)).strip()


@dataclass(frozen=True)
class Heading:
    text: str


@dataclass(frozen=True)
class Paragraph:
    text: str
    note: bool = False  # mise en évidence (avertissement, mention)


@dataclass(frozen=True)
class Column:
    label: str
    width: float  # largeur RELATIVE : les moteurs la convertissent en mm ou en pouces


@dataclass(frozen=True)
class Table:
    columns: tuple[Column, ...]
    rows: tuple[tuple[str, ...], ...]
    caption: str = ""

    def __post_init__(self):
        for row in self.rows:
            if len(row) != len(self.columns):
                raise ValueError("Chaque ligne doit avoir autant de cellules que de colonnes.")


Block = Heading | Paragraph | Table


@dataclass
class Document:
    title: str
    organization: str
    generated_by: str
    generated_at: datetime.datetime
    filename: str  # sans extension, caractères sûrs uniquement
    subtitle: str = ""
    landscape: bool = False
    meta: list[tuple[str, str]] = field(default_factory=list)
    blocks: list[Block] = field(default_factory=list)

    # Langue du document (balise BCP 47, par exemple « fr » ou « en ») : déclarée dans le
    # PDF et le Word pour les lecteurs d'écran et la correction orthographique.
    language: str = field(default_factory=translation.get_language)

    @property
    def language_tag(self) -> str:
        """Langue et variante régionale : « fr-FR », « en-GB » (anglais britannique)."""
        return LANGUAGE_TAGS.get(self.language, self.language or "fr-FR")

    @property
    def footer(self) -> str:
        when = dateformat.format(self.generated_at, _("d/m/Y à H:i"))
        return _("%(organization)s — généré le %(when)s par %(person)s") % {
            "organization": self.organization,
            "when": when,
            "person": self.generated_by,
        }
