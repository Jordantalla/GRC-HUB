"""
Chiffres clés du tableau de bord (étape 18b) : FONCTIONS PURES (aucun accès à la base).

Les valeurs viennent du module Indicateurs (EF-91) : même calcul, même formule, même
sens d'évolution que la page « Indicateurs ». Le tableau de bord n'invente aucun chiffre.

La courbe de tendance (sparkline) est un dessin SVG calculé ici, côté serveur : aucun
script, aucun style en ligne (CSP stricte). Elle est DÉCORATIVE : les mêmes valeurs
sont écrites en texte pour les lecteurs d'écran (WCAG 1.1.1).
"""

from dataclasses import dataclass

from apps.indicators import rules
from apps.indicators.definitions import BY_CODE, Indicator

# Quatre indicateurs, un par domaine : risques, traitement, conformité, audits.
CODES = (
    "risks_above_unaccepted",
    "measures_overdue",
    "compliance_iso27001",
    "nonconformities_open",
)
POINTS = 6  # relevés affichés dans la courbe, valeur actuelle comprise

WIDTH, HEIGHT, MARGIN = 96, 32, 3

TONES = {
    rules.Trend.FAVORABLE: "ok",
    rules.Trend.UNFAVORABLE: "bad",
    rules.Trend.STABLE: "flat",
    rules.Trend.UNKNOWN: "flat",
}


@dataclass(frozen=True)
class Spark:
    # Chaînes déjà formatées : un nombre passé au gabarit serait écrit à la française
    # (« 92,5 »), ce qui casserait les coordonnées SVG.
    points: str  # attribut « points » d'une <polyline>
    last_x: str
    last_y: str


@dataclass(frozen=True)
class Kpi:
    indicator: Indicator
    value: str
    evolution: rules.Evolution
    delta: str
    tone: str
    since: str  # mois du relevé de comparaison (« 11/2026 »), vide sans relevé
    history: list[tuple[str, str]]  # (mois, valeur) pour l'alternative textuelle
    spark: Spark | None


def sparkline(values: list) -> Spark | None:
    """
    Coordonnées d'une courbe de WIDTH × HEIGHT pour une suite de valeurs.

    Les valeurs absentes (None : indicateur non disponible ce mois-là) sont ignorées.
    Moins de deux valeurs : pas de courbe (une tendance demande deux points).
    Une série constante est dessinée au milieu de la hauteur.
    """
    known = [v for v in values if v is not None]
    if len(known) < 2:
        return None
    low, high = min(known), max(known)
    step = (WIDTH - 2 * MARGIN) / (len(known) - 1)
    usable = HEIGHT - 2 * MARGIN
    coords = []
    for index, value in enumerate(known):
        x = MARGIN + index * step
        # L'axe vertical du SVG descend : la valeur la plus haute est en haut (y petit).
        y = HEIGHT / 2 if high == low else MARGIN + (high - value) / (high - low) * usable
        coords.append((round(x, 1), round(y, 1)))
    return Spark(
        points=" ".join(f"{x:g},{y:g}" for x, y in coords),
        last_x=f"{coords[-1][0]:g}",
        last_y=f"{coords[-1][1]:g}",
    )


def build(current: dict, snapshots: list, current_label: str) -> list[Kpi]:
    """
    current : valeurs actuelles (apps.indicators.collect.compute) ;
    snapshots : relevés du plus ancien au plus récent (au plus POINTS - 1) ;
    current_label : libellé de la valeur actuelle dans l'historique (« Aujourd'hui »).
    """
    last = snapshots[-1] if snapshots else None
    result = []
    for code in CODES:
        indicator = BY_CODE[code]
        value = current[code]
        previous = last.values.get(code) if last else None
        evolution = rules.evolution(indicator, previous, value)
        series = [s.values.get(code) for s in snapshots] + [value]
        history = [
            (f"{s.period:%m/%Y}", rules.display(indicator, s.values.get(code))) for s in snapshots
        ]
        history.append((current_label, rules.display(indicator, value)))
        result.append(
            Kpi(
                indicator=indicator,
                value=rules.display(indicator, value),
                evolution=evolution,
                delta=rules.format_delta(indicator, evolution.delta),
                tone=TONES[evolution.state],
                since=f"{last.period:%m/%Y}" if last else "",
                history=history,
                spark=sparkline(series),
            )
        )
    return result
