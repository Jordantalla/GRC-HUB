"""
Règles métier de l'atelier 1 (EF-20).

Toute modification :
1. passe par risk_core.services.lock_editable_study() : droit de modifier,
   étude relue et verrouillée, refus si elle est validée (figée) ou archivée ;
2. n'accepte que les champs de la liste blanche (kinds.py) ;
3. vérifie que chaque élément lié (mission, valeur métier...) appartient à la
   MÊME étude : impossible de rattacher un élément d'une autre étude ou d'une
   autre organisation, même en forgeant la requête (anti-IDOR) ;
4. est tracée dans le journal d'audit, dans la même transaction.
"""

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import ProtectedError

from apps.audit_log.models import AuditAction
from apps.audit_log.services import record_event
from apps.organizations.models import Membership
from apps.risk_core.models import RiskStudy
from apps.risk_core.scales import LEVEL_COUNT
from apps.risk_core.services import StudyError, lock_editable_study

from .kinds import KINDS, ItemKind
from .models import (
    BusinessValue,
    FearedEvent,
    ImpactCategory,
    Mission,
    SecurityBaselineItem,
    SupportingAsset,
)

# Champs gérés par le système, jamais par l'utilisateur.
_SYSTEM_FIELDS = ["id", "organization", "study", "created_by", "updated_by", "is_archived"]


# --------------------------------------------------------------------------- #
# Contrôles                                                                   #
# --------------------------------------------------------------------------- #


def _check_fields(kind: ItemKind, data: dict) -> None:
    unexpected = set(data) - set(kind.fields)
    if unexpected:
        # Erreur de programmation ou requête forgée : on refuse sans détailler.
        raise PermissionDenied(f"Champs non autorisés : {sorted(unexpected)}")


def _check_relations(kind: ItemKind, study: RiskStudy, data: dict) -> None:
    """Chaque élément lié doit appartenir à la même étude."""
    for field in kind.foreign_keys:
        related = data.get(field)
        if related is not None and related.study_id != study.id:
            raise PermissionDenied("Élément lié appartenant à une autre étude.")
    for field in kind.many_to_many:
        for related in data.get(field) or []:
            if related.study_id != study.id:
                raise PermissionDenied("Élément lié appartenant à une autre étude.")


def _check_feared_event(data: dict) -> None:
    gravity = data.get("gravity")
    if isinstance(gravity, bool) or not isinstance(gravity, int):
        raise StudyError("La gravité doit être un niveau de l'échelle (G1 à G4).")
    if not 1 <= gravity <= LEVEL_COUNT:
        raise StudyError("La gravité doit être un niveau de l'échelle (G1 à G4).")
    categories = data.get("impact_categories") or []
    if not isinstance(categories, list) or not set(categories) <= set(ImpactCategory.values):
        raise StudyError("Catégorie d'impact inconnue.")
    if not categories:
        raise StudyError("Indiquez au moins une catégorie d'impact.")
    # Ordre stable et sans doublon, quel que soit l'ordre de saisie
    data["impact_categories"] = [c for c in ImpactCategory.values if c in categories]


def _check_unique_name(kind: ItemKind, study: RiskStudy, name: str, exclude=None) -> None:
    """Pas deux éléments de même nom dans une étude (comparaison Unicode : casefold)."""
    if not kind.unique_name:
        return
    others = kind.model.objects.filter(study=study)
    if exclude is not None:
        others = others.exclude(pk=exclude.pk)
    wanted = name.strip().casefold()
    if any(other.casefold() == wanted for other in others.values_list("name", flat=True)):
        raise StudyError(f"Un élément « {name.strip()} » existe déjà dans cette étude.")


def _full_clean(item) -> None:
    """Validation du modèle (longueurs, choix autorisés) : défense en profondeur."""
    try:
        item.full_clean(exclude=_SYSTEM_FIELDS)
    except ValidationError as error:
        raise StudyError(" ".join(error.messages)) from error


def _validate(kind: ItemKind, study: RiskStudy, data: dict, exclude=None) -> dict:
    data = dict(data)  # copie : on ne modifie jamais le dictionnaire de l'appelant
    _check_fields(kind, data)
    _check_relations(kind, study, data)
    if kind.model is FearedEvent:
        _check_feared_event(data)
    if kind.unique_name:
        _check_unique_name(kind, study, data.get("name", ""), exclude=exclude)
    return data


def _audit(action: AuditAction, actor: Membership, item, kind: ItemKind, changes: dict):
    record_event(
        action=action,
        actor=actor.user,
        organization=actor.organization,
        target=item,
        target_repr=str(item),
        changes={"element": kind.label, **changes},
    )


def _assign(item, kind: ItemKind, data: dict) -> list[str]:
    """Affecte les champs simples ; renvoie la liste des champs réellement modifiés."""
    changed = []
    missing = object()  # valeur « absente », différente de toute valeur réelle (même None)
    for field, value in data.items():
        if field in kind.many_to_many:
            continue
        # getattr(..., missing) : sur un objet neuf, lire une relation encore vide lève
        # RelatedObjectDoesNotExist (sous-classe d'AttributeError) ; on la traite comme absente.
        if getattr(item, field, missing) != value:
            setattr(item, field, value)
            changed.append(field)
    return changed


def _verbose(kind: ItemKind, fields: list[str]) -> list[str]:
    return [str(kind.model._meta.get_field(f).verbose_name) for f in fields]


# --------------------------------------------------------------------------- #
# Création, modification, suppression                                        #
# --------------------------------------------------------------------------- #


def get_item(kind: ItemKind, study: RiskStudy, item_id, *, for_update: bool = False):
    """Un élément PRÉCIS, uniquement s'il appartient à cette étude (et organisation)."""
    queryset = kind.model.objects.filter(
        study=study, organization_id=study.organization_id, id=item_id
    )
    if for_update:
        queryset = queryset.select_for_update()
    return queryset.first()


@transaction.atomic
def create_item(*, actor: Membership, study: RiskStudy, kind: ItemKind, data: dict):
    study = lock_editable_study(actor, study)
    data = _validate(kind, study, data)
    item = kind.model(
        organization=study.organization, study=study, created_by=actor.user, updated_by=actor.user
    )
    _assign(item, kind, data)
    _full_clean(item)
    item.save()
    for field in kind.many_to_many:
        getattr(item, field).set(data.get(field) or [])
    _audit(AuditAction.WORKSHOP_ITEM_CREATED, actor, item, kind, {})
    return item


@transaction.atomic
def update_item(*, actor: Membership, study: RiskStudy, kind: ItemKind, item, data: dict):
    study = lock_editable_study(actor, study)
    item = get_item(kind, study, item.pk, for_update=True)
    if item is None:
        raise PermissionDenied
    data = _validate(kind, study, data, exclude=item)
    changed = _assign(item, kind, data)
    for field in kind.many_to_many:
        new_ids = {obj.pk for obj in data.get(field) or []}
        if set(getattr(item, field).values_list("pk", flat=True)) != new_ids:
            getattr(item, field).set(data.get(field) or [])
            changed.append(field)
    if changed:
        _full_clean(item)
        item.updated_by = actor.user
        item.save()
        _audit(
            AuditAction.WORKSHOP_ITEM_UPDATED,
            actor,
            item,
            kind,
            {"champs": _verbose(kind, changed)},
        )
    return item


@transaction.atomic
def delete_item(*, actor: Membership, study: RiskStudy, kind: ItemKind, item) -> None:
    """
    Suppression DÉFINITIVE d'un élément de travail (ENF-SEC-8 : réservée aux
    rôles autorisés, confirmée, et seulement dans une étude non figée).
    La trace subsiste dans le journal d'audit.
    """
    study = lock_editable_study(actor, study)
    item = get_item(kind, study, item.pk, for_update=True)
    if item is None:
        raise PermissionDenied
    description = str(item)
    try:
        # Point de sauvegarde : si la base refuse (élément encore utilisé), seule
        # cette suppression est annulée, puis on explique pourquoi.
        with transaction.atomic():
            _audit(AuditAction.WORKSHOP_ITEM_DELETED, actor, item, kind, {})
            item.delete()
    except ProtectedError as error:
        users = sorted({str(obj) for obj in error.protected_objects})[:5]
        raise StudyError(
            f"Impossible de supprimer « {description} » : cet élément est encore utilisé par "
            + ", ".join(f"« {u} »" for u in users)
            + ". Modifiez ou supprimez d'abord ces éléments."
        ) from error


def dependents_of(item) -> list[str]:
    """Éléments qui empêchent la suppression (affichés sur la page de confirmation)."""
    if isinstance(item, Mission):
        return [str(bv) for bv in item.business_values.all()]
    if isinstance(item, BusinessValue):
        return [str(fe) for fe in item.feared_events.all()]
    return []


# --------------------------------------------------------------------------- #
# Copie lors d'une nouvelle version d'étude                                   #
# --------------------------------------------------------------------------- #


def copy_workshop1(source: RiskStudy, target: RiskStudy, actor: Membership) -> None:
    """
    Copie tout l'atelier 1 dans la nouvelle version.

    Les liens sont RECONSTRUITS vers les copies : la valeur métier copiée pointe
    vers la mission copiée (et non vers l'originale, qui appartient à la version
    figée). Les dictionnaires « ancien id -> nouvel objet » servent à cela.
    """
    common = {"organization": target.organization, "study": target}
    audit_fields = {"created_by": actor.user, "updated_by": actor.user}

    def clone(obj, **overrides):
        values = {
            f.name: getattr(obj, f.name)
            for f in obj._meta.concrete_fields
            if f.name not in [*_SYSTEM_FIELDS, "created_at", "updated_at"]
        }
        values.update(common, **audit_fields, **overrides)
        return type(obj).objects.create(**values)

    missions = {old.pk: clone(old) for old in Mission.objects.filter(study=source).order_by("pk")}
    values = {
        old.pk: clone(old, mission=missions.get(old.mission_id))
        for old in BusinessValue.objects.filter(study=source).order_by("pk")
    }
    for old in SupportingAsset.objects.filter(study=source).prefetch_related("business_values"):
        new = clone(old)
        new.business_values.set([values[bv.pk] for bv in old.business_values.all()])
    for old in FearedEvent.objects.filter(study=source):
        clone(old, business_value=values[old.business_value_id])
    for old in SecurityBaselineItem.objects.filter(study=source):
        clone(old)


__all__ = ["KINDS", "copy_workshop1", "create_item", "delete_item", "update_item"]
