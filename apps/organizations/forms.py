"""
Formulaires : ils VALIDENT les données envoyées par le navigateur avant tout
traitement (type, format, valeurs autorisées). Une donnée qui arrive du
navigateur est toujours considérée comme non fiable.
"""

from django import forms
from django.utils.translation import gettext_lazy as _

from .models import Role


class AddMemberForm(forms.Form):
    email = forms.EmailField(
        label=_("Adresse e-mail du compte"),
        max_length=254,
        help_text=_("Le compte doit déjà exister sur la plateforme."),
    )
    # ChoiceField refuse toute valeur hors de la liste (ex. un rôle inventé
    # en modifiant la page avec les outils du navigateur).
    role = forms.ChoiceField(label=_("Rôle"), choices=Role.choices, initial=Role.READER)


class ChangeRoleForm(forms.Form):
    role = forms.ChoiceField(label=_("Nouveau rôle"), choices=Role.choices)
