"""
Règles de cotation MEHARI : FONCTIONS PURES (aucun accès à la base).

Principe de la méthode (CLUSIF), reformulé par l'auteur :

- un SCÉNARIO décrit ce qui peut arriver à un actif (ex. « vol d'un portable contenant
  des dossiers patients ») ;
- sans aucune mesure, il a une EXPOSITION NATURELLE (chance qu'il survienne, 1 à 4) et
  un IMPACT INTRINSÈQUE (gravité des conséquences, 1 à 4) ;
- les mesures en place jouent sur deux axes :
    * DISSUASION et PRÉVENTION réduisent la POTENTIALITÉ (le scénario survient moins) ;
    * CONFINEMENT, PALLIATION et RÉCUPÉRATION réduisent l'IMPACT (il fait moins mal) ;
- potentialité et impact placent le scénario dans la matrice de l'étude : c'est son
  niveau de risque (la « gravité » du scénario dans le vocabulaire MEHARI).

IMPORTANT (RM-PI-3) : les grilles officielles de MEHARI appartiennent à sa base de
connaissances, dont la licence n'a pas été vérifiée. La réduction ci-dessous est une
SIMPLIFICATION de l'auteur, volontairement lisible : la mesure la plus efficace d'un
axe réduit la cotation de 0, 1 ou 2 niveaux, sans descendre sous 1.
"""

from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy

from apps.risk_core.scales import LEVEL_COUNT

# Efficacité d'une mesure, de 1 à 4 (None : aucune mesure de ce type).
EFFICACY_LABELS = {
    1: gettext_lazy("Insuffisante"),
    2: gettext_lazy("Moyenne"),
    3: gettext_lazy("Efficace"),
    4: gettext_lazy("Très efficace"),
}

# Réduction apportée par la MEILLEURE mesure d'un axe, selon son efficacité.
# Une mesure insuffisante ou moyenne ne suffit pas à changer de niveau.
REDUCTION = {1: 0, 2: 0, 3: 1, 4: 2}

POTENTIALITY_MEASURES = ("dissuasion", "prevention")
IMPACT_MEASURES = ("confinement", "palliation", "recovery")
MEASURE_FIELDS = (*POTENTIALITY_MEASURES, *IMPACT_MEASURES)


class MehariRuleError(ValueError):
    """Cotation incohérente ; le message est destiné à l'utilisateur."""


def _rating(value, name: str, *, optional: bool = False):
    if value is None and optional:
        return None
    # bool est un sous-type de int en Python : True vaudrait 1 ; on l'exclut.
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= LEVEL_COUNT:
        raise MehariRuleError(
            _("%(name)s doit être un niveau de 1 à %(max)s.") % {"name": name, "max": LEVEL_COUNT}
        )
    return value


def reduction(efficacies) -> int:
    """Nombre de niveaux retirés par la mesure la plus efficace (0 sans mesure)."""
    levels = [_rating(e, _("L'efficacité d'une mesure"), optional=True) for e in efficacies]
    best = max((e for e in levels if e is not None), default=None)
    return REDUCTION[best] if best is not None else 0


def reduced(intrinsic: int, efficacies, *, name: str) -> int:
    """Cotation après mesures : jamais en dessous de 1 (le risque zéro n'existe pas)."""
    return max(1, _rating(intrinsic, name) - reduction(efficacies))


def potentiality(natural_exposure: int, dissuasion=None, prevention=None) -> int:
    return reduced(natural_exposure, (dissuasion, prevention), name="L'exposition naturelle")


def impact(intrinsic_impact: int, confinement=None, palliation=None, recovery=None) -> int:
    return reduced(
        intrinsic_impact, (confinement, palliation, recovery), name=_("L'impact intrinsèque")
    )


def check_scenario(data: dict) -> None:
    """
    Vérifie une cotation complète. Une mesure qui RÉDUIT le risque (efficace ou très
    efficace) doit être décrite : sans preuve, le calcul ne vaut rien en audit.
    """
    _rating(data.get("natural_exposure"), "L'exposition naturelle")
    _rating(data.get("intrinsic_impact"), _("L'impact intrinsèque"))
    for field in MEASURE_FIELDS:
        _rating(data.get(field), _("L'efficacité d'une mesure"), optional=True)
    if (
        reduction(data.get(f) for f in MEASURE_FIELDS)
        and not (data.get("existing_measures") or "").strip()
    ):
        raise MehariRuleError(
            _(
                "Décrivez les mesures en place : elles justifient la réduction de la "
                "potentialité ou de l'impact."
            )
        )
