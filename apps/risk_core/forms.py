"""
Formulaires des études : validation des données envoyées par le navigateur.

Les formulaires vérifient le FORMAT (longueurs, valeurs autorisées) ; les RÈGLES
MÉTIER (étude figée, nom déjà pris...) restent dans services.py.
"""

from django import forms

from . import scales
from .models import RatingScaleSet, StudyMethod
from .scales import RiskLevel


class StudyForm(forms.Form):
    name = forms.CharField(label="Nom de l'étude", max_length=200)
    scope = forms.CharField(
        label="Périmètre",
        max_length=4000,
        required=False,
        widget=forms.Textarea(attrs={"rows": 5}),
        help_text="Activités, systèmes et sites couverts par l'étude.",
    )


class StudyCreateForm(StudyForm):
    """Création : la méthode est choisie une fois pour toutes (le contenu en dépend)."""

    method = forms.ChoiceField(
        label="Méthode d'analyse",
        choices=StudyMethod.choices,
        initial=StudyMethod.EBIOS_RM,
        widget=forms.RadioSelect,
        help_text=(
            "EBIOS Risk Manager : cinq ateliers, des sources de risque aux scénarios. "
            "MEHARI : des scénarios cotés par leur exposition et leur impact, réduits par "
            "les mesures en place. La méthode ne pourra plus être changée."
        ),
    )


class ScalesForm(forms.Form):
    """
    Formulaire des échelles et de la matrice.

    Les champs sont créés dynamiquement (boucles) plutôt qu'écrits un par un :
    4 niveaux × 2 échelles × 2 champs + 16 cases de matrice = 32 champs.
    """

    SCALES = (("gravity", "G", "gravité"), ("likelihood", "V", "vraisemblance"))

    acceptance_threshold = forms.ChoiceField(
        label="Seuil d'acceptation",
        choices=RiskLevel.choices,
        help_text=(
            "Niveau de risque maximal acceptable sans justification renforcée. "
            "Au-delà, l'acceptation d'un risque résiduel exigera un commentaire."
        ),
    )

    def __init__(self, *args, scale_set: RatingScaleSet, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["acceptance_threshold"].initial = scale_set.acceptance_threshold
        for key, prefix, name in self.SCALES:
            levels = getattr(scale_set, f"{key}_levels")
            for number in range(1, scales.LEVEL_COUNT + 1):
                self.fields[f"{key}_label_{number}"] = forms.CharField(
                    label=f"Libellé du niveau {prefix}{number} ({name})",
                    max_length=scales.LABEL_MAX_LENGTH,
                    initial=levels[number - 1]["label"],
                )
                self.fields[f"{key}_description_{number}"] = forms.CharField(
                    label=f"Description du niveau {prefix}{number} ({name})",
                    max_length=scales.DESCRIPTION_MAX_LENGTH,
                    required=False,
                    initial=levels[number - 1]["description"],
                    widget=forms.Textarea(attrs={"rows": 2}),
                )
        for g in range(1, scales.LEVEL_COUNT + 1):
            for v in range(1, scales.LEVEL_COUNT + 1):
                self.fields[f"cell_{g}_{v}"] = forms.ChoiceField(
                    label=f"Niveau de risque pour la gravité G{g} et la vraisemblance V{v}",
                    choices=RiskLevel.choices,
                    initial=scale_set.matrix[g - 1][v - 1],
                )

    # --- Aides pour le gabarit (regroupent les champs par ligne) ---
    def level_rows(self, key: str):
        prefix = dict((k, p) for k, p, _ in self.SCALES)[key]
        return [
            {
                "code": f"{prefix}{n}",
                "label": self[f"{key}_label_{n}"],
                "description": self[f"{key}_description_{n}"],
            }
            for n in range(1, scales.LEVEL_COUNT + 1)
        ]

    def gravity_rows(self):
        return self.level_rows("gravity")

    def likelihood_rows(self):
        return self.level_rows("likelihood")

    def matrix_rows(self):
        """Gravité la plus forte en haut, comme dans l'affichage de la matrice."""
        return [
            {
                "gravity": g,
                "cells": [self[f"cell_{g}_{v}"] for v in range(1, scales.LEVEL_COUNT + 1)],
            }
            for g in range(scales.LEVEL_COUNT, 0, -1)
        ]

    def clean(self):
        data = super().clean()
        if self.errors:  # un champ est déjà invalide : inutile d'aller plus loin
            return data
        for key, _, _ in self.SCALES:
            data[f"{key}_levels"] = [
                {
                    "label": data[f"{key}_label_{n}"],
                    "description": data[f"{key}_description_{n}"],
                }
                for n in range(1, scales.LEVEL_COUNT + 1)
            ]
        data["matrix"] = [
            [data[f"cell_{g}_{v}"] for v in range(1, scales.LEVEL_COUNT + 1)]
            for g in range(1, scales.LEVEL_COUNT + 1)
        ]
        try:
            scales.validate_levels(data["gravity_levels"], scale_name="gravité")
            scales.validate_levels(data["likelihood_levels"], scale_name="vraisemblance")
            scales.validate_matrix(data["matrix"])
        except scales.ScaleError as error:
            # Erreur générale affichée en haut du formulaire ; la saisie est conservée.
            raise forms.ValidationError(str(error)) from error
        return data


# --------------------------------------------------------------------------- #
# Registre des risques                                                        #
# --------------------------------------------------------------------------- #

TEXTAREA = forms.Textarea(attrs={"rows": 3})


def _scale_choices(levels, prefix: str, empty: str):
    return [("", empty)] + [
        (n, f"{prefix}{n} — {level['label']}") for n, level in enumerate(levels, start=1)
    ]


def _optional_level(label: str, help_text: str = "") -> forms.TypedChoiceField:
    return forms.TypedChoiceField(
        label=label, coerce=int, empty_value=None, required=False, help_text=help_text
    )


class RiskForm(forms.Form):
    """Décisions de l'analyste sur un risque (atelier 5, EF-24 CA2, EF-31 CA1)."""

    section_layout = [
        ("Vraisemblance", ("likelihood_override", "override_justification")),
        ("Traitement", ("owner", "treatment_strategy", "treatment_justification")),
        (
            "Risque résiduel (après traitement)",
            ("residual_gravity", "residual_likelihood", "residual_justification"),
        ),
    ]

    likelihood_override = _optional_level(
        "Vraisemblance retenue",
        "Laissez « Calculée » pour reprendre le scénario opérationnel le plus vraisemblable.",
    )
    override_justification = forms.CharField(
        label="Justification de la vraisemblance retenue",
        required=False,
        max_length=4000,
        widget=TEXTAREA,
    )
    owner = forms.CharField(
        label="Propriétaire du risque",
        required=False,
        max_length=150,
        help_text="Entité ou fonction responsable, par exemple « Direction des soins ».",
    )
    treatment_strategy = forms.ChoiceField(label="Stratégie de traitement", required=False)
    treatment_justification = forms.CharField(
        label="Justification de la stratégie",
        required=False,
        max_length=4000,
        widget=TEXTAREA,
        help_text="Obligatoire pour « Accepter ».",
    )
    residual_gravity = _optional_level("Gravité résiduelle")
    residual_likelihood = _optional_level("Vraisemblance résiduelle")
    residual_justification = forms.CharField(
        label="Justification du risque résiduel",
        required=False,
        max_length=4000,
        widget=TEXTAREA,
        help_text="Mesures prises en compte pour estimer le risque après traitement.",
    )

    def __init__(self, *args, scale_set: RatingScaleSet, computed_likelihood=None, **kwargs):
        from .models import TreatmentStrategy  # import local : modèles chargés

        super().__init__(*args, **kwargs)
        computed = f"V{computed_likelihood}" if computed_likelihood else "non évaluée"
        self.fields["likelihood_override"].choices = _scale_choices(
            scale_set.likelihood_levels, "V", f"— Calculée ({computed}) —"
        )
        self.fields["residual_gravity"].choices = _scale_choices(
            scale_set.gravity_levels, "G", "— Non évaluée —"
        )
        self.fields["residual_likelihood"].choices = _scale_choices(
            scale_set.likelihood_levels, "V", "— Non évaluée —"
        )
        self.fields["treatment_strategy"].choices = [
            ("", "— À décider —"),
            *TreatmentStrategy.choices,
        ]

    def sections(self):
        return [
            {"title": title, "fields": [self[name] for name in names]}
            for title, names in self.section_layout
        ]

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("likelihood_override") and not cleaned.get("override_justification"):
            self.add_error("override_justification", "Justifiez la vraisemblance retenue.")
        if cleaned.get("treatment_strategy") == "ACCEPT" and not cleaned.get(
            "treatment_justification"
        ):
            self.add_error("treatment_justification", "Justifiez l'acceptation de ce risque.")
        residual = [cleaned.get("residual_gravity"), cleaned.get("residual_likelihood")]
        if any(v is not None for v in residual) and None in residual:
            missing = "residual_gravity" if residual[0] is None else "residual_likelihood"
            self.add_error(missing, "Renseignez la gravité ET la vraisemblance résiduelles.")
        return cleaned


class RegisterFilterForm(forms.Form):
    """Filtres et tri du registre (EF-12 CA2), transmis dans l'adresse (GET)."""

    SORTS = [
        ("number", "Référence"),
        ("level", "Niveau initial (du plus élevé)"),
        ("residual", "Niveau résiduel (du plus élevé)"),
        ("owner", "Propriétaire"),
    ]
    level = forms.ChoiceField(label="Niveau initial", required=False)
    strategy = forms.ChoiceField(label="Traitement", required=False)
    owner = forms.ChoiceField(label="Propriétaire", required=False)
    sort = forms.ChoiceField(label="Trier par", required=False, choices=SORTS)

    def __init__(self, *args, owners=(), **kwargs):
        from .models import TreatmentStrategy

        super().__init__(*args, **kwargs)
        self.fields["level"].choices = [("", "Tous"), *RiskLevel.choices]
        self.fields["strategy"].choices = [
            ("", "Toutes"),
            ("NONE", "À décider"),
            *TreatmentStrategy.choices,
        ]
        self.fields["owner"].choices = [("", "Tous"), *[(o, o) for o in owners]]
