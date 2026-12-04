"""
Règles métier des scénarios MEHARI (EF-25).

Même schéma que les autres modules — chaque fonction d'écriture :
1. passe par risk_core.services.lock_editable_study() : droit de modifier, étude
   relue et VERROUILLÉE, refus si elle est figée, archivée ou d'une autre méthode ;
2. n'accepte que les champs de la LISTE BLANCHE (SCENARIO_FIELDS) ;
3. applique les règles de cotation (rules.py) ;
4. tient le REGISTRE à jour dans la même transaction (un scénario = un risque) ;
5. trace l'action dans le journal d'audit.

Contrairement à EBIOS RM (bouton « Mettre à jour le registre » à l'atelier 5), le
registre suit chaque enregistrement : un scénario MEHARI suffit à définir son risque.
"""

from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.utils.translation import gettext as _

from apps.audit_log.models import AuditAction
from apps.audit_log.services import record_event
from apps.locking import lock_one
from apps.organizations.models import Membership
from apps.risk_core import services as core
from apps.risk_core.models import Risk, RiskStudy, StudyMethod
from apps.risk_core.services import StudyError

from . import rules
from .models import Criterion, Scenario

# Champs saisis par l'analyste (LISTE BLANCHE) ; le risque est géré ici.
SCENARIO_FIELDS = (
    "name",
    "asset",
    "criterion",
    "description",
    "natural_exposure",
    "intrinsic_impact",
    *rules.MEASURE_FIELDS,
    "existing_measures",
)
_TEXT_LIMITS = {"name": 200, "asset": 200, "description": 4000, "existing_measures": 4000}


def _lock_study(actor: Membership, study: RiskStudy) -> RiskStudy:
    return core.lock_editable_study(actor, study, method=StudyMethod.MEHARI)


def _clean(data: dict) -> dict:
    unexpected = set(data) - set(SCENARIO_FIELDS)
    if unexpected:
        raise PermissionDenied(f"Champs non autorisés : {sorted(unexpected)}")
    cleaned = {
        key: (value.strip() if isinstance(value, str) else value) for key, value in data.items()
    }
    for field, limit in _TEXT_LIMITS.items():
        if len(cleaned.get(field) or "") > limit:
            raise StudyError(
                _("Le champ « %(field)s » est trop long (%(limit)s caractères au plus).")
                % {"field": field, "limit": limit}
            )
    return cleaned


def _validate(study: RiskStudy, data: dict, exclude: Scenario | None = None) -> None:
    if not data.get("name"):
        raise StudyError(_("L'intitulé du scénario est obligatoire."))
    if not data.get("asset"):
        raise StudyError(_("Indiquez l'actif concerné par le scénario."))
    if data.get("criterion") not in Criterion.values:
        raise StudyError(_("Critère de sécurité inconnu."))
    try:
        rules.check_scenario(data)
    except rules.MehariRuleError as error:
        raise StudyError(str(error)) from error
    # Même intitulé interdit dans l'étude, sans tenir compte des majuscules
    # (comparaison en Python : SQLite n'ignore la casse que des lettres ASCII).
    others = Scenario.objects.filter(study=study)
    if exclude is not None:
        others = others.exclude(pk=exclude.pk)
    wanted = data["name"].casefold()
    if any(name.casefold() == wanted for name in others.values_list("name", flat=True)):
        raise StudyError(_("Un scénario porte déjà cet intitulé dans cette étude."))


def _verbose(fields) -> list[str]:
    return [str(Scenario._meta.get_field(f).verbose_name) for f in fields]


def _audit(action: AuditAction, actor: Membership, scenario: Scenario, changes: dict) -> None:
    record_event(
        action=action,
        actor=actor.user,
        organization=actor.organization,
        target=scenario,
        target_repr=str(scenario),
        changes={"element": "scénario MEHARI", **changes},
    )


def get_scenario(study: RiskStudy, scenario_id, *, for_update: bool = False):
    """Scénario cherché DANS l'étude (anti-IDOR) ; None s'il n'y est pas."""
    queryset = Scenario.objects.filter(study=study, pk=scenario_id)
    if for_update:
        return lock_one(queryset)
    return queryset.select_related("risk").first()


@transaction.atomic
def create_scenario(*, actor: Membership, study: RiskStudy, data: dict) -> Scenario:
    study = _lock_study(actor, study)
    data = _clean(data)
    _validate(study, data)
    scenario = Scenario(
        **data,
        organization=study.organization,
        study=study,
        created_by=actor.user,
        updated_by=actor.user,
    )
    scenario.risk = core.create_method_risk(
        actor=actor,
        study=study,
        name=data["name"],
        gravity=scenario.impact,
        computed_likelihood=scenario.potentiality,
    )
    try:
        with transaction.atomic():  # deux créations simultanées du même intitulé
            scenario.save()
    except IntegrityError as error:
        raise StudyError(_("Un scénario porte déjà cet intitulé dans cette étude.")) from error
    _audit(
        AuditAction.MEHARI_SCENARIO_CREATED,
        actor,
        scenario,
        {
            "risque": scenario.risk.reference,
            "potentialite": scenario.potentiality,
            "impact": scenario.impact,
        },
    )
    return scenario


@transaction.atomic
def update_scenario(
    *, actor: Membership, study: RiskStudy, scenario: Scenario, data: dict
) -> Scenario:
    study = _lock_study(actor, study)
    scenario = get_scenario(study, scenario.pk, for_update=True)
    if scenario is None:
        raise PermissionDenied
    data = _clean(data)
    merged = {f: data.get(f, getattr(scenario, f)) for f in SCENARIO_FIELDS}
    _validate(study, merged, exclude=scenario)

    changed = [f for f in SCENARIO_FIELDS if getattr(scenario, f) != merged[f]]
    if not changed:
        return scenario
    for field in changed:
        setattr(scenario, field, merged[field])
    scenario.updated_by = actor.user

    risk_changes = []
    if scenario.risk_id is None:  # lien perdu (ne devrait pas arriver) : on le recrée
        scenario.risk = core.create_method_risk(
            actor=actor,
            study=study,
            name=scenario.name,
            gravity=scenario.impact,
            computed_likelihood=scenario.potentiality,
        )
        risk_changes = ["risque recréé"]
    else:
        risk = lock_one(Risk.objects.filter(pk=scenario.risk_id, study=study))
        risk_changes = core.refresh_method_risk(
            actor=actor,
            risk=risk,
            name=scenario.name,
            gravity=scenario.impact,
            computed_likelihood=scenario.potentiality,
        )
    scenario.save()
    changes = {"champs": _verbose(changed)}
    if risk_changes:
        changes["registre"] = f"{scenario.risk.reference} : {', '.join(risk_changes)}"
    _audit(AuditAction.MEHARI_SCENARIO_UPDATED, actor, scenario, changes)
    return scenario


@transaction.atomic
def delete_scenario(*, actor: Membership, study: RiskStudy, scenario: Scenario) -> None:
    """
    Supprime le scénario et retire son risque du registre. Un risque déjà accepté
    formellement est ARCHIVÉ au lieu d'être supprimé (preuve conservée).
    """
    study = _lock_study(actor, study)
    scenario = get_scenario(study, scenario.pk, for_update=True)
    if scenario is None:
        raise PermissionDenied
    risk = Risk.objects.filter(pk=scenario.risk_id, study=study).first()
    changes = {}
    if risk is not None:
        archived = core.withdraw_method_risk(actor=actor, risk=risk)
        note = " (archivé : acceptation formelle conservée)" if archived else ""
        changes["registre"] = f"{risk} retiré{note}"
    # Trace écrite AVANT la suppression : l'identifiant du scénario y figure encore.
    _audit(AuditAction.MEHARI_SCENARIO_DELETED, actor, scenario, changes)
    scenario.delete()


# --------------------------------------------------------------------------- #
# Copie lors d'une nouvelle version d'étude                                   #
# --------------------------------------------------------------------------- #

_SYSTEM_FIELDS = {"id", "organization", "study", "risk", "created_by", "updated_by"}


def copy_mehari_content(source: RiskStudy, target: RiskStudy, actor: Membership) -> None:
    """
    Copie les scénarios dans la nouvelle version. Le noyau a déjà copié les risques
    avec le MÊME numéro (R1, R2...) : chaque copie est reliée au risque copié.
    """
    if source.method != StudyMethod.MEHARI:
        return
    new_risks = {risk.number: risk for risk in Risk.all_objects.filter(study=target)}
    for old in Scenario.objects.filter(study=source).select_related("risk").order_by("pk"):
        values = {
            f.name: getattr(old, f.name)
            for f in Scenario._meta.concrete_fields
            if f.name not in _SYSTEM_FIELDS and f.name not in ("created_at", "updated_at")
        }
        Scenario.objects.create(
            **values,
            organization=target.organization,
            study=target,
            risk=new_risks.get(old.risk.number) if old.risk else None,
            created_by=actor.user,
            updated_by=actor.user,
        )
