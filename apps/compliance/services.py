"""
Services de conformité : toutes les écritures passent par ici (même schéma que
treatment.services : permission, verrou filtré par organisation, liste blanche,
règles, trace d'audit dans la même transaction).
"""

import datetime

from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, connection, transaction
from django.db.models import Max
from django.utils import timezone
from django.utils.translation import gettext as _

from apps.audit_log.models import AuditAction
from apps.audit_log.services import record_event
from apps.i18n import reference_language
from apps.locking import lock_one
from apps.organizations.models import Membership
from apps.organizations.permissions import Perm, require_permission
from apps.treatment import services as treatment_services
from apps.treatment.models import MeasureType, SecurityMeasure

from . import selectors, soa
from .models import (
    Assessment,
    ComplianceStatus,
    Framework,
    Requirement,
    RequirementAssessment,
    SoAVersion,
)

ASSESSMENT_FIELDS = ("framework", "name", "scope")
ASSESSMENT_EDIT_FIELDS = ("name", "scope")  # le référentiel ne change jamais (EF-40 CA2)
ITEM_FIELDS = ("status", "comment", "justification", "measures")
SOA_FIELDS = ("comment",)
# Délai proposé pour une mesure créée depuis une non-conformité (modifiable ensuite).
DEFAULT_MEASURE_DELAY = datetime.timedelta(days=90)
# Une non-conformité (totale ou partielle) peut donner lieu à une mesure (EF-41 CA3).
GAP_STATUSES = (ComplianceStatus.NON_COMPLIANT, ComplianceStatus.PARTIAL)


class ComplianceError(Exception):
    """Règle métier non respectée ; le message est affiché à l'utilisateur."""


def _whitelist(data: dict, allowed) -> dict:
    unexpected = set(data) - set(allowed)
    if unexpected:
        raise PermissionDenied(f"Champs non autorisés : {sorted(unexpected)}")
    return {
        key: (value.strip() if isinstance(value, str) else value) for key, value in data.items()
    }


def _lock_assessment(actor: Membership, assessment: Assessment) -> Assessment:
    locked = lock_one(
        Assessment.objects.filter(pk=assessment.pk, organization_id=actor.organization_id)
    )
    if locked is None:
        raise PermissionDenied
    return locked


def _check_name(actor: Membership, name, exclude_pk=None) -> str:
    if not name:
        raise ComplianceError(_("Donnez un nom à l'évaluation."))
    if len(name) > 200:
        raise ComplianceError(_("Le nom ne doit pas dépasser 200 caractères."))
    duplicates = Assessment.objects.filter(organization_id=actor.organization_id, name=name)
    if duplicates.exclude(pk=exclude_pk).exists():
        raise ComplianceError(_("Une évaluation porte déjà ce nom dans l'organisation."))
    return name


def _audit(action, actor: Membership, assessment: Assessment, changes: dict) -> None:
    record_event(
        action=action,
        actor=actor.user,
        organization=actor.organization,
        target=assessment,
        target_repr=str(assessment),
        changes={"element": "évaluation de conformité", **changes},
    )


def _assessable(framework: Framework):
    return Requirement.objects.filter(framework=framework, assessable=True)


@transaction.atomic
def create_assessment(*, actor: Membership, data: dict) -> Assessment:
    """Crée l'évaluation et une ligne « non évaluée » par exigence du référentiel."""
    require_permission(actor, Perm.COMPLIANCE_EDIT)
    data = _whitelist(data, ASSESSMENT_FIELDS)
    framework = data.get("framework")
    if not isinstance(framework, Framework):
        raise ComplianceError(_("Choisissez un référentiel."))
    name = _check_name(actor, data.get("name"))
    try:
        with transaction.atomic():  # deux créations simultanées du même nom
            assessment = Assessment.objects.create(
                organization_id=actor.organization_id,
                framework=framework,
                name=name,
                scope=data.get("scope") or "",
                created_by=actor.user,
                updated_by=actor.user,
            )
    except IntegrityError as error:
        raise ComplianceError(_("Une évaluation porte déjà ce nom dans l'organisation.")) from error
    RequirementAssessment.objects.bulk_create(
        RequirementAssessment(assessment=assessment, requirement=requirement)
        for requirement in _assessable(framework)
    )
    _audit(
        AuditAction.ASSESSMENT_CREATED,
        actor,
        assessment,
        {"conformite": f"Référentiel : {framework}"},
    )
    return assessment


@transaction.atomic
def update_assessment(*, actor: Membership, assessment: Assessment, data: dict) -> Assessment:
    require_permission(actor, Perm.COMPLIANCE_EDIT)
    assessment = _lock_assessment(actor, assessment)
    if assessment.is_archived:
        raise ComplianceError(_("Cette évaluation est archivée. Restaurez-la d'abord."))
    data = _whitelist(data, ASSESSMENT_EDIT_FIELDS)
    merged = {"name": assessment.name, "scope": assessment.scope, **data}
    merged["scope"] = merged["scope"] or ""
    _check_name(actor, merged["name"], exclude_pk=assessment.pk)
    changed = [f for f, value in merged.items() if getattr(assessment, f) != value]
    if not changed:
        return assessment
    for field in changed:
        setattr(assessment, field, merged[field])
    assessment.updated_by = actor.user
    assessment.save()
    labels = [str(Assessment._meta.get_field(f).verbose_name) for f in changed]
    _audit(AuditAction.ASSESSMENT_UPDATED, actor, assessment, {"champs": labels})
    return assessment


@transaction.atomic
def set_archived(*, actor: Membership, assessment: Assessment, archived: bool) -> Assessment:
    """Archivage (suppression logique, ENF-SEC-8) ou restauration."""
    require_permission(actor, Perm.COMPLIANCE_EDIT)
    assessment = _lock_assessment(actor, assessment)
    if assessment.is_archived == archived:
        raise ComplianceError(
            _("Cette évaluation est déjà archivée.")
            if archived
            else _("Cette évaluation n'est pas archivée.")
        )
    assessment.is_archived = archived
    assessment.updated_by = actor.user
    assessment.save(update_fields=["is_archived", "updated_by", "updated_at"])
    action = AuditAction.ASSESSMENT_ARCHIVED if archived else AuditAction.ASSESSMENT_RESTORED
    _audit(action, actor, assessment, {})
    return assessment


def _lock_item(actor: Membership, item: RequirementAssessment) -> RequirementAssessment:
    """Verrouille l'évaluation PUIS la ligne (même ordre partout : pas d'interblocage)."""
    assessment = _lock_assessment(actor, item.assessment)
    if assessment.is_archived:
        raise ComplianceError(_("Cette évaluation est archivée : elle ne peut plus être modifiée."))
    locked = lock_one(
        RequirementAssessment.objects.select_related("requirement").filter(
            pk=item.pk, assessment=assessment
        )
    )
    if locked is None:
        raise PermissionDenied
    locked.assessment = assessment
    return locked


def _check_measures(actor: Membership, measures, current_ids=frozenset()) -> list:
    measures = list(measures)
    ids = {m.pk for m in measures}
    found = SecurityMeasure.objects.filter(pk__in=ids, organization_id=actor.organization_id)
    if ids - set(found.values_list("pk", flat=True)):
        raise PermissionDenied  # mesure d'une autre organisation : identifiant forgé
    if found.filter(pk__in=ids - set(current_ids), is_archived=True).exists():
        raise ComplianceError(_("Une mesure archivée ne peut pas être associée."))
    return measures


def _generated_description(item: RequirementAssessment, requirement) -> str:
    """Texte enregistré dans la mesure créée : langue de référence, comme les données."""
    with reference_language():
        status = item.get_status_display().lower()
    return (
        f"Créée depuis l'évaluation « {item.assessment} » (exigence {requirement.ref}, {status})."
    )


def _item_sentence(item: RequirementAssessment, before: str | None) -> str:
    with reference_language():  # phrase du journal : langue de référence
        label = ComplianceStatus(item.status).label
        sentence = f"{item.requirement.ref} : "
        sentence += f"{ComplianceStatus(before).label} → {label}" if before else label
    return sentence


@transaction.atomic
def assess_requirement(
    *, actor: Membership, item: RequirementAssessment, data: dict
) -> RequirementAssessment:
    """Statut, commentaire et mesures associées d'une exigence (EF-41 CA1)."""
    require_permission(actor, Perm.COMPLIANCE_EDIT)
    item = _lock_item(actor, item)
    data = _whitelist(data, ITEM_FIELDS)
    current_measures = list(item.measures.all())
    merged = {
        "status": item.status,
        "comment": item.comment,
        "justification": item.justification,
        "measures": current_measures,
    }
    merged.update(data)
    merged["comment"] = merged["comment"] or ""
    merged["justification"] = merged["justification"] or ""
    if merged["status"] not in ComplianceStatus.values:
        raise ComplianceError(_("Statut de conformité inconnu."))
    if merged["status"] == ComplianceStatus.NOT_APPLICABLE and item.requirement.mandatory:
        raise ComplianceError(
            _(
                "L'exigence %(ref)s est obligatoire : elle ne peut pas être "
                "déclarée non applicable (EF-43)."
            )
            % {"ref": item.requirement.ref}
        )
    if merged["status"] == ComplianceStatus.NOT_APPLICABLE and not merged["justification"]:
        raise ComplianceError(
            _("Justifiez pourquoi cette exigence ne s'applique pas (justification obligatoire).")
        )
    measures = _check_measures(actor, merged.pop("measures"), {m.pk for m in current_measures})

    before = item.status
    changed = [f for f, value in merged.items() if getattr(item, f) != value]
    measures_changed = {m.pk for m in measures} != {m.pk for m in current_measures}
    if not changed and not measures_changed:
        return item
    for field in changed:
        setattr(item, field, merged[field])
    item.updated_by = actor.user
    item.save()
    if measures_changed:
        item.measures.set(measures)
    sentence = _item_sentence(item, before if before != item.status else None)
    details = []
    if "comment" in changed:
        details.append("commentaire modifié")
    if "justification" in changed:
        details.append("justification modifiée")
    if measures_changed:
        details.append(f"{len(measures)} mesure(s) associée(s)")
    if details:
        sentence += " (" + ", ".join(details) + ")"
    _audit(AuditAction.REQUIREMENT_ASSESSED, actor, item.assessment, {"conformite": sentence})
    return item


@transaction.atomic
def create_measure_for(*, actor: Membership, item: RequirementAssessment) -> SecurityMeasure:
    """
    Crée en un clic une mesure pour une non-conformité et l'y associe (EF-41 CA3).
    Valeurs proposées (à compléter ensuite) : intitulé de l'exigence, responsable =
    l'auteur, échéance à 90 jours, type « Protection ».
    """
    require_permission(actor, Perm.COMPLIANCE_EDIT)
    require_permission(actor, Perm.TREATMENT_EDIT)
    item = _lock_item(actor, item)
    if item.status not in GAP_STATUSES:
        raise ComplianceError(
            _("Une mesure se crée depuis une exigence non conforme ou partiellement conforme.")
        )
    requirement = item.requirement
    title = f"{requirement.ref} — {requirement.title}"[:200]
    try:
        measure = treatment_services.create_measure(
            actor=actor,
            data={
                "title": title,
                "description": _generated_description(item, requirement),
                "measure_type": MeasureType.PROTECTION,
                "owner": actor,
                "due_date": timezone.localdate() + DEFAULT_MEASURE_DELAY,
            },
        )
    except treatment_services.MeasureError as error:
        raise ComplianceError(str(error)) from error
    item.measures.add(measure)
    item.updated_by = actor.user
    item.save(update_fields=["updated_by", "updated_at"])
    _audit(
        AuditAction.REQUIREMENT_ASSESSED,
        actor,
        item.assessment,
        {"conformite": f"{requirement.ref} : mesure {measure.reference} créée et associée"},
    )
    return measure


def add_missing_items(framework: Framework) -> int:
    """
    Après le chargement d'une nouvelle exigence (load_referentials) : ajoute la ligne
    « non évaluée » correspondante à chaque évaluation existante. Renvoie le nombre
    de lignes créées. Opération technique (pas d'acteur) : pas de trace métier.
    """
    requirement_ids = list(_assessable(framework).values_list("pk", flat=True))
    rows = []
    for assessment_id in Assessment.objects.filter(framework=framework).values_list(
        "pk", flat=True
    ):
        existing = set(
            RequirementAssessment.objects.filter(assessment_id=assessment_id).values_list(
                "requirement_id", flat=True
            )
        )
        rows += [
            RequirementAssessment(assessment_id=assessment_id, requirement_id=requirement_id)
            for requirement_id in requirement_ids
            if requirement_id not in existing
        ]
    # Les lignes existantes sont déjà écartées ci-dessus ; « ignore_conflicts » ne couvre
    # qu'une exécution simultanée, et Oracle ne le propose pas.
    RequirementAssessment.objects.bulk_create(
        rows, ignore_conflicts=connection.features.supports_ignore_conflicts
    )
    return len(rows)


# --------------------------------------------------------------------------- #
# Déclaration d'applicabilité (EF-42)                                          #
# --------------------------------------------------------------------------- #


@transaction.atomic
def validate_soa(*, actor: Membership, assessment: Assessment, data: dict) -> SoAVersion:
    """
    Le RSSI valide la SoA (EF-42 CA3) : le contenu actuel est figé dans une nouvelle
    version numérotée, horodatée, avec son empreinte inscrite au journal d'audit.
    """
    require_permission(actor, Perm.SOA_VALIDATE)
    data = _whitelist(data, SOA_FIELDS)
    # Verrou : personne ne modifie l'évaluation (ni ne valide en parallèle) pendant ce temps.
    assessment = _lock_assessment(actor, assessment)
    if assessment.is_archived:
        raise ComplianceError(
            _("Cette évaluation est archivée : sa SoA ne peut plus être validée.")
        )
    framework = Framework.objects.get(pk=assessment.framework_id)
    if not soa.has_soa(framework):
        raise ComplianceError(_("Ce référentiel n'a pas de déclaration d'applicabilité."))
    rows = selectors.soa_rows(assessment)
    problems = soa.blockers(rows)
    if problems:
        raise ComplianceError(
            _("La SoA ne peut pas encore être validée. %(problems)s")
            % {"problems": " ".join(str(p) for p in problems)}
        )
    latest = assessment.soa_versions.order_by("-number").first()
    if soa.state(latest, rows) == soa.SoAState.VALID:
        raise ComplianceError(
            _("Rien n'a changé depuis la version %(number)s : elle reste valable.")
            % {"number": latest.number}
        )
    number = (assessment.soa_versions.aggregate(top=Max("number"))["top"] or 0) + 1
    applicable, excluded = soa.counts(rows)
    fingerprint = soa.digest(rows)
    version = SoAVersion.objects.create(
        organization_id=actor.organization_id,
        assessment=assessment,
        number=number,
        validated_by=actor.user,
        comment=data.get("comment") or "",
        snapshot=rows,
        digest=fingerprint,
        applicable_count=applicable,
        excluded_count=excluded,
    )
    _audit(
        AuditAction.SOA_VALIDATED,
        actor,
        assessment,
        {
            "conformite": (
                f"SoA version {number} validée : {applicable} mesure(s) applicable(s), "
                f"{excluded} exclue(s) ; empreinte {fingerprint[:16]}…"
            ),
            "empreinte": fingerprint,
        },
    )
    return version


# --------------------------------------------------------------------------- #
# Correspondances entre référentiels (EF-44)                                   #
# --------------------------------------------------------------------------- #


@transaction.atomic
def apply_suggestions(*, actor: Membership, assessment: Assessment, source_id) -> int:
    """
    Reprend les statuts suggérés par l'évaluation `source_id` (EF-44 CA3), pour les
    exigences ENCORE NON ÉVALUÉES uniquement : une saisie n'est jamais écrasée. Chaque
    reprise passe par assess_requirement (mêmes règles, une trace par exigence).
    Renvoie le nombre d'exigences reprises.
    """
    require_permission(actor, Perm.COMPLIANCE_EDIT)
    assessment = _lock_assessment(actor, assessment)
    if assessment.is_archived:
        raise ComplianceError(_("Cette évaluation est archivée : elle ne peut plus être modifiée."))
    # Filtrée par organisation ET par référentiel compatible : un identifiant forgé
    # (autre organisation, évaluation archivée ou sans correspondance) est refusé.
    source = selectors.comparable_assessments(assessment).filter(pk=source_id).first()
    if source is None:
        raise PermissionDenied
    found = selectors.correspondences(assessment, source)
    items = RequirementAssessment.objects.filter(
        assessment=assessment, status=ComplianceStatus.NOT_ASSESSED
    ).select_related("requirement")
    applied = 0
    for item in items:
        match = found.get(item.requirement_id)
        if match is None or match.suggestion is None:
            continue
        details = ", ".join(f"{ref} {label.lower()}" for ref, _title, _status, label in match.rows)
        note = f"Statut repris de l'évaluation « {source} » par correspondance : {details}."
        comment = f"{item.comment}\n{note}" if item.comment else note
        assess_requirement(
            actor=actor,
            item=item,
            data={"status": match.suggestion, "comment": comment[:4000]},
        )
        applied += 1
    return applied
