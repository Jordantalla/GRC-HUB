"""Lectures du module d'audit : TOUJOURS filtrées par organisation (anti-IDOR)."""

from django.db.models import Count, QuerySet

from apps.compliance.models import RequirementAssessment
from apps.organizations.models import Membership, Organization

from .models import AuditCampaign, AuditEvidence, AuditFinding, FindingType
from .services import can_lead


def campaigns_of(organization: Organization, *, archived: bool = False) -> list[AuditCampaign]:
    """Campagnes, avec le nombre de constats actifs et de non-conformités (une requête)."""
    campaigns = list(
        AuditCampaign.objects.filter(organization=organization, is_archived=archived)
        .select_related("lead_auditor__user", "assessment")
        .order_by("-planned_start", "name")
    )
    counts = summaries(campaigns)
    for campaign in campaigns:
        campaign.counts = counts[campaign.pk]
        campaign.finding_count = sum(campaign.counts.values())
        campaign.nc_count = sum(
            campaign.counts[t] for t in (FindingType.MAJOR_NC, FindingType.MINOR_NC)
        )
    return campaigns


def summaries(campaigns) -> dict:
    """Nombre de constats actifs par type, pour plusieurs campagnes, en UNE requête."""
    result = {c.pk: dict.fromkeys(FindingType.values, 0) for c in campaigns}
    rows = (
        AuditFinding.objects.filter(campaign__in=list(result), is_archived=False)
        .values("campaign_id", "finding_type")
        .annotate(total=Count("pk"))
    )
    for row in rows:
        result[row["campaign_id"]][row["finding_type"]] = row["total"]
    return result


def get_campaign(organization: Organization, campaign_id) -> AuditCampaign | None:
    return (
        AuditCampaign.objects.filter(organization=organization, id=campaign_id)
        .select_related("lead_auditor__user", "assessment__framework", "closed_by")
        .first()
    )


def findings_of(campaign: AuditCampaign, *, archived: bool = False) -> QuerySet:
    return (
        AuditFinding.objects.filter(campaign=campaign, is_archived=archived)
        .select_related("requirement__requirement")
        .order_by("number")
    )


def get_finding(campaign: AuditCampaign, finding_id) -> AuditFinding | None:
    return (
        AuditFinding.objects.filter(campaign=campaign, id=finding_id)
        .select_related("requirement__requirement")
        .first()
    )


def lead_auditor_choices(organization: Organization, current_id=None) -> QuerySet:
    """Membres pouvant être responsables (RM-11), plus le responsable actuel s'il ne l'est plus."""
    members = Membership.objects.filter(organization=organization).select_related("user")
    allowed = [m.pk for m in members if can_lead(m) or m.pk == current_id]
    return members.filter(pk__in=allowed).order_by("user__full_name", "user__email")


def requirement_choices(campaign: AuditCampaign) -> QuerySet:
    """Exigences de l'évaluation auditée (critères d'audit possibles)."""
    if campaign.assessment_id is None:
        return RequirementAssessment.objects.none()
    return (
        RequirementAssessment.objects.filter(assessment_id=campaign.assessment_id)
        .select_related("requirement")
        .order_by("requirement__order")
    )


def evidence_of(campaign: AuditCampaign, *, archived: bool = False) -> QuerySet:
    return (
        AuditEvidence.objects.filter(campaign=campaign, is_archived=archived)
        .select_related("finding", "created_by")
        .order_by("-created_at")
    )


def evidence_count(campaign: AuditCampaign) -> int:
    return AuditEvidence.objects.filter(campaign=campaign, is_archived=False).count()


def get_evidence(campaign: AuditCampaign, evidence_id) -> AuditEvidence | None:
    return (
        AuditEvidence.objects.filter(campaign=campaign, id=evidence_id)
        .select_related("finding")
        .first()
    )


def evidence_finding_choices(campaign: AuditCampaign) -> QuerySet:
    return AuditFinding.objects.filter(campaign=campaign, is_archived=False).order_by("number")
