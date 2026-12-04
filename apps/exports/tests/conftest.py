"""Fixtures des livrables : une étude avec deux risques, une SoA ISO 27001 validée."""

import io
import re
import zlib

import pytest
from docx import Document as DocxDocument

from apps.compliance import services as compliance_services
from apps.compliance.models import ComplianceStatus, Framework, RequirementAssessment
from apps.mehari import services as mehari_services
from apps.organizations.models import Role
from apps.risk_core import services as study_services


@pytest.fixture
def manager(org_a):
    return org_a[1][Role.RISK_MANAGER]


@pytest.fixture
def rssi(org_a):
    return org_a[1][Role.RSSI]


def _scenario(name, **overrides):
    data = {
        "name": name,
        "asset": "Serveur",
        "criterion": "AVAILABILITY",
        "description": "",
        "natural_exposure": 4,
        "intrinsic_impact": 4,
        "dissuasion": None,
        "prevention": None,
        "confinement": None,
        "palliation": None,
        "recovery": None,
        "existing_measures": "",
    }
    data.update(overrides)
    return data


@pytest.fixture
def study(manager):
    """Étude avec deux risques (créés par MEHARI : le moyen le plus court)."""
    study = study_services.create_study(
        actor=manager, name="Étude « SI clinique »", scope="Dossier patient", method="MEHARI"
    )
    first = mehari_services.create_scenario(
        actor=manager, study=study, data=_scenario("Rançongiciel — serveur ≥ 2")
    )
    mehari_services.create_scenario(
        actor=manager,
        study=study,
        data=_scenario("Erreur de saisie", natural_exposure=2, intrinsic_impact=1),
    )
    study_services.update_risk(
        actor=manager,
        study=study,
        risk=first.risk,
        data={
            "owner": "DSI",
            "treatment_strategy": "REDUCE",
            "treatment_justification": "Sauvegardes hors ligne",
            "residual_gravity": 2,
            "residual_likelihood": 2,
            "residual_justification": "Après sauvegardes",
        },
    )
    return study


@pytest.fixture
def assessment(manager):
    iso = Framework.objects.get(code="ISO27001")
    return compliance_services.create_assessment(
        actor=manager, data={"framework": iso, "name": "ISO 2026"}
    )


@pytest.fixture
def soa_version(rssi, assessment):
    RequirementAssessment.objects.filter(
        assessment=assessment, requirement__mandatory=False
    ).update(status=ComplianceStatus.COMPLIANT, justification="Risque R1")
    RequirementAssessment.objects.filter(assessment=assessment, requirement__ref="A.7.1").update(
        status=ComplianceStatus.NOT_APPLICABLE, justification="Hébergement externalisé"
    )
    return compliance_services.validate_soa(
        actor=rssi, assessment=assessment, data={"comment": "Revue de direction"}
    )


def pdf_text(content: bytes) -> str:
    """Texte des flux d'un PDF fpdf2 (compressés en zlib), pour les assertions."""
    chunks = []
    # Pas de « \r? » avant « endstream » : un flux compressé peut se terminer par l'octet
    # \r, qui serait alors retiré (décompression en échec, test instable). decompressobj
    # tolère au contraire un octet de trop en fin de flux.
    for raw in re.findall(rb"stream\r?\n(.*?)\nendstream", content, re.S):
        try:
            data = zlib.decompressobj().decompress(raw)
            chunks.append(data.decode("cp1252", errors="replace"))
        except zlib.error:
            continue
    # fpdf2 écrit parfois une ligne en plusieurs fragments « (a) Tj (b) Tj » : on les recolle.
    text = re.sub(r"(?<!\\)\) Tj \(", "", "\n".join(chunks))
    # Dans une chaîne PDF, les parenthèses du texte sont échappées : « \( » et « \) ».
    return text.replace(r"\(", "(").replace(r"\)", ")").replace("\\\\", "\\")


def word_text(content: bytes) -> str:
    docx = DocxDocument(io.BytesIO(content))
    parts = [p.text for p in docx.paragraphs]
    for table in docx.tables:
        for row in table.rows:
            parts.extend(cell.text for cell in row.cells)
    parts.extend(p.text for p in docx.sections[0].footer.paragraphs)
    return "\n".join(parts)
