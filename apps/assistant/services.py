"""
Services du profil de contexte (EF-102 CA1) : seul endroit qui l'écrit.

Comme pour les éléments des ateliers : droit de modifier l'étude, étude relue et
verrouillée, refus si elle est figée ou archivée, valeurs contrôlées (liste blanche),
traçabilité dans le journal d'audit.
"""

from django.db import transaction
from django.utils.translation import gettext as _

from apps.audit_log.models import AuditAction
from apps.audit_log.services import record_event
from apps.organizations.models import Membership
from apps.risk_core.models import RiskStudy
from apps.risk_core.services import StudyError, lock_editable_study

from .models import DataType, Sector, StudyContext, SystemType

FIELDS = ("sector", "system_types", "data_types", "internet_exposed")


def get_context(study: RiskStudy) -> StudyContext | None:
    """Profil de l'étude, ou None s'il n'a jamais été renseigné."""
    return StudyContext.objects.filter(study=study, organization_id=study.organization_id).first()


def _codes(values, choices, label: str) -> list[str]:
    """Codes connus, sans doublon, dans l'ordre des choix (comparaison stable)."""
    if values is None:
        return []
    if isinstance(values, str) or not isinstance(values, (list, tuple, set, frozenset)):
        raise StudyError(_("%(label)s : valeur invalide.") % {"label": label})
    values = set(values)
    unknown = values - set(choices.values)
    if unknown:
        raise StudyError(_("%(label)s : valeur inconnue.") % {"label": label})
    return [code for code in choices.values if code in values]


def clean(data: dict) -> dict:
    """Valide et normalise les données d'un profil (liste blanche des champs)."""
    sector = data.get("sector") or ""
    if sector not in ("", *Sector.values):
        raise StudyError(_("Secteur inconnu."))
    exposed = data.get("internet_exposed", False)
    if not isinstance(exposed, bool):
        raise StudyError(_("Exposition à Internet : valeur invalide."))
    return {
        "sector": sector,
        "system_types": _codes(
            data.get("system_types"), SystemType, _("Types de système d'information")
        ),
        "data_types": _codes(data.get("data_types"), DataType, _("Données traitées")),
        "internet_exposed": exposed,
    }


@transaction.atomic
def update_context(*, actor: Membership, study: RiskStudy, data: dict) -> StudyContext:
    """Crée ou modifie le profil de contexte d'une étude modifiable."""
    study = lock_editable_study(actor, study, method=None)
    values = clean(data)
    context = get_context(study)
    if context is None:
        context = StudyContext(organization=study.organization, study=study, created_by=actor.user)
        before = {field: None for field in FIELDS}
    else:
        before = {field: getattr(context, field) for field in FIELDS}
    changed = [field for field in FIELDS if before[field] != values[field]]
    if not changed:
        return context
    for field, value in values.items():
        setattr(context, field, value)
    context.updated_by = actor.user
    context.save()
    record_event(
        action=AuditAction.STUDY_CONTEXT_UPDATED,
        actor=actor.user,
        organization=actor.organization,
        target=study,
        target_repr=str(study),
        changes={field: {"avant": before[field], "après": values[field]} for field in changed},
    )
    return context


def copy_context(source: RiskStudy, new_study: RiskStudy, actor: Membership) -> None:
    """Nouvelle version d'étude : le contexte est repris tel quel (voir apps.py)."""
    context = get_context(source)
    if context is None:
        return
    StudyContext.objects.create(
        organization=new_study.organization,
        study=new_study,
        created_by=actor.user,
        updated_by=actor.user,
        **{field: getattr(context, field) for field in FIELDS},
    )
