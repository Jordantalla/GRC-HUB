"""
Règles métier des études de risques et du registre des risques
(EF-10, EF-11, EF-12, EF-24, EF-31 CA1, RM-1, RM-4, RM-8).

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
from django.db.models import ProtectedError
from django.utils import timezone
from django.utils.translation import gettext as _

from apps.audit_log.models import AuditAction
from apps.audit_log.services import record_event
from apps.locking import lock_one
from apps.organizations.models import Membership
from apps.organizations.permissions import Perm, require_permission

from . import risks as rules
from . import scales
from .models import (
    RatingScaleSet,
    Risk,
    RiskStudy,
    StudyMethod,
    StudyStatus,
    TreatmentStrategy,
)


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
    locked = lock_one(RiskStudy.objects.filter(pk=study.pk, organization_id=actor.organization_id))
    if locked is None:
        raise PermissionDenied  # ne devrait jamais arriver : les sélecteurs filtrent déjà
    return locked


def lock_editable_study(actor: Membership, study: RiskStudy, *, method: str | None) -> RiskStudy:
    """
    Pour les méthodes (ateliers EBIOS RM, scénarios MEHARI...) : vérifie le droit de
    modifier, relit et verrouille l'étude, et refuse si elle est figée, archivée, ou
    conduite selon une AUTRE méthode (un scénario MEHARI n'a rien à faire dans une
    étude EBIOS RM). À appeler dans une transaction, AVANT toute modification.
    method=None : élément commun à toutes les méthodes (contexte de l'assistant).
    """
    require_permission(actor, Perm.STUDY_EDIT)
    study = _lock(actor, study)
    if method is not None and study.method != method:
        raise PermissionDenied  # les pages filtrent déjà : requête forgée
    _ensure_editable(study)
    return study


def _ensure_editable(study: RiskStudy) -> None:
    if study.status == StudyStatus.VALIDATED:
        raise StudyError(
            _(
                "Cette étude est validée : elle est figée. "
                "Créez une nouvelle version pour la faire évoluer."
            )
        )
    if study.is_archived:
        raise StudyError(_("Cette étude est archivée. Restaurez-la avant de la modifier."))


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
        raise StudyError(_("Une étude porte déjà ce nom dans votre organisation."))


def _clean_name(name: str) -> str:
    name = (name or "").strip()
    if not name:
        raise StudyError(_("Le nom de l'étude est obligatoire."))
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
def create_study(
    *, actor: Membership, name: str, scope: str = "", method: str = StudyMethod.EBIOS_RM
) -> RiskStudy:
    """
    Crée une étude (brouillon, version 1) avec les échelles par défaut. La méthode
    est choisie à la création et ne change plus : le contenu en dépend.
    """
    require_permission(actor, Perm.STUDY_EDIT)
    if method not in StudyMethod.values:
        raise StudyError(_("Méthode d'analyse inconnue."))
    name = _clean_name(name)
    _ensure_name_available(actor, name, version=1)
    study = RiskStudy.objects.create(
        organization=actor.organization,
        name=name,
        scope=(scope or "").strip(),
        method=method,
        created_by=actor.user,
        updated_by=actor.user,
    )
    RatingScaleSet.objects.create(study=study, **scales.default_scales())
    _audit(
        AuditAction.STUDY_CREATED,
        actor,
        study,
        {"version": 1, "methode": StudyMethod(study.method).label},
    )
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
            "gravity_levels": scales.validate_levels(gravity_levels, scale_name=_("gravité")),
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
        # La matrice a pu changer : les niveaux STOCKÉS des risques sont recalculés.
        for risk in Risk.objects.filter(study=study).select_for_update():
            if _refresh_levels(risk, scale_set):
                risk.save()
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
        raise StudyError(_("Cette étude est déjà démarrée."))
    study.status = StudyStatus.IN_PROGRESS
    _touch(study, actor, ["status"])
    _audit(AuditAction.STUDY_STARTED, actor, study, {"statut": StudyStatus(study.status).label})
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
        raise StudyError(_("Seule une étude en cours peut être validée. Démarrez-la d'abord."))
    study.status = StudyStatus.VALIDATED
    study.validated_by = actor.user
    study.validated_at = timezone.now()
    _touch(study, actor, ["status", "validated_by", "validated_at"])
    _audit(AuditAction.STUDY_VALIDATED, actor, study, {"statut": StudyStatus(study.status).label})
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
        raise StudyError(
            _("Une nouvelle version ne peut être créée qu'à partir d'une étude validée.")
        )
    if source.is_archived:
        raise StudyError(_("Cette étude est archivée. Restaurez-la d'abord."))
    if RiskStudy.objects.filter(previous_version=source).exists():
        raise StudyError(_("Une version suivante de cette étude existe déjà."))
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
        raise StudyError(_("Une version suivante de cette étude existe déjà.")) from error

    source_scales = source.scales
    RatingScaleSet.objects.create(
        study=new_study,
        gravity_levels=source_scales.gravity_levels,
        likelihood_levels=source_scales.likelihood_levels,
        matrix=source_scales.matrix,
        acceptance_threshold=source_scales.acceptance_threshold,
    )
    # Registre des risques : même numéro (R1, R2...) dans la nouvelle version, ce
    # qui permet aux méthodes de relier leurs propres objets aux risques copiés.
    for old in Risk.objects.filter(study=source).order_by("number"):
        Risk.objects.create(
            **{
                f.name: getattr(old, f.name)
                for f in Risk._meta.concrete_fields
                if f.name in RISK_COPIED_FIELDS
            },
            organization=new_study.organization,
            study=new_study,
            created_by=actor.user,
            updated_by=actor.user,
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
        raise StudyError(_("Cette étude est déjà archivée."))
    study.is_archived = True
    _touch(study, actor, ["is_archived"])
    _audit(AuditAction.STUDY_ARCHIVED, actor, study)
    return study


@transaction.atomic
def restore_study(*, actor: Membership, study: RiskStudy) -> RiskStudy:
    require_permission(actor, Perm.STUDY_EDIT)
    study = _lock(actor, study)
    if not study.is_archived:
        raise StudyError(_("Cette étude n'est pas archivée."))
    study.is_archived = False
    _touch(study, actor, ["is_archived"])
    _audit(AuditAction.STUDY_RESTORED, actor, study)
    return study


# --------------------------------------------------------------------------- #
# Registre des risques                                                        #
# --------------------------------------------------------------------------- #

# Champs saisis par l'analyste (LISTE BLANCHE) ; les autres sont calculés.
RISK_EDITABLE_FIELDS = (
    "owner",
    "likelihood_override",
    "override_justification",
    "treatment_strategy",
    "treatment_justification",
    "residual_gravity",
    "residual_likelihood",
    "residual_justification",
)
RISK_COPIED_FIELDS = (
    "number",
    "name",
    "gravity",
    "computed_likelihood",
    "likelihood",
    "level",
    "is_archived",
    "residual_level",
    *RISK_EDITABLE_FIELDS,
)


def _refresh_levels(risk: Risk, scale_set: RatingScaleSet) -> bool:
    """
    Recalcule les valeurs dérivées (vraisemblance effective, niveaux).
    Renvoie True si quelque chose a changé.
    """
    before = (risk.likelihood, risk.level, risk.residual_level)
    risk.likelihood = rules.effective_likelihood(risk.computed_likelihood, risk.likelihood_override)
    level = rules.level_or_none(scale_set.matrix, risk.gravity, risk.likelihood)
    risk.level = level or ""
    residual = rules.level_or_none(
        scale_set.matrix, risk.residual_gravity, risk.residual_likelihood
    )
    risk.residual_level = residual or ""
    return before != (risk.likelihood, risk.level, risk.residual_level)


def _residual_still_valid(risk: Risk) -> bool:
    """L'évaluation résiduelle ne peut pas dépasser une évaluation initiale qui a baissé."""
    if risk.residual_gravity is None:
        return True
    return (
        risk.likelihood is not None
        and risk.residual_gravity <= risk.gravity
        and risk.residual_likelihood <= risk.likelihood
    )


def create_method_risk(
    *, actor: Membership, study: RiskStudy, name: str, gravity: int, computed_likelihood
) -> Risk:
    """
    Crée un risque à partir de l'évaluation d'une méthode (EBIOS RM...).
    À appeler DANS la transaction de la méthode, étude déjà verrouillée ; la trace
    d'audit est écrite par l'appelant (une seule pour toute la mise à jour).
    """
    # Risques retirés compris : un numéro n'est JAMAIS réutilisé dans une étude.
    last = Risk.all_objects.filter(study=study).order_by("-number").first()
    risk = Risk(
        organization=study.organization,
        study=study,
        number=(last.number + 1) if last else 1,
        name=name[:200],
        gravity=gravity,
        computed_likelihood=computed_likelihood,
        created_by=actor.user,
        updated_by=actor.user,
    )
    _refresh_levels(risk, study.scales)
    risk.save()
    return risk


def refresh_method_risk(
    *, actor: Membership, risk: Risk, name: str, gravity: int, computed_likelihood
) -> list[str]:
    """
    Met à jour l'évaluation initiale d'un risque depuis sa méthode. Renvoie les
    changements (texte lisible) ; une évaluation résiduelle devenue incohérente est
    effacée et signalée (sa justification est conservée pour être revue).
    """
    changes = []
    if risk.name != name[:200]:
        risk.name = name[:200]
        changes.append("intitulé")
    if risk.gravity != gravity:
        changes.append(f"gravité G{risk.gravity} → G{gravity}")
        risk.gravity = gravity
    if risk.computed_likelihood != computed_likelihood:
        old = f"V{risk.computed_likelihood}" if risk.computed_likelihood else "non évaluée"
        new = f"V{computed_likelihood}" if computed_likelihood else "non évaluée"
        changes.append(f"vraisemblance calculée {old} → {new}")
        risk.computed_likelihood = computed_likelihood
    _refresh_levels(risk, risk.study.scales)
    if not _residual_still_valid(risk):
        risk.residual_gravity = risk.residual_likelihood = None
        risk.residual_level = ""
        changes.append("évaluation résiduelle à refaire")
    if changes:
        risk.updated_by = actor.user
        risk.save()
    return changes


def withdraw_method_risk(*, actor: Membership, risk: Risk) -> bool:
    """
    Retire un risque du registre (son scénario n'existe plus). Le risque est SUPPRIMÉ,
    sauf s'il est référencé par une donnée protégée (acceptation formelle, en ajout
    seul) : il est alors ARCHIVÉ pour conserver la preuve. Renvoie True si archivé.
    À appeler dans la transaction de la méthode, étude déjà verrouillée.
    """
    try:
        with transaction.atomic():  # point de sauvegarde : l'échec n'annule que ceci
            risk.delete()
    except ProtectedError:
        risk.is_archived = True
        risk.updated_by = actor.user
        risk.save(update_fields=["is_archived", "updated_by", "updated_at"])
        return True
    return False


@transaction.atomic
def update_risk(*, actor: Membership, study: RiskStudy, risk: Risk, data: dict) -> Risk:
    """Saisie de l'analyste : vraisemblance retenue, traitement, évaluation résiduelle."""
    require_permission(actor, Perm.STUDY_EDIT)
    study = _lock(actor, study)
    _ensure_editable(study)
    risk = lock_one(Risk.objects.filter(study=study, pk=risk.pk))
    if risk is None:
        raise PermissionDenied
    unexpected = set(data) - set(RISK_EDITABLE_FIELDS)
    if unexpected:
        raise PermissionDenied(f"Champs non autorisés : {sorted(unexpected)}")
    data = {
        key: (value.strip() if isinstance(value, str) else value) for key, value in data.items()
    }
    merged = {f: data.get(f, getattr(risk, f)) for f in RISK_EDITABLE_FIELDS}
    try:
        rules.check_override(merged["likelihood_override"], merged["override_justification"])
        likelihood = rules.effective_likelihood(
            risk.computed_likelihood, merged["likelihood_override"]
        )
        rules.check_strategy(
            merged["treatment_strategy"],
            merged["treatment_justification"],
            TreatmentStrategy.values,
        )
        rules.check_residual(
            gravity=risk.gravity,
            likelihood=likelihood,
            residual_gravity=merged["residual_gravity"],
            residual_likelihood=merged["residual_likelihood"],
            justification=merged["residual_justification"],
        )
    except rules.RiskRuleError as error:
        raise StudyError(str(error)) from error

    changed = [f for f in RISK_EDITABLE_FIELDS if getattr(risk, f) != merged[f]]
    if not changed:
        return risk
    for field in changed:
        setattr(risk, field, merged[field])
    _refresh_levels(risk, study.scales)
    risk.updated_by = actor.user
    risk.save()
    record_event(
        action=AuditAction.RISK_UPDATED,
        actor=actor.user,
        organization=actor.organization,
        target=risk,
        target_repr=str(risk),
        changes={
            "element": "risque",
            "champs": [str(Risk._meta.get_field(f).verbose_name) for f in changed],
        },
    )
    return risk
