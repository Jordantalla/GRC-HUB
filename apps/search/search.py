"""
Recherche globale d'une organisation (étape 18c) : pages et objets métier.

Sécurité (docs/THREAT_MODEL.md) :
- chaque lecture est FILTRÉE PAR ORGANISATION (anti-IDOR) : on ne cherche que dans
  l'organisation de l'URL, après vérification de l'appartenance (OrganizationAccessMixin) ;
- chaque source déclare la permission requise pour OUVRIR ses résultats : un rôle qui
  ne pourrait pas ouvrir la page ne voit pas le résultat (refus par défaut) ;
- le texte cherché passe par l'ORM (requête paramétrée, jamais concaténée au SQL) ;
  il est raccourci (MAX_LENGTH) et chaque source est limitée (PER_SOURCE) ;
- éléments archivés exclus : la recherche montre l'état en vigueur.
"""

import re
import unicodedata
from dataclasses import dataclass, field

from django.db.models import Q
from django.urls import reverse
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy

from apps.audits.models import NC_TYPES, AuditCampaign, AuditFinding
from apps.compliance.models import Assessment
from apps.organizations.models import Membership
from apps.organizations.permissions import Perm, role_has_permission
from apps.risk_core.models import Risk, RiskStudy
from apps.treatment.models import SecurityMeasure

MIN_LENGTH = 2  # en dessous : seulement les pages (évite de tout renvoyer)
MAX_LENGTH = 100
PER_SOURCE = 5


@dataclass(frozen=True)
class Result:
    title: str
    url: str
    reference: str = ""
    context: str = ""
    icon: str = "i-arrow"


@dataclass
class Group:
    label: str
    results: list[Result] = field(default_factory=list)


def normalize(query) -> str:
    """Texte cherché : espaces superflus retirés, longueur bornée."""
    return " ".join(str(query or "").split())[:MAX_LENGTH]


def fold(text: str) -> str:
    """Minuscules sans accents : « Conformité » est trouvée en tapant « conformite »."""
    decomposed = unicodedata.normalize("NFKD", str(text).casefold())
    return "".join(c for c in decomposed if not unicodedata.combining(c))


def reference_number(query: str, prefix: str) -> int | None:
    """« M3 », « m 3 » → 3 pour le préfixe « M » ; sinon None."""
    match = re.fullmatch(rf"{prefix}\s*(\d{{1,9}})", query, flags=re.IGNORECASE)
    return int(match.group(1)) if match else None


def _url(name: str, organization, **kwargs) -> str:
    return reverse(name, kwargs={"org_id": organization.id, **kwargs})


# --------------------------------------------------------------------------- #
# Pages (« Aller à »)                                                          #
# --------------------------------------------------------------------------- #

# (libellé, nom d'URL, permission, icône) : les mêmes pages que le menu latéral.
PAGES = (
    (gettext_lazy("Vue d'ensemble"), "organizations:home", Perm.ORG_VIEW, "i-home"),
    (gettext_lazy("Tableau de bord"), "dashboard:dashboard", Perm.ORG_VIEW, "i-dashboard"),
    (gettext_lazy("Indicateurs"), "indicators:index", Perm.ORG_VIEW, "i-chart"),
    (gettext_lazy("Études de risques"), "risk_core:list", Perm.STUDY_VIEW, "i-risk"),
    (gettext_lazy("Plan de traitement"), "treatment:plan", Perm.ORG_VIEW, "i-plan"),
    (gettext_lazy("Acceptation des risques"), "treatment:acceptances", Perm.ORG_VIEW, "i-stamp"),
    (gettext_lazy("Mes actions"), "treatment:my_actions", Perm.ACTION_UPDATE_ASSIGNED, "i-task"),
    (gettext_lazy("Conformité"), "compliance:list", Perm.ORG_VIEW, "i-shield"),
    (gettext_lazy("Audits"), "audits:list", Perm.ORG_VIEW, "i-audit"),
    (gettext_lazy("Non-conformités"), "audits:nc_list", Perm.ORG_VIEW, "i-flag"),
    (gettext_lazy("Journal d'audit"), "audit_log:organization", Perm.AUDIT_VIEW, "i-log"),
    (gettext_lazy("Membres"), "organizations:members", Perm.ORG_MANAGE_MEMBERS, "i-users"),
)  # fmt: skip


def pages(membership: Membership, query: str) -> Group:
    """Pages permises au rôle dont le libellé contient le texte (toutes si vide)."""
    wanted = fold(query)
    group = Group(_("Aller à"))
    for label, url_name, permission, icon in PAGES:
        if not role_has_permission(membership.role, permission):
            continue
        if wanted and wanted not in fold(label):
            continue
        group.results.append(Result(str(label), _url(url_name, membership.organization), icon=icon))
    return group


# --------------------------------------------------------------------------- #
# Objets métier                                                                #
# --------------------------------------------------------------------------- #


def _studies(organization, query: str) -> list[Result]:
    studies = RiskStudy.objects.filter(
        organization=organization, is_archived=False, name__icontains=query
    ).order_by("name", "-version")[:PER_SOURCE]
    return [
        Result(
            str(study),
            _url("risk_core:detail", organization, study_id=study.id),
            context=study.get_method_display(),
            icon="i-risk",
        )
        for study in studies
    ]


def _risks(organization, query: str) -> list[Result]:
    condition = Q(name__icontains=query)
    number = reference_number(query, "R")
    if number is not None:
        condition |= Q(number=number)
    risks = (
        Risk.objects.filter(condition, organization=organization, study__is_archived=False)
        .select_related("study")
        .order_by("study__name", "-study__version", "number")[:PER_SOURCE]
    )
    return [
        Result(
            risk.name,
            _url("risk_core:register", organization, study_id=risk.study_id) + f"#{risk.reference}",
            reference=risk.reference,
            context=str(risk.study),
            icon="i-risk",
        )
        for risk in risks
    ]


def _measures(organization, query: str) -> list[Result]:
    condition = Q(title__icontains=query)
    number = reference_number(query, "M")
    if number is not None:
        condition |= Q(number=number)
    measures = SecurityMeasure.objects.filter(
        condition, organization=organization, is_archived=False
    ).order_by("number")[:PER_SOURCE]
    return [
        Result(
            measure.title,
            _url("treatment:detail", organization, measure_id=measure.id),
            reference=measure.reference,
            context=measure.get_status_display(),
            icon="i-plan",
        )
        for measure in measures
    ]


def _assessments(organization, query: str) -> list[Result]:
    assessments = (
        Assessment.objects.filter(
            Q(name__icontains=query) | Q(framework__name__icontains=query),
            organization=organization,
            is_archived=False,
        )
        .select_related("framework")
        .order_by("name")[:PER_SOURCE]
    )
    return [
        Result(
            assessment.name,
            _url("compliance:detail", organization, assessment_id=assessment.id),
            context=assessment.framework.name,
            icon="i-shield",
        )
        for assessment in assessments
    ]


def _campaigns(organization, query: str) -> list[Result]:
    campaigns = AuditCampaign.objects.filter(
        organization=organization, is_archived=False, name__icontains=query
    ).order_by("-planned_start", "name")[:PER_SOURCE]
    return [
        Result(
            campaign.name,
            _url("audits:detail", organization, campaign_id=campaign.id),
            context=campaign.get_status_display(),
            icon="i-audit",
        )
        for campaign in campaigns
    ]


def _findings(organization, query: str) -> list[Result]:
    condition = Q(title__icontains=query)
    number = reference_number(query, "C")
    if number is not None:
        condition |= Q(number=number)
    findings = (
        AuditFinding.objects.filter(
            condition, organization=organization, is_archived=False, campaign__is_archived=False
        )
        .select_related("campaign")
        .order_by("-campaign__planned_start", "number")[:PER_SOURCE]
    )
    results = []
    for finding in findings:
        if finding.finding_type in NC_TYPES:
            url = _url(
                "audits:nc_detail",
                organization,
                campaign_id=finding.campaign_id,
                finding_id=finding.id,
            )
        else:
            url = _url("audits:detail", organization, campaign_id=finding.campaign_id)
        results.append(
            Result(
                finding.title,
                url,
                reference=finding.reference,
                context=f"{finding.get_finding_type_display()} · {finding.campaign.name}",
                icon="i-flag",
            )
        )
    return results


# (libellé du groupe, permission pour ouvrir les résultats, fonction de recherche)
SOURCES = (
    (gettext_lazy("Études de risques"), Perm.STUDY_VIEW, _studies),
    (gettext_lazy("Risques"), Perm.STUDY_VIEW, _risks),
    (gettext_lazy("Mesures de sécurité"), Perm.ORG_VIEW, _measures),
    (gettext_lazy("Évaluations de conformité"), Perm.ORG_VIEW, _assessments),
    (gettext_lazy("Campagnes d'audit"), Perm.ORG_VIEW, _campaigns),
    (gettext_lazy("Constats d'audit"), Perm.ORG_VIEW, _findings),
)


def search(membership: Membership, query) -> list[Group]:
    """
    Groupes de résultats NON VIDES pour le membre. Pages d'abord ; objets métier
    seulement à partir de MIN_LENGTH caractères.
    """
    query = normalize(query)
    groups = [pages(membership, query)]
    if len(query) >= MIN_LENGTH:
        for label, permission, find in SOURCES:
            if role_has_permission(membership.role, permission):
                groups.append(Group(str(label), find(membership.organization, query)))
    return [group for group in groups if group.results]
