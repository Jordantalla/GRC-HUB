"""
Règles métier des ateliers 1 à 5 d'EBIOS RM (EF-20 à EF-24).

Toute modification :
1. passe par risk_core.services.lock_editable_study() : droit de modifier,
   étude relue et verrouillée, refus si elle est validée (figée) ou archivée ;
2. n'accepte que les champs de la liste blanche (kinds.py) ;
3. vérifie que chaque élément lié (mission, valeur métier...) appartient à la
   MÊME étude : impossible de rattacher un élément d'une autre étude ou d'une
   autre organisation, même en forgeant la requête (anti-IDOR) ;
4. est tracée dans le journal d'audit, dans la même transaction.
"""

from decimal import Decimal

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import ProtectedError
from django.utils.translation import gettext as _

from apps.audit_log.models import AuditAction
from apps.audit_log.services import record_event
from apps.compliance.models import Assessment
from apps.locking import lock_one
from apps.organizations.models import Membership
from apps.risk_core import services as core
from apps.risk_core.models import Risk, RiskStudy, StudyMethod
from apps.risk_core.scales import LEVEL_COUNT
from apps.risk_core.services import StudyError, lock_editable_study

from . import threat
from .kinds import KINDS, ItemKind
from .models import (
    CRITERIA,
    RESIDUAL_CRITERIA,
    BusinessValue,
    FearedEvent,
    ImpactCategory,
    Mission,
    OperationalScenario,
    RiskOriginPair,
    SecurityBaselineItem,
    Stakeholder,
    StrategicScenario,
    SupportingAsset,
    ThreatThresholds,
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
            raise PermissionDenied(_("Élément lié appartenant à une autre étude."))
    for field in kind.many_to_many:
        for related in data.get(field) or []:
            if related.study_id != study.id:
                raise PermissionDenied(_("Élément lié appartenant à une autre étude."))


def _check_feared_event(data: dict) -> None:
    gravity = data.get("gravity")
    if isinstance(gravity, bool) or not isinstance(gravity, int):
        raise StudyError(_("La gravité doit être un niveau de l'échelle (G1 à G4)."))
    if not 1 <= gravity <= LEVEL_COUNT:
        raise StudyError(_("La gravité doit être un niveau de l'échelle (G1 à G4)."))
    categories = data.get("impact_categories") or []
    if not isinstance(categories, list) or not set(categories) <= set(ImpactCategory.values):
        raise StudyError(_("Catégorie d'impact inconnue."))
    if not categories:
        raise StudyError(_("Indiquez au moins une catégorie d'impact."))
    # Ordre stable et sans doublon, quel que soit l'ordre de saisie
    data["impact_categories"] = [c for c in ImpactCategory.values if c in categories]


def _check_levels(data: dict, fields, *, optional: bool = False) -> None:
    """Chaque cotation est un entier de 1 à 4 (None accepté si optional)."""
    for field in fields:
        value = data.get(field)
        if optional and value is None:
            continue
        try:
            threat.check_level(value, field)
        except threat.ThreatError as error:
            raise StudyError(_("Chaque cotation doit être un niveau de 1 à 4.")) from error


def _check_pair(study: RiskStudy, data: dict, item) -> None:
    """Atelier 2 : un couple RETENU doit être justifié ; il reste retenu s'il est utilisé."""
    _check_levels(data, ("motivation", "resources", "activity"))
    if not isinstance(data.get("retained"), bool):
        raise StudyError(_("Indiquez si le couple est retenu."))
    data["justification"] = (data.get("justification") or "").strip()
    if data["retained"] and not data["justification"]:
        raise StudyError(_("Justifiez pourquoi ce couple est retenu."))
    if item is not None and not data["retained"] and item.scenarios.exists():
        raise StudyError(
            _(
                "Ce couple est utilisé par des scénarios stratégiques : il doit rester retenu. "
                "Modifiez ou supprimez d'abord ces scénarios."
            )
        )


def _check_stakeholder(study: RiskStudy, data: dict, item) -> None:
    """Atelier 3 : cotations 1 à 4 ; cotation résiduelle complète ou absente."""
    _check_levels(data, CRITERIA)
    _check_levels(data, RESIDUAL_CRITERIA, optional=True)
    filled = [data.get(field) is not None for field in RESIDUAL_CRITERIA]
    if any(filled) and not all(filled):
        raise StudyError(
            _("Cotation résiduelle incomplète : renseignez les quatre critères, ou aucun.")
        )


def _check_scenario(study: RiskStudy, data: dict, item) -> None:
    """Atelier 3 : un scénario part d'un couple SR/OV RETENU à l'atelier 2."""
    pair = data.get("risk_origin_pair")
    if pair is not None and not pair.retained:
        raise StudyError(_("Choisissez un couple source de risque / objectif visé retenu."))


def _check_operational(study: RiskStudy, data: dict, item) -> None:
    """Atelier 4 : vraisemblance V1 à V4, toujours justifiée (EF-23 CA2)."""
    value = data.get("likelihood")
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= LEVEL_COUNT:
        raise StudyError(_("La vraisemblance doit être un niveau de l'échelle (V1 à V4)."))
    data["likelihood_justification"] = (data.get("likelihood_justification") or "").strip()
    if not data["likelihood_justification"]:
        raise StudyError(_("Justifiez la vraisemblance de ce scénario opérationnel."))


# Règles propres à certains types, appliquées après les contrôles communs.
def _check_baseline(study: RiskStudy, data: dict, item) -> None:
    """
    Évaluation liée au socle (EF-20 CA3) : de la MÊME organisation (anti-IDOR), et non
    archivée lorsqu'on crée le lien (un lien existant vers une évaluation archivée
    depuis reste valide, comme pour les mesures).
    """
    assessment = data.get("assessment")
    if assessment is None:
        return
    # Relecture en base, filtrée par organisation : on ne se fie ni à l'organisation ni à
    # l'état d'archivage portés par l'objet reçu (il peut être périmé ou fabriqué).
    assessment = Assessment.objects.filter(
        pk=assessment.pk, organization_id=study.organization_id
    ).first()
    if assessment is None:
        raise PermissionDenied(_("Évaluation appartenant à une autre organisation."))
    already_linked = item is not None and item.assessment_id == assessment.pk
    if assessment.is_archived and not already_linked:
        raise StudyError(_("Cette évaluation est archivée : choisissez une évaluation active."))


_RULES = {
    SecurityBaselineItem: _check_baseline,
    FearedEvent: lambda study, data, item: _check_feared_event(data),
    RiskOriginPair: _check_pair,
    Stakeholder: _check_stakeholder,
    StrategicScenario: _check_scenario,
    OperationalScenario: _check_operational,
}


def _check_unique(kind: ItemKind, study: RiskStudy, data: dict, exclude=None) -> None:
    """
    Pas deux éléments identiques dans une étude (même nom ; même couple SR/OV).
    Comparaison Unicode en Python (casefold) : en SQLite, iexact ignore la casse
    des seules lettres ASCII (« É » et « é » seraient jugés différents).
    """
    fields = kind.unique_fields
    if not fields:
        return
    others = kind.model.objects.filter(study=study)
    if exclude is not None:
        others = others.exclude(pk=exclude.pk)
    wanted = tuple(str(data.get(f, "")).strip().casefold() for f in fields)
    for values in others.values_list(*fields):
        if tuple(str(v).casefold() for v in values) == wanted:
            label = " → ".join(str(data.get(f, "")).strip() for f in fields)
            raise StudyError(
                _("Un élément « %(label)s » existe déjà dans cette étude.") % {"label": label}
            )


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
    rule = _RULES.get(kind.model)
    if rule is not None:
        rule(study, data, exclude)
    _check_unique(kind, study, data, exclude=exclude)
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
        return lock_one(queryset)
    return queryset.first()


@transaction.atomic
def create_item(*, actor: Membership, study: RiskStudy, kind: ItemKind, data: dict):
    study = lock_editable_study(actor, study, method=StudyMethod.EBIOS_RM)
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
    study = lock_editable_study(actor, study, method=StudyMethod.EBIOS_RM)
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
    study = lock_editable_study(actor, study, method=StudyMethod.EBIOS_RM)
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
            _(
                "Impossible de supprimer « %(item)s » : cet élément est encore utilisé par "
                "%(users)s. Modifiez ou supprimez d'abord ces éléments."
            )
            % {"item": description, "users": ", ".join(f"« {u} »" for u in users)}
        ) from error


def dependents_of(item) -> list[str]:
    """Éléments qui empêchent la suppression (affichés sur la page de confirmation)."""
    if isinstance(item, Mission):
        return [str(bv) for bv in item.business_values.all()]
    if isinstance(item, BusinessValue):
        return [str(fe) for fe in item.feared_events.all()]
    if isinstance(item, (FearedEvent, RiskOriginPair)):
        return [str(scenario) for scenario in item.scenarios.all()]
    if isinstance(item, StrategicScenario):
        return [str(op) for op in item.operational_scenarios.all()]
    return []


# --------------------------------------------------------------------------- #
# Seuils de la cartographie de menace (atelier 3)                             #
# --------------------------------------------------------------------------- #


def get_thresholds(study: RiskStudy) -> tuple:
    """(danger, contrôle) de l'étude, ou les valeurs par défaut s'ils n'ont pas été définis."""
    row = ThreatThresholds.objects.filter(study=study).first()
    if row is None:
        return threat.DEFAULT_DANGER_THRESHOLD, threat.DEFAULT_CONTROL_THRESHOLD
    return row.danger, row.control


def _describe_thresholds(danger, control) -> str:
    """« danger ≥ 3,5 ; contrôle ≥ 1,2 » : décimales à la française, comme dans l'interface."""

    def french(value) -> str:
        return f"{value.normalize():f}".replace(".", ",")

    return f"danger ≥ {french(Decimal(danger))} ; contrôle ≥ {french(Decimal(control))}"


@transaction.atomic
def update_thresholds(*, actor: Membership, study: RiskStudy, danger, control) -> None:
    study = lock_editable_study(actor, study, method=StudyMethod.EBIOS_RM)
    try:
        threat.check_thresholds(danger, control)
    except threat.ThreatError as error:
        raise StudyError(str(error)) from error
    before = get_thresholds(study)
    if before == (danger, control):
        return  # rien ne change : pas d'écriture, pas de trace inutile
    ThreatThresholds.objects.update_or_create(
        study=study,
        defaults={"danger": danger, "control": control, "updated_by": actor.user},
        create_defaults={
            "organization": study.organization,
            "danger": danger,
            "control": control,
            "created_by": actor.user,
            "updated_by": actor.user,
        },
    )
    record_event(
        action=AuditAction.THREAT_THRESHOLDS_UPDATED,
        actor=actor.user,
        organization=actor.organization,
        target=study,
        target_repr=str(study),
        changes={
            "avant": _describe_thresholds(*before),
            "apres": _describe_thresholds(danger, control),
        },
    )


# --------------------------------------------------------------------------- #
# Atelier 5 : mise à jour du registre des risques                             #
# --------------------------------------------------------------------------- #


@transaction.atomic
def sync_register(*, actor: Membership, study: RiskStudy) -> dict:
    """
    Met le registre en accord avec les scénarios (EF-24 CA1) : un risque par scénario
    stratégique, gravité de l'événement redouté (RM-3), vraisemblance du scénario
    opérationnel le plus vraisemblable (RM-4). Les décisions de l'analyste
    (traitement, propriétaire...) sont conservées. Une seule trace d'audit.
    """
    from .workshop5 import (  # import local : évite un cycle
        plan_register_sync,
        register_inputs,
        scenario_inputs,
    )

    study = lock_editable_study(actor, study, method=StudyMethod.EBIOS_RM)
    scenarios, risks = register_inputs(study)  # étude déjà verrouillée
    plan = plan_register_sync(scenario_inputs(scenarios), risks)
    if not plan.has_changes:
        raise StudyError(_("Le registre est déjà à jour."))

    by_id = {scenario.pk: scenario for scenario in scenarios}
    created, updated = [], []
    for change in plan.creations:
        scenario = by_id[change.scenario_id]
        scenario.risk = core.create_method_risk(
            actor=actor,
            study=study,
            name=scenario.name,
            gravity=scenario.gravity,
            computed_likelihood=scenario.computed_likelihood,
        )
        scenario.save(update_fields=["risk", "updated_at"])
        created.append(str(scenario.risk))
    for change in plan.updates:
        scenario = by_id[change.scenario_id]
        details = core.refresh_method_risk(
            actor=actor,
            risk=scenario.risk,
            name=scenario.name,
            gravity=scenario.gravity,
            computed_likelihood=scenario.computed_likelihood,
        )
        updated.append(f"{scenario.risk.reference} ({', '.join(details)})")
    removed = []
    for change in plan.removals:
        risk = Risk.objects.get(pk=change.risk_id, study=study)
        archived = core.withdraw_method_risk(actor=actor, risk=risk)
        note = " (archivé : acceptation formelle conservée)" if archived else ""
        removed.append(f"{risk}{note}")

    summary = {
        "registre": (
            f"{len(created)} risque(s) créé(s), {len(updated)} mis à jour, {len(removed)} retiré(s)"
        ),
        "crees": created,
        "mis_a_jour": updated,
        "retires": removed,
    }
    record_event(
        action=AuditAction.RISK_REGISTER_UPDATED,
        actor=actor.user,
        organization=actor.organization,
        target=study,
        target_repr=str(study),
        changes=summary,
    )
    return summary


# --------------------------------------------------------------------------- #
# Copie lors d'une nouvelle version d'étude                                   #
# --------------------------------------------------------------------------- #


def copy_ebios_content(source: RiskStudy, target: RiskStudy, actor: Membership) -> None:
    """
    Copie tout le contenu EBIOS RM (ateliers 1 à 4, liens vers le registre) dans la
    nouvelle version.

    Les liens sont RECONSTRUITS vers les copies : la valeur métier copiée pointe
    vers la mission copiée (et non vers l'originale, qui appartient à la version
    figée). Les dictionnaires « ancien id -> nouvel objet » servent à cela.
    L'ordre compte : d'abord ce qui est référencé, ensuite ce qui référence.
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

    def of_source(model):
        return model.objects.filter(study=source).order_by("pk")

    # --- Atelier 1 ---
    missions = {old.pk: clone(old) for old in of_source(Mission)}
    values = {
        old.pk: clone(old, mission=missions.get(old.mission_id)) for old in of_source(BusinessValue)
    }
    assets = {}
    for old in of_source(SupportingAsset).prefetch_related("business_values"):
        assets[old.pk] = new = clone(old)
        new.business_values.set([values[bv.pk] for bv in old.business_values.all()])
    events = {
        old.pk: clone(old, business_value=values[old.business_value_id])
        for old in of_source(FearedEvent)
    }
    for old in of_source(SecurityBaselineItem):
        clone(old)
    # --- Atelier 2 ---
    pairs = {old.pk: clone(old) for old in of_source(RiskOriginPair)}
    # --- Atelier 3 ---
    stakeholders = {old.pk: clone(old) for old in of_source(Stakeholder)}
    # Les risques ont déjà été copiés par le noyau, avec le MÊME numéro (R1, R2...).
    new_risks = {risk.number: risk for risk in Risk.objects.filter(study=target)}
    scenarios = {}
    for old in of_source(StrategicScenario).select_related("risk").prefetch_related("stakeholders"):
        scenarios[old.pk] = new = clone(
            old,
            risk_origin_pair=pairs[old.risk_origin_pair_id],
            feared_event=events[old.feared_event_id],
            risk=new_risks.get(old.risk.number) if old.risk else None,
        )
        new.stakeholders.set([stakeholders[sh.pk] for sh in old.stakeholders.all()])
    # --- Atelier 4 ---
    for old in of_source(OperationalScenario).prefetch_related("supporting_assets"):
        new = clone(old, strategic_scenario=scenarios[old.strategic_scenario_id])
        new.supporting_assets.set([assets[a.pk] for a in old.supporting_assets.all()])
    old_thresholds = ThreatThresholds.objects.filter(study=source).first()
    if old_thresholds is not None:
        clone(old_thresholds)


__all__ = [
    "KINDS",
    "copy_ebios_content",
    "create_item",
    "delete_item",
    "get_thresholds",
    "sync_register",
    "update_item",
    "update_thresholds",
]
