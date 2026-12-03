"""
Formulaires du plan de traitement.

Les listes de choix (responsables, risques) ne proposent QUE des objets de
l'organisation en cours : un identifiant forgé est rejeté comme « choix invalide ».
Le service refait tous les contrôles (le formulaire n'apporte que le confort
d'une erreur affichée sous le bon champ).
"""

from django import forms
from django.db.models import Q

from apps.organizations.models import Membership
from apps.risk_core.models import Risk

from . import selectors
from .models import MeasureStatus, MeasureType

TEXTAREA = forms.Textarea(attrs={"rows": 3})


class _OwnerChoice(forms.ModelChoiceField):
    def label_from_instance(self, obj: Membership) -> str:
        label = obj.user.get_full_name()
        return label if obj.is_active else f"{label} (inactif)"


class _RiskChoice(forms.ModelMultipleChoiceField):
    def label_from_instance(self, obj: Risk) -> str:
        return f"{obj.study} — {obj}"


class _AmountField(forms.DecimalField):
    """Montant à la française : « 1 500,50 » (espaces de milliers acceptés)."""

    def to_python(self, value):
        if isinstance(value, str):
            value = "".join(value.split())  # supprime espaces, insécables compris
        return super().to_python(value)


def _progress_field():
    return forms.IntegerField(
        label="Avancement (%)",
        required=False,
        min_value=0,
        max_value=100,
        widget=forms.NumberInput(attrs={"step": 5}),
        help_text="Calculé automatiquement : 0 % si « À faire », 100 % si « Terminée ».",
    )


class _ProgressMixin:
    """Contrôles communs statut / avancement / commentaire, rattachés au bon champ."""

    def clean(self):
        cleaned = super().clean()
        status = cleaned.get("status")
        if status in (MeasureStatus.IN_PROGRESS, MeasureStatus.ABANDONED):
            if cleaned.get("progress") is None:
                self.add_error("progress", "Indiquez l'avancement (de 0 à 100 %).")
        else:
            cleaned["progress"] = 0  # normalisé par le service (0 ou 100)
        if status == MeasureStatus.ABANDONED and not cleaned.get("progress_note", "").strip():
            self.add_error("progress_note", "Expliquez pourquoi la mesure est abandonnée.")
        return cleaned


class MeasureForm(_ProgressMixin, forms.Form):
    """Définition d'une mesure (EF-30 CA1, CA2) par le RSSI ou le risk manager."""

    section_layout = [
        ("Mesure", ("title", "description", "measure_type")),
        ("Pilotage", ("owner", "due_date", "estimated_cost")),
        ("Avancement", ("status", "progress", "progress_note")),
        ("Risques couverts", ("risks",)),
    ]

    title = forms.CharField(
        label="Intitulé",
        max_length=200,
        help_text="Exemple : « Sauvegardes hors ligne du dossier patient ».",
    )
    description = forms.CharField(
        label="Description", required=False, max_length=4000, widget=TEXTAREA
    )
    measure_type = forms.ChoiceField(label="Type", choices=MeasureType.choices)
    owner = _OwnerChoice(
        label="Responsable",
        queryset=Membership.objects.none(),
        empty_label="— Choisir —",
        help_text="Le responsable retrouve la mesure dans « Mes actions ».",
    )
    due_date = forms.DateField(label="Échéance", widget=forms.DateInput(attrs={"type": "date"}))
    estimated_cost = _AmountField(
        label="Coût estimé (€)",
        required=False,
        min_value=0,
        max_digits=12,
        decimal_places=2,
        localize=True,
        help_text="Facultatif. Exemple : 1 500,50.",
    )
    status = forms.ChoiceField(label="Statut", choices=MeasureStatus.choices)
    progress = _progress_field()
    progress_note = forms.CharField(
        label="Commentaire d'avancement", required=False, max_length=4000, widget=TEXTAREA
    )
    risks = _RiskChoice(
        label="Risques couverts",
        required=False,
        queryset=Risk.objects.none(),
        widget=forms.CheckboxSelectMultiple,
        help_text="Risques des études non archivées de l'organisation.",
    )

    def __init__(self, *args, organization, measure=None, **kwargs):
        super().__init__(*args, **kwargs)
        owners = Q(pk__in=selectors.eligible_owners(organization).values("pk"))
        risks = Q(pk__in=selectors.linkable_risks(organization).values("pk"))
        if measure is not None:
            # Valeurs déjà en place conservées (responsable devenu inactif, étude archivée).
            owners |= Q(pk=measure.owner_id)
            risks |= Q(pk__in=measure.risks.values("pk"))
        self.fields["owner"].queryset = (
            Membership.objects.filter(owners, organization=organization)
            .select_related("user")
            .order_by("user__full_name", "user__email")
        )
        self.fields["risks"].queryset = (
            Risk.all_objects.filter(risks, organization=organization)
            .select_related("study")
            .order_by("study__name", "-study__version", "number")
        )

    def sections(self):
        return [
            {"title": title, "fields": [self[name] for name in names]}
            for title, names in self.section_layout
        ]


class ProgressForm(_ProgressMixin, forms.Form):
    """Mise à jour de l'avancement par le responsable (EF-30 CA3)."""

    status = forms.ChoiceField(label="Statut", choices=MeasureStatus.choices)
    progress = _progress_field()
    progress_note = forms.CharField(
        label="Commentaire d'avancement",
        required=False,
        max_length=4000,
        widget=TEXTAREA,
        help_text="Ce qui a été fait, ce qui bloque. Obligatoire en cas d'abandon.",
    )


class PlanFilterForm(forms.Form):
    """Filtres et tri du plan, transmis dans l'adresse (GET)."""

    SORTS = [
        ("due_date", "Échéance"),
        ("number", "Référence"),
        ("progress", "Avancement (le plus faible d'abord)"),
        ("status", "Statut"),
    ]
    status = forms.ChoiceField(label="Statut", required=False)
    owner = forms.ModelChoiceField(
        label="Responsable", required=False, queryset=Membership.objects.none(), empty_label="Tous"
    )
    measure_type = forms.ChoiceField(label="Type", required=False)
    sort = forms.ChoiceField(label="Trier par", required=False, choices=SORTS)
    overdue = forms.BooleanField(label="En retard uniquement", required=False)
    archived = forms.BooleanField(label="Mesures archivées", required=False)

    def __init__(self, *args, organization, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["status"].choices = [("", "Tous"), *MeasureStatus.choices]
        self.fields["measure_type"].choices = [("", "Tous"), *MeasureType.choices]
        self.fields["owner"].queryset = (
            Membership.objects.filter(organization=organization, assigned_measures__isnull=False)
            .distinct()
            .select_related("user")
            .order_by("user__full_name", "user__email")
        )
        self.fields["owner"].label_from_instance = lambda m: m.user.get_full_name()


class AcceptanceForm(forms.Form):
    """Acceptation formelle d'un risque par le RSSI (EF-31 CA2-CA3)."""

    review_date = forms.DateField(
        label="Date de revue",
        widget=forms.DateInput(attrs={"type": "date"}),
        help_text="Date à laquelle l'acceptation devra être réexaminée (au plus 3 ans).",
    )
    comment = forms.CharField(label="Commentaire", required=False, max_length=4000, widget=TEXTAREA)
    confirm = forms.BooleanField(
        label="Je confirme accepter ce risque au nom de l'organisation, en connaissance de cause.",
        error_messages={"required": "Cochez la case pour confirmer l'acceptation."},
    )

    def __init__(self, *args, above_threshold: bool, **kwargs):
        super().__init__(*args, **kwargs)
        self.above_threshold = above_threshold
        if above_threshold:
            self.fields["comment"].help_text = (
                "Obligatoire : ce risque dépasse le seuil d'acceptation de l'étude. Expliquez "
                "pourquoi il est accepté en l'état."
            )
        else:
            self.fields["comment"].help_text = "Facultatif."

    def clean(self):
        cleaned = super().clean()
        if self.above_threshold and not cleaned.get("comment", "").strip():
            self.add_error(
                "comment",
                "Ce risque dépasse le seuil d'acceptation : le commentaire est obligatoire.",
            )
        return cleaned


class AcceptanceFilterForm(forms.Form):
    STATES = [
        ("", "Tous"),
        ("NONE", "Non acceptés"),
        ("VALID", "Acceptés"),
        ("REVIEW", "À réexaminer"),
    ]
    state = forms.ChoiceField(label="État", required=False, choices=STATES)
    above = forms.BooleanField(label="Au-dessus du seuil uniquement", required=False)
