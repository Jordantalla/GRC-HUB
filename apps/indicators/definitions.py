"""
Fiches des indicateurs (EF-91), à la manière de l'ISO/IEC 27004 : pour chacun, une
formule, une unité et le sens d'évolution souhaité. SOURCE UNIQUE : la page, les
relevés et les tests lisent cette liste.

Ajouter un indicateur = ajouter une fiche ici et son calcul dans collect.py ; les
anciens relevés, qui ne le contiennent pas, l'affichent « non disponible ».
"""

from dataclasses import dataclass

COUNT = "count"
PERCENT = "percent"
LOWER_IS_BETTER = "down"
HIGHER_IS_BETTER = "up"


@dataclass(frozen=True)
class Indicator:
    code: str
    section: str
    label: str
    unit: str
    better: str
    formula: str


INDICATORS = (
    Indicator(
        "risks_total", "Risques", "Risques des études de référence", COUNT, LOWER_IS_BETTER,
        "Nombre de risques des études validées en vigueur (non archivées, non remplacées).",
    ),
    Indicator(
        "risks_high", "Risques", "Risques élevés ou critiques", COUNT, LOWER_IS_BETTER,
        "Risques dont le niveau actuel (résiduel s'il est évalué, sinon initial) est élevé "
        "ou critique.",
    ),
    Indicator(
        "risks_above_unaccepted", "Risques", "Risques au-dessus du seuil non acceptés", COUNT,
        LOWER_IS_BETTER,
        "Risques dont le niveau actuel dépasse le seuil d'acceptation de leur étude, sans "
        "acceptation formelle valide.",
    ),
    Indicator(
        "acceptances_to_review", "Risques", "Acceptations à réexaminer", COUNT, LOWER_IS_BETTER,
        "Acceptations dont la date de revue est atteinte ou dont l'évaluation a changé.",
    ),
    Indicator(
        "plan_completion", "Traitement", "Réalisation du plan de traitement", PERCENT,
        HIGHER_IS_BETTER,
        "Mesures terminées / mesures non abandonnées (mesures archivées exclues).",
    ),
    Indicator(
        "measures_overdue", "Traitement", "Mesures en retard", COUNT, LOWER_IS_BETTER,
        "Mesures à faire ou en cours dont l'échéance est dépassée.",
    ),
    Indicator(
        "compliance_iso27001", "Conformité", "Conformité ISO/IEC 27001", PERCENT,
        HIGHER_IS_BETTER,
        "Taux de l'évaluation ISO/IEC 27001 non archivée la plus récente (conforme = 1, "
        "partiel = 0,5 ; non applicable exclu).",
    ),
    Indicator(
        "compliance_nis2", "Conformité", "Conformité NIS2", PERCENT, HIGHER_IS_BETTER,
        "Taux de l'évaluation NIS2 non archivée la plus récente (même formule).",
    ),
    Indicator(
        "nonconformities_open", "Audits", "Non-conformités d'audit non closes", COUNT,
        LOWER_IS_BETTER,
        "Non-conformités majeures ou mineures dont le suivi n'est pas clos.",
    ),
    Indicator(
        "reviews_overdue", "Pilotage", "Revues d'étude en retard", COUNT, LOWER_IS_BETTER,
        "Études de référence dont l'échéance de revue périodique est dépassée.",
    ),
)  # fmt: skip

BY_CODE = {indicator.code: indicator for indicator in INDICATORS}
