"""
Livrables : transforment les données d'une organisation en Document neutre.

Les données arrivent DÉJÀ cloisonnées (objets obtenus par les sélecteurs filtrés par
organisation, dans les vues) ; ce module ne fait aucune requête de recherche par
identifiant, ce qui écarte tout risque d'accès à une autre organisation (IDOR).
"""

import datetime
from collections import Counter

from django.utils.text import slugify

from apps.compliance import soa
from apps.risk_core.models import RiskStudy, StudyStatus
from apps.risk_core.scales import RISK_LEVEL_RANK, RiskLevel

from .document import Column, Document, Heading, Paragraph, Table, clean


def _filename(*parts) -> str:
    """Nom de fichier sûr (ASCII, sans espace ni séparateur de chemin)."""
    return "-".join(slugify(str(p)) for p in parts if str(p))[:120] or "livrable"


def _date(value: datetime.datetime) -> str:
    return value.strftime("%d/%m/%Y à %H:%M")


# --------------------------------------------------------------------------- #
# Registre des risques d'une étude                                            #
# --------------------------------------------------------------------------- #


def _level(level: str) -> str:
    return RiskLevel(level).label if level else "Non évalué"


def _rating(prefix: str, value, labels) -> str:
    if value is None:
        return "Non évaluée"
    return f"{prefix}{value} — {labels[value - 1]['label']}"


def risk_register(
    *, study: RiskStudy, risks, generated_by: str, generated_at: datetime.datetime
) -> Document:
    scales = study.scales
    gravity_labels, likelihood_labels = scales.gravity_levels, scales.likelihood_levels
    risks = list(risks)

    status = study.get_status_display()
    if study.status == StudyStatus.VALIDATED:
        who = study.validated_by.get_full_name() or study.validated_by.email
        status += f" le {_date(study.validated_at)} par {who}"
    document = Document(
        title="Registre des risques",
        subtitle=f"{clean(study.name)} — version {study.version}",
        organization=clean(study.organization.name),
        generated_by=generated_by,
        generated_at=generated_at,
        filename=_filename("registre-des-risques", study.name, f"v{study.version}"),
        landscape=True,
        meta=[
            ("Organisation", clean(study.organization.name)),
            ("Étude", f"{clean(study.name)} (version {study.version})"),
            ("Méthode", study.get_method_display()),
            ("Statut", status),
            ("Seuil d'acceptation", RiskLevel(scales.acceptance_threshold).label),
            ("Périmètre", clean(study.scope) or "Non renseigné"),
        ],
    )
    if study.status != StudyStatus.VALIDATED:
        document.blocks.append(
            Paragraph(
                "Document de travail : l'étude n'est pas validée, son contenu peut encore évoluer.",
                note=True,
            )
        )

    counts = Counter(r.level for r in risks if r.level)
    summary = " ; ".join(
        f"{RiskLevel(level).label} : {counts[level]}"
        for level in sorted(RISK_LEVEL_RANK, key=RISK_LEVEL_RANK.get, reverse=True)
    )
    unrated = sum(1 for r in risks if not r.level)
    document.blocks += [
        Heading("Synthèse"),
        Paragraph(
            f"{len(risks)} risque(s). Niveau initial — {summary}"
            + (f" ; non évalués : {unrated}" if unrated else "")
            + "."
        ),
        Heading("Risques"),
    ]
    if not risks:
        document.blocks.append(Paragraph("Le registre ne contient aucun risque.", note=True))
        return document

    rows = []
    for risk in risks:
        treatment = risk.get_treatment_strategy_display() or "À décider"
        if risk.treatment_justification:
            treatment += f"\n{clean(risk.treatment_justification)}"
        if risk.residual_gravity is not None:
            residual = (
                f"G{risk.residual_gravity} V{risk.residual_likelihood} — "
                f"{_level(risk.residual_level)}"
            )
            if risk.residual_justification:
                residual += f"\n{clean(risk.residual_justification)}"
        else:
            residual = "Non évalué"
        likelihood = _rating("V", risk.likelihood, likelihood_labels)
        if risk.likelihood_override is not None:
            likelihood += " (valeur retenue)"
        rows.append(
            (
                risk.reference,
                clean(risk.name),
                _rating("G", risk.gravity, gravity_labels),
                likelihood,
                _level(risk.level),
                treatment,
                clean(risk.owner) or "—",
                residual,
            )
        )
    document.blocks.append(
        Table(
            columns=(
                Column("Réf.", 0.6),
                Column("Risque", 3),
                Column("Gravité", 1.4),
                Column("Vraisemblance", 1.6),
                Column("Niveau", 1),
                Column("Traitement", 2.6),
                Column("Propriétaire", 1.4),
                Column("Risque résiduel", 2.4),
            ),
            rows=tuple(rows),
            caption="Niveau = matrice de risque de l'étude (gravité × vraisemblance).",
        )
    )
    return document


# --------------------------------------------------------------------------- #
# Déclaration d'applicabilité validée                                         #
# --------------------------------------------------------------------------- #


def _applicable(value) -> str:
    return {True: "Oui", False: "Non"}.get(value, "À décider")


def soa_version(
    *, assessment, version, generated_by: str, generated_at: datetime.datetime
) -> Document:
    """
    Version VALIDÉE (contenu figé). L'appelant a vérifié l'intégrité : on n'exporte
    jamais un contenu dont l'empreinte ne correspond plus à celle de la validation.
    """
    validator = version.validated_by.get_full_name() or version.validated_by.email
    document = Document(
        title="Déclaration d'applicabilité",
        # La SoA ne porte que sur l'annexe A, même si le référentiel contient les clauses.
        subtitle=f"Mesures de l'annexe A — {clean(assessment.framework.name)} — "
        f"version {version.number}",
        organization=clean(assessment.organization.name),
        generated_by=generated_by,
        generated_at=generated_at,
        filename=_filename("declaration-d-applicabilite", assessment.name, f"v{version.number}"),
        landscape=True,
        meta=[
            ("Organisation", clean(assessment.organization.name)),
            ("Évaluation", clean(assessment.name)),
            ("Référentiel", clean(assessment.framework.name)),
            ("Version", str(version.number)),
            ("Validée", f"le {_date(version.validated_at)} par {validator}"),
            (
                "Mesures",
                f"{version.applicable_count} applicable(s), {version.excluded_count} exclue(s)",
            ),
            ("Empreinte SHA-256", version.digest),
            ("Intégrité", "Contenu vérifié identique à la version validée."),
        ],
    )
    if version.comment:
        document.blocks += [Heading("Commentaire de validation"), Paragraph(clean(version.comment))]

    themes: dict[str, list] = {}
    for row in version.snapshot:
        themes.setdefault(row["theme"], []).append(row)
    columns = (
        Column("Réf.", 0.8),
        Column("Mesure", 3.2),
        Column("Applicable", 1),
        Column("Justification", 3.6),
        Column("Mise en œuvre", 1.6),
        Column("Mesures du plan", 2.4),
    )
    for theme, rows in themes.items():
        document.blocks.append(Heading(clean(theme)))
        document.blocks.append(
            Table(
                columns=columns,
                rows=tuple(
                    (
                        row["ref"],
                        clean(row["title"]),
                        _applicable(row["applicable"]),
                        clean(row["justification"]) or "—",
                        soa.IMPLEMENTATION_LABELS[row["implementation"]],
                        "\n".join(f"{m['ref']} {clean(m['title'])}" for m in row["measures"])
                        or "—",
                    )
                    for row in rows
                ),
            )
        )
    document.blocks.append(
        Paragraph(
            "Intitulés des mesures reformulés ; le texte de la norme ISO/IEC 27001 est à "
            "consulter auprès de l'ISO.",
            note=True,
        )
    )
    return document
