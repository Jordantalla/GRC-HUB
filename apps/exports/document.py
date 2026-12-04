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

# Caractères interdits dans un document XML (Word) : les caractères de contrôle, sauf
# tabulation et retours à la ligne. Un texte saisi peut en contenir (copier-coller) :
# python-docx refuserait alors tout le document.
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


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

    @property
    def footer(self) -> str:
        when = self.generated_at.strftime("%d/%m/%Y à %H:%M")
        return f"{self.organization} — généré le {when} par {self.generated_by}"
