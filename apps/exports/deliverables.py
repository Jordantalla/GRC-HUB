"""
Livrables : transforment les données d'une organisation en Document neutre.

Les données arrivent DÉJÀ cloisonnées (objets obtenus par les sélecteurs filtrés par
organisation, dans les vues) ; ce module ne fait aucune requête de recherche par
identifiant, ce qui écarte tout risque d'accès à une autre organisation (IDOR).
"""

import datetime
from collections import Counter

from django.utils import timezone
from django.utils.text import slugify

from apps.audits.models import NC_TYPES, CampaignStatus, FindingType
from apps.compliance import soa
from apps.risk_core.models import RiskStudy, StudyStatus
from apps.risk_core.scales import RISK_LEVEL_RANK, RiskLevel
from apps.treatment.models import OPEN_STATUSES, MeasureStatus
from apps.treatment.rules import days_overdue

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


# --------------------------------------------------------------------------- #
# Rapport d'une campagne d'audit (EF-81)                                      #
# --------------------------------------------------------------------------- #


def _person(user) -> str:
    return user.get_full_name() or user.email


def _criterion(finding) -> str:
    """Critère d'audit : exigence de l'évaluation auditée (intitulé reformulé) ou texte libre."""
    if finding.requirement_id:
        requirement = finding.requirement.requirement
        return f"{requirement.ref} {clean(requirement.title)}"
    return clean(finding.criterion) or "—"


def _corrective_actions(finding) -> str:
    lines = []
    for measure in finding.measures.all():
        line = f"{measure.reference} {clean(measure.title)} ({measure.get_status_display()})"
        if measure.is_archived:
            line += " — archivée"
        lines.append(line)
    return "\n".join(lines) or "Aucune"


def audit_report(
    *,
    campaign,
    findings,
    evidence,
    evidence_total: int,
    generated_by: str,
    generated_at: datetime.datetime,
) -> Document:
    """
    Rapport de campagne, dans l'ordre de l'ISO 19011 (objectifs, périmètre, critères,
    constats, conclusion). `findings` : constats NON archivés, mesures préchargées.
    `evidence` : liste des preuves, ou None si l'exportateur n'a pas le droit de les
    télécharger (il ne voit alors que leur nombre, comme sur la page).
    """
    findings = list(findings)
    status = campaign.get_status_display()
    if campaign.status == CampaignStatus.CLOSED:
        status += f" le {_date(campaign.closed_at)} par {_person(campaign.closed_by)}"
    if campaign.is_archived:
        status += " (campagne archivée)"
    assessment = campaign.assessment
    document = Document(
        title="Rapport d'audit",
        subtitle=clean(campaign.name),
        organization=clean(campaign.organization.name),
        generated_by=generated_by,
        generated_at=generated_at,
        filename=_filename("rapport-d-audit", campaign.name),
        landscape=True,
        meta=[
            ("Organisation", clean(campaign.organization.name)),
            ("Campagne", clean(campaign.name)),
            ("Type", campaign.get_audit_type_display()),
            ("Statut", status),
            (
                "Dates prévues",
                f"du {campaign.planned_start:%d/%m/%Y} au {campaign.planned_end:%d/%m/%Y}",
            ),
            ("Auditeur responsable", _person(campaign.lead_auditor.user)),
            (
                "Évaluation auditée",
                f"{clean(assessment.name)} ({clean(assessment.framework.name)})"
                if assessment
                else "Aucune",
            ),
        ],
    )
    if campaign.status != CampaignStatus.CLOSED:
        document.blocks.append(
            Paragraph(
                "Document de travail : la campagne n'est pas clôturée, ses constats peuvent "
                "encore évoluer.",
                note=True,
            )
        )
    document.blocks += [Heading("Périmètre"), Paragraph(clean(campaign.scope))]
    if campaign.objectives:
        document.blocks += [Heading("Objectifs"), Paragraph(clean(campaign.objectives))]

    counts = Counter(f.finding_type for f in findings)
    document.blocks += [
        Heading("Synthèse"),
        Paragraph(
            f"{len(findings)} constat(s) — "
            + " ; ".join(f"{label} : {counts[value]}" for value, label in FindingType.choices)
            + "."
        ),
        Heading("Conclusion"),
        Paragraph(clean(campaign.conclusion))
        if campaign.conclusion
        else Paragraph("Conclusion rédigée à la clôture de la campagne.", note=True),
        Heading("Constats"),
    ]
    if not findings:
        document.blocks.append(Paragraph("Aucun constat enregistré.", note=True))
    else:
        document.blocks.append(
            Table(
                columns=(
                    Column("Réf.", 0.6),
                    Column("Type", 1.6),
                    Column("Constat", 2.4),
                    Column("Critère d'audit", 2.4),
                    Column("Description", 4),
                ),
                rows=tuple(
                    (
                        f.reference,
                        f.get_finding_type_display(),
                        clean(f.title),
                        _criterion(f),
                        clean(f.description) or "—",
                    )
                    for f in findings
                ),
            )
        )

    nonconformities = [f for f in findings if f.finding_type in NC_TYPES]
    if nonconformities:
        rows = []
        for f in nonconformities:
            verification = clean(f.nc_closure_comment) or "—"
            if f.nc_closed_at:
                verification += f"\nClose le {_date(f.nc_closed_at)} par {_person(f.nc_closed_by)}"
            rows.append(
                (
                    f.reference,
                    f.get_nc_status_display(),
                    clean(f.root_cause) or "À analyser",
                    _corrective_actions(f),
                    verification,
                )
            )
        document.blocks += [
            Heading("Suivi des non-conformités"),
            Table(
                columns=(
                    Column("Réf.", 0.6),
                    Column("Suivi", 1.6),
                    Column("Cause", 2.6),
                    Column("Actions correctives", 3),
                    Column("Vérification de l'efficacité", 3),
                ),
                rows=tuple(rows),
                caption="Actions correctives = mesures du plan de traitement (statut actuel).",
            ),
        ]

    document.blocks.append(Heading("Preuves"))
    if evidence is None:
        document.blocks.append(
            Paragraph(
                f"{evidence_total} preuve(s) jointe(s). Leur liste est réservée aux rôles "
                "habilités à les télécharger.",
                note=True,
            )
        )
    elif not evidence:
        document.blocks.append(Paragraph("Aucune preuve jointe.", note=True))
    else:
        document.blocks.append(
            Table(
                columns=(
                    Column("Preuve", 2.6),
                    Column("Constat", 0.8),
                    Column("Fichier", 2.2),
                    Column("Ajoutée le", 1.4),
                    Column("Empreinte SHA-256", 4),
                ),
                rows=tuple(
                    (
                        clean(e.title),
                        e.finding.reference if e.finding_id else "Campagne",
                        f"{clean(e.original_name)} ({e.get_kind_display()})",
                        timezone.localtime(e.created_at).strftime("%d/%m/%Y"),
                        # Coupée en deux : une chaîne de 64 caractères sans espace
                        # déborderait de la cellule.
                        f"{e.sha256[:32]}\n{e.sha256[32:]}",
                    )
                    for e in evidence
                ),
                caption="L'empreinte permet de vérifier que le fichier conservé n'a pas changé.",
            )
        )
    return document


# --------------------------------------------------------------------------- #
# Plan de traitement des risques (EF-82)                                      #
# --------------------------------------------------------------------------- #


def _euros(value) -> str:
    return f"{value:,.2f} €".replace(",", " ").replace(".", ",")


def treatment_plan(
    *, organization, measures, today: datetime.date, generated_by: str, generated_at
) -> Document:
    """Mesures NON archivées de l'organisation, risques couverts préchargés."""
    measures = list(measures)
    overdue = sum(1 for m in measures if days_overdue(m.status, m.due_date, today))
    costs = [m.estimated_cost for m in measures if m.estimated_cost is not None]
    document = Document(
        title="Plan de traitement des risques",
        subtitle=f"Mesures de sécurité au {today:%d/%m/%Y}",
        organization=clean(organization.name),
        generated_by=generated_by,
        generated_at=generated_at,
        filename=_filename("plan-de-traitement", organization.name, f"{today:%Y-%m-%d}"),
        landscape=True,
        meta=[
            ("Organisation", clean(organization.name)),
            ("Situation au", f"{today:%d/%m/%Y}"),
            (
                "Mesures",
                f"{len(measures)} dont "
                f"{sum(1 for m in measures if m.status in OPEN_STATUSES)} ouverte(s) "
                f"et {overdue} en retard",
            ),
            (
                "Coût estimé",
                f"{_euros(sum(costs))} ({len(costs)} mesure(s) chiffrée(s))"
                if costs
                else "Non chiffré",
            ),
        ],
    )
    status_counts = Counter(m.status for m in measures)
    document.blocks += [
        Heading("Synthèse"),
        Paragraph(
            " ; ".join(
                f"{label} : {status_counts[value]}" for value, label in MeasureStatus.choices
            )
            + "."
        ),
        Heading("Mesures"),
    ]
    if not measures:
        document.blocks.append(
            Paragraph("Le plan de traitement ne contient aucune mesure.", note=True)
        )
        return document

    rows = []
    for m in measures:
        due = f"{m.due_date:%d/%m/%Y}"
        late = days_overdue(m.status, m.due_date, today)
        if late:
            due += f"\nEn retard de {late} j"
        owner = _person(m.owner.user)
        if not m.owner.is_active:
            owner += " (inactif)"
        risks = "\n".join(
            f"{r.reference} — {clean(str(r.study))}"
            + (" — retiré du registre" if r.is_archived else "")
            for r in m.risks.all()
        )
        status = m.get_status_display()
        if m.status == MeasureStatus.ABANDONED and m.progress_note:
            status += f"\n{clean(m.progress_note)}"
        rows.append(
            (
                m.reference,
                f"{clean(m.title)}\n{m.get_measure_type_display()}",
                owner,
                due,
                status,
                f"{m.progress} %",
                _euros(m.estimated_cost) if m.estimated_cost is not None else "—",
                risks or "Aucun",
            )
        )
    document.blocks += [
        Table(
            columns=(
                Column("Réf.", 0.6),
                Column("Mesure", 3),
                Column("Responsable", 1.6),
                Column("Échéance", 1.2),
                Column("Statut", 1.6),
                Column("Avancement", 1),
                Column("Coût estimé", 1.2),
                Column("Risques couverts", 2.4),
            ),
            rows=tuple(rows),
        ),
        Paragraph("Les mesures archivées ne figurent pas dans ce document.", note=True),
    ]
    return document
