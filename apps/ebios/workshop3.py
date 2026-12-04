"""
Lecture de l'atelier 3 : parties prenantes, cartographie de menace (radar),
scénarios stratégiques et complétude.
"""

from collections import defaultdict
from dataclasses import dataclass

from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy

from apps.risk_core.models import RiskStudy

from . import threat
from .models import RiskOriginPair, Stakeholder, StakeholderCategory, StrategicScenario
from .services import get_thresholds
from .workshop1 import Check


def evaluate_completeness(
    *,
    stakeholders: int,
    scenarios: int,
    retained_pairs_covered: list[bool],
    danger_residual_unhandled: int,
) -> list[Check]:
    """
    FONCTION PURE : points à vérifier pour l'atelier 3.
    danger_residual_unhandled : parties prenantes en zone de danger AVANT mesures
    qui n'ont pas de cotation résiduelle ou qui y restent APRÈS mesures.
    """
    has_pairs = bool(retained_pairs_covered)
    return [
        Check(_("Au moins une partie prenante de l'écosystème est cotée"), stakeholders > 0),
        Check(_("Au moins un scénario stratégique est décrit"), scenarios > 0),
        Check(
            _("Chaque couple retenu à l'atelier 2 a au moins un scénario stratégique"),
            has_pairs and all(retained_pairs_covered),
        ),
        Check(
            _("Des mesures ramènent chaque partie prenante hors de la zone de danger"),
            stakeholders > 0 and danger_residual_unhandled == 0,
        ),
    ]


@dataclass(frozen=True)
class Assessment:
    """Niveau de menace d'une partie prenante et sa zone, avant et après mesures."""

    level: object  # Fraction
    zone: str
    residual_level: object | None
    residual_zone: str | None

    @property
    def level_display(self) -> str:
        return threat.format_level(self.level)

    @property
    def residual_display(self) -> str:
        return "" if self.residual_level is None else threat.format_level(self.residual_level)


def assess(stakeholder: Stakeholder, danger, control) -> Assessment:
    level = threat.threat_level(*stakeholder.criteria())
    residual = stakeholder.residual_criteria()
    residual_level = None if residual is None else threat.threat_level(*residual)
    return Assessment(
        level=level,
        zone=threat.zone(level, danger, control),
        residual_level=residual_level,
        residual_zone=None
        if residual_level is None
        else threat.zone(residual_level, danger, control),
    )


RADAR_MARGIN = 75

# Libellés courts des secteurs du radar : le libellé complet de la catégorie déborderait de
# la figure. Ils sont traduits, contrairement à un découpage du texte français.
SECTOR_LABELS = {
    StakeholderCategory.CLIENT: gettext_lazy("Client"),
    StakeholderCategory.PARTNER: gettext_lazy("Partenaire"),
    StakeholderCategory.PROVIDER: gettext_lazy("Prestataire"),
    StakeholderCategory.SUBSIDIARY: gettext_lazy("Entité interne"),
    StakeholderCategory.AUTHORITY: gettext_lazy("Autorité"),
    StakeholderCategory.OTHER: gettext_lazy("Autre"),
}


def build_radar(stakeholders: list[Stakeholder], danger, control) -> dict:
    """
    Données de la cartographie (SVG dessiné côté serveur : aucun script, compatible
    avec la politique CSP stricte). Les coordonnées sont des ATTRIBUTS SVG, les
    couleurs des CLASSES CSS : aucun attribut « style » n'est nécessaire.
    """
    categories = list(StakeholderCategory)
    sectors = len(categories)
    by_category = defaultdict(list)
    for number, stakeholder in enumerate(stakeholders, start=1):
        by_category[stakeholder.category].append((number, stakeholder))

    points = []
    for sector, category in enumerate(categories):
        members = by_category[category.value]
        for slot, (number, stakeholder) in enumerate(members):
            a = stakeholder.assessment
            x, y = threat.radar_point(a.level, sector, slot, len(members), sectors)
            point = {"number": number, "name": stakeholder.name, "x": x, "y": y, "zone": a.zone}
            if a.residual_level is not None and a.residual_level != a.level:
                rx, ry = threat.radar_point(a.residual_level, sector, slot, len(members), sectors)
                point.update(rx=rx, ry=ry, residual_zone=a.residual_zone)
            points.append(point)

    sector_lines = [threat.sector_edge(s, sectors, threat.RADAR_RADIUS) for s in range(sectors)]
    labels = []
    for sector, category in enumerate(categories):
        x, y, anchor = threat.sector_label_position(sector, sectors)
        labels.append({"x": x, "y": y, "anchor": anchor, "text": str(SECTOR_LABELS[category])})
    return {
        "center": threat.RADAR_CENTER,
        "outer": threat.RADAR_RADIUS,
        "control_r": round(threat.radar_radius(control), 1),
        "danger_r": round(threat.radar_radius(danger), 1),
        "sector_lines": sector_lines,
        "labels": labels,
        "points": points,
        # Marge horizontale : les libellés des secteurs latéraux débordent du cercle.
        "viewbox": f"{-RADAR_MARGIN} 0 {2 * threat.RADAR_CENTER + 2 * RADAR_MARGIN} "
        f"{2 * threat.RADAR_CENTER}",
    }


def workshop3_content(study: RiskStudy) -> dict:
    danger, control = get_thresholds(study)
    stakeholders = list(Stakeholder.objects.filter(study=study))
    for stakeholder in stakeholders:
        stakeholder.assessment = assess(stakeholder, danger, control)
    scenarios = list(
        StrategicScenario.objects.filter(study=study)
        .select_related("risk_origin_pair", "feared_event__business_value")
        .prefetch_related("stakeholders")
    )
    retained = list(
        RiskOriginPair.objects.filter(study=study, retained=True).prefetch_related("scenarios")
    )
    in_danger = [s for s in stakeholders if s.assessment.zone == threat.Zone.DANGER]
    checks = evaluate_completeness(
        stakeholders=len(stakeholders),
        scenarios=len(scenarios),
        retained_pairs_covered=[bool(pair.scenarios.all()) for pair in retained],
        danger_residual_unhandled=sum(
            s.assessment.residual_zone in (None, threat.Zone.DANGER) for s in in_danger
        ),
    )
    return {
        "stakeholders": stakeholders,
        "scenarios": scenarios,
        "retained_pairs": retained,
        "danger_threshold": danger,
        "control_threshold": control,
        "radar": build_radar(stakeholders, danger, control),
        "zone_labels": threat.Zone.LABELS,
        "checks": checks,
        "complete": all(check.ok for check in checks),
        "done_count": sum(check.ok for check in checks),
    }
