"""
Règles du module d'audit (EF-70 à EF-72, RM-9 à RM-11).

Même schéma que les autres modules : permission → verrou filtré par organisation →
liste blanche des champs → règles → écriture → trace au journal, dans UNE transaction.
Les objets liés (évaluation, exigence, auditeur) sont toujours RELUS en base, filtrés par
organisation : on ne fait pas confiance à l'objet reçu (identifiant forgé, état périmé).
"""

import datetime
import logging

from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.db.models import Max
from django.utils import timezone
from django.utils.translation import gettext as _

from apps.audit_log.models import AuditAction
from apps.audit_log.services import record_event
from apps.compliance.models import Assessment, RequirementAssessment
from apps.i18n import reference_language
from apps.locking import lock_one
from apps.organizations.models import Membership, Organization
from apps.organizations.permissions import Perm, require_permission, role_has_permission
from apps.treatment import services as treatment_services
from apps.treatment.models import MeasureStatus, MeasureType, SecurityMeasure

from . import evidence as evidence_files
from .models import (
    NC_TYPES,
    AuditCampaign,
    AuditEvidence,
    AuditFinding,
    AuditType,
    CampaignStatus,
    FindingType,
    NcStatus,
)

logger = logging.getLogger(__name__)

CAMPAIGN_FIELDS = (
    "name",
    "audit_type",
    "scope",
    "objectives",
    "assessment",
    "lead_auditor",
    "planned_start",
    "planned_end",
)
CLOSE_FIELDS = ("conclusion",)
FINDING_FIELDS = ("finding_type", "title", "description", "requirement", "criterion")


class AuditError(Exception):
    """Règle métier non respectée ; le message est affiché à l'utilisateur."""


# --------------------------------------------------------------------------- #
# Outils communs                                                              #
# --------------------------------------------------------------------------- #


def _whitelist(data: dict, allowed) -> dict:
    unexpected = set(data) - set(allowed)
    if unexpected:
        raise PermissionDenied(f"Champs non autorisés : {sorted(unexpected)}")
    return {
        key: (value.strip() if isinstance(value, str) else value) for key, value in data.items()
    }


def _audit(action: AuditAction, actor: Membership, target, element: str, changes: dict) -> None:
    record_event(
        action=action,
        actor=actor.user,
        organization=actor.organization,
        target=target,
        target_repr=str(target),
        changes={"element": element, **changes},
    )


def _lock_campaign(actor: Membership, campaign: AuditCampaign) -> AuditCampaign:
    locked = lock_one(
        AuditCampaign.objects.filter(pk=campaign.pk, organization_id=actor.organization_id)
    )
    if locked is None:
        raise PermissionDenied
    return locked


def _ensure_editable(campaign: AuditCampaign) -> None:
    if campaign.is_archived:
        raise AuditError(_("Cette campagne est archivée. Restaurez-la d'abord."))
    if campaign.is_closed:
        raise AuditError(_("Cette campagne est clôturée : elle ne peut plus être modifiée (RM-9)."))


def _changed(instance, merged: dict, fields) -> list[str]:
    return [f for f in fields if getattr(instance, f) != merged[f]]


def _labels(model, fields) -> list[str]:
    return [str(model._meta.get_field(f).verbose_name) for f in fields]


# --------------------------------------------------------------------------- #
# Campagnes (EF-71)                                                           #
# --------------------------------------------------------------------------- #


def can_lead(membership: Membership) -> bool:
    """RM-11 : membre actif habilité à gérer les audits."""
    return membership.is_active and role_has_permission(membership.role, Perm.AUDITS_MANAGE)


def _check_lead_auditor(actor: Membership, lead) -> Membership:
    if not isinstance(lead, Membership):
        raise AuditError(_("Désignez l'auditeur responsable."))
    lead = Membership.objects.filter(pk=lead.pk, organization_id=actor.organization_id).first()
    if lead is None:
        raise PermissionDenied  # membre d'une autre organisation : identifiant forgé
    if not can_lead(lead):
        raise AuditError(
            _(
                "L'auditeur responsable doit être un membre actif habilité à conduire des audits "
                "(auditeur ou RSSI)."
            )
        )
    return lead


def _check_assessment(actor: Membership, assessment, current_id=None):
    if assessment is None:
        return None
    found = Assessment.objects.filter(
        pk=assessment.pk, organization_id=actor.organization_id
    ).first()
    if found is None:
        raise PermissionDenied
    if found.is_archived and found.pk != current_id:
        raise AuditError(_("Cette évaluation est archivée : choisissez une évaluation active."))
    return found


def _validate_campaign(actor: Membership, merged: dict, current: AuditCampaign | None) -> dict:
    name = merged.get("name") or ""
    if not name:
        raise AuditError(_("Donnez un nom à la campagne."))
    if len(name) > 200:
        raise AuditError(_("Le nom ne doit pas dépasser 200 caractères."))
    duplicates = AuditCampaign.objects.filter(organization_id=actor.organization_id, name=name)
    if current is not None:
        duplicates = duplicates.exclude(pk=current.pk)
    if duplicates.exists():
        raise AuditError(_("Une campagne porte déjà ce nom dans l'organisation."))
    if merged.get("audit_type") not in AuditType.values:
        raise AuditError(_("Type d'audit inconnu."))
    if not merged.get("scope"):
        raise AuditError(_("Décrivez le périmètre de l'audit."))
    start, end = merged.get("planned_start"), merged.get("planned_end")
    if not isinstance(start, datetime.date) or not isinstance(end, datetime.date):
        raise AuditError(_("Indiquez les dates prévues de début et de fin."))
    if end < start:
        raise AuditError(_("La fin prévue ne peut pas précéder le début."))
    merged["lead_auditor"] = _check_lead_auditor(actor, merged.get("lead_auditor"))
    merged["assessment"] = _check_assessment(
        actor, merged.get("assessment"), current.assessment_id if current else None
    )
    merged["objectives"] = merged.get("objectives") or ""
    return merged


@transaction.atomic
def create_campaign(*, actor: Membership, data: dict) -> AuditCampaign:
    require_permission(actor, Perm.AUDITS_MANAGE)
    data = _whitelist(data, CAMPAIGN_FIELDS)
    merged = _validate_campaign(actor, {"objectives": "", "assessment": None, **data}, None)
    # Verrou sur l'organisation : deux créations simultanées du même nom sont sérialisées
    # (la contrainte d'unicité en base reste la dernière barrière).
    Organization.objects.select_for_update().get(pk=actor.organization_id)
    try:
        with transaction.atomic():
            campaign = AuditCampaign.objects.create(
                **merged,
                organization_id=actor.organization_id,
                created_by=actor.user,
                updated_by=actor.user,
            )
    except IntegrityError as error:
        raise AuditError(_("Une campagne porte déjà ce nom dans l'organisation.")) from error
    _audit(
        AuditAction.CAMPAIGN_CREATED,
        actor,
        campaign,
        "campagne d'audit",
        {"statut": CampaignStatus(campaign.status).label},
    )
    return campaign


@transaction.atomic
def update_campaign(*, actor: Membership, campaign: AuditCampaign, data: dict) -> AuditCampaign:
    require_permission(actor, Perm.AUDITS_MANAGE)
    campaign = _lock_campaign(actor, campaign)
    _ensure_editable(campaign)
    data = _whitelist(data, CAMPAIGN_FIELDS)
    merged = {f: getattr(campaign, f) for f in CAMPAIGN_FIELDS}
    merged.update(data)
    merged = _validate_campaign(actor, merged, campaign)
    if campaign.assessment_id != (merged["assessment"].pk if merged["assessment"] else None):
        # Changer l'évaluation auditée rendrait incohérents les critères déjà cités.
        if campaign.findings.filter(requirement__isnull=False).exists():
            raise AuditError(
                _(
                    "Des constats citent des exigences de l'évaluation actuelle : "
                    "elle ne peut plus être changée."
                )
            )
    changed = _changed(campaign, merged, CAMPAIGN_FIELDS)
    if not changed:
        return campaign
    for field in changed:
        setattr(campaign, field, merged[field])
    campaign.updated_by = actor.user
    campaign.save()
    _audit(
        AuditAction.CAMPAIGN_UPDATED,
        actor,
        campaign,
        "campagne d'audit",
        {"champs": _labels(AuditCampaign, changed)},
    )
    return campaign


@transaction.atomic
def start_campaign(*, actor: Membership, campaign: AuditCampaign) -> AuditCampaign:
    """Planifiée → en cours : les constats peuvent être enregistrés."""
    require_permission(actor, Perm.AUDITS_MANAGE)
    campaign = _lock_campaign(actor, campaign)
    _ensure_editable(campaign)
    if campaign.status != CampaignStatus.PLANNED:
        raise AuditError(_("Cette campagne est déjà démarrée."))
    campaign.status = CampaignStatus.IN_PROGRESS
    campaign.updated_by = actor.user
    campaign.save(update_fields=["status", "updated_by", "updated_at"])
    _audit(
        AuditAction.CAMPAIGN_STARTED,
        actor,
        campaign,
        "campagne d'audit",
        {"statut": CampaignStatus(campaign.status).label},
    )
    return campaign


@transaction.atomic
def close_campaign(*, actor: Membership, campaign: AuditCampaign, data: dict) -> AuditCampaign:
    """En cours → clôturée, avec une conclusion (EF-71 CA2). La campagne est figée (RM-9)."""
    require_permission(actor, Perm.AUDITS_MANAGE)
    data = _whitelist(data, CLOSE_FIELDS)
    campaign = _lock_campaign(actor, campaign)
    _ensure_editable(campaign)
    if campaign.status != CampaignStatus.IN_PROGRESS:
        raise AuditError(_("Seule une campagne en cours peut être clôturée. Démarrez-la d'abord."))
    conclusion = data.get("conclusion") or ""
    if not conclusion:
        raise AuditError(_("Rédigez la conclusion de l'audit avant de le clôturer."))
    campaign.status = CampaignStatus.CLOSED
    campaign.conclusion = conclusion
    campaign.closed_at = timezone.now()
    campaign.closed_by = actor.user
    campaign.updated_by = actor.user
    campaign.save()
    _audit(
        AuditAction.CAMPAIGN_CLOSED,
        actor,
        campaign,
        "campagne d'audit",
        {"statut": CampaignStatus(campaign.status).label},
    )
    return campaign


@transaction.atomic
def set_campaign_archived(
    *, actor: Membership, campaign: AuditCampaign, archived: bool
) -> AuditCampaign:
    """Archivage (suppression logique, ENF-SEC-8) ou restauration."""
    require_permission(actor, Perm.AUDITS_MANAGE)
    campaign = _lock_campaign(actor, campaign)
    if campaign.is_archived == archived:
        raise AuditError(
            _("Cette campagne est déjà archivée.")
            if archived
            else _("Cette campagne n'est pas archivée.")
        )
    campaign.is_archived = archived
    campaign.updated_by = actor.user
    campaign.save(update_fields=["is_archived", "updated_by", "updated_at"])
    action = AuditAction.CAMPAIGN_ARCHIVED if archived else AuditAction.CAMPAIGN_RESTORED
    _audit(action, actor, campaign, "campagne d'audit", {})
    return campaign


# --------------------------------------------------------------------------- #
# Constats (EF-72)                                                            #
# --------------------------------------------------------------------------- #


def _check_requirement(campaign: AuditCampaign, requirement):
    """L'exigence citée doit appartenir à l'évaluation auditée PAR CETTE campagne."""
    if requirement is None:
        return None
    if campaign.assessment_id is None:
        raise AuditError(
            _("Cette campagne n'audite aucune évaluation : saisissez un critère libre.")
        )
    found = (
        RequirementAssessment.objects.select_related("requirement")
        .filter(pk=requirement.pk, assessment_id=campaign.assessment_id)
        .first()
    )
    if found is None:
        raise PermissionDenied  # exigence d'une autre évaluation : identifiant forgé
    return found


def _validate_finding(campaign: AuditCampaign, merged: dict) -> dict:
    if merged.get("finding_type") not in FindingType.values:
        raise AuditError(_("Type de constat inconnu."))
    title = merged.get("title") or ""
    if not title:
        raise AuditError(_("Donnez un intitulé au constat."))
    if len(title) > 200:
        raise AuditError(_("L'intitulé ne doit pas dépasser 200 caractères."))
    merged["description"] = merged.get("description") or ""
    merged["criterion"] = merged.get("criterion") or ""
    merged["requirement"] = _check_requirement(campaign, merged.get("requirement"))
    if merged["finding_type"] in NC_TYPES:  # RM-10
        if not merged["description"]:
            raise AuditError(_("Décrivez la non-conformité (ce qui a été constaté)."))
        if merged["requirement"] is None and not merged["criterion"]:
            raise AuditError(
                _(
                    "Indiquez le critère non respecté : une exigence de l'évaluation ou un "
                    "critère saisi librement."
                )
            )
    return merged


def _lock_finding(actor: Membership, finding: AuditFinding):
    """Verrouille la campagne PUIS le constat (même ordre partout : pas d'interblocage)."""
    campaign = _lock_campaign(actor, finding.campaign)
    locked = lock_one(AuditFinding.objects.filter(pk=finding.pk, campaign=campaign))
    if locked is None:
        raise PermissionDenied
    locked.campaign = campaign
    return campaign, locked


def _ensure_findings_open(campaign: AuditCampaign) -> None:
    _ensure_editable(campaign)
    if campaign.status != CampaignStatus.IN_PROGRESS:
        raise AuditError(_("Démarrez la campagne pour enregistrer des constats."))


def _transition(before, after) -> str:
    """« Avant → après » pour le journal, dans la langue de référence."""
    with reference_language():
        return f"{before.label} → {after.label}"


def _finding_changes(finding: AuditFinding) -> dict:
    with reference_language():  # journal : langue de référence
        return {"constat": f"{finding.reference} : {finding.get_finding_type_display()}"}


@transaction.atomic
def create_finding(*, actor: Membership, campaign: AuditCampaign, data: dict) -> AuditFinding:
    require_permission(actor, Perm.AUDITS_MANAGE)
    campaign = _lock_campaign(actor, campaign)  # sérialise aussi la numérotation
    _ensure_findings_open(campaign)
    data = _whitelist(data, FINDING_FIELDS)
    merged = _validate_finding(campaign, {"requirement": None, **data})
    number = (campaign.findings.aggregate(top=Max("number"))["top"] or 0) + 1
    finding = AuditFinding.objects.create(
        **merged,
        nc_status=NcStatus.OPEN if merged["finding_type"] in NC_TYPES else "",
        campaign=campaign,
        number=number,
        organization_id=actor.organization_id,
        created_by=actor.user,
        updated_by=actor.user,
    )
    _audit(
        AuditAction.FINDING_CREATED, actor, finding, "constat d'audit", _finding_changes(finding)
    )
    return finding


@transaction.atomic
def update_finding(*, actor: Membership, finding: AuditFinding, data: dict) -> AuditFinding:
    require_permission(actor, Perm.AUDITS_MANAGE)
    campaign, finding = _lock_finding(actor, finding)
    _ensure_findings_open(campaign)
    if finding.is_archived:
        raise AuditError(_("Ce constat est archivé. Restaurez-le d'abord."))
    data = _whitelist(data, FINDING_FIELDS)
    merged = {f: getattr(finding, f) for f in FINDING_FIELDS}
    merged.update(data)
    merged = _validate_finding(campaign, merged)
    changed = _changed(finding, merged, FINDING_FIELDS)
    if not changed:
        return finding
    becomes_nc = merged["finding_type"] in NC_TYPES
    if finding.is_nonconformity and not becomes_nc:
        # Requalifier une NC dont le traitement a commencé effacerait ce suivi.
        if finding.nc_status != NcStatus.OPEN or finding.measures.exists():
            raise AuditError(
                _(
                    "Le traitement de cette non-conformité a commencé (cause ou mesures) : "
                    "elle ne peut plus être requalifiée."
                )
            )
    for field in changed:
        setattr(finding, field, merged[field])
    if becomes_nc and not finding.nc_status:
        finding.nc_status = NcStatus.OPEN
    elif not becomes_nc:
        finding.nc_status = ""
    finding.updated_by = actor.user
    finding.save()
    _audit(
        AuditAction.FINDING_UPDATED,
        actor,
        finding,
        "constat d'audit",
        {"champs": _labels(AuditFinding, changed)},
    )
    return finding


@transaction.atomic
def set_finding_archived(*, actor: Membership, finding: AuditFinding, archived: bool):
    require_permission(actor, Perm.AUDITS_MANAGE)
    campaign, finding = _lock_finding(actor, finding)
    _ensure_findings_open(campaign)
    if finding.is_archived == archived:
        raise AuditError(
            _("Ce constat est déjà archivé.") if archived else _("Ce constat n'est pas archivé.")
        )
    finding.is_archived = archived
    finding.updated_by = actor.user
    finding.save(update_fields=["is_archived", "updated_by", "updated_at"])
    action = AuditAction.FINDING_ARCHIVED if archived else AuditAction.FINDING_RESTORED
    _audit(action, actor, finding, "constat d'audit", _finding_changes(finding))
    return finding


# --------------------------------------------------------------------------- #
# Preuves (EF-73)                                                             #
# --------------------------------------------------------------------------- #

EVIDENCE_FIELDS = ("title", "finding")


class EvidenceFileError(AuditError):
    """Le fichier lui-même est refusé (type, taille, contenu)."""


def _evidence_changes(evidence: AuditEvidence) -> dict:
    changes = {
        "preuve": evidence.title,
        "fichier": evidence.original_name,
        "sha256": evidence.sha256,
    }
    if evidence.finding_id:
        changes["constat"] = evidence.finding.reference
    return changes


def _check_finding(campaign: AuditCampaign, finding):
    """Le constat étayé doit appartenir à CETTE campagne et être actif (relu en base)."""
    if finding is None:
        return None
    found = AuditFinding.objects.filter(pk=finding.pk, campaign=campaign).first()
    if found is None:
        raise PermissionDenied  # constat d'une autre campagne : identifiant forgé
    if found.is_archived:
        raise AuditError(_("Ce constat est archivé : restaurez-le pour y joindre une preuve."))
    return found


def add_evidence(*, actor: Membership, campaign: AuditCampaign, data: dict, upload):
    """
    Joint un fichier à une campagne (ou à l'un de ses constats). Le fichier est contrôlé
    AVANT toute écriture ; s'il est écrit puis que l'enregistrement échoue, il est effacé.
    """
    require_permission(actor, Perm.AUDITS_MANAGE)
    data = _whitelist(data, EVIDENCE_FIELDS)
    try:
        inspected = evidence_files.inspect(upload)
    except evidence_files.InvalidFile as error:
        raise EvidenceFileError(str(error)) from error
    title = data.get("title") or inspected.original_name
    if len(title) > 200:
        raise AuditError(_("L'intitulé ne doit pas dépasser 200 caractères."))

    storage = evidence_files.storage()
    stored_name = None
    try:
        with transaction.atomic():
            campaign = _lock_campaign(actor, campaign)
            _ensure_editable(campaign)  # RM-9 : campagne clôturée ou archivée → figée
            finding = _check_finding(campaign, data.get("finding"))
            stored_name = storage.save(
                evidence_files.new_storage_name(actor.organization_id), upload
            )
            evidence = AuditEvidence.objects.create(
                organization_id=actor.organization_id,
                campaign=campaign,
                finding=finding,
                title=title,
                original_name=inspected.original_name,
                kind=inspected.kind,
                content_type=inspected.content_type,
                size=inspected.size,
                sha256=inspected.sha256,
                storage_name=evidence_files.check_storage_name(stored_name),
                created_by=actor.user,
                updated_by=actor.user,
            )
            _audit(
                AuditAction.EVIDENCE_ADDED,
                actor,
                evidence,
                "preuve d'audit",
                _evidence_changes(evidence),
            )
    except BaseException:
        if stored_name is not None:
            storage.delete(stored_name)  # pas de fichier orphelin
        raise
    return evidence


@transaction.atomic
def set_evidence_archived(*, actor: Membership, evidence: AuditEvidence, archived: bool):
    """Retirer (ou restaurer) une preuve : le fichier n'est jamais effacé (EF-73 CA4)."""
    require_permission(actor, Perm.AUDITS_MANAGE)
    campaign = _lock_campaign(actor, evidence.campaign)
    _ensure_editable(campaign)
    locked = lock_one(
        AuditEvidence.objects.filter(pk=evidence.pk, campaign=campaign).select_related("finding")
    )
    if locked is None:
        raise PermissionDenied
    if locked.is_archived == archived:
        raise AuditError(
            _("Cette preuve est déjà retirée.")
            if archived
            else _("Cette preuve n'est pas retirée.")
        )
    locked.is_archived = archived
    locked.updated_by = actor.user
    locked.save(update_fields=["is_archived", "updated_by", "updated_at"])
    action = AuditAction.EVIDENCE_ARCHIVED if archived else AuditAction.EVIDENCE_RESTORED
    _audit(action, actor, locked, "preuve d'audit", _evidence_changes(locked))
    return locked


class EvidenceIntegrityError(AuditError):
    """Le fichier stocké ne correspond plus à l'empreinte enregistrée."""


@transaction.atomic
def open_evidence(*, actor: Membership, evidence: AuditEvidence):
    """
    Ouvre le fichier d'une preuve pour téléchargement (EF-73 CA3), après avoir vérifié
    la permission et l'intégrité (SHA-256). Chaque téléchargement est tracé.
    """
    require_permission(actor, Perm.AUDITS_EVIDENCE_DOWNLOAD)
    evidence = (
        AuditEvidence.objects.filter(pk=evidence.pk, organization_id=actor.organization_id)
        .select_related("finding")
        .first()
    )
    if evidence is None:
        raise PermissionDenied
    try:
        actual = evidence_files.stored_sha256(evidence.storage_name)
    except (OSError, evidence_files.InvalidFile) as error:
        logger.error(_("Preuve %s : fichier illisible ou absent."), evidence.pk)
        raise EvidenceIntegrityError(
            _("Le fichier de cette preuve est introuvable. Prévenez l'administrateur.")
        ) from error
    if actual != evidence.sha256:
        logger.error(
            _("Preuve %s : empreinte SHA-256 différente de l'enregistrement."), evidence.pk
        )
        raise EvidenceIntegrityError(
            _(
                "Le fichier de cette preuve a été altéré : il n'est pas transmis. "
                "Prévenez l'administrateur."
            )
        )
    _audit(
        AuditAction.EVIDENCE_DOWNLOADED,
        actor,
        evidence,
        "preuve d'audit",
        _evidence_changes(evidence),
    )
    return evidence, evidence_files.storage().open(evidence.storage_name, "rb")


# --------------------------------------------------------------------------- #
# Suivi des non-conformités (EF-74, ISO/IEC 27001 §10.2)                      #
# --------------------------------------------------------------------------- #
#
# Séparation des tâches : l'organisation auditée (RSSI, risk manager : permission
# treatment.edit) analyse la cause et choisit les actions correctives ; l'auditeur
# (audits.manage) vérifie leur efficacité et clôt. Le suivi continue après la clôture
# de la campagne (RM-9) : seules les campagnes et constats archivés l'arrêtent.

CORRECTIVE_FIELDS = ("root_cause", "measures")
NC_CLOSE_FIELDS = ("comment",)
DEFAULT_MEASURE_DELAY = datetime.timedelta(days=90)


def _lock_nonconformity(actor: Membership, finding: AuditFinding) -> AuditFinding:
    campaign, finding = _lock_finding(actor, finding)
    if campaign.is_archived:
        raise AuditError(_("Cette campagne est archivée : le suivi est suspendu."))
    if finding.is_archived:
        raise AuditError(_("Ce constat est archivé : le suivi est suspendu."))
    if not finding.is_nonconformity:
        raise AuditError(_("Seule une non-conformité fait l'objet d'un suivi."))
    if finding.nc_status == NcStatus.CLOSED:
        raise AuditError(_("Cette non-conformité est close."))
    return finding


def _check_corrective_measures(actor: Membership, measures, current_ids) -> list:
    measures = list(measures or [])
    ids = {m.pk for m in measures}
    found = list(SecurityMeasure.objects.filter(pk__in=ids, organization_id=actor.organization_id))
    if len(found) != len(ids):
        raise PermissionDenied  # mesure d'une autre organisation : identifiant forgé
    if any(m.is_archived and m.pk not in current_ids for m in found):
        raise AuditError(_("Une mesure archivée ne peut pas être choisie comme action corrective."))
    return found


@transaction.atomic
def define_corrective_action(*, actor: Membership, finding: AuditFinding, data: dict):
    """Cause et actions correctives (mesures du plan de traitement) : EF-74 CA2."""
    require_permission(actor, Perm.TREATMENT_EDIT)
    finding = _lock_nonconformity(actor, finding)
    data = _whitelist(data, CORRECTIVE_FIELDS)
    current = list(finding.measures.all())
    root_cause = data.get("root_cause", finding.root_cause) or ""
    if not root_cause:
        raise AuditError(_("Analysez la cause de la non-conformité."))
    measures = _check_corrective_measures(
        actor, data.get("measures", current), {m.pk for m in current}
    )
    if not measures:
        raise AuditError(_("Choisissez au moins une mesure du plan de traitement."))
    before = finding.nc_status
    finding.root_cause = root_cause
    finding.nc_status = NcStatus.ACTION_DEFINED
    finding.updated_by = actor.user
    finding.save(update_fields=["root_cause", "nc_status", "updated_by", "updated_at"])
    finding.measures.set(measures)
    _audit(
        AuditAction.NC_ACTION_DEFINED,
        actor,
        finding,
        "non-conformité",
        {
            "constat": finding.reference,
            "statut": _transition(NcStatus(before), NcStatus(finding.nc_status)),
            "mesures": sorted(m.reference for m in measures),
        },
    )
    return finding


@transaction.atomic
def create_measure_for_nonconformity(*, actor: Membership, finding: AuditFinding):
    """
    Crée en un clic une mesure pour la non-conformité et l'y associe (EF-74 CA2, comme
    EF-41 CA3). Valeurs proposées, à compléter ensuite : intitulé du constat, responsable
    = l'auteur, échéance à 90 jours, type « Protection ».
    """
    require_permission(actor, Perm.TREATMENT_EDIT)
    finding = _lock_nonconformity(actor, finding)
    campaign = finding.campaign
    try:
        measure = treatment_services.create_measure(
            actor=actor,
            data={
                "title": f"{finding.reference} — {finding.title}"[:200],
                "description": (
                    f"Action corrective de la non-conformité {finding.reference} "
                    f"(campagne « {campaign} »)."
                ),
                "measure_type": MeasureType.PROTECTION,
                "owner": actor,
                "due_date": timezone.localdate() + DEFAULT_MEASURE_DELAY,
            },
        )
    except treatment_services.MeasureError as error:
        raise AuditError(str(error)) from error
    finding.measures.add(measure)
    finding.updated_by = actor.user
    finding.save(update_fields=["updated_by", "updated_at"])
    _audit(
        AuditAction.NC_MEASURE_CREATED,
        actor,
        finding,
        "non-conformité",
        {"constat": finding.reference, "mesures": [measure.reference]},
    )
    return measure


def closure_blockers(finding: AuditFinding) -> list[str]:
    """
    RM-12 : une non-conformité se clôt quand ses actions correctives sont réalisées :
    au moins une mesure terminée, aucune encore à faire ou en cours (mesures archivées
    ignorées). Renvoie les raisons qui empêchent la clôture (liste vide : possible).
    """
    if finding.nc_status != NcStatus.ACTION_DEFINED:
        return [_("Définissez d'abord la cause et les actions correctives.")]
    measures = [m for m in finding.measures.all() if not m.is_archived]
    pending = [m for m in measures if m.status in (MeasureStatus.TODO, MeasureStatus.IN_PROGRESS)]
    reasons = []
    if pending:
        refs = ", ".join(sorted(m.reference for m in pending))
        reasons.append(_("Actions correctives non terminées : %(refs)s.") % {"refs": refs})
    elif not any(m.status == MeasureStatus.DONE for m in measures):
        reasons.append(_("Aucune action corrective n'est terminée (abandonnées ou archivées)."))
    return reasons


@transaction.atomic
def close_nonconformity(*, actor: Membership, finding: AuditFinding, data: dict):
    """Clôture après vérification de l'efficacité (EF-74 CA3) : auditeur ou RSSI."""
    require_permission(actor, Perm.AUDITS_MANAGE)
    finding = _lock_nonconformity(actor, finding)
    data = _whitelist(data, NC_CLOSE_FIELDS)
    comment = data.get("comment") or ""
    if not comment:
        raise AuditError(_("Décrivez la vérification de l'efficacité des actions correctives."))
    blockers = closure_blockers(finding)
    if blockers:
        raise AuditError(" ".join(blockers))
    finding.nc_status = NcStatus.CLOSED
    finding.nc_closure_comment = comment
    finding.nc_closed_at = timezone.now()
    finding.nc_closed_by = actor.user
    finding.updated_by = actor.user
    finding.save(
        update_fields=[
            "nc_status",
            "nc_closure_comment",
            "nc_closed_at",
            "nc_closed_by",
            "updated_by",
            "updated_at",
        ]
    )
    _audit(
        AuditAction.NC_CLOSED,
        actor,
        finding,
        "non-conformité",
        {"constat": finding.reference, "statut": NcStatus(finding.nc_status).label},
    )
    return finding
