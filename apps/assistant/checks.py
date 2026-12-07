"""
Assistant méthodologique, niveau 1 : moteur des contrôles de cohérence (EF-101).

- workshop_findings / mehari_findings : constats d'UNE page, calculés sur le contenu
  qu'elle a déjà chargé (aucune requête de plus, EF-103 CA4) ;
- study_report : tous les constats d'une étude, pour la page « Contrôle de l'étude »
  et le rappel avant validation. Il relit l'étude atelier par atelier : un nombre de
  requêtes fixe, quel que soit le nombre d'éléments ;
- present : ajoute à chaque constat le lien de correction, seulement si la personne a
  le droit de modifier l'élément (refus par défaut ; la page de modification revérifie).

Les règles elles-mêmes sont dans rules_ebios.py, rules_mehari.py et rules_treatment.py.
"""

from dataclasses import dataclass, field

from django.db.models import Prefetch
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy

from apps.compliance.models import ComplianceStatus, RequirementAssessment
from apps.compliance.soa import SOA_FRAMEWORK_CODES
from apps.ebios.kinds import KINDS
from apps.risk_core.models import Risk, StudyMethod
from apps.risk_core.scales import is_acceptable
from apps.treatment.models import SecurityMeasure

from . import rules_ebios, rules_mehari, rules_treatment
from .findings import Finding, Level

__all__ = ["RULES", "Finding", "Level", "mehari_findings", "present", "workshop_findings"]

RULES = rules_ebios.RULES


def _sorted(findings: list[Finding]) -> list[Finding]:
    """Du plus grave au moins grave ; ordre des règles conservé à niveau égal."""
    return sorted(findings, key=lambda finding: finding.level)


def workshop_findings(number: int, content: dict) -> list[Finding]:
    """Constats d'un atelier d'EBIOS RM."""
    return _sorted([f for rule in RULES.get(number, []) for f in rule(content)])


def mehari_findings(content: dict) -> list[Finding]:
    """Constats de la page des scénarios MEHARI."""
    return _sorted([f for rule in rules_mehari.RULES for f in rule(content)])


# --------------------------------------------------------------------------- #
# Liens de correction                                                          #
# --------------------------------------------------------------------------- #


def edit_url(finding: Finding, study, can) -> str:
    """Adresse de la page qui corrige le constat, ou "" si la personne ne peut pas modifier."""
    if finding.item_id is None:
        return ""
    org_id = study.organization_id
    study_editable = can.study_edit and study.is_editable
    if finding.kind in KINDS and study_editable:
        return reverse(
            "ebios:item_update",
            kwargs={
                "org_id": org_id,
                "study_id": study.id,
                "kind": finding.kind,
                "item_id": finding.item_id,
            },
        )
    if finding.kind == "risque" and study_editable:
        return reverse(
            "risk_core:risk_update",
            kwargs={"org_id": org_id, "study_id": study.id, "risk_id": finding.item_id},
        )
    if finding.kind == "scenario-mehari" and study_editable:
        return reverse(
            "mehari:update",
            kwargs={"org_id": org_id, "study_id": study.id, "scenario_id": finding.item_id},
        )
    if finding.kind == "mesure" and can.treatment_edit:
        return reverse("treatment:update", kwargs={"org_id": org_id, "measure_id": finding.item_id})
    if finding.kind == "exigence" and can.compliance_edit:
        return reverse(
            "compliance:item",
            kwargs={
                "org_id": org_id,
                "assessment_id": finding.parent_id,
                "item_id": finding.item_id,
            },
        )
    return ""


@dataclass(frozen=True)
class Entry:
    """Un constat prêt à afficher : lien de correction et, sur la page d'étude, sa section."""

    finding: Finding
    url: str = ""
    section: str = ""
    section_url: str = ""


def present(findings: list[Finding], study, can, section: str = "", section_url: str = ""):
    return [
        Entry(finding, edit_url(finding, study, can), str(section), section_url)
        for finding in findings
    ]


# --------------------------------------------------------------------------- #
# Contrôle de l'étude entière                                                  #
# --------------------------------------------------------------------------- #


@dataclass
class Report:
    entries: list[Entry] = field(default_factory=list)

    def count(self, level: Level) -> int:
        return sum(entry.finding.level == level for entry in self.entries)

    @property
    def to_fix(self) -> int:
        return self.count(Level.FIX)

    @property
    def to_review(self) -> int:
        return self.count(Level.REVIEW)

    @property
    def tips(self) -> int:
        return self.count(Level.TIP)


def _measures_prefetch() -> Prefetch:
    """Mesures actives des risques, avec leur responsable (règles du traitement)."""
    return Prefetch(
        "measures",
        queryset=SecurityMeasure.objects.filter(is_archived=False)
        .select_related("owner")
        .order_by("number"),
    )


def _soa_findings(study, measures: list) -> list[Finding]:
    """Exigences de la SoA exclues alors qu'une mesure de l'étude s'y rattache."""
    if not measures:
        return []
    through = RequirementAssessment.measures.through
    linked = through.objects.filter(securitymeasure_id__in=[m.id for m in measures]).values(
        "requirementassessment_id"
    )
    items = (
        RequirementAssessment.objects.filter(
            id__in=linked,
            status=ComplianceStatus.NOT_APPLICABLE,
            assessment__organization_id=study.organization_id,
            assessment__is_archived=False,
            assessment__framework__code__in=SOA_FRAMEWORK_CODES,
        )
        .select_related("requirement")
        .prefetch_related(Prefetch("measures", queryset=SecurityMeasure.objects.order_by("number")))
        .order_by("requirement__order")
    )
    return rules_treatment.excluded_but_planned(list(items))


SECTION_TREATMENT = gettext_lazy("Traitement et déclaration d'applicabilité")
SECTION_REGISTER = gettext_lazy("Registre et traitement")
SECTION_MEHARI = gettext_lazy("Scénarios MEHARI")


def _ebios_entries(study, can, today) -> tuple[list[Entry], list]:
    # Import local : les ateliers importent ce module (panneaux) ; l'inverse créerait un cycle.
    from apps.ebios.workshop1 import workshop1_content
    from apps.ebios.workshop2 import workshop2_content
    from apps.ebios.workshop3 import workshop3_content
    from apps.ebios.workshop4 import workshop4_content
    from apps.ebios.workshop5 import workshop5_content

    loaders = [
        workshop1_content,
        workshop2_content,
        workshop3_content,
        workshop4_content,
        workshop5_content,
    ]
    entries, measures = [], []
    for number, load in enumerate(loaders, start=1):
        content = load(study)
        content["today"] = today
        url = reverse(
            f"ebios:workshop{number}",
            kwargs={"org_id": study.organization_id, "study_id": study.id},
        )
        section = _("Atelier %(number)s") % {"number": number}
        entries += present(workshop_findings(number, content), study, can, section, url)
        if number == 5:
            measures = list({m.id: m for r in content["risks"] for m in r.measures.all()}.values())
    return entries, measures


def _mehari_entries(study, can, today) -> tuple[list[Entry], list]:
    from apps.mehari.models import Scenario

    url = reverse(
        "mehari:scenarios", kwargs={"org_id": study.organization_id, "study_id": study.id}
    )
    scenarios = list(Scenario.objects.filter(study=study))
    entries = present(mehari_findings({"scenarios": scenarios}), study, can, SECTION_MEHARI, url)
    risks = list(Risk.objects.filter(study=study).prefetch_related(_measures_prefetch()))
    threshold = study.scales.acceptance_threshold
    for risk in risks:
        risk.acceptable = bool(risk.level) and is_acceptable(risk.level, threshold)
    content = {"risks": risks, "today": today}
    register_rules = [
        rules_ebios.unacceptable_without_strategy,
        rules_ebios.reduce_without_measures,
        rules_ebios.worse_residual_risks,
        rules_ebios.register_measures,
    ]
    register_url = reverse(
        "risk_core:register", kwargs={"org_id": study.organization_id, "study_id": study.id}
    )
    findings = _sorted([f for rule in register_rules for f in rule(content)])
    entries += present(findings, study, can, SECTION_REGISTER, register_url)
    measures = list({m.id: m for r in risks for m in r.measures.all()}.values())
    return entries, measures


def study_report(study, can) -> Report:
    """Tous les constats d'une étude, du plus grave au moins grave (EF-101 CA2)."""
    today = timezone.localdate()
    if study.method == StudyMethod.MEHARI:
        entries, measures = _mehari_entries(study, can, today)
    else:
        entries, measures = _ebios_entries(study, can, today)
    soa_url = reverse("compliance:list", kwargs={"org_id": study.organization_id})
    entries += present(_soa_findings(study, measures), study, can, SECTION_TREATMENT, soa_url)
    return Report(sorted(entries, key=lambda entry: entry.finding.level))
