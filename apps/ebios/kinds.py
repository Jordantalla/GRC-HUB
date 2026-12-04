"""
Catalogue des types d'éléments des ateliers EBIOS RM.

Tous les types (mission, valeur métier, partie prenante...) se gèrent de la même
façon : créer, modifier, supprimer. Plutôt que d'écrire huit fois le même code,
chaque type est DÉCRIT ici une seule fois ; services et vues lisent cette
description (DRY).
"""

from dataclasses import dataclass

from django.db import models

from . import models as m


@dataclass(frozen=True)
class ItemKind:
    slug: str  # identifiant dans l'URL (ex. "valeurs-metier")
    model: type[models.Model]
    label: str  # libellé au singulier, pour les messages (« valeur métier »)
    feminine: bool  # accord des messages : « créée » / « créé »
    # Champs modifiables par l'utilisateur : LISTE BLANCHE. Tout autre champ envoyé
    # (organisation, étude, auteur...) est ignoré par les formulaires et refusé par
    # les services (protection contre l'« affectation de masse »).
    fields: tuple[str, ...]
    workshop: int = 1  # atelier auquel appartient ce type (page de retour, fil d'Ariane)
    # Champs dont la COMBINAISON doit être unique dans l'étude (vide : pas de contrôle).
    unique_fields: tuple[str, ...] = ("name",)
    # Relations vers d'autres éléments de la MÊME étude (contrôlées par le service)
    foreign_keys: tuple[str, ...] = ()
    many_to_many: tuple[str, ...] = ()

    def done(self, verb: str) -> str:
        """« La valeur métier a été créée. » / « Le bien support a été créé. »"""
        article = "La" if self.feminine else "Le"
        if self.label[0] in "aeéiouy":
            article = "L'"
        ending = "e" if self.feminine else ""
        separator = "" if article == "L'" else " "
        return f"{article}{separator}{self.label} a été {verb}{ending}."


KINDS: dict[str, ItemKind] = {
    kind.slug: kind
    for kind in [
        ItemKind("missions", m.Mission, "mission", True, ("name", "description")),
        ItemKind(
            "valeurs-metier",
            m.BusinessValue,
            "valeur métier",
            True,
            ("name", "nature", "owner", "mission", "description"),
            foreign_keys=("mission",),
        ),
        ItemKind(
            "biens-supports",
            m.SupportingAsset,
            "bien support",
            False,
            ("name", "asset_type", "owner", "business_values", "description"),
            many_to_many=("business_values",),
        ),
        ItemKind(
            "evenements-redoutes",
            m.FearedEvent,
            "événement redouté",
            False,
            (
                "business_value",
                "criterion",
                "description",
                "impact_categories",
                "impacts",
                "gravity",
            ),
            unique_fields=(),
            foreign_keys=("business_value",),
        ),
        ItemKind(
            "socle",
            m.SecurityBaselineItem,
            "référentiel",
            False,
            ("name", "baseline_type", "application_status", "gaps", "assessment"),
        ),
        # --- Atelier 2 ---
        ItemKind(
            "sources-de-risque",
            m.RiskOriginPair,
            "couple source de risque / objectif visé",
            False,
            (
                "risk_source",
                "source_category",
                "target_objective",
                "motivation",
                "resources",
                "activity",
                "retained",
                "justification",
            ),
            workshop=2,
            unique_fields=("risk_source", "target_objective"),
        ),
        # --- Atelier 3 ---
        ItemKind(
            "parties-prenantes",
            m.Stakeholder,
            "partie prenante",
            True,
            (
                "name",
                "category",
                "description",
                "dependency",
                "penetration",
                "cyber_maturity",
                "trust",
                "measures",
                "residual_dependency",
                "residual_penetration",
                "residual_cyber_maturity",
                "residual_trust",
            ),
            workshop=3,
        ),
        ItemKind(
            "scenarios-strategiques",
            m.StrategicScenario,
            "scénario stratégique",
            False,
            ("name", "risk_origin_pair", "feared_event", "attack_path", "stakeholders"),
            workshop=3,
            foreign_keys=("risk_origin_pair", "feared_event"),
            many_to_many=("stakeholders",),
        ),
        # --- Atelier 4 ---
        ItemKind(
            "scenarios-operationnels",
            m.OperationalScenario,
            "scénario opérationnel",
            False,
            (
                "name",
                "strategic_scenario",
                "operating_mode",
                "supporting_assets",
                "likelihood",
                "likelihood_justification",
            ),
            workshop=4,
            foreign_keys=("strategic_scenario",),
            many_to_many=("supporting_assets",),
        ),
    ]
}
