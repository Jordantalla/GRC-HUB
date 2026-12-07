"""
Règles de l'assistant pour EBIOS RM, ateliers 1 à 5 (EF-101 CA3).

Chaque règle est une FONCTION PURE : elle reçoit le contenu déjà chargé d'un atelier
(aucune requête supplémentaire, EF-103 CA4) et renvoie des constats. Elle ne bloque
rien (RM-16) : elle signale, l'analyste décide.

Ajouter une règle : écrire la fonction, l'ajouter à la liste de son atelier (RULES),
la tester. Les pages n'ont pas à changer (EF-101 CA7).
"""

from django.utils.translation import gettext as _

from apps.ebios import threat
from apps.ebios.models import ApplicationStatus, RiskSourceCategory
from apps.risk_core.models import TreatmentStrategy
from apps.risk_core.scales import RISK_LEVEL_RANK

from .findings import SHORT_TEXT, Finding, Level
from .rules_treatment import measure_findings

# Seuils des règles (choix de conception, documentés dans REQUIREMENTS.md EF-101).
SHORT_JUSTIFICATION = SHORT_TEXT  # en dessous, une justification est jugée trop brève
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


# --------------------------------------------------------------------------- #
# Atelier 3 — écosystème et scénarios stratégiques                             #
# --------------------------------------------------------------------------- #


def danger_stakeholders_untreated(content: dict) -> list[Finding]:
    """Une partie prenante en zone de danger appelle des mesures et une cotation résiduelle."""
    return [
        Finding(
            Level.REVIEW,
            "EB3-DANGER",
            _(
                "La partie prenante « %(stakeholder)s » est en zone de danger sans mesure "
                "ni cotation résiduelle."
            )
            % {"stakeholder": stakeholder},
            _(
                "La zone de danger signale un accès trop facile à l'objet étudié par cet "
                "intermédiaire. Décrivez les mesures sur l'écosystème (clauses, contrôles "
                "d'accès, audits...) et la cotation attendue une fois ces mesures appliquées."
            ),
            "parties-prenantes",
            stakeholder.id,
            str(stakeholder),
        )
        for stakeholder in content["stakeholders"]
        if stakeholder.assessment.zone == threat.Zone.DANGER
        and (not stakeholder.measures.strip() or not stakeholder.has_residual)
    ]


def worse_residual_stakeholders(content: dict) -> list[Finding]:
    """Des mesures ne peuvent pas augmenter la menace : la cotation résiduelle est à revoir."""
    return [
        Finding(
            Level.FIX,
            "EB3-RESIDUAL-WORSE",
            _(
                "La cotation résiduelle de « %(stakeholder)s » est plus défavorable que sa "
                "cotation initiale."
            )
            % {"stakeholder": stakeholder},
            _(
                "La cotation résiduelle décrit la situation APRÈS les mesures : elle devrait "
                "réduire le niveau de menace, pas l'augmenter. Vérifiez les quatre critères "
                "(une confiance ou une maturité plus faible après mesures est souvent une "
                "inversion)."
            ),
            "parties-prenantes",
            stakeholder.id,
            str(stakeholder),
        )
        for stakeholder in content["stakeholders"]
        if stakeholder.assessment.residual_level is not None
        and stakeholder.assessment.residual_level > stakeholder.assessment.level
    ]


def short_attack_paths(content: dict) -> list[Finding]:
    """Un chemin d'attaque en quelques mots ne permet pas de construire l'atelier 4."""
    return [
        Finding(
            Level.REVIEW,
            "EB3-ATTACK-PATH",
            _("Le chemin d'attaque du scénario « %(scenario)s » est très succinct.")
            % {"scenario": scenario},
            _(
                "Le chemin d'attaque dit par où passe la source de risque (parties prenantes, "
                "accès) jusqu'à l'événement redouté. C'est la base des scénarios opérationnels "
                "de l'atelier 4 : quelques phrases suffisent, quelques mots non."
            ),
            "scenarios-strategiques",
            scenario.id,
            str(scenario),
        )
        for scenario in content["scenarios"]
        if len(scenario.attack_path.strip()) < SHORT_TEXT
    ]


# --------------------------------------------------------------------------- #
# Atelier 4 — scénarios opérationnels                                          #
# --------------------------------------------------------------------------- #


def strategic_without_operational(content: dict) -> list[Finding]:
    """Sans scénario opérationnel, le risque n'aura pas de vraisemblance (RM-4)."""
    return [
        Finding(
            Level.REVIEW,
            "EB4-NO-OPERATIONAL",
            _("Le scénario stratégique « %(scenario)s » n'a aucun scénario opérationnel.")
            % {"scenario": scenario},
            _(
                "La vraisemblance d'un risque vient de ses scénarios opérationnels : sans eux, "
                "le risque reste non évalué au registre. Décrivez au moins un mode opératoire."
            ),
        )
        for scenario in content["strategic_scenarios"]
        if not scenario.operational
    ]


def high_likelihood_short_justification(content: dict) -> list[Finding]:
    """Une vraisemblance forte pèse sur les priorités : elle doit être étayée."""
    return [
        Finding(
            Level.REVIEW,
            "EB4-LIKELIHOOD",
            _(
                "Le scénario opérationnel « %(scenario)s » est coté V%(likelihood)s avec une "
                "justification très brève."
            )
            % {"scenario": op, "likelihood": op.likelihood},
            _(
                "Une vraisemblance de 3 ou 4 place le risque parmi les priorités. Appuyez-la "
                "sur des faits : vulnérabilités connues, exposition, incidents dans le secteur, "
                "difficulté du mode opératoire."
            ),
            "scenarios-operationnels",
            op.id,
            str(op),
        )
        for scenario in content["strategic_scenarios"]
        for op in scenario.operational
        if op.likelihood >= 3 and len(op.likelihood_justification.strip()) < SHORT_TEXT
    ]


def untargeted_supporting_assets(content: dict) -> list[Finding]:
    """Un bien support qu'aucun mode opératoire ne vise a peut-être été oublié."""
    operational = [op for s in content["strategic_scenarios"] for op in s.operational]
    if not operational:
        return []  # l'atelier n'est pas commencé : le point d'avancement suffit
    targeted = {asset.id for op in operational for asset in op.supporting_assets.all()}
    return [
        Finding(
            Level.TIP,
            "EB4-ASSET-UNTARGETED",
            _("Aucun scénario opérationnel ne vise le bien support « %(asset)s ».")
            % {"asset": asset},
            _(
                "Un attaquant passe par les biens supports pour atteindre les valeurs métier. "
                "Si celui-ci est exposé, un mode opératoire le vise sans doute ; sinon, ce "
                "conseil peut être ignoré."
            ),
            "biens-supports",
            asset.id,
            str(asset),
        )
        for asset in content["supporting_assets"]
        if asset.id not in targeted
    ]


# --------------------------------------------------------------------------- #
# Atelier 5 — registre et traitement                                           #
# --------------------------------------------------------------------------- #


def register_out_of_date(content: dict) -> list[Finding]:
    """Le registre doit refléter les scénarios : sinon l'atelier 5 traite des risques périmés."""
    if not content["plan"].has_changes:
        return []
    return [
        Finding(
            Level.FIX,
            "EB5-REGISTER",
            _("Le registre des risques n'est pas à jour avec les scénarios stratégiques."),
            _(
                "Des scénarios ont été ajoutés, modifiés ou supprimés depuis la dernière mise "
                "à jour du registre. Relisez les changements proposés dans la section « Registre "
                "des risques », puis appliquez-les."
            ),
        )
    ]


def unacceptable_without_strategy(content: dict) -> list[Finding]:
    """Un risque au-dessus du seuil d'acceptation doit recevoir une décision de traitement."""
    return [
        Finding(
            Level.FIX,
            "EB5-NO-STRATEGY",
            _(
                "Le risque %(risk)s dépasse le seuil d'acceptation et n'a pas de stratégie "
                "de traitement."
            )
            % {"risk": risk},
            _(
                "Au-delà du seuil d'acceptation, la direction attend une décision : réduire, "
                "transférer, éviter, ou accepter de façon motivée."
            ),
            "risque",
            risk.id,
            str(risk),
        )
        for risk in content["risks"]
        if risk.level and not risk.acceptable and not risk.treatment_strategy
    ]


def reduce_without_measures(content: dict) -> list[Finding]:
    """« Réduire » sans mesure au plan de traitement reste une intention."""
    return [
        Finding(
            Level.REVIEW,
            "EB5-REDUCE-NO-MEASURE",
            _(
                "Le risque %(risk)s doit être réduit, mais aucune mesure du plan de traitement "
                "ne le couvre."
            )
            % {"risk": risk},
            _(
                "La réduction passe par des mesures concrètes, avec un responsable et une "
                "échéance : créez-les dans le plan de traitement et rattachez-les à ce risque."
            ),
            "risque",
            risk.id,
            str(risk),
        )
        for risk in content["risks"]
        if risk.treatment_strategy == TreatmentStrategy.REDUCE and not risk.measures.all()
    ]


def worse_residual_risks(content: dict) -> list[Finding]:
    """Le traitement ne peut pas aggraver un risque : l'évaluation résiduelle est à revoir."""
    return [
        Finding(
            Level.FIX,
            "EB5-RESIDUAL-WORSE",
            _("Le niveau résiduel du risque %(risk)s est supérieur à son niveau initial.")
            % {"risk": risk},
            _(
                "Le risque résiduel est celui qui subsiste APRÈS traitement : il ne peut pas "
                "dépasser le risque initial. La gravité ou la vraisemblance initiale a peut-être "
                "changé depuis l'évaluation résiduelle : refaites-la."
            ),
            "risque",
            risk.id,
            str(risk),
        )
        for risk in content["risks"]
        if risk.level
        and risk.residual_level
        and RISK_LEVEL_RANK[risk.residual_level] > RISK_LEVEL_RANK[risk.level]
    ]


def register_measures(content: dict) -> list[Finding]:
    """Mesures qui couvrent les risques de l'étude : leurs propres contrôles (EF-101 CA5)."""
    measures = {m.id: m for risk in content["risks"] for m in risk.measures.all()}
    return measure_findings(list(measures.values()), content.get("today"))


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
    3: [danger_stakeholders_untreated, worse_residual_stakeholders, short_attack_paths],
    4: [
        strategic_without_operational,
        high_likelihood_short_justification,
        untargeted_supporting_assets,
    ],
    5: [
        register_out_of_date,
        unacceptable_without_strategy,
        reduce_without_measures,
        worse_residual_risks,
        register_measures,
    ],
}
