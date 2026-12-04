"""
Rendu PDF avec fpdf2 (bibliothèque Python pure : aucune dépendance système).

Polices : les polices PDF standard (Helvetica) suffisent en codage Windows-1252, qui
couvre le français (accents, « », —, ’, œ, €). Les rares caractères hors de ce codage
sont remplacés par un équivalent lisible (≥ devient >=) : aucun fichier de police à
embarquer, aucun caractère qui ferait échouer l'export.
"""

from fpdf import FPDF
from fpdf.fonts import FontFace

from .document import Document, Heading, Paragraph, Table

_ENCODING = "windows-1252"
_TRANSLITERATION = str.maketrans(
    {"≥": ">=", "≤": "<=", "→": "->", "←": "<-", "↔": "<->", "×": "x", "✓": "oui", "✗": "non"}
)
_GREY = (90, 90, 90)
_HEADER_FILL = (230, 236, 244)


def pdf_text(text: str) -> str:
    """Texte représentable dans le codage des polices standard (jamais d'exception)."""
    text = text.translate(_TRANSLITERATION)
    return text.encode(_ENCODING, errors="replace").decode(_ENCODING)


class _Pdf(FPDF):
    def __init__(self, document: Document):
        super().__init__(orientation="L" if document.landscape else "P", unit="mm", format="A4")
        self.document = document
        self.core_fonts_encoding = _ENCODING
        self.set_margins(15, 15, 15)
        self.set_auto_page_break(auto=True, margin=18)
        self.set_title(pdf_text(document.title))
        self.set_author(pdf_text(document.organization))
        self.set_creator("GRC-HUB")
        self.set_lang(document.language_tag)  # lecteurs d'écran (WCAG 3.1.1)

    def header(self):
        if self.page_no() == 1:
            return
        self.set_font("Helvetica", size=8)
        self.set_text_color(*_GREY)
        self.cell(0, 5, pdf_text(self.document.title), new_x="LMARGIN", new_y="NEXT")
        self.ln(2)
        self.set_text_color(0, 0, 0)

    def footer(self):
        self.set_y(-12)
        self.set_font("Helvetica", size=8)
        self.set_text_color(*_GREY)
        self.cell(0, 5, pdf_text(self.document.footer), align="L")
        self.set_x(self.l_margin)
        self.cell(0, 5, f"Page {self.page_no()} / {{nb}}", align="R")
        self.set_text_color(0, 0, 0)


def _title(pdf: _Pdf, document: Document) -> None:
    pdf.set_font("Helvetica", style="B", size=16)
    pdf.multi_cell(0, 8, pdf_text(document.title), new_x="LMARGIN", new_y="NEXT")
    if document.subtitle:
        pdf.set_font("Helvetica", size=11)
        pdf.set_text_color(*_GREY)
        pdf.multi_cell(0, 6, pdf_text(document.subtitle), new_x="LMARGIN", new_y="NEXT")
        pdf.set_text_color(0, 0, 0)
    pdf.ln(3)
    if document.meta:
        pdf.set_font("Helvetica", size=9)
        with pdf.table(
            col_widths=(1, 3),
            first_row_as_headings=False,
            text_align="LEFT",
            line_height=5,
            borders_layout="HORIZONTAL_LINES",
        ) as table:
            for label, value in document.meta:
                row = table.row()
                row.cell(pdf_text(label), style=FontFace(emphasis="BOLD"))
                row.cell(pdf_text(value))
        pdf.ln(4)


def _table(pdf: _Pdf, block: Table) -> None:
    pdf.set_font("Helvetica", size=8)
    headings = FontFace(emphasis="BOLD", fill_color=_HEADER_FILL)
    with pdf.table(
        col_widths=tuple(c.width for c in block.columns),
        headings_style=headings,
        text_align="LEFT",
        line_height=4.5,
        repeat_headings=1,  # en-têtes répétés à chaque page
    ) as table:
        header = table.row()
        for column in block.columns:
            header.cell(pdf_text(column.label))
        for values in block.rows:
            row = table.row()
            for value in values:
                row.cell(pdf_text(value))
    if block.caption:
        pdf.set_font("Helvetica", style="I", size=8)
        pdf.multi_cell(0, 4.5, pdf_text(block.caption), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(3)


def render_pdf(document: Document) -> bytes:
    pdf = _Pdf(document)
    pdf.alias_nb_pages()
    pdf.add_page()
    _title(pdf, document)
    for block in document.blocks:
        if isinstance(block, Heading):
            pdf.ln(2)
            pdf.set_font("Helvetica", style="B", size=12)
            pdf.multi_cell(0, 7, pdf_text(block.text), new_x="LMARGIN", new_y="NEXT")
            pdf.ln(1)
        elif isinstance(block, Paragraph):
            pdf.set_font("Helvetica", style="I" if block.note else "", size=10)
            pdf.multi_cell(0, 5, pdf_text(block.text), new_x="LMARGIN", new_y="NEXT")
            pdf.ln(2)
        elif isinstance(block, Table):
            _table(pdf, block)
    return bytes(pdf.output())
