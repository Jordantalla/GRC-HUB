"""Modèle de document et moteurs de rendu, indépendamment des données métier."""

import datetime

import pytest

from apps.exports.document import Column, Document, Heading, Paragraph, Table, clean
from apps.exports.pdf import pdf_text, render_pdf
from apps.exports.word import render_word

from .conftest import pdf_text as extract_pdf
from .conftest import word_text


def sample(rows=1):
    return Document(
        title="Titre — « essai »",
        organization="Organisation A",
        generated_by="Camille",
        generated_at=datetime.datetime(2026, 12, 4, 10, 30),
        filename="essai",
        landscape=True,
        meta=[("Clé", "Valeur")],
        blocks=[
            Heading("Section"),
            Paragraph("Texte ≥ seuil → œuvre", note=True),
            Table(
                columns=(Column("A", 1), Column("B", 2)),
                rows=tuple((f"a{i}", "ligne\nsuivante") for i in range(rows)),
                caption="Légende",
            ),
        ],
    )


def test_clean_retire_les_caracteres_de_controle():
    assert clean(" a\x00b\x0bc\td\ne ") == "abc\td\ne"
    assert clean(None) == ""


def test_une_ligne_incomplete_est_refusee():
    with pytest.raises(ValueError):
        Table(columns=(Column("A", 1), Column("B", 1)), rows=(("seul",),))


def test_texte_pdf_jamais_en_echec():
    assert pdf_text("≥ → é — € œ") == ">= -> é — € œ"
    assert pdf_text("日本") == "??"  # hors codage : remplacé, pas d'exception


def test_pied_de_page():
    assert sample().footer == "Organisation A — généré le 04/12/2026 à 10:30 par Camille"


def test_rendu_pdf():
    content = render_pdf(sample())
    assert content.startswith(b"%PDF-")
    text = extract_pdf(content)
    assert "Section" in text and "Texte >= seuil -> œuvre" in text
    assert "Page 1 / 1" in text


def test_rendu_pdf_sur_plusieurs_pages():
    text = extract_pdf(render_pdf(sample(rows=150)))
    assert "Page 2 /" in text
    assert text.count("Titre") >= 2  # en-tête rappelé à partir de la page 2


def test_rendu_word():
    content = render_word(sample())
    assert content.startswith(b"PK")  # un .docx est une archive ZIP
    text = word_text(content)
    assert "Titre — « essai »" in text and "Texte ≥ seuil → œuvre" in text
    assert "ligne\nsuivante" in text and "généré le 04/12/2026" in text
