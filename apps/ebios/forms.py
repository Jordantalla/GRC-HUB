"""
Formulaires des ateliers 1 à 3.

ModelForm génère les champs depuis le modèle ; « fields » reprend la LISTE BLANCHE
de kinds.py. Les listes de choix (mission, valeurs métier) ne proposent QUE les
éléments de l'étude en cours : un identifiant forgé (autre étude, autre
organisation) est rejeté comme « choix invalide ».
"""

from decimal import Decimal

from django import forms
from django.db.models import Q
from django.utils.translation import gettext_lazy as _

from apps.compliance.models import Assessment
from apps.risk_core.models import RiskStudy
from apps.risk_core.scales import LEVEL_COUNT

from .kinds import KINDS
from .models import (
    CRITERIA,
    RESIDUAL_CRITERIA,
    BusinessValue,
    FearedEvent,
    ImpactCategory,
    Mission,
    OperationalScenario,
    RiskOriginPair,
    SecurityBaselineItem,
    Stakeholder,
    StrategicScenario,
    SupportingAsset,
)

TEXTAREA = forms.Textarea(attrs={"rows": 3})


class _StudyItemForm(forms.ModelForm):
    # Regroupement facultatif des champs en sections (fieldset + legend) :
    # liste de (titre, noms de champs). Vide : champs affichés à la suite.
    section_layout: list[tuple[str, tuple[str, ...]]] = []

    def __init__(self, *args, study: RiskStudy, **kwargs):
        self.study = study
        super().__init__(*args, **kwargs)

    def sections(self):
        return [
            {"title": title, "fields": [self[name] for name in names]}
            for title, names in self.section_layout
        ]


def _set_empty_label(form, fields, label: str) -> None:
    """Remplace le libellé « --------- » des listes de cotation par un texte explicite."""
    for name in fields:
        field = form.fields[name]
        field.choices = [("", label), *[c for c in field.choices if c[0] != ""]]


class MissionForm(_StudyItemForm):
    class Meta:
        model = Mission
        fields = KINDS["missions"].fields
        widgets = {"description": TEXTAREA}
        help_texts = {"name": _("Exemple : « Prendre en charge les patients aux urgences ».")}


class BusinessValueForm(_StudyItemForm):
    class Meta:
        model = BusinessValue
        fields = KINDS["valeurs-metier"].fields
        widgets = {"description": TEXTAREA}
        help_texts = {
            "name": (
                _(
                    "Exemple : « Dossier patient » (information) "
                    "ou « Régulation des appels » (processus)."
                )
            ),
            "owner": _("Entité ou fonction responsable, par exemple « Direction des soins »."),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["mission"].queryset = Mission.objects.filter(study=self.study)
        self.fields["mission"].empty_label = _("— Aucune mission —")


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
            "business_values": _("Cochez les valeurs métier qui reposent sur ce bien support."),
            "owner": _("Entité ou fonction responsable, par exemple « Direction informatique »."),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["business_values"].queryset = BusinessValue.objects.filter(study=self.study)


class FearedEventForm(_StudyItemForm):
    impact_categories = forms.MultipleChoiceField(
        label=_("Catégories d'impacts"),
        choices=ImpactCategory.choices,
        widget=forms.CheckboxSelectMultiple,
        help_text=_("Cochez toutes les catégories concernées."),
    )
    gravity = forms.TypedChoiceField(label=_("Gravité"), coerce=int)

    class Meta:
        model = FearedEvent
        fields = KINDS["evenements-redoutes"].fields
        widgets = {"description": TEXTAREA, "impacts": TEXTAREA}
        help_texts = {
            "description": (
                _("Exemple : « Indisponibilité du dossier patient pendant plus de 4 heures ».")
            ),
            "impacts": (
                _(
                    "Décrivez concrètement les conséquences "
                    "(patients, activité, obligations légales...)."
                )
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
                _(
                    "Exemple : « ISO/IEC 27001:2022 », « Directive NIS2 », "
                    "« PSSI de l'établissement »."
                )
            ),
            "gaps": _("Écarts connus entre le référentiel et la situation actuelle."),
            "assessment": (
                _(
                    "Facultatif : reliez le référentiel à une évaluation du module Conformité ; "
                    "son taux et ses écarts s'afficheront dans l'atelier."
                )
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Évaluations ACTIVES de l'organisation de l'étude (jamais d'une autre), plus
        # celle déjà liée si elle a été archivée depuis (le lien reste affichable).
        current = self.instance.assessment_id if self.instance.pk else None
        field = self.fields["assessment"]
        field.queryset = (
            Assessment.objects.filter(organization_id=self.study.organization_id)
            .filter(Q(is_archived=False) | Q(pk=current))
            .select_related("framework")
            .order_by("name")
        )
        field.empty_label = _("Aucune (écarts saisis librement)")


# --------------------------------------------------------------------------- #
# Atelier 2                                                                   #
# --------------------------------------------------------------------------- #


class RiskOriginPairForm(_StudyItemForm):
    section_layout = [
        (
            _("Couple source de risque / objectif visé"),
            ("risk_source", "source_category", "target_objective"),
        ),
        (_("Évaluation"), ("motivation", "resources", "activity")),
        (_("Décision"), ("retained", "justification")),
    ]

    class Meta:
        model = RiskOriginPair
        fields = KINDS["sources-de-risque"].fields
        widgets = {"justification": TEXTAREA}
        help_texts = {
            "risk_source": _(
                "Qui pourrait attaquer ? Exemple : « Groupe cybercriminel spécialisé "
                "dans les rançongiciels »."
            ),
            "target_objective": _(
                "Que cherche-t-elle à obtenir ? Exemple : « Extorquer une rançon "
                "en bloquant le système d'information »."
            ),
            "motivation": _(
                "À quel point la source de risque tient-elle à atteindre cet objectif ?"
            ),
            "resources": _("Moyens financiers, techniques et humains dont elle dispose."),
            "activity": _("Activité constatée de cette source dans le secteur ou l'écosystème."),
            "justification": _("Obligatoire si le couple est retenu ; recommandé s'il est écarté."),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _set_empty_label(self, ("motivation", "resources", "activity"), _("— Choisir —"))

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("retained") and not (cleaned.get("justification") or "").strip():
            self.add_error("justification", _("Justifiez pourquoi ce couple est retenu."))
        return cleaned


# --------------------------------------------------------------------------- #
# Atelier 3                                                                   #
# --------------------------------------------------------------------------- #


class StakeholderForm(_StudyItemForm):
    section_layout = [
        (_("Partie prenante"), ("name", "category", "description")),
        (_("Cotation actuelle (niveau de menace)"), CRITERIA),
        (
            _("Mesures de sécurité et cotation résiduelle (facultatif)"),
            ("measures", *RESIDUAL_CRITERIA),
        ),
    ]

    class Meta:
        model = Stakeholder
        fields = KINDS["parties-prenantes"].fields
        widgets = {"description": TEXTAREA, "measures": TEXTAREA}
        help_texts = {
            "name": _("Exemple : « Éditeur du logiciel du dossier patient (fictif) »."),
            "dependency": _("À quel point vos missions dépendent-elles de cette relation ?"),
            "penetration": _(
                "Quels accès cette partie prenante a-t-elle à votre système d'information ?"
            ),
            "cyber_maturity": _("Niveau de sécurité de ses propres pratiques."),
            "trust": _("Ce que vous savez de ses intentions et de sa fiabilité."),
            "measures": _(
                "Exemple : « Clause de sécurité au contrat, accès d'administration "
                "via un bastion, revue annuelle »."
            ),
            "residual_dependency": _(
                "Cotations attendues une fois les mesures appliquées : "
                "renseignez les quatre, ou aucune."
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _set_empty_label(self, CRITERIA, _("— Choisir —"))
        _set_empty_label(self, RESIDUAL_CRITERIA, _("— Non évalué —"))

    def clean(self):
        cleaned = super().clean()
        filled = [cleaned.get(name) is not None for name in RESIDUAL_CRITERIA]
        if any(filled) and not all(filled):
            for name, ok in zip(RESIDUAL_CRITERIA, filled, strict=True):
                if not ok:
                    self.add_error(
                        name, _("Renseignez les quatre cotations résiduelles, ou aucune.")
                    )
        return cleaned


class _FearedEventChoice(forms.ModelChoiceField):
    def label_from_instance(self, obj):
        return f"{obj} (G{obj.gravity})"


class StrategicScenarioForm(_StudyItemForm):
    feared_event = _FearedEventChoice(
        queryset=FearedEvent.objects.none(),
        label=_("Événement redouté visé"),
        help_text=_("La gravité du scénario sera celle de cet événement redouté."),
    )

    class Meta:
        model = StrategicScenario
        fields = KINDS["scenarios-strategiques"].fields
        widgets = {"attack_path": TEXTAREA, "stakeholders": forms.CheckboxSelectMultiple}
        help_texts = {
            "name": _("Exemple : « Rançongiciel via l'éditeur du dossier patient »."),
            "risk_origin_pair": _("Seuls les couples RETENUS à l'atelier 2 sont proposés."),
            "attack_path": _(
                "Étapes de haut niveau : par où passe l'attaquant, quels biens "
                "supports il atteint, comment il réalise son objectif."
            ),
            "stakeholders": _(
                "Cochez les parties prenantes par lesquelles passe l'attaque, s'il y en a."
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["risk_origin_pair"].queryset = RiskOriginPair.objects.filter(
            study=self.study, retained=True
        )
        self.fields["feared_event"].queryset = FearedEvent.objects.filter(
            study=self.study
        ).select_related("business_value")
        self.fields["stakeholders"].queryset = Stakeholder.objects.filter(study=self.study)


# --------------------------------------------------------------------------- #
# Atelier 4                                                                   #
# --------------------------------------------------------------------------- #


class OperationalScenarioForm(_StudyItemForm):
    likelihood = forms.TypedChoiceField(label=_("Vraisemblance"), coerce=int)

    class Meta:
        model = OperationalScenario
        fields = KINDS["scenarios-operationnels"].fields
        widgets = {
            "operating_mode": TEXTAREA,
            "likelihood_justification": TEXTAREA,
            "supporting_assets": forms.CheckboxSelectMultiple,
        }
        help_texts = {
            "name": _("Exemple : « Hameçonnage du compte de télémaintenance puis chiffrement »."),
            "operating_mode": _(
                "Étapes techniques : reconnaissance, intrusion, propagation, action sur l'objectif."
            ),
            "supporting_assets": _(
                "Cochez les biens supports que l'attaquant exploite ou atteint."
            ),
            "likelihood_justification": _(
                "Facilité d'exécution, vulnérabilités connues, mesures déjà en place..."
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["strategic_scenario"].queryset = StrategicScenario.objects.filter(
            study=self.study
        )
        self.fields["supporting_assets"].queryset = SupportingAsset.objects.filter(study=self.study)
        # Niveaux et libellés de l'ÉCHELLE DE L'ÉTUDE.
        self.fields["likelihood"].choices = [
            ("", _("— Choisir —")),
            *[
                (n, f"V{n} — {level['label']}")
                for n, level in enumerate(self.study.scales.likelihood_levels, start=1)
            ],
        ]


class ThresholdsForm(forms.Form):
    """Seuils de zone de la cartographie de menace (EF-22 CA2)."""

    _bounds = {
        "max_digits": 4,
        "decimal_places": 2,
        "min_value": Decimal("0.07"),
        "max_value": Decimal(LEVEL_COUNT * LEVEL_COUNT),
        # Saisie à la française (« 2,5 ») ; clavier numérique sur mobile.
        "localize": True,
        "widget": forms.TextInput(attrs={"inputmode": "decimal"}),
    }
    danger = forms.DecimalField(
        label=_("Seuil de la zone de danger"),
        help_text=_(
            "Une partie prenante dont le niveau de menace atteint ce seuil est en zone de danger."
        ),
        **_bounds,
    )
    control = forms.DecimalField(
        label=_("Seuil de la zone de contrôle"),
        help_text=_(
            "Entre ce seuil (inclus) et le seuil de danger : zone de contrôle. "
            "En dessous : zone de veille."
        ),
        **_bounds,
    )

    def clean(self):
        cleaned = super().clean()
        danger, control = cleaned.get("danger"), cleaned.get("control")
        if danger is not None and control is not None and control >= danger:
            self.add_error(
                "control", _("Le seuil de contrôle doit être inférieur au seuil de danger.")
            )
        return cleaned


FORMS: dict[str, type[_StudyItemForm]] = {
    "missions": MissionForm,
    "valeurs-metier": BusinessValueForm,
    "biens-supports": SupportingAssetForm,
    "evenements-redoutes": FearedEventForm,
    "socle": SecurityBaselineForm,
    "sources-de-risque": RiskOriginPairForm,
    "parties-prenantes": StakeholderForm,
    "scenarios-strategiques": StrategicScenarioForm,
    "scenarios-operationnels": OperationalScenarioForm,
}
