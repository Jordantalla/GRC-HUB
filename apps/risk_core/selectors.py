"""
Sélecteurs des études : TOUTES les lectures passent par ici et sont filtrées par
organisation (anti-IDOR, docs/THREAT_MODEL.md T1/I1).
"""

from django.db.models import QuerySet

from apps.organizations.models import Organization

from .models import RiskStudy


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
