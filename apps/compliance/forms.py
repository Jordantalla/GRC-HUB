"""
Formulaires de conformité. Les listes de choix ne proposent que des objets autorisés
(référentiels existants, mesures de l'organisation) ; le service refait les contrôles.
"""

from django import forms
from django.utils.translation import gettext_lazy as _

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
        return _("%(label)s (archivée)") % {"label": label} if obj.is_archived else label


class AssessmentForm(forms.Form):
    """Création (référentiel compris) ou modification (nom, périmètre) d'une évaluation."""

    framework = _FrameworkChoice(
        label=_("Référentiel"),
        queryset=Framework.objects.none(),
        empty_label=_("— Choisir —"),
        help_text=_("Le référentiel d'une évaluation ne change plus après sa création."),
    )
    name = forms.CharField(
        label=_("Nom"),
        max_length=200,
        help_text=_("Exemple : « Évaluation ISO 27001 — 2026 »."),
    )
    scope = forms.CharField(
        label=_("Périmètre"),
        required=False,
        max_length=4000,
        widget=TEXTAREA,
        help_text=_("Facultatif. Exemple : « Système d'information du dossier patient »."),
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
        label=_("Statut"),
        choices=ComplianceStatus.choices,
        widget=forms.RadioSelect,
    )
    comment = forms.CharField(
        label=_("Commentaire"),
        required=False,
        max_length=4000,
        widget=TEXTAREA,
        help_text=_("Constat, preuves consultées."),
    )
    justification = forms.CharField(
        label=_("Justification d'applicabilité (SoA)"),
        required=False,
        max_length=4000,
        widget=TEXTAREA,
        help_text=(
            _(
                "Pourquoi la mesure est retenue ou exclue. Exemples : "
                "« Risque R3 (rançongiciel) », « Exigence légale (RGPD) », "
                "« Aucun local en propre : hébergement externalisé ». "
                "Obligatoire si l'exigence est « non applicable »."
            )
        ),
    )
    measures = _MeasureChoice(
        label=_("Mesures associées"),
        required=False,
        queryset=SecurityMeasure.objects.none(),
        widget=forms.CheckboxSelectMultiple,
        help_text=_("Mesures du plan de traitement qui répondent à cette exigence."),
    )

    def __init__(self, *args, organization, item, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["measures"].queryset = selectors.linkable_measures(organization, item)
        if item.requirement.mandatory:
            # Clause obligatoire (EF-43) : jamais « non applicable », hors SoA.
            self.fields["status"].choices = [
                c for c in ComplianceStatus.choices if c[0] != ComplianceStatus.NOT_APPLICABLE
            ]
            self.fields["status"].help_text = _(
                "Exigence obligatoire du système de management : elle ne peut pas être "
                "déclarée non applicable."
            )
            del self.fields["justification"]

    def clean(self):
        cleaned = super().clean()
        if (
            cleaned.get("status") == ComplianceStatus.NOT_APPLICABLE
            and not (cleaned.get("justification") or "").strip()
        ):
            self.add_error(
                "justification", _("Justifiez pourquoi cette exigence ne s'applique pas.")
            )
        return cleaned


class ItemFilterForm(forms.Form):
    status = forms.ChoiceField(
        label=_("Statut"),
        required=False,
        choices=[("", _("Tous"))] + list(ComplianceStatus.choices),
    )
    theme = forms.ChoiceField(label=_("Thème"), required=False, choices=[("", _("Tous"))])

    def __init__(self, *args, themes=(), **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["theme"].choices = [("", _("Tous"))] + [
            (t.ref, f"{t.ref} — {t.title}") for t in themes
        ]


class SoAValidationForm(forms.Form):
    """Validation de la SoA par le RSSI (EF-42 CA3) : acte formel et réfléchi."""

    comment = forms.CharField(
        label=_("Commentaire de validation"),
        required=False,
        max_length=4000,
        widget=TEXTAREA,
        help_text=_("Facultatif. Exemple : « Revue annuelle, comité de sécurité du 03/12 »."),
    )
    confirm = forms.BooleanField(
        label=(
            _(
                "Je valide cette déclaration d'applicabilité au nom de l'organisation ; "
                "son contenu sera figé."
            )
        ),
        required=True,
        error_messages={"required": _("Cochez la case pour confirmer la validation.")},
    )
