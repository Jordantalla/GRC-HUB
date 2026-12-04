"""
Calculs des ateliers 2 et 3 d'EBIOS RM : FONCTIONS PURES.

« Pure » : aucune base de données, aucun effet de bord ; le résultat ne dépend que
des paramètres. Ces fonctions se testent donc facilement et exhaustivement.

Les calculs utilisent des FRACTIONS exactes (fractions.Fraction) et non des nombres
à virgule flottante : 0,1 + 0,2 vaut 0,30000000000000004 en flottant, ce qui
pourrait placer une partie prenante dans la mauvaise zone pile sur un seuil.
"""

import math
from dataclasses import dataclass
from decimal import Decimal
from fractions import Fraction

from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy

from apps.i18n import decimal_text
from apps.risk_core.scales import LEVEL_COUNT

# Seuils par défaut de la cartographie de menace. VALEURS INDICATIVES, choix de
# conception (REQUIREMENTS RM-2) : chaque étude peut les adapter.
DEFAULT_DANGER_THRESHOLD = Decimal("2.5")
DEFAULT_CONTROL_THRESHOLD = Decimal("1")
# Bornes possibles du niveau de menace : 1×1 / (4×4) et 4×4 / (1×1).
MIN_THREAT = Fraction(1, LEVEL_COUNT * LEVEL_COUNT)
MAX_THREAT = Fraction(LEVEL_COUNT * LEVEL_COUNT)


class ThreatError(ValueError):
    """Donnée hors des bornes de la méthode."""


def check_level(value, name: str) -> int:
    """Une cotation est un ENTIER de 1 à 4 (un booléen n'est pas accepté)."""
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= LEVEL_COUNT:
        raise ThreatError(
            _("%(name)s : la cotation doit être un entier de 1 à %(max)s.")
            % {"name": name, "max": LEVEL_COUNT}
        )
    return value


# --------------------------------------------------------------------------- #
# Atelier 2 : pertinence d'un couple source de risque / objectif visé          #
# --------------------------------------------------------------------------- #

# Score = motivation + ressources + activité (de 3 à 12). Choix de conception
# INDICATIF : il aide à comparer les couples, la décision de les retenir reste
# humaine et justifiée.
RELEVANCE_LABELS = [
    (5, gettext_lazy("Faible")),
    (8, gettext_lazy("Moyenne")),
    (10, gettext_lazy("Élevée")),
    (12, gettext_lazy("Très élevée")),
]


@dataclass(frozen=True)
class Relevance:
    score: int
    label: str
    rank: int  # 1 à 4, pour la couleur du badge


def relevance(motivation: int, resources: int, activity: int) -> Relevance:
    score = (
        check_level(motivation, _("Motivation"))
        + check_level(resources, _("Ressources"))
        + check_level(activity, _("Activité"))
    )
    for rank, (ceiling, label) in enumerate(RELEVANCE_LABELS, start=1):
        if score <= ceiling:
            return Relevance(score, label, rank)
    raise AssertionError(_("inaccessible : le score est au plus 12"))  # pragma: no cover


# --------------------------------------------------------------------------- #
# Atelier 3 : niveau de menace d'une partie prenante (RM-2)                    #
# --------------------------------------------------------------------------- #


def threat_level(dependency: int, penetration: int, maturity: int, trust: int) -> Fraction:
    """
    RM-2 : menace = (dépendance × pénétration) / (maturité cyber × confiance).

    Plus une partie prenante est indispensable et a d'accès à notre SI, plus elle
    expose ; plus elle est mature en cybersécurité et digne de confiance, moins elle
    expose.
    """
    exposure = check_level(dependency, _("Dépendance")) * check_level(penetration, _("Pénétration"))
    reliability = check_level(maturity, _("Maturité cyber")) * check_level(trust, _("Confiance"))
    return Fraction(exposure, reliability)


class Zone:
    DANGER = "DANGER"
    CONTROL = "CONTROL"
    WATCH = "WATCH"

    LABELS = {
        DANGER: gettext_lazy("Danger"),
        CONTROL: gettext_lazy("Contrôle"),
        WATCH: gettext_lazy("Veille"),
    }


def check_thresholds(danger, control) -> None:
    """Les deux seuils doivent être ordonnés et dans les bornes du niveau de menace."""
    for value in (danger, control):
        if isinstance(value, bool) or not isinstance(value, (int, Decimal, Fraction)):
            raise ThreatError(_("Les seuils doivent être des nombres."))
    if not MIN_THREAT < Fraction(control) < Fraction(danger) <= MAX_THREAT:
        raise ThreatError(
            _(
                "Le seuil de contrôle doit être strictement inférieur au seuil de danger, "
                "et les deux compris entre %(min)s (exclu) et %(max)s."
            )
            % {"min": f"{float(MIN_THREAT):g}", "max": MAX_THREAT}
        )


def zone(level: Fraction, danger, control) -> str:
    """Zone de la cartographie : un niveau ÉGAL au seuil appartient à la zone supérieure."""
    check_thresholds(danger, control)
    if level >= Fraction(danger):
        return Zone.DANGER
    if level >= Fraction(control):
        return Zone.CONTROL
    return Zone.WATCH


def format_level(level: Fraction) -> str:
    """Affichage à 2 décimales dans la langue active : « 2,25 » (fr), « 2.25 » (en)."""
    return decimal_text(Decimal(f"{float(level):.2f}"), 2)


# --------------------------------------------------------------------------- #
# Géométrie du radar                                                          #
# --------------------------------------------------------------------------- #

RADAR_CENTER = 210
RADAR_RADIUS = 160


def radar_radius(level: Fraction) -> float:
    """
    Distance au centre : plus la menace est FORTE, plus le point est PROCHE du centre
    (convention de la cartographie EBIOS RM, « la cible au centre »).
    r = R / (1 + menace) : décroissante, toujours positive, jamais hors du cadre.
    """
    return RADAR_RADIUS / (1 + float(level))


def radar_point(level: Fraction, sector: int, slot: int, slots: int, sectors: int):
    """
    Coordonnées (x, y) d'un point. Chaque catégorie de partie prenante occupe un
    SECTEUR angulaire ; les parties prenantes d'une même catégorie y sont réparties
    régulièrement (« slot » = rang dans le secteur, « slots » = nombre total).
    """
    width = 2 * math.pi / sectors
    angle = -math.pi / 2 + sector * width + width * (slot + 1) / (slots + 1)
    distance = radar_radius(level)
    return (
        round(RADAR_CENTER + distance * math.cos(angle), 1),
        round(RADAR_CENTER + distance * math.sin(angle), 1),
    )


def sector_edge(sector: int, sectors: int, distance: float):
    """Point du bord d'un secteur (pour tracer les séparations et placer les libellés)."""
    angle = -math.pi / 2 + sector * 2 * math.pi / sectors
    return (
        round(RADAR_CENTER + distance * math.cos(angle), 1),
        round(RADAR_CENTER + distance * math.sin(angle), 1),
    )


def sector_label_position(sector: int, sectors: int):
    """Position et alignement du libellé d'un secteur, au milieu de son arc extérieur."""
    angle = -math.pi / 2 + (sector + 0.5) * 2 * math.pi / sectors
    distance = RADAR_RADIUS + 18
    x = RADAR_CENTER + distance * math.cos(angle)
    y = RADAR_CENTER + distance * math.sin(angle) + 4
    cos = math.cos(angle)
    anchor = "middle" if abs(cos) < 0.2 else ("start" if cos > 0 else "end")
    return round(x, 1), round(y, 1), anchor
