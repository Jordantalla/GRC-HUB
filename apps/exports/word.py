"""Rendu Word (.docx) avec python-docx : un document modifiable par l'organisation."""

import io

from django.utils.translation import gettext as _
from docx import Document as DocxDocument
from docx.enum.section import WD_ORIENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Mm, Pt, RGBColor

from .document import Document, Heading, Paragraph, Table

_GREY = RGBColor(0x5A, 0x5A, 0x5A)


def _landscape(section) -> None:
    section.orientation = WD_ORIENT.LANDSCAPE
    section.page_width, section.page_height = Mm(297), Mm(210)


def _repeat_header(row) -> None:
    """Ligne d'en-tête répétée en haut de chaque page (balise w:tblHeader)."""
    properties = row._tr.get_or_add_trPr()
    flag = OxmlElement("w:tblHeader")
    flag.set(qn("w:val"), "true")
    properties.append(flag)


def _table(docx, block: Table, usable_width) -> None:
    table = docx.add_table(rows=1, cols=len(block.columns))
    table.style = "Table Grid"
    total = sum(c.width for c in block.columns)
    widths = [int(usable_width * c.width / total) for c in block.columns]
    header = table.rows[0]
    _repeat_header(header)
    for cell, column, width in zip(header.cells, block.columns, widths, strict=True):
        cell.width = width
        cell.text = ""
        run = cell.paragraphs[0].add_run(column.label)
        run.bold = True
    for values in block.rows:
        cells = table.add_row().cells
        for cell, value, width in zip(cells, values, widths, strict=True):
            cell.width = width
            cell.text = value
    for row in table.rows:
        for cell in row.cells:
            for paragraph in cell.paragraphs:
                for run in paragraph.runs:
                    run.font.size = Pt(8)
    if block.caption:
        caption = docx.add_paragraph()
        run = caption.add_run(block.caption)
        run.italic = True
        run.font.size = Pt(8)


def render_word(document: Document) -> bytes:
    docx = DocxDocument()
    section = docx.sections[0]
    if document.landscape:
        _landscape(section)
    for margin in ("left_margin", "right_margin", "top_margin", "bottom_margin"):
        setattr(section, margin, Mm(15))
    usable_width = section.page_width - section.left_margin - section.right_margin

    properties = docx.core_properties
    properties.title = document.title
    properties.author = document.organization
    properties.comments = _("Document généré par GRC-HUB.")
    properties.language = document.language_tag
    # Langue du style de base : correction orthographique et lecteurs d'écran (WCAG 3.1.1).
    language = OxmlElement("w:lang")
    language.set(qn("w:val"), document.language_tag)
    docx.styles["Normal"].element.get_or_add_rPr().append(language)

    footer = section.footer.paragraphs[0]
    footer.text = document.footer
    for run in footer.runs:
        run.font.size = Pt(8)
        run.font.color.rgb = _GREY

    docx.add_heading(document.title, level=0)
    if document.subtitle:
        docx.add_paragraph(document.subtitle).runs[0].font.color.rgb = _GREY
    if document.meta:
        meta = docx.add_table(rows=0, cols=2)
        meta.style = "Table Grid"
        for label, value in document.meta:
            cells = meta.add_row().cells
            cells[0].width, cells[1].width = usable_width // 4, usable_width * 3 // 4
            cells[0].paragraphs[0].add_run(label).bold = True
            cells[1].text = value
    for block in document.blocks:
        if isinstance(block, Heading):
            docx.add_heading(block.text, level=1)
        elif isinstance(block, Paragraph):
            paragraph = docx.add_paragraph()
            run = paragraph.add_run(block.text)
            run.italic = block.note
        elif isinstance(block, Table):
            _table(docx, block, usable_width)

    buffer = io.BytesIO()
    docx.save(buffer)
    return buffer.getvalue()
