"""Formulaire du profil de contexte (EF-102 CA1). La validation finale reste au service."""

from django import forms
from django.utils.translation import gettext_lazy as _

from .models import DataType, Sector, SystemType


class StudyContextForm(forms.Form):
    sector = forms.ChoiceField(
        label=_("Secteur d'activité"),
        choices=[("", _("Non précisé")), *Sector.choices],
        required=False,
    )
    system_types = forms.MultipleChoiceField(
        label=_("Types de système d'information étudiés"),
        choices=SystemType.choices,
        required=False,
        widget=forms.CheckboxSelectMultiple,
    )
    data_types = forms.MultipleChoiceField(
        label=_("Données sensibles traitées"),
        choices=DataType.choices,
        required=False,
        widget=forms.CheckboxSelectMultiple,
    )
    internet_exposed = forms.BooleanField(
        label=_("Le système étudié est exposé à Internet"),
        required=False,
        help_text=_(
            "Par exemple : portail, messagerie ou accès à distance ouverts depuis Internet."
        ),
    )
