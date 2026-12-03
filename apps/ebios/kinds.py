"""
Catalogue des types d'éléments de l'atelier 1.

Les cinq types (mission, valeur métier...) se gèrent de la même façon : créer,
modifier, supprimer. Plutôt que d'écrire cinq fois le même code, chaque type est
DÉCRIT ici une seule fois ; services et vues lisent cette description (DRY).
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
    unique_name: bool = True  # le nom doit être unique dans l'étude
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
            unique_name=False,
            foreign_keys=("business_value",),
        ),
        ItemKind(
            "socle",
            m.SecurityBaselineItem,
            "référentiel",
            False,
            ("name", "baseline_type", "application_status", "gaps"),
        ),
    ]
}
