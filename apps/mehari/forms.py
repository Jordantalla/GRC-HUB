"""
Formulaire d'un scénario MEHARI : FORMAT seulement (longueurs, niveaux 1 à 4).
Les règles (mesure efficace à justifier, intitulé unique...) restent dans services.py.
"""

from django import forms
from django.utils.translation import gettext_lazy as _

from . import rules
from .models import Scenario
from .services import SCENARIO_FIELDS

# Pas de valeur par défaut : une cotation préremplie à 1 serait une sous-estimation
# silencieuse. L'analyste choisit explicitement chaque niveau.
LEVEL_CHOICES = [("", _("Choisir un niveau")), *[(n, str(n)) for n in range(1, 5)]]
EFFICACY_CHOICES = [
    ("", _("Aucune mesure")),
    *[(n, f"{n} — {label}") for n, label in rules.EFFICACY_LABELS.items()],
]

HELP = {
    "natural_exposure": _(
        "Chance que le scénario survienne SANS aucune mesure : 1 très faible, "
        "4 très forte (situation exposée, scénario fréquent dans le secteur)."
    ),
    "intrinsic_impact": _(
        "Gravité des conséquences SANS aucune mesure : 1 faible, 4 vitale pour l'organisation."
    ),
    "dissuasion": _(
        "Rend l'action moins tentante pour son auteur (sanctions connues, traçabilité "
        "affichée). Réduit la potentialité."
    ),
    "prevention": _(
        "Empêche ou rend plus difficile la survenue (contrôle d'accès, correctifs, "
        "chiffrement). Réduit la potentialité."
    ),
    "confinement": _(
        "Limite l'étendue des dégâts directs (cloisonnement réseau, détection "
        "rapide). Réduit l'impact."
    ),
    "palliation": _(
        "Permet de continuer à fonctionner malgré l'incident (mode dégradé, "
        "secours). Réduit l'impact."
    ),
    "recovery": _(
        "Permet de récupérer les pertes (sauvegardes restaurables, assurance). Réduit l'impact."
    ),
    "existing_measures": _(
        "Obligatoire dès qu'une mesure est efficace ou très efficace : "
        "décrivez-la pour qu'un auditeur puisse la vérifier."
    ),
}


class ScenarioForm(forms.ModelForm):
    natural_exposure = forms.TypedChoiceField(
        label=_("Exposition naturelle"), choices=LEVEL_CHOICES, coerce=int
    )
    intrinsic_impact = forms.TypedChoiceField(
        label=_("Impact intrinsèque"), choices=LEVEL_CHOICES, coerce=int
    )

    class Meta:
        model = Scenario
        fields = SCENARIO_FIELDS
        widgets = {
            "description": forms.Textarea(attrs={"rows": 3}),
            "existing_measures": forms.Textarea(attrs={"rows": 4}),
        }

    SECTIONS = (
        (_("Le scénario"), ("name", "asset", "criterion", "description")),
        (_("Sans aucune mesure"), ("natural_exposure", "intrinsic_impact")),
        (
            _("Mesures en place (efficacité)"),
            (*rules.MEASURE_FIELDS, "existing_measures"),
        ),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in rules.MEASURE_FIELDS:
            self.fields[field] = forms.TypedChoiceField(
                label=Scenario._meta.get_field(field).verbose_name.capitalize(),
                choices=EFFICACY_CHOICES,
                coerce=int,
                empty_value=None,
                required=False,
                initial=getattr(self.instance, field, None),
            )
        for name, text in HELP.items():
            self.fields[name].help_text = text
        self.fields["description"].max_length = 4000
        self.fields["existing_measures"].max_length = 4000

    @property
    def sections(self):
        return [(title, [self[name] for name in names]) for title, names in self.SECTIONS]
