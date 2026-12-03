"""
Sélecteurs des études : TOUTES les lectures passent par ici et sont filtrées par
organisation (anti-IDOR, docs/THREAT_MODEL.md T1/I1).
"""

from django.db.models import Case, IntegerField, QuerySet, Value, When

from apps.organizations.models import Organization

from .models import Risk, RiskStudy
from .scales import RISK_LEVEL_RANK


def studies_of(organization: Organization, *, archived: bool = False) -> QuerySet[RiskStudy]:
    """Études de l'organisation : actives par défaut, ou archivées."""
    return RiskStudy.objects.filter(organization=organization, is_archived=archived).order_by(
        "name", "-version"
    )


def get_study(organization: Organization, study_id) -> RiskStudy | None:
    """Une étude PRÉCISE, uniquement si elle appartient à cette organisation."""
    return (
        RiskStudy.objects.select_related("scales", "validated_by", "previous_version")
        .filter(organization=organization, id=study_id)
        .first()
    )


# --------------------------------------------------------------------------- #
# Registre des risques                                                        #
# --------------------------------------------------------------------------- #


# Tri par niveau : l'ordre alphabétique des codes (CRITICAL, HIGH...) n'a pas de
# sens ; on traduit chaque niveau en rang numérique dans la requête SQL.
def _rank(field: str) -> Case:
    return Case(
        *[When(**{field: level}, then=Value(rank)) for level, rank in RISK_LEVEL_RANK.items()],
        default=Value(-1),  # « non évalué » : après tous les niveaux
        output_field=IntegerField(),
    )


REGISTER_SORTS = {
    "number": ("number",),
    "level": ("-level_rank", "number"),
    "residual": ("-residual_rank", "number"),
    "owner": ("owner", "number"),
}


def risks_of(study: RiskStudy, *, level="", strategy="", owner="", sort="number"):
    """Risques d'UNE étude (déjà cloisonnée par organisation), filtrés et triés."""
    risks = Risk.objects.filter(study=study, organization_id=study.organization_id).annotate(
        level_rank=_rank("level"), residual_rank=_rank("residual_level")
    )
    if level:
        risks = risks.filter(level=level)
    if strategy == "NONE":
        risks = risks.filter(treatment_strategy="")
    elif strategy:
        risks = risks.filter(treatment_strategy=strategy)
    if owner:
        risks = risks.filter(owner=owner)
    return risks.order_by(*REGISTER_SORTS.get(sort, REGISTER_SORTS["number"]))


def get_risk(study: RiskStudy, risk_id) -> Risk | None:
    return Risk.objects.filter(
        study=study, organization_id=study.organization_id, id=risk_id
    ).first()
