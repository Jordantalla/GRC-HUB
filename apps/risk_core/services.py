"""
Règles métier des études de risques (EF-10, EF-11, RM-8).

Même schéma que apps/organizations/services.py — chaque fonction :
1. vérifie la permission de l'ACTEUR (défense en profondeur) ;
2. RELIT l'étude en la verrouillant (select_for_update) : les contrôles portent
   sur l'état réel en base, pas sur une copie peut-être périmée chargée par la vue
   (évite les situations « vérifié puis modifié entre-temps », dites TOCTOU) ;
3. applique les règles métier ;
4. trace l'action dans le journal d'audit, dans la même transaction.

Un refus métier lève StudyError (message destiné à l'utilisateur) ; un refus de
droits lève PermissionDenied (page 403).
"""

from collections.abc import Callable

from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.audit_log.models import AuditAction
from apps.audit_log.services import record_event
from apps.organizations.models import Membership
from apps.organizations.permissions import Perm, require_permission

from . import scales
from .models import RatingScaleSet, RiskStudy, StudyStatus


class StudyError(Exception):
    """Erreur métier compréhensible par l'utilisateur (affichée telle quelle)."""


# --------------------------------------------------------------------------- #
# Copie du contenu des méthodes lors d'une nouvelle version                   #
# --------------------------------------------------------------------------- #
# Le noyau ne connaît PAS les méthodes (EBIOS RM, MEHARI...) : il ne les importe
# jamais. Chaque méthode ENREGISTRE ici une fonction qui copie son propre contenu
# (voir apps/ebios/apps.py). Le noyau reste ainsi indépendant (ADR-002).
VersionCopier = Callable[[RiskStudy, RiskStudy, Membership], None]
_version_copiers: list[VersionCopier] = []


def register_version_copier(copier: VersionCopier) -> None:
    """Enregistre une fonction copier(source, nouvelle_etude, acteur)."""
    if copier not in _version_copiers:  # idempotent : pas de double copie
        _version_copiers.append(copier)


# --------------------------------------------------------------------------- #
# Outils internes                                                             #
# --------------------------------------------------------------------------- #


def _lock(actor: Membership, study: RiskStudy) -> RiskStudy:
    """Relit et verrouille l'étude, en vérifiant qu'elle appartient à l'organisation de l'acteur."""
    locked = (
        RiskStudy.objects.select_for_update()
        .filter(pk=study.pk, organization_id=actor.organization_id)
        .first()
    )
    if locked is None:
        raise PermissionDenied  # ne devrait jamais arriver : les sélecteurs filtrent déjà
    return locked


def lock_editable_study(actor: Membership, study: RiskStudy) -> RiskStudy:
    """
    Pour les méthodes (ateliers EBIOS RM...) : vérifie le droit de modifier, relit
    et verrouille l'étude, et refuse si elle est figée ou archivée. À appeler dans
    une transaction, AVANT toute modification du contenu de l'étude.
    """
    require_permission(actor, Perm.STUDY_EDIT)
    study = _lock(actor, study)
    _ensure_editable(study)
    return study


def _ensure_editable(study: RiskStudy) -> None:
    if study.status == StudyStatus.VALIDATED:
        raise StudyError(
            "Cette étude est validée : elle est figée. "
            "Créez une nouvelle version pour la faire évoluer."
        )
    if study.is_archived:
        raise StudyError("Cette étude est archivée. Restaurez-la avant de la modifier.")


def _ensure_name_available(actor: Membership, name: str, version: int, exclude=None) -> None:
    """
    Refuse deux études de même nom (et même version) dans une organisation, sans
    tenir compte des majuscules : « Étude » et « étude » sont le même nom.

    La comparaison est faite en Python (casefold) et non par la base : sous
    SQLite, « name__iexact » n'ignore la casse que pour les lettres ASCII, et
    laisserait passer « Étude » / « étude » (bogue détecté par les tests).
    Le volume d'études par organisation est faible : ce choix reste performant.
    """
    others = RiskStudy.objects.filter(organization_id=actor.organization_id, version=version)
    if exclude is not None:
        others = others.exclude(pk=exclude.pk)
    wanted = name.casefold()
    if any(other.casefold() == wanted for other in others.values_list("name", flat=True)):
        raise StudyError("Une étude porte déjà ce nom dans votre organisation.")


def _clean_name(name: str) -> str:
    name = (name or "").strip()
    if not name:
        raise StudyError("Le nom de l'étude est obligatoire.")
    return name


def _audit(action: AuditAction, actor: Membership, study: RiskStudy, changes: dict | None = None):
    record_event(
        action=action,
        actor=actor.user,
        organization=actor.organization,
        target=study,
        target_repr=str(study),
        changes=changes or {},
    )


def _touch(study: RiskStudy, actor: Membership, fields: list[str]) -> None:
    """Enregistre les champs modifiés + qui a modifié (updated_at est automatique)."""
    study.updated_by = actor.user
    study.save(update_fields=[*fields, "updated_by", "updated_at"])


# --------------------------------------------------------------------------- #
# Création et modification                                                    #
# --------------------------------------------------------------------------- #


@transaction.atomic
def create_study(*, actor: Membership, name: str, scope: str = "") -> RiskStudy:
    """Crée une étude (brouillon, version 1) avec les échelles par défaut."""
    require_permission(actor, Perm.STUDY_EDIT)
    name = _clean_name(name)
    _ensure_name_available(actor, name, version=1)
    study = RiskStudy.objects.create(
        organization=actor.organization,
        name=name,
        scope=(scope or "").strip(),
        created_by=actor.user,
        updated_by=actor.user,
    )
    RatingScaleSet.objects.create(study=study, **scales.default_scales())
    _audit(AuditAction.STUDY_CREATED, actor, study, {"version": 1})
    return study


@transaction.atomic
def update_study(*, actor: Membership, study: RiskStudy, name: str, scope: str) -> RiskStudy:
    require_permission(actor, Perm.STUDY_EDIT)
    study = _lock(actor, study)
    _ensure_editable(study)
    name, scope = _clean_name(name), (scope or "").strip()
    _ensure_name_available(actor, name, study.version, exclude=study)

    changed = []
    if name != study.name:
        study.name = name
        changed.append("nom")
    if scope != study.scope:
        study.scope = scope
        changed.append("périmètre")
    if changed:  # rien à tracer si rien n'a changé
        _touch(study, actor, ["name", "scope"])
        _audit(AuditAction.STUDY_UPDATED, actor, study, {"champs": changed})
    return study


@transaction.atomic
def update_scales(
    *,
    actor: Membership,
    study: RiskStudy,
    gravity_levels,
    likelihood_levels,
    matrix,
    acceptance_threshold,
) -> RatingScaleSet:
    """Modifie les échelles et la matrice (EF-11) après validation complète."""
    require_permission(actor, Perm.STUDY_EDIT)
    study = _lock(actor, study)
    _ensure_editable(study)
    try:
        new_values = {
            "gravity_levels": scales.validate_levels(gravity_levels, scale_name="gravité"),
            "likelihood_levels": scales.validate_levels(
                likelihood_levels, scale_name="vraisemblance"
            ),
            "matrix": scales.validate_matrix(matrix),
            "acceptance_threshold": scales.validate_threshold(acceptance_threshold),
        }
    except scales.ScaleError as error:
        raise StudyError(str(error)) from error

    scale_set = RatingScaleSet.objects.select_for_update().get(study=study)
    labels = {
        "gravity_levels": "échelle de gravité",
        "likelihood_levels": "échelle de vraisemblance",
        "matrix": "matrice de risque",
        "acceptance_threshold": "seuil d'acceptation",
    }
    changed = [labels[f] for f, value in new_values.items() if getattr(scale_set, f) != value]
    if changed:
        for field, value in new_values.items():
            setattr(scale_set, field, value)
        scale_set.save()
        _touch(study, actor, [])
        _audit(AuditAction.STUDY_SCALES_UPDATED, actor, study, {"champs": changed})
    return scale_set


# --------------------------------------------------------------------------- #
# Cycle de vie                                                                #
# --------------------------------------------------------------------------- #


@transaction.atomic
def start_study(*, actor: Membership, study: RiskStudy) -> RiskStudy:
    """Brouillon -> En cours : le cadrage (échelles) est jugé prêt."""
    require_permission(actor, Perm.STUDY_EDIT)
    study = _lock(actor, study)
    _ensure_editable(study)
    if study.status != StudyStatus.DRAFT:
        raise StudyError("Cette étude est déjà démarrée.")
    study.status = StudyStatus.IN_PROGRESS
    _touch(study, actor, ["status"])
    _audit(AuditAction.STUDY_STARTED, actor, study, {"statut": study.get_status_display()})
    return study


@transaction.atomic
def validate_study(*, actor: Membership, study: RiskStudy) -> RiskStudy:
    """
    Validation par le RSSI : l'étude devient FIGÉE (RM-8). Son contenu sert alors
    de référence (preuve pour un audit ISO 27001, par exemple).
    """
    require_permission(actor, Perm.STUDY_VALIDATE)
    study = _lock(actor, study)
    _ensure_editable(study)  # refuse aussi une double validation
    if study.status != StudyStatus.IN_PROGRESS:
        raise StudyError("Seule une étude en cours peut être validée. Démarrez-la d'abord.")
    study.status = StudyStatus.VALIDATED
    study.validated_by = actor.user
    study.validated_at = timezone.now()
    _touch(study, actor, ["status", "validated_by", "validated_at"])
    _audit(AuditAction.STUDY_VALIDATED, actor, study, {"statut": study.get_status_display()})
    return study


@transaction.atomic
def create_new_version(*, actor: Membership, study: RiskStudy) -> RiskStudy:
    """
    Crée la version suivante d'une étude VALIDÉE (RM-8 : on ne modifie jamais une
    étude validée, on en crée une copie de travail).

    Le contenu des méthodes (ateliers EBIOS RM...) est copié par les fonctions
    enregistrées avec register_version_copier().
    """
    require_permission(actor, Perm.STUDY_EDIT)
    source = _lock(actor, study)
    if source.status != StudyStatus.VALIDATED:
        raise StudyError("Une nouvelle version ne peut être créée qu'à partir d'une étude validée.")
    if source.is_archived:
        raise StudyError("Cette étude est archivée. Restaurez-la d'abord.")
    if RiskStudy.objects.filter(previous_version=source).exists():
        raise StudyError("Une version suivante de cette étude existe déjà.")
    _ensure_name_available(actor, source.name, source.version + 1)

    try:
        # Point de sauvegarde (savepoint) : si la base refuse l'insertion (deux
        # demandes simultanées), seule cette partie est annulée, puis on renvoie
        # un message clair au lieu d'une erreur technique.
        with transaction.atomic():
            new_study = RiskStudy.objects.create(
                organization=source.organization,
                name=source.name,
                scope=source.scope,
                method=source.method,
                version=source.version + 1,
                previous_version=source,
                created_by=actor.user,
                updated_by=actor.user,
            )
    except IntegrityError as error:
        raise StudyError("Une version suivante de cette étude existe déjà.") from error

    source_scales = source.scales
    RatingScaleSet.objects.create(
        study=new_study,
        gravity_levels=source_scales.gravity_levels,
        likelihood_levels=source_scales.likelihood_levels,
        matrix=source_scales.matrix,
        acceptance_threshold=source_scales.acceptance_threshold,
    )
    # Copie du contenu des méthodes (ateliers...), dans la MÊME transaction :
    # si une copie échoue, la nouvelle version n'est pas créée du tout.
    for copier in _version_copiers:
        copier(source, new_study, actor)
    _audit(
        AuditAction.STUDY_VERSION_CREATED,
        actor,
        new_study,
        {"version": new_study.version, "version_precedente": source.version},
    )
    return new_study


@transaction.atomic
def archive_study(*, actor: Membership, study: RiskStudy) -> RiskStudy:
    """Suppression LOGIQUE (ENF-SEC-8) : l'étude est masquée, jamais effacée."""
    require_permission(actor, Perm.STUDY_EDIT)
    study = _lock(actor, study)
    if study.is_archived:
        raise StudyError("Cette étude est déjà archivée.")
    study.is_archived = True
    _touch(study, actor, ["is_archived"])
    _audit(AuditAction.STUDY_ARCHIVED, actor, study)
    return study


@transaction.atomic
def restore_study(*, actor: Membership, study: RiskStudy) -> RiskStudy:
    require_permission(actor, Perm.STUDY_EDIT)
    study = _lock(actor, study)
    if not study.is_archived:
        raise StudyError("Cette étude n'est pas archivée.")
    study.is_archived = False
    _touch(study, actor, ["is_archived"])
    _audit(AuditAction.STUDY_RESTORED, actor, study)
    return study
