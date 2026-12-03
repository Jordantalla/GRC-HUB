"""
Formulaires de conformité. Les listes de choix ne proposent que des objets autorisés
(référentiels existants, mesures de l'organisation) ; le service refait les contrôles.
"""

from django import forms

from apps.treatment.models import SecurityMeasure

from . import selectors
from .models import ComplianceStatus, Framework

TEXTAREA = forms.Textarea(attrs={"rows": 3})


class _FrameworkChoice(forms.ModelChoiceField):
    def label_from_instance(self, obj: Framework) -> str:
        return f"{obj.name} (version {obj.version})"


class _MeasureChoice(forms.ModelMultipleChoiceField):
    def label_from_instance(self, obj: SecurityMeasure) -> str:
        label = f"{obj.reference} — {obj.title}"
        return f"{label} (archivée)" if obj.is_archived else label


class AssessmentForm(forms.Form):
    """Création (référentiel compris) ou modification (nom, périmètre) d'une évaluation."""

    framework = _FrameworkChoice(
        label="Référentiel",
        queryset=Framework.objects.none(),
        empty_label="— Choisir —",
        help_text="Le référentiel d'une évaluation ne change plus après sa création.",
    )
    name = forms.CharField(
        label="Nom",
        max_length=200,
        help_text="Exemple : « Évaluation ISO 27001 — 2026 ».",
    )
    scope = forms.CharField(
        label="Périmètre",
        required=False,
        max_length=4000,
        widget=TEXTAREA,
        help_text="Facultatif. Exemple : « Système d'information du dossier patient ».",
    )

    def __init__(self, *args, editing=False, **kwargs):
        super().__init__(*args, **kwargs)
        if editing:
            del self.fields["framework"]
        else:
            self.fields["framework"].queryset = selectors.frameworks()


class RequirementAssessmentForm(forms.Form):
    """Évaluation d'une exigence (EF-41 CA1)."""

    status = forms.ChoiceField(
        label="Statut",
        choices=ComplianceStatus.choices,
        widget=forms.RadioSelect,
    )
    comment = forms.CharField(
        label="Commentaire",
        required=False,
        max_length=4000,
        widget=TEXTAREA,
        help_text="Constat, preuves consultées. Obligatoire si l'exigence est « non applicable ».",
    )
    measures = _MeasureChoice(
        label="Mesures associées",
        required=False,
        queryset=SecurityMeasure.objects.none(),
        widget=forms.CheckboxSelectMultiple,
        help_text="Mesures du plan de traitement qui répondent à cette exigence.",
    )

    def __init__(self, *args, organization, item, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["measures"].queryset = selectors.linkable_measures(organization, item)

    def clean(self):
        cleaned = super().clean()
        if (
            cleaned.get("status") == ComplianceStatus.NOT_APPLICABLE
            and not (cleaned.get("comment") or "").strip()
        ):
            self.add_error("comment", "Justifiez pourquoi cette exigence ne s'applique pas.")
        return cleaned


class ItemFilterForm(forms.Form):
    status = forms.ChoiceField(
        label="Statut",
        required=False,
        choices=[("", "Tous")] + list(ComplianceStatus.choices),
    )
    theme = forms.ChoiceField(label="Thème", required=False, choices=[("", "Tous")])

    def __init__(self, *args, themes=(), **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["theme"].choices = [("", "Tous")] + [
            (t.ref, f"{t.ref} — {t.title}") for t in themes
        ]
