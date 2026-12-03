"""
Formulaires des études : validation des données envoyées par le navigateur.

Les formulaires vérifient le FORMAT (longueurs, valeurs autorisées) ; les RÈGLES
MÉTIER (étude figée, nom déjà pris...) restent dans services.py.
"""

from django import forms

from . import scales
from .models import RatingScaleSet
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
