"""Formulaire de revue périodique (EF-90). Les règles sont revérifiées par le service."""

from django import forms

from .models import ReviewConclusion

TEXTAREA = forms.Textarea(attrs={"rows": 3})
DATE = forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")


class ReviewForm(forms.Form):
    review_date = forms.DateField(
        label="Date de la revue",
        widget=DATE,
        help_text="Jour où la revue a eu lieu (pas dans le futur).",
    )
    participants = forms.CharField(
        label="Participants",
        max_length=2000,
        widget=TEXTAREA,
        help_text="Noms et fonctions des personnes présentes.",
    )
    context_changes = forms.CharField(
        label="Évolutions du contexte",
        required=False,
        max_length=4000,
        widget=TEXTAREA,
        help_text="Nouvelles menaces, nouveaux actifs ou vulnérabilités, changements "
        "d'organisation, incidents survenus depuis la dernière revue. Facultatif.",
    )
    conclusion = forms.ChoiceField(
        label="Conclusion",
        choices=ReviewConclusion.choices,
        widget=forms.RadioSelect,
    )
    summary = forms.CharField(
        label="Synthèse et décisions",
        max_length=4000,
        widget=TEXTAREA,
        help_text="Ce qui a été examiné et décidé. Obligatoire : c'est la preuve de la revue.",
    )
    next_review_date = forms.DateField(
        label="Prochaine revue",
        widget=DATE,
        help_text="Au plus 3 ans après cette revue. Proposée : 12 mois.",
    )
