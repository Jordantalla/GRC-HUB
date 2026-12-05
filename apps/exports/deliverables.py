"""
Livrables : transforment les données d'une organisation en Document neutre.

Les données arrivent DÉJÀ cloisonnées (objets obtenus par les sélecteurs filtrés par
organisation, dans les vues) ; ce module ne fait aucune requête de recherche par
identifiant, ce qui écarte tout risque d'accès à une autre organisation (IDOR).

Langue (étape 17d) : le document est rédigé dans la langue ACTIVE, celle de la personne
qui l'exporte. Seuls les textes de l'application sont traduits : les données saisies
(noms, justifications, constats) et les intitulés des référentiels restent tels quels.
"""

import datetime
from collections import Counter

from django.utils import dateformat, timezone
from django.utils.text import slugify
from django.utils.translation import gettext as _
from django.utils.translation import ngettext

from apps.audits.models import NC_TYPES, CampaignStatus, FindingType
from apps.compliance import soa
from apps.i18n import amount_text, percent_text
from apps.risk_core.models import RiskStudy, StudyStatus
from apps.risk_core.scales import RISK_LEVEL_RANK, RiskLevel
from apps.treatment.models import OPEN_STATUSES, MeasureStatus
from apps.treatment.rules import days_overdue

from .document import Column, Document, Heading, Paragraph, Table, clean


def _filename(*parts) -> str:
    """Nom de fichier sûr (ASCII, sans espace ni séparateur de chemin)."""
    return "-".join(slugify(str(p)) for p in parts if str(p))[:120] or _("livrable")


def _date(value: datetime.datetime) -> str:
    """Date et heure dans la langue active : « 04/12/2026 à 10:30 », « 04/12/2026 at 10:30 »."""
    return dateformat.format(value, _("d/m/Y à H:i"))


def _day(value: datetime.date) -> str:
    return f"{value:%d/%m/%Y}"


# --------------------------------------------------------------------------- #
# Registre des risques d'une étude                                            #
# --------------------------------------------------------------------------- #


def _level(level: str) -> str:
    return str(RiskLevel(level).label) if level else _("Non évalué")


def _rating(prefix: str, value, labels) -> str:
    if value is None:
        return _("Non évaluée")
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
        status = _("%(status)s le %(date)s par %(person)s") % {
            "status": status,
            "date": _date(study.validated_at),
            "person": who,
        }
    title = _("Registre des risques")
    document = Document(
        title=title,
        subtitle=_("%(name)s — version %(version)s")
        % {"name": clean(study.name), "version": study.version},
        organization=clean(study.organization.name),
        generated_by=generated_by,
        generated_at=generated_at,
        filename=_filename(_("registre-des-risques"), study.name, f"v{study.version}"),
        landscape=True,
        meta=[
            (_("Organisation"), clean(study.organization.name)),
            (
                _("Étude"),
                _("%(name)s (version %(version)s)")
                % {"name": clean(study.name), "version": study.version},
            ),
            (_("Méthode"), study.get_method_display()),
            (_("Statut"), status),
            (_("Seuil d'acceptation"), str(RiskLevel(scales.acceptance_threshold).label)),
            (_("Périmètre"), clean(study.scope) or _("Non renseigné")),
        ],
    )
    if study.status != StudyStatus.VALIDATED:
        document.blocks.append(
            Paragraph(
                _(
                    "Document de travail : l'étude n'est pas validée, son contenu peut "
                    "encore évoluer."
                ),
                note=True,
            )
        )

    counts = Counter(r.level for r in risks if r.level)
    summary = _(" ; ").join(
        _("%(label)s : %(count)s") % {"label": RiskLevel(level).label, "count": counts[level]}
        for level in sorted(RISK_LEVEL_RANK, key=RISK_LEVEL_RANK.get, reverse=True)
    )
    unrated = sum(1 for r in risks if not r.level)
    text = ngettext(
        "%(count)s risque. Niveau initial — %(summary)s",
        "%(count)s risques. Niveau initial — %(summary)s",
        len(risks),
    ) % {"count": len(risks), "summary": summary}
    if unrated:
        text += _(" ; non évalués : %(count)s") % {"count": unrated}
    document.blocks += [Heading(_("Synthèse")), Paragraph(text + "."), Heading(_("Risques"))]
    if not risks:
        document.blocks.append(Paragraph(_("Le registre ne contient aucun risque."), note=True))
        return document

    rows = []
    for risk in risks:
        treatment = risk.get_treatment_strategy_display() or _("À décider")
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
            residual = _("Non évalué")
        likelihood = _rating("V", risk.likelihood, likelihood_labels)
        if risk.likelihood_override is not None:
            likelihood += " " + _("(valeur retenue)")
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
                Column(_("Réf."), 0.6),
                Column(_("Risque"), 3),
                Column(_("Gravité"), 1.4),
                Column(_("Vraisemblance"), 1.6),
                Column(_("Niveau"), 1),
                Column(_("Traitement"), 2.6),
                Column(_("Propriétaire"), 1.4),
                Column(_("Risque résiduel"), 2.4),
            ),
            rows=tuple(rows),
            caption=_("Niveau = matrice de risque de l'étude (gravité × vraisemblance)."),
        )
    )
    return document


# --------------------------------------------------------------------------- #
# Déclaration d'applicabilité validée                                         #
# --------------------------------------------------------------------------- #


def _applicable(value) -> str:
    return {True: _("Oui"), False: _("Non")}.get(value, _("À décider"))


def soa_version(
    *, assessment, version, generated_by: str, generated_at: datetime.datetime
) -> Document:
    """
    Version VALIDÉE (contenu figé). L'appelant a vérifié l'intégrité : on n'exporte
    jamais un contenu dont l'empreinte ne correspond plus à celle de la validation.
    Le contenu figé enregistre des CODES (applicabilité, mise en œuvre) : leur libellé
    suit la langue du document sans toucher à l'empreinte.
    """
    validator = version.validated_by.get_full_name() or version.validated_by.email
    title = _("Déclaration d'applicabilité")
    document = Document(
        title=title,
        # La SoA ne porte que sur l'annexe A, même si le référentiel contient les clauses.
        subtitle=_("Mesures de l'annexe A — %(framework)s — version %(number)s")
        % {"framework": clean(assessment.framework.name), "number": version.number},
        organization=clean(assessment.organization.name),
        generated_by=generated_by,
        generated_at=generated_at,
        filename=_filename(_("declaration-d-applicabilite"), assessment.name, f"v{version.number}"),
        landscape=True,
        meta=[
            (_("Organisation"), clean(assessment.organization.name)),
            (_("Évaluation"), clean(assessment.name)),
            (_("Référentiel"), clean(assessment.framework.name)),
            (_("Version"), str(version.number)),
            (
                _("Validée"),
                _("le %(date)s par %(person)s")
                % {"date": _date(version.validated_at), "person": validator},
            ),
            (
                _("Mesures"),
                _("applicables : %(applicable)s ; exclues : %(excluded)s")
                % {"applicable": version.applicable_count, "excluded": version.excluded_count},
            ),
            (_("Empreinte SHA-256"), version.digest),
            (_("Intégrité"), _("Contenu vérifié identique à la version validée.")),
        ],
    )
    if version.comment:
        document.blocks += [
            Heading(_("Commentaire de validation")),
            Paragraph(clean(version.comment)),
        ]

    themes: dict[str, list] = {}
    for row in version.snapshot:
        themes.setdefault(row["theme"], []).append(row)
    columns = (
        Column(_("Réf."), 0.8),
        Column(_("Mesure"), 3.2),
        Column(_("Applicable"), 1),
        Column(_("Justification"), 3.6),
        Column(_("Mise en œuvre"), 1.6),
        Column(_("Mesures du plan"), 2.4),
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
                        str(soa.IMPLEMENTATION_LABELS[row["implementation"]]),
                        "\n".join(f"{m['ref']} {clean(m['title'])}" for m in row["measures"])
                        or "—",
                    )
                    for row in rows
                ),
            )
        )
    document.blocks.append(
        Paragraph(
            _(
                "Intitulés des mesures reformulés ; le texte de la norme ISO/IEC 27001 est à "
                "consulter auprès de l'ISO."
            ),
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
            line += " — " + _("archivée")
        lines.append(line)
    return "\n".join(lines) or _("Aucune")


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
        status = _("%(status)s le %(date)s par %(person)s") % {
            "status": status,
            "date": _date(campaign.closed_at),
            "person": _person(campaign.closed_by),
        }
    if campaign.is_archived:
        status += " " + _("(campagne archivée)")
    assessment = campaign.assessment
    title = _("Rapport d'audit")
    document = Document(
        title=title,
        subtitle=clean(campaign.name),
        organization=clean(campaign.organization.name),
        generated_by=generated_by,
        generated_at=generated_at,
        filename=_filename(_("rapport-d-audit"), campaign.name),
        landscape=True,
        meta=[
            (_("Organisation"), clean(campaign.organization.name)),
            (_("Campagne"), clean(campaign.name)),
            (_("Type"), campaign.get_audit_type_display()),
            (_("Statut"), status),
            (
                _("Dates prévues"),
                _("du %(start)s au %(end)s")
                % {"start": _day(campaign.planned_start), "end": _day(campaign.planned_end)},
            ),
            (_("Auditeur responsable"), _person(campaign.lead_auditor.user)),
            (
                _("Évaluation auditée"),
                f"{clean(assessment.name)} ({clean(assessment.framework.name)})"
                if assessment
                else _("Aucune"),
            ),
        ],
    )
    if campaign.status != CampaignStatus.CLOSED:
        document.blocks.append(
            Paragraph(
                _(
                    "Document de travail : la campagne n'est pas clôturée, ses constats "
                    "peuvent encore évoluer."
                ),
                note=True,
            )
        )
    document.blocks += [Heading(_("Périmètre")), Paragraph(clean(campaign.scope))]
    if campaign.objectives:
        document.blocks += [Heading(_("Objectifs")), Paragraph(clean(campaign.objectives))]

    counts = Counter(f.finding_type for f in findings)
    by_type = _(" ; ").join(
        _("%(label)s : %(count)s") % {"label": label, "count": counts[value]}
        for value, label in FindingType.choices
    )
    document.blocks += [
        Heading(_("Synthèse")),
        Paragraph(
            ngettext(
                "%(count)s constat — %(by_type)s.",
                "%(count)s constats — %(by_type)s.",
                len(findings),
            )
            % {"count": len(findings), "by_type": by_type}
        ),
        Heading(_("Conclusion")),
        Paragraph(clean(campaign.conclusion))
        if campaign.conclusion
        else Paragraph(_("Conclusion rédigée à la clôture de la campagne."), note=True),
        Heading(_("Constats")),
    ]
    if not findings:
        document.blocks.append(Paragraph(_("Aucun constat enregistré."), note=True))
    else:
        document.blocks.append(
            Table(
                columns=(
                    Column(_("Réf."), 0.6),
                    Column(_("Type"), 1.6),
                    Column(_("Constat"), 2.4),
                    Column(_("Critère d'audit"), 2.4),
                    Column(_("Description"), 4),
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
                verification += "\n" + _("Close le %(date)s par %(person)s") % {
                    "date": _date(f.nc_closed_at),
                    "person": _person(f.nc_closed_by),
                }
            rows.append(
                (
                    f.reference,
                    f.get_nc_status_display(),
                    clean(f.root_cause) or _("À analyser"),
                    _corrective_actions(f),
                    verification,
                )
            )
        document.blocks += [
            Heading(_("Suivi des non-conformités")),
            Table(
                columns=(
                    Column(_("Réf."), 0.6),
                    Column(_("Suivi"), 1.6),
                    Column(_("Cause"), 2.6),
                    Column(_("Actions correctives"), 3),
                    Column(_("Vérification de l'efficacité"), 3),
                ),
                rows=tuple(rows),
                caption=_("Actions correctives = mesures du plan de traitement (statut actuel)."),
            ),
        ]

    document.blocks.append(Heading(_("Preuves")))
    if evidence is None:
        document.blocks.append(
            Paragraph(
                ngettext(
                    "%(count)s preuve jointe. Leur liste est réservée aux rôles habilités à "
                    "les télécharger.",
                    "%(count)s preuves jointes. Leur liste est réservée aux rôles habilités "
                    "à les télécharger.",
                    evidence_total,
                )
                % {"count": evidence_total},
                note=True,
            )
        )
    elif not evidence:
        document.blocks.append(Paragraph(_("Aucune preuve jointe."), note=True))
    else:
        document.blocks.append(
            Table(
                columns=(
                    Column(_("Preuve"), 2.6),
                    Column(_("Constat"), 0.8),
                    Column(_("Fichier"), 2.2),
                    Column(_("Ajoutée le"), 1.4),
                    Column(_("Empreinte SHA-256"), 4),
                ),
                rows=tuple(
                    (
                        clean(e.title),
                        e.finding.reference if e.finding_id else _("Campagne"),
                        f"{clean(e.original_name)} ({e.get_kind_display()})",
                        _day(timezone.localtime(e.created_at)),
                        # Coupée en deux : une chaîne de 64 caractères sans espace
                        # déborderait de la cellule.
                        f"{e.sha256[:32]}\n{e.sha256[32:]}",
                    )
                    for e in evidence
                ),
                caption=_("L'empreinte permet de vérifier que le fichier conservé n'a pas changé."),
            )
        )
    return document


# --------------------------------------------------------------------------- #
# Plan de traitement des risques (EF-82)                                      #
# --------------------------------------------------------------------------- #


def treatment_plan(
    *, organization, measures, today: datetime.date, generated_by: str, generated_at
) -> Document:
    """Mesures NON archivées de l'organisation, risques couverts préchargés."""
    measures = list(measures)
    overdue = sum(1 for m in measures if days_overdue(m.status, m.due_date, today))
    opened = sum(1 for m in measures if m.status in OPEN_STATUSES)
    costs = [m.estimated_cost for m in measures if m.estimated_cost is not None]
    title = _("Plan de traitement des risques")
    document = Document(
        title=title,
        subtitle=_("Mesures de sécurité au %(date)s") % {"date": _day(today)},
        organization=clean(organization.name),
        generated_by=generated_by,
        generated_at=generated_at,
        filename=_filename(_("plan-de-traitement"), organization.name, f"{today:%Y-%m-%d}"),
        landscape=True,
        meta=[
            (_("Organisation"), clean(organization.name)),
            (_("Situation au"), _day(today)),
            (
                _("Mesures"),
                _("%(total)s au total ; ouvertes : %(open)s ; en retard : %(overdue)s")
                % {"total": len(measures), "open": opened, "overdue": overdue},
            ),
            (
                _("Coût estimé"),
                ngettext(
                    "%(amount)s (%(count)s mesure chiffrée)",
                    "%(amount)s (%(count)s mesures chiffrées)",
                    len(costs),
                )
                % {"amount": amount_text(sum(costs)), "count": len(costs)}
                if costs
                else _("Non chiffré"),
            ),
        ],
    )
    status_counts = Counter(m.status for m in measures)
    document.blocks += [
        Heading(_("Synthèse")),
        Paragraph(
            _(" ; ").join(
                _("%(label)s : %(count)s") % {"label": label, "count": status_counts[value]}
                for value, label in MeasureStatus.choices
            )
            + "."
        ),
        Heading(_("Mesures")),
    ]
    if not measures:
        document.blocks.append(
            Paragraph(_("Le plan de traitement ne contient aucune mesure."), note=True)
        )
        return document

    rows = []
    for m in measures:
        due = _day(m.due_date)
        late = days_overdue(m.status, m.due_date, today)
        if late:
            due += "\n" + _("En retard de %(days)s j") % {"days": late}
        owner = _person(m.owner.user)
        if not m.owner.is_active:
            owner += " " + _("(inactif)")
        risks = "\n".join(
            f"{r.reference} — {clean(str(r.study))}"
            + (" — " + _("retiré du registre") if r.is_archived else "")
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
                percent_text(m.progress),
                amount_text(m.estimated_cost) if m.estimated_cost is not None else "—",
                risks or _("Aucun"),
            )
        )
    document.blocks += [
        Table(
            columns=(
                Column(_("Réf."), 0.6),
                Column(_("Mesure"), 3),
                Column(_("Responsable"), 1.6),
                Column(_("Échéance"), 1.2),
                Column(_("Statut"), 1.6),
                Column(_("Avancement"), 1),
                Column(_("Coût estimé"), 1.2),
                Column(_("Risques couverts"), 2.4),
            ),
            rows=tuple(rows),
        ),
        Paragraph(_("Les mesures archivées ne figurent pas dans ce document."), note=True),
    ]
    return document
