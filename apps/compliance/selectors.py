"""
Lectures de la conformité : TOUJOURS filtrées par organisation (anti-IDOR).
Les référentiels, eux, sont communs à toutes les organisations.
"""

from dataclasses import dataclass

from django.db.models import Prefetch, Q, QuerySet
from django.utils.translation import gettext as _

from apps.organizations.models import Organization
from apps.treatment.models import SecurityMeasure

from . import mapping, rates, soa
from .models import (
    Assessment,
    ComplianceStatus,
    Framework,
    Requirement,
    RequirementAssessment,
    RequirementMapping,
)


def frameworks() -> QuerySet:
    return Framework.objects.order_by("code", "version")


def framework_catalogue() -> list[tuple[Framework, list]]:
    """
    Référentiels et leurs thèmes/exigences, en 3 requêtes. Chaque exigence reçoit
    `mapped_refs` : les identifiants des exigences correspondantes (EF-44 CA5).
    """
    items = list(frameworks())
    requirements = Requirement.objects.filter(framework__in=items).order_by("order")
    mapped: dict = {}
    for source_id, target_ref in RequirementMapping.objects.order_by("target__order").values_list(
        "source_id", "target__ref"
    ):
        mapped.setdefault(source_id, []).append(target_ref)
    by_framework = {f.pk: [] for f in items}
    for requirement in requirements:
        requirement.mapped_refs = mapped.get(requirement.pk, [])
        by_framework[requirement.framework_id].append(requirement)
    return [(f, by_framework[f.pk]) for f in items]


def assessments_of(organization: Organization, *, archived: bool = False) -> QuerySet:
    return (
        Assessment.objects.filter(organization=organization, is_archived=archived)
        .select_related("framework")
        .order_by("name")
    )


def get_assessment(organization: Organization, assessment_id) -> Assessment | None:
    return (
        Assessment.objects.filter(organization=organization, id=assessment_id)
        .select_related("framework")
        .first()
    )


def _items(assessment: Assessment) -> QuerySet:
    return (
        RequirementAssessment.objects.filter(assessment=assessment)
        .select_related("requirement__parent")
        .prefetch_related(
            Prefetch(
                "measures",
                queryset=SecurityMeasure.objects.order_by("number"),
            )
        )
        .order_by("requirement__order")
    )


def get_item(assessment: Assessment, item_id) -> RequirementAssessment | None:
    """Ligne d'une évaluation DÉJÀ obtenue par get_assessment (donc de l'organisation)."""
    return _items(assessment).filter(pk=item_id).first()


@dataclass
class ThemeView:
    theme: Requirement
    items: list
    summary: rates.Summary

    @property
    def rate_text(self) -> str:
        return rates.format_rate(self.summary.rate)


def assessment_overview(assessment: Assessment):
    """Taux global et taux par thème (EF-41 CA2), lignes regroupées par thème."""
    items = list(_items(assessment))
    themes: dict = {}
    for item in items:
        parent = item.requirement.parent
        themes.setdefault(parent.pk, (parent, []))[1].append(item)
    theme_views = [
        ThemeView(
            theme=parent, items=theme_items, summary=rates.summarize(i.status for i in theme_items)
        )
        for parent, theme_items in themes.values()
    ]
    return rates.summarize(i.status for i in items), theme_views


@dataclass(frozen=True)
class PartView:
    label: str
    summary: rates.Summary

    @property
    def rate_text(self) -> str:
        return rates.format_rate(self.summary.rate)


def parts_of(themes: list[ThemeView]) -> list[PartView]:
    """
    Taux séparés « système de management » (clauses obligatoires) et « mesures » (EF-43
    CA4), calculés sur les lignes déjà chargées. Vide si le référentiel n'a qu'une partie.
    """
    groups = {True: [], False: []}
    for theme_view in themes:
        groups[theme_view.theme.mandatory] += [i.status for i in theme_view.items]
    if not groups[True] or not groups[False]:
        return []
    return [
        PartView(_("Système de management (clauses 4 à 10)"), rates.summarize(groups[True])),
        PartView(_("Mesures de sécurité (annexe A)"), rates.summarize(groups[False])),
    ]


def summaries(assessments) -> dict:
    """Taux de plusieurs évaluations en UNE requête (page de liste)."""
    statuses: dict = {a.pk: [] for a in assessments}
    for assessment_id, status in RequirementAssessment.objects.filter(
        assessment__in=list(statuses)
    ).values_list("assessment_id", "status"):
        statuses[assessment_id].append(status)
    return {pk: rates.summarize(values) for pk, values in statuses.items()}


def linkable_measures(organization: Organization, item: RequirementAssessment) -> QuerySet:
    """Mesures actives de l'organisation, plus celles déjà associées (même archivées)."""
    current = [m.pk for m in item.measures.all()]
    return SecurityMeasure.objects.filter(
        Q(is_archived=False) | Q(pk__in=current), organization=organization
    ).order_by("number")


def requirements_for_measure(measure: SecurityMeasure) -> QuerySet:
    """Exigences couvertes par une mesure (fiche mesure), évaluations actives seulement."""
    return (
        RequirementAssessment.objects.filter(
            measures=measure,
            assessment__organization_id=measure.organization_id,
            assessment__is_archived=False,
        )
        .select_related("requirement", "assessment")
        .order_by("assessment__name", "requirement__order")
    )


def soa_rows(assessment: Assessment) -> list[dict]:
    """
    Lignes actuelles de la SoA (3 requêtes, quel que soit le nombre de mesures).
    Annexe A seulement : les exigences obligatoires (clauses 4 à 10) n'y figurent pas.
    """
    items = _items(assessment).filter(requirement__mandatory=False)
    return [soa.build_row(item) for item in items]


def soa_versions(assessment: Assessment) -> QuerySet:
    return assessment.soa_versions.select_related("validated_by").order_by("-number")


def get_soa_version(assessment: Assessment, number: int):
    """Version d'une évaluation DÉJÀ obtenue par get_assessment (donc de l'organisation)."""
    return soa_versions(assessment).filter(number=number).first()


# --------------------------------------------------------------------------- #
# Correspondances entre référentiels (EF-44)                                  #
# --------------------------------------------------------------------------- #


def comparable_assessments(assessment: Assessment) -> QuerySet:
    """
    Évaluations ACTIVES de la même organisation dont le référentiel est la cible d'une
    correspondance depuis celui de `assessment` (ex. ISO 27001 pour une évaluation NIS2).
    """
    targets = RequirementMapping.objects.filter(
        source__framework_id=assessment.framework_id
    ).values("target__framework_id")
    return (
        Assessment.objects.filter(
            organization_id=assessment.organization_id,
            is_archived=False,
            framework_id__in=targets,
        )
        .select_related("framework")
        .order_by("name")
    )


@dataclass(frozen=True)
class Correspondence:
    rows: list  # [(référence, intitulé, statut, libellé)] dans l'ordre du référentiel cible
    suggestion: str | None

    @property
    def suggestion_label(self) -> str:
        return ComplianceStatus(self.suggestion).label if self.suggestion else ""


def correspondences(assessment: Assessment, source: Assessment) -> dict:
    """
    {id d'exigence de `assessment` : Correspondence} d'après l'évaluation `source`
    (de la même organisation : à garantir par l'appelant). 2 requêtes.
    """
    links = RequirementMapping.objects.filter(
        source__framework_id=assessment.framework_id,
        target__framework_id=source.framework_id,
    ).values_list("source_id", "target_id", "target__ref", "target__title", "target__order")
    statuses = dict(
        RequirementAssessment.objects.filter(assessment=source).values_list(
            "requirement_id", "status"
        )
    )
    grouped: dict = {}
    for source_id, target_id, ref, title, order in links:
        status = statuses.get(target_id, ComplianceStatus.NOT_ASSESSED)
        grouped.setdefault(source_id, []).append((order, ref, title, status))
    result = {}
    for requirement_id, rows in grouped.items():
        rows.sort()
        result[requirement_id] = Correspondence(
            rows=[
                (ref, title, status, ComplianceStatus(status).label)
                for _, ref, title, status in rows
            ],
            suggestion=mapping.suggest(status for *_, status in rows),
        )
    return result
