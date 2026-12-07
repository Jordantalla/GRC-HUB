"""
Règles de l'assistant pour les scénarios MEHARI (EF-101 CA4). Fonctions pures.

Formulations propres au projet : aucune grille ni aucun texte de la base de
connaissances MEHARI (RM-PI-3, RM-17).
"""

from django.utils.translation import gettext as _

from apps.mehari import rules
from apps.risk_core.scales import LEVEL_COUNT

from .findings import SHORT_TEXT, Finding, Level

EFFECTIVE = 3  # efficacité « efficace » (3) ou « très efficace » (4)


def effective_measures_undescribed(content: dict) -> list[Finding]:
    """
    Une mesure jugée efficace doit être identifiable : laquelle, où, comment ?
    Le service refuse déjà une réduction sans aucune description ; l'assistant signale
    celle qui tient en quelques mots.
    """
    return [
        Finding(
            Level.REVIEW,
            "MEH-MEASURES",
            _(
                "Le scénario « %(scenario)s » compte des mesures jugées efficaces, mais les "
                "mesures en place sont décrites très brièvement."
            )
            % {"scenario": scenario},
            _(
                "Une efficacité « efficace » ou « très efficace » réduit la cotation du risque. "
                "Précisez quelles mesures, sur quel périmètre : c'est ce qu'un auditeur "
                "demandera, et ce qui permet de les maintenir."
            ),
            "scenario-mehari",
            scenario.id,
            str(scenario),
        )
        for scenario in content["scenarios"]
        if any((getattr(scenario, field) or 0) >= EFFECTIVE for field in rules.MEASURE_FIELDS)
        and len(scenario.existing_measures.strip()) < SHORT_TEXT
    ]


def maximal_impact_unmitigated(content: dict) -> list[Finding]:
    """Un impact maximal sans aucune mesure qui le limite mérite d'être examiné."""
    return [
        Finding(
            Level.REVIEW,
            "MEH-IMPACT",
            _(
                "Le scénario « %(scenario)s » a un impact intrinsèque maximal sans aucune "
                "mesure de confinement, de palliation ou de récupération."
            )
            % {"scenario": scenario},
            _(
                "Quand un scénario ferait très mal, on ne compte pas seulement sur la "
                "prévention : limiter les dégâts (confinement), assurer la continuité "
                "(palliation) et revenir à la normale (récupération). Vérifiez si de telles "
                "mesures existent ou doivent être prévues."
            ),
            "scenario-mehari",
            scenario.id,
            str(scenario),
        )
        for scenario in content["scenarios"]
        if scenario.intrinsic_impact == LEVEL_COUNT
        and all(getattr(scenario, field) is None for field in rules.IMPACT_MEASURES)
    ]


RULES = [effective_measures_undescribed, maximal_impact_unmitigated]
