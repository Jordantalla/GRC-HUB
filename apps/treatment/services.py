"""
Services du plan de traitement : toutes les écritures passent par ici.

Chaque service :
1. vérifie la permission de l'acteur (défense en profondeur : la vue l'a déjà fait) ;
2. relit et VERROUILLE l'objet en base, filtré par organisation (anti-IDOR) ;
3. accepte uniquement une LISTE BLANCHE de champs (pas d'affectation massive) ;
4. applique les règles (rules.py) et écrit la trace d'audit dans la MÊME transaction.

Erreurs : MeasureError porte un message destiné à l'utilisateur ; PermissionDenied
donne une page 403.
"""

import datetime

from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Max
from django.utils import timezone
from django.utils.translation import gettext as _

from apps.audit_log.models import AuditAction
from apps.audit_log.services import record_event
from apps.i18n import reference_language
from apps.locking import lock_one
from apps.organizations.models import Membership, Organization
from apps.organizations.permissions import Perm, require_permission, role_has_permission
from apps.risk_core.models import Risk, RiskStudy
from apps.risk_core.scales import RiskLevel, is_acceptable

from . import rules
from .models import MeasureStatus, MeasureType, RiskAcceptance, SecurityMeasure

# Champs saisis par les rôles qui DÉFINISSENT le plan (RSSI, risk manager).
MEASURE_FIELDS = (
    "title",
    "description",
    "measure_type",
    "owner",
    "due_date",
    "estimated_cost",
    "status",
    "progress",
    "progress_note",
    "risks",
)
# Champs qu'un RESPONSABLE de mesure peut mettre à jour (EF-30 CA3).
PROGRESS_FIELDS = ("status", "progress", "progress_note")


class MeasureError(Exception):
    """Règle métier non respectée ; le message est affiché à l'utilisateur."""


def can_be_owner(membership: Membership) -> bool:
    """Un responsable doit être un membre actif capable de mettre à jour ses actions."""
    return membership.is_active and role_has_permission(
        membership.role, Perm.ACTION_UPDATE_ASSIGNED
    )


def _whitelist(data: dict, allowed) -> dict:
    unexpected = set(data) - set(allowed)
    if unexpected:
        raise PermissionDenied(f"Champs non autorisés : {sorted(unexpected)}")
    return {
        key: (value.strip() if isinstance(value, str) else value) for key, value in data.items()
    }


def _lock_measure(actor: Membership, measure: SecurityMeasure) -> SecurityMeasure:
    locked = lock_one(
        SecurityMeasure.objects.filter(pk=measure.pk, organization_id=actor.organization_id)
    )
    if locked is None:
        raise PermissionDenied
    return locked


def _check_owner(actor: Membership, owner, current_owner_id=None) -> None:
    if not isinstance(owner, Membership) or owner.organization_id != actor.organization_id:
        raise PermissionDenied
    # Un responsable déjà en place (devenu inactif) peut être conservé le temps de
    # le remplacer ; un NOUVEAU responsable doit pouvoir mettre à jour l'action.
    if owner.pk != current_owner_id and not can_be_owner(owner):
        raise MeasureError(
            _("Ce membre ne peut pas être responsable d'une mesure (membre inactif ou lecteur).")
        )


def _check_risks(actor: Membership, risks, current_ids=frozenset()) -> list[Risk]:
    risks = list(risks)
    ids = {risk.pk for risk in risks}
    allowed = set(
        Risk.objects.filter(pk__in=ids, organization_id=actor.organization_id).values_list(
            "pk", flat=True
        )
    )
    if ids - allowed:
        raise PermissionDenied  # risque d'une autre organisation : identifiant forgé
    added = ids - set(current_ids)
    if Risk.objects.filter(pk__in=added, study__is_archived=True).exists():
        raise MeasureError(_("Un risque d'une étude archivée ne peut pas être ajouté."))
    return risks


def _validate(actor: Membership, merged: dict, *, current: SecurityMeasure | None) -> dict:
    """Applique toutes les règles ; renvoie les valeurs normalisées."""
    if not merged.get("title"):
        raise MeasureError(_("Donnez un intitulé à la mesure."))
    if len(merged["title"]) > 200:
        raise MeasureError(_("L'intitulé ne doit pas dépasser 200 caractères."))
    if merged.get("measure_type") not in MeasureType.values:
        raise MeasureError(_("Type de mesure inconnu."))
    if not isinstance(merged.get("due_date"), datetime.date):
        raise MeasureError(_("Indiquez une échéance."))
    _check_owner(actor, merged.get("owner"), current.owner_id if current else None)
    try:
        rules.check_cost(merged.get("estimated_cost"))
        merged["progress"] = rules.normalize_progress(merged["status"], merged["progress"])
        rules.check_abandon(merged["status"], merged["progress_note"])
    except rules.MeasureRuleError as error:
        raise MeasureError(str(error)) from error
    return merged


def _audit(action: AuditAction, actor: Membership, measure: SecurityMeasure, changes: dict):
    record_event(
        action=action,
        actor=actor.user,
        organization=actor.organization,
        target=measure,
        target_repr=str(measure),
        changes={"element": "mesure", **changes},
    )


def _label(field: str) -> str:
    return str(SecurityMeasure._meta.get_field(field).verbose_name)


@transaction.atomic
def create_measure(*, actor: Membership, data: dict) -> SecurityMeasure:
    require_permission(actor, Perm.TREATMENT_EDIT)
    data = _whitelist(data, MEASURE_FIELDS)
    merged = {
        "description": "",
        "estimated_cost": None,
        "status": MeasureStatus.TODO,
        "progress": 0,
        "progress_note": "",
        "risks": [],
        **data,
    }
    merged = _validate(actor, merged, current=None)
    risks = _check_risks(actor, merged.pop("risks"))
    # Verrou sur l'ORGANISATION : deux créations simultanées n'obtiennent pas le même
    # numéro (la contrainte d'unicité en base reste la dernière barrière).
    Organization.objects.select_for_update().get(pk=actor.organization_id)
    number = (
        SecurityMeasure.objects.filter(organization_id=actor.organization_id).aggregate(
            top=Max("number")
        )["top"]
        or 0
    ) + 1
    measure = SecurityMeasure.objects.create(
        **merged,
        number=number,
        organization_id=actor.organization_id,
        created_by=actor.user,
        updated_by=actor.user,
    )
    measure.risks.set(risks)
    _audit(
        AuditAction.MEASURE_CREATED,
        actor,
        measure,
        {"risques": [_risk_repr(r) for r in risks]},
    )
    return measure


@transaction.atomic
def update_measure(*, actor: Membership, measure: SecurityMeasure, data: dict) -> SecurityMeasure:
    require_permission(actor, Perm.TREATMENT_EDIT)
    measure = _lock_measure(actor, measure)
    if measure.is_archived:
        raise MeasureError(_("Cette mesure est archivée. Restaurez-la d'abord."))
    data = _whitelist(data, MEASURE_FIELDS)
    current_risks = list(measure.risks.all())
    merged = {f: getattr(measure, f) for f in MEASURE_FIELDS if f != "risks"}
    merged["risks"] = current_risks
    merged.update(data)
    merged = _validate(actor, merged, current=measure)
    risks = _check_risks(actor, merged.pop("risks"), {r.pk for r in current_risks})

    changed = [f for f, value in merged.items() if getattr(measure, f) != value]
    risks_changed = {r.pk for r in risks} != {r.pk for r in current_risks}
    if not changed and not risks_changed:
        return measure
    for field in changed:
        setattr(measure, field, merged[field])
    measure.updated_by = actor.user
    measure.save()
    if risks_changed:
        measure.risks.set(risks)
    labels = [_label(f) for f in changed] + (["risques couverts"] if risks_changed else [])
    _audit(AuditAction.MEASURE_UPDATED, actor, measure, {"champs": labels})
    return measure


@transaction.atomic
def update_progress(*, actor: Membership, measure: SecurityMeasure, data: dict) -> SecurityMeasure:
    """
    Mise à jour de l'avancement (EF-30 CA3). Un contributeur ne peut mettre à jour
    QUE les mesures dont il est responsable ; les rôles qui définissent le plan
    peuvent mettre à jour toutes les mesures.
    """
    require_permission(actor, Perm.ACTION_UPDATE_ASSIGNED)
    measure = _lock_measure(actor, measure)
    if measure.owner_id != actor.pk and not role_has_permission(actor.role, Perm.TREATMENT_EDIT):
        raise PermissionDenied
    if measure.is_archived:
        raise MeasureError(_("Cette mesure est archivée : son avancement ne peut plus changer."))
    data = _whitelist(data, PROGRESS_FIELDS)
    merged = {f: getattr(measure, f) for f in PROGRESS_FIELDS}
    merged.update(data)
    try:
        merged["progress"] = rules.normalize_progress(merged["status"], merged["progress"])
        rules.check_abandon(merged["status"], merged["progress_note"])
    except rules.MeasureRuleError as error:
        raise MeasureError(str(error)) from error

    changed = [f for f in PROGRESS_FIELDS if getattr(measure, f) != merged[f]]
    if not changed:
        return measure
    for field in changed:
        setattr(measure, field, merged[field])
    measure.updated_by = actor.user
    measure.save()
    _audit(
        AuditAction.MEASURE_PROGRESS_UPDATED,
        actor,
        measure,
        {"statut": MeasureStatus(measure.status).label, "avancement": measure.progress},
    )
    return measure


@transaction.atomic
def set_archived(*, actor: Membership, measure: SecurityMeasure, archived: bool) -> SecurityMeasure:
    """Archivage (suppression logique, ENF-SEC-8) ou restauration."""
    require_permission(actor, Perm.TREATMENT_EDIT)
    measure = _lock_measure(actor, measure)
    if measure.is_archived == archived:
        raise MeasureError(
            _("Cette mesure est déjà archivée.")
            if archived
            else _("Cette mesure n'est pas archivée.")
        )
    measure.is_archived = archived
    measure.updated_by = actor.user
    measure.save(update_fields=["is_archived", "updated_by", "updated_at"])
    action = AuditAction.MEASURE_ARCHIVED if archived else AuditAction.MEASURE_RESTORED
    _audit(action, actor, measure, {})
    return measure


def _risk_repr(risk: Risk) -> str:
    return f"{risk.study} — {risk}"


def copy_measure_links(source: RiskStudy, new_study: RiskStudy, actor: Membership) -> None:
    """
    Nouvelle version d'étude : une mesure qui couvre R1 de la version validée couvre
    aussi R1 de la nouvelle version (les risques copiés gardent leur numéro).
    """
    new_risks = {risk.number: risk for risk in Risk.objects.filter(study=new_study)}
    through = SecurityMeasure.risks.through
    links = [
        through(securitymeasure_id=measure_id, risk_id=new_risks[number].pk)
        for measure_id, number in through.objects.filter(risk__study=source).values_list(
            "securitymeasure_id", "risk__number"
        )
        if number in new_risks
    ]
    through.objects.bulk_create(links)


# --------------------------------------------------------------------------- #
# Acceptation formelle des risques (EF-31 CA2-CA3, RM-5)                       #
# --------------------------------------------------------------------------- #

ACCEPTANCE_FIELDS = ("review_date", "comment")


@transaction.atomic
def accept_risk(*, actor: Membership, risk: Risk, data: dict) -> RiskAcceptance:
    """
    Le RSSI accepte un risque (RM-5) : l'évaluation acceptée (résiduelle si elle
    existe, sinon initiale) est copiée, avec la date de revue et le commentaire
    (obligatoire au-dessus du seuil, CA3). L'acceptation est définitive (ajout seul).
    """
    require_permission(actor, Perm.RISK_ACCEPT)
    data = _whitelist(data, ACCEPTANCE_FIELDS)
    # Verrou sur le risque : son évaluation ne change pas pendant l'acceptation.
    risk = lock_one(Risk.objects.filter(pk=risk.pk, organization_id=actor.organization_id))
    if risk is None:
        raise PermissionDenied
    study = RiskStudy.objects.select_related("scales").get(pk=risk.study_id)
    if study.is_archived:
        raise MeasureError(
            _("Cette étude est archivée : ses risques ne peuvent plus être acceptés.")
        )
    evaluation = rules.evaluation_to_accept(risk)
    if evaluation is None:
        raise MeasureError(
            _(
                "Ce risque n'est pas encore évalué (vraisemblance inconnue) : il ne peut pas être "
                "accepté."
            )
        )
    threshold = study.scales.acceptance_threshold
    above = not is_acceptable(evaluation.level, threshold)
    comment = data.get("comment") or ""
    try:
        rules.check_review_date(data.get("review_date"), timezone.localdate())
        rules.check_acceptance_comment(above, comment)
    except rules.MeasureRuleError as error:
        raise MeasureError(str(error)) from error

    acceptance = RiskAcceptance.objects.create(
        organization_id=actor.organization_id,
        risk=risk,
        accepted_by=actor.user,
        review_date=data["review_date"],
        comment=comment,
        residual=evaluation.residual,
        gravity=evaluation.gravity,
        likelihood=evaluation.likelihood,
        level=evaluation.level,
        threshold=threshold,
        above_threshold=above,
    )
    kind = "résiduel" if evaluation.residual else "initial"
    with reference_language():  # phrase du journal : langue de référence
        level_label = str(RiskLevel(evaluation.level).label)
    sentence = (
        f"Accepté au niveau {level_label} ({kind}, "
        f"G{evaluation.gravity} V{evaluation.likelihood})"
        f"{', au-dessus du seuil' if above else ''} ; revue le "
        f"{acceptance.review_date:%d/%m/%Y}"
    )
    record_event(
        action=AuditAction.RISK_ACCEPTED,
        actor=actor.user,
        organization=actor.organization,
        target=risk,
        target_repr=f"{study} — {risk}",
        changes={"acceptation": sentence},
    )
    return acceptance
