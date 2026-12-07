"""
Assistant méthodologique, niveau 1 : contrôles de cohérence (EF-101).

Chaque règle est une FONCTION PURE : elle reçoit le contenu déjà chargé d'un atelier
(aucune requête supplémentaire, EF-103 CA4) et renvoie des constats. Elle ne bloque
rien (RM-16) : elle signale, l'analyste décide.

Ajouter une règle : écrire la fonction, l'ajouter à la liste de son atelier (RULES),
la tester. Les pages n'ont pas à changer (EF-101 CA7).
"""

from dataclasses import dataclass
from enum import IntEnum

from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy

from apps.ebios import threat
from apps.ebios.models import ApplicationStatus, RiskSourceCategory


class Level(IntEnum):
    """Niveau d'un constat ; l'ordre sert au tri (le plus grave d'abord)."""

    FIX = 1
    REVIEW = 2
    TIP = 3

    @property
    def label(self) -> str:
        return str(LEVEL_LABELS[self])

    @property
    def css(self) -> str:
        return LEVEL_CSS[self]


LEVEL_LABELS = {
    Level.FIX: gettext_lazy("À corriger"),
    Level.REVIEW: gettext_lazy("À vérifier"),
    Level.TIP: gettext_lazy("Conseil"),
}
LEVEL_CSS = {Level.FIX: "fix", Level.REVIEW: "review", Level.TIP: "tip"}


@dataclass(frozen=True)
class Finding:
    """
    Un constat de l'assistant.
    kind et item_id désignent l'élément à corriger (slug d'EBIOS RM, identifiant) ;
    ils sont vides quand le constat porte sur l'atelier entier.
    """

    level: Level
    code: str
    message: str
    explanation: str
    kind: str = ""
    item_id: object = None
    item_label: str = ""


# Seuils des règles (choix de conception, documentés dans REQUIREMENTS.md EF-101).
SHORT_JUSTIFICATION = 40  # caractères : en dessous, une justification est jugée trop brève
HIGH_RELEVANCE = 9  # score sur 12 : au-delà, écarter un couple mérite une explication
LOW_RELEVANCE = 5  # score sur 12 : en dessous, retenir un couple mérite une explication
MANY_PAIRS = 4  # à partir de ce nombre, tout retenir signifie ne rien prioriser


# --------------------------------------------------------------------------- #
# Atelier 1 — cadrage et socle de sécurité                                     #
# --------------------------------------------------------------------------- #


def feared_events_without_impacts(content: dict) -> list[Finding]:
    """Une gravité forte (3 ou 4) doit être justifiée par la description de ses impacts."""
    return [
        Finding(
            Level.FIX,
            "EB1-IMPACTS",
            _(
                "L'événement redouté « %(event)s » est coté G%(gravity)s sans description "
                "des impacts."
            )
            % {"event": event, "gravity": event.gravity},
            _(
                "La gravité mesure les conséquences d'une atteinte. Sans impacts décrits, une "
                "cotation forte ne peut être ni comprise ni défendue devant la direction."
            ),
            "evenements-redoutes",
            event.id,
            str(event),
        )
        for event in content["feared_events"]
        if event.gravity >= 3 and not event.impacts.strip()
    ]


def feared_events_without_categories(content: dict) -> list[Finding]:
    """Les catégories d'impacts (missions, financier, juridique...) guident la cotation."""
    return [
        Finding(
            Level.REVIEW,
            "EB1-CATEGORIES",
            _("L'événement redouté « %(event)s » n'a aucune catégorie d'impacts.")
            % {"event": event},
            _(
                "Les catégories d'impacts (missions, humains, financiers, juridiques, image...) "
                "aident à n'oublier aucune conséquence et à coter la gravité de façon homogène."
            ),
            "evenements-redoutes",
            event.id,
            str(event),
        )
        for event in content["feared_events"]
        if not event.impact_categories
    ]


def orphan_supporting_assets(content: dict) -> list[Finding]:
    """Un bien support sert une valeur métier : sinon, il est hors sujet ou mal relié."""
    return [
        Finding(
            Level.REVIEW,
            "EB1-ASSET-ORPHAN",
            _("Le bien support « %(asset)s » n'est relié à aucune valeur métier.")
            % {"asset": asset},
            _(
                "Un bien support n'a d'intérêt dans l'étude que s'il porte une valeur métier : "
                "reliez-le, ou retirez-le s'il est hors du périmètre."
            ),
            "biens-supports",
            asset.id,
            str(asset),
        )
        for asset in content["supporting_assets"]
        if not asset.business_values.all()
    ]


def single_criterion_values(content: dict) -> list[Finding]:
    """Une valeur métier dont un seul critère est redouté : les autres ont-ils été envisagés ?"""
    findings = []
    for value in content["business_values"]:
        criteria = {event.criterion for event in value.feared_events.all()}
        if len(criteria) == 1:
            event = value.feared_events.all()[0]
            findings.append(
                Finding(
                    Level.TIP,
                    "EB1-ONE-CRITERION",
                    _(
                        "Pour la valeur métier « %(value)s », seul le critère « %(criterion)s » "
                        "est redouté."
                    )
                    % {"value": value, "criterion": event.get_criterion_display()},
                    _(
                        "Vérifiez les autres critères : une information peut être divulguée ou "
                        "altérée, pas seulement rendue indisponible. Si l'atteinte n'est pas "
                        "grave, inutile de l'ajouter."
                    ),
                    "valeurs-metier",
                    value.id,
                    str(value),
                )
            )
    return findings


def unused_missions(content: dict) -> list[Finding]:
    """Une mission qu'aucune valeur métier ne sert ne pèsera pas dans l'analyse."""
    used = {value.mission_id for value in content["business_values"]}
    return [
        Finding(
            Level.TIP,
            "EB1-MISSION-UNUSED",
            _("Aucune valeur métier n'est rattachée à la mission « %(mission)s ».")
            % {"mission": mission},
            _(
                "Les valeurs métier rendent les missions concrètes : rattachez-en au moins une, "
                "sinon cette mission ne sera jamais prise en compte."
            ),
            "missions",
            mission.id,
            str(mission),
        )
        for mission in content["missions"]
        if mission.id not in used
    ]


def baseline_gaps_undescribed(content: dict) -> list[Finding]:
    """Un référentiel mal appliqué sans écarts décrits ni évaluation reliée : rien à exploiter."""
    unfinished = (ApplicationStatus.PARTIAL, ApplicationStatus.NOT_APPLIED)
    return [
        Finding(
            Level.REVIEW,
            "EB1-BASELINE-GAPS",
            _(
                "Le référentiel « %(item)s » n'est pas entièrement appliqué, mais ses écarts "
                "ne sont pas décrits."
            )
            % {"item": item.name},
            _(
                "Les écarts du socle de sécurité sont des vulnérabilités connues : décrivez-les, "
                "ou reliez une évaluation de conformité, pour les retrouver aux ateliers suivants."
            ),
            "socle",
            item.id,
            item.name,
        )
        for item in content["baseline"]
        if item.application_status in unfinished
        and not item.gaps.strip()
        and item.assessment_id is None
    ]


# --------------------------------------------------------------------------- #
# Atelier 2 — sources de risque                                                #
# --------------------------------------------------------------------------- #


def _score(pair) -> int:
    return threat.relevance(pair.motivation, pair.resources, pair.activity).score


def short_retained_justifications(content: dict) -> list[Finding]:
    """Retenir un couple engage la suite de l'étude : la raison doit être explicite."""
    return [
        Finding(
            Level.REVIEW,
            "EB2-JUSTIFICATION",
            _("Le couple retenu « %(pair)s » a une justification très brève.") % {"pair": pair},
            _(
                "Expliquez pourquoi ce couple est pertinent (motivation, moyens, activité "
                "observée dans le secteur) : c'est ce qui permettra de défendre l'analyse lors "
                "d'une revue ou d'un audit."
            ),
            "sources-de-risque",
            pair.id,
            str(pair),
        )
        for pair in content["pairs"]
        if pair.retained and len(pair.justification.strip()) < SHORT_JUSTIFICATION
    ]


def dismissed_relevant_pairs(content: dict) -> list[Finding]:
    """Écarter un couple très pertinent sans explication ressemble à un oubli."""
    return [
        Finding(
            Level.REVIEW,
            "EB2-DISMISSED",
            _(
                "Le couple « %(pair)s » est écarté sans justification malgré une pertinence "
                "de %(score)s/12."
            )
            % {"pair": pair, "score": _score(pair)},
            _(
                "Un couple très pertinent écarté sans raison sera difficile à expliquer. "
                "Justifiez ce choix ou retenez le couple."
            ),
            "sources-de-risque",
            pair.id,
            str(pair),
        )
        for pair in content["pairs"]
        if not pair.retained and not pair.justification.strip() and _score(pair) >= HIGH_RELEVANCE
    ]


def weak_retained_pairs(content: dict) -> list[Finding]:
    """Retenir un couple peu pertinent peut se justifier, mais doit être volontaire."""
    return [
        Finding(
            Level.TIP,
            "EB2-WEAK",
            _("Le couple retenu « %(pair)s » a une pertinence faible (%(score)s/12).")
            % {"pair": pair, "score": _score(pair)},
            _(
                "Un couple peu motivé, avec peu de moyens et peu actif, est rarement prioritaire. "
                "S'il est retenu volontairement (exigence réglementaire, incident passé), "
                "précisez-le dans la justification."
            ),
            "sources-de-risque",
            pair.id,
            str(pair),
        )
        for pair in content["pairs"]
        if pair.retained and _score(pair) < LOW_RELEVANCE
    ]


# Catégories qui couvrent la menace interne : l'interne malveillant, et le vengeur, qui est
# le plus souvent un salarié ou un ancien salarié (« employé mécontent »).
INTERNAL_CATEGORIES = {RiskSourceCategory.INSIDER, RiskSourceCategory.AVENGER}


def no_insider_threat(content: dict) -> list[Finding]:
    """La menace interne est souvent oubliée alors qu'elle est fréquente."""
    pairs = content["pairs"]
    if not pairs or any(p.source_category in INTERNAL_CATEGORIES for p in pairs):
        return []
    return [
        Finding(
            Level.TIP,
            "EB2-INSIDER",
            _("Aucune source de risque interne n'est envisagée."),
            _(
                "Un salarié ou un prestataire malveillant, qui dispose déjà d'accès, est une "
                "source de risque fréquente et souvent oubliée. Envisagez-la, quitte à l'écarter "
                "avec une justification."
            ),
        )
    ]


def everything_retained(content: dict) -> list[Finding]:
    """L'atelier 2 sert à prioriser : tout retenir alourdit l'étude sans l'éclairer."""
    pairs = content["pairs"]
    if len(pairs) < MANY_PAIRS or not all(p.retained for p in pairs):
        return []
    return [
        Finding(
            Level.TIP,
            "EB2-ALL-RETAINED",
            _("Les %(count)s couples identifiés sont tous retenus.") % {"count": len(pairs)},
            _(
                "L'atelier 2 sert à choisir les couples les plus pertinents : chacun donnera des "
                "scénarios à analyser. Écartez ceux qui ne sont pas prioritaires, avec leur "
                "justification."
            ),
        )
    ]


RULES = {
    1: [
        feared_events_without_impacts,
        feared_events_without_categories,
        orphan_supporting_assets,
        single_criterion_values,
        unused_missions,
        baseline_gaps_undescribed,
    ],
    2: [
        short_retained_justifications,
        dismissed_relevant_pairs,
        weak_retained_pairs,
        no_insider_threat,
        everything_retained,
    ],
}


def workshop_findings(number: int, content: dict) -> list[Finding]:
    """Constats d'un atelier, du plus grave au moins grave (ordre stable sinon)."""
    findings = [finding for rule in RULES.get(number, []) for finding in rule(content)]
    return sorted(findings, key=lambda finding: finding.level)
