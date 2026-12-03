"""
Formulaires de l'atelier 1.

ModelForm génère les champs depuis le modèle ; « fields » reprend la LISTE BLANCHE
de kinds.py. Les listes de choix (mission, valeurs métier) ne proposent QUE les
éléments de l'étude en cours : un identifiant forgé (autre étude, autre
organisation) est rejeté comme « choix invalide ».
"""

from django import forms

from apps.risk_core.models import RiskStudy

from .kinds import KINDS
from .models import (
    BusinessValue,
    FearedEvent,
    ImpactCategory,
    Mission,
    SecurityBaselineItem,
    SupportingAsset,
)

TEXTAREA = forms.Textarea(attrs={"rows": 3})


class _StudyItemForm(forms.ModelForm):
    def __init__(self, *args, study: RiskStudy, **kwargs):
        self.study = study
        super().__init__(*args, **kwargs)


class MissionForm(_StudyItemForm):
    class Meta:
        model = Mission
        fields = KINDS["missions"].fields
        widgets = {"description": TEXTAREA}
        help_texts = {"name": "Exemple : « Prendre en charge les patients aux urgences »."}


class BusinessValueForm(_StudyItemForm):
    class Meta:
        model = BusinessValue
        fields = KINDS["valeurs-metier"].fields
        widgets = {"description": TEXTAREA}
        help_texts = {
            "name": (
                "Exemple : « Dossier patient » (information) "
                "ou « Régulation des appels » (processus)."
            ),
            "owner": "Entité ou fonction responsable, par exemple « Direction des soins ».",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["mission"].queryset = Mission.objects.filter(study=self.study)
        self.fields["mission"].empty_label = "— Aucune mission —"


class SupportingAssetForm(_StudyItemForm):
    class Meta:
        model = SupportingAsset
        fields = KINDS["biens-supports"].fields
        widgets = {
            "description": TEXTAREA,
            # Cases à cocher plutôt qu'une liste à sélection multiple (Ctrl+clic),
            # bien plus simple à utiliser, au clavier comme à la souris.
            "business_values": forms.CheckboxSelectMultiple,
        }
        help_texts = {
            "business_values": "Cochez les valeurs métier qui reposent sur ce bien support.",
            "owner": "Entité ou fonction responsable, par exemple « Direction informatique ».",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["business_values"].queryset = BusinessValue.objects.filter(study=self.study)


class FearedEventForm(_StudyItemForm):
    impact_categories = forms.MultipleChoiceField(
        label="Catégories d'impacts",
        choices=ImpactCategory.choices,
        widget=forms.CheckboxSelectMultiple,
        help_text="Cochez toutes les catégories concernées.",
    )
    gravity = forms.TypedChoiceField(label="Gravité", coerce=int)

    class Meta:
        model = FearedEvent
        fields = KINDS["evenements-redoutes"].fields
        widgets = {"description": TEXTAREA, "impacts": TEXTAREA}
        help_texts = {
            "description": (
                "Exemple : « Indisponibilité du dossier patient pendant plus de 4 heures »."
            ),
            "impacts": (
                "Décrivez concrètement les conséquences "
                "(patients, activité, obligations légales...)."
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["business_value"].queryset = BusinessValue.objects.filter(study=self.study)
        # Les niveaux proposés sont ceux de l'ÉCHELLE DE L'ÉTUDE (libellés personnalisés).
        self.fields["gravity"].choices = [
            (number, f"G{number} — {level['label']}")
            for number, level in enumerate(self.study.scales.gravity_levels, start=1)
        ]


class SecurityBaselineForm(_StudyItemForm):
    class Meta:
        model = SecurityBaselineItem
        fields = KINDS["socle"].fields
        widgets = {"gaps": TEXTAREA}
        help_texts = {
            "name": (
                "Exemple : « ISO/IEC 27001:2022 », « Directive NIS2 », « PSSI de l'établissement »."
            ),
            "gaps": "Écarts connus entre le référentiel et la situation actuelle.",
        }


FORMS: dict[str, type[_StudyItemForm]] = {
    "missions": MissionForm,
    "valeurs-metier": BusinessValueForm,
    "biens-supports": SupportingAssetForm,
    "evenements-redoutes": FearedEventForm,
    "socle": SecurityBaselineForm,
}
