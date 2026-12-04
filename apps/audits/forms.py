"""
Formulaires du module d'audit. Les listes ne proposent que des objets autorisés
(évaluations et membres de l'organisation, exigences de l'évaluation auditée) ;
le service refait tous les contrôles.
"""

from django import forms
from django.db.models import Q
from django.utils.translation import gettext_lazy as _

from apps.compliance.models import Assessment, RequirementAssessment
from apps.organizations.models import Membership, Organization
from apps.treatment.models import SecurityMeasure

from . import selectors
from .evidence import ACCEPTED_EXTENSIONS
from .models import AuditCampaign, AuditFinding, AuditType, FindingType, NcStatus

TEXTAREA = forms.Textarea(attrs={"rows": 3})
DATE = forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")


class _MemberChoice(forms.ModelChoiceField):
    def label_from_instance(self, obj: Membership) -> str:
        return f"{obj.user} ({obj.get_role_display()})"


class _AssessmentChoice(forms.ModelChoiceField):
    def label_from_instance(self, obj: Assessment) -> str:
        return _("%(name)s (archivée)") % {"name": obj.name} if obj.is_archived else obj.name


class _RequirementChoice(forms.ModelChoiceField):
    def label_from_instance(self, obj: RequirementAssessment) -> str:
        return f"{obj.requirement.ref} — {obj.requirement.title}"


class CampaignForm(forms.Form):
    name = forms.CharField(
        label=_("Nom"), max_length=200, help_text=_("Exemple : « Audit interne ISO 27001 — 2027 ».")
    )
    audit_type = forms.ChoiceField(label=_("Type"), choices=AuditType.choices)
    scope = forms.CharField(
        label=_("Périmètre"),
        max_length=4000,
        widget=TEXTAREA,
        help_text=_("Sites, processus, systèmes couverts par l'audit."),
    )
    objectives = forms.CharField(
        label=_("Objectifs"), required=False, max_length=4000, widget=TEXTAREA
    )
    assessment = _AssessmentChoice(
        label=_("Évaluation de conformité auditée"),
        required=False,
        queryset=Assessment.objects.none(),
        empty_label=_("Aucune (critères saisis librement)"),
        help_text=_("Facultatif : ses exigences pourront être citées comme critères des constats."),
    )
    lead_auditor = _MemberChoice(
        label=_("Auditeur responsable"),
        queryset=Membership.objects.none(),
        empty_label=_("— Choisir —"),
        help_text=_("Un membre ayant le rôle Auditeur ou RSSI."),
    )
    planned_start = forms.DateField(label=_("Début prévu"), widget=DATE)
    planned_end = forms.DateField(label=_("Fin prévue"), widget=DATE)

    def __init__(self, *args, organization: Organization, campaign: AuditCampaign | None = None,
                 **kwargs):  # fmt: skip
        super().__init__(*args, **kwargs)
        current_assessment = campaign.assessment_id if campaign else None
        self.fields["assessment"].queryset = (
            Assessment.objects.filter(organization=organization)
            .filter(Q(is_archived=False) | Q(pk=current_assessment))
            .order_by("name")
        )
        self.fields["lead_auditor"].queryset = selectors.lead_auditor_choices(
            organization, campaign.lead_auditor_id if campaign else None
        )

    def clean(self):
        cleaned = super().clean()
        start, end = cleaned.get("planned_start"), cleaned.get("planned_end")
        if start and end and end < start:
            self.add_error("planned_end", _("La fin prévue ne peut pas précéder le début."))
        return cleaned


class CloseCampaignForm(forms.Form):
    conclusion = forms.CharField(
        label=_("Conclusion de l'audit"),
        max_length=8000,
        widget=forms.Textarea(attrs={"rows": 6}),
        help_text=(
            _(
                "Synthèse : atteinte des objectifs, principaux constats, avis sur l'efficacité "
                "du système de management. Après clôture, les constats ne sont plus modifiables."
            )
        ),
    )
    confirm = forms.BooleanField(
        label=_("Je confirme la clôture : la campagne et ses constats seront figés."),
    )


class FindingForm(forms.Form):
    finding_type = forms.ChoiceField(label=_("Type de constat"), choices=FindingType.choices)
    title = forms.CharField(label=_("Intitulé"), max_length=200)
    description = forms.CharField(
        label=_("Description"),
        required=False,
        max_length=8000,
        widget=forms.Textarea(attrs={"rows": 5}),
        help_text=_("Obligatoire pour une non-conformité : ce qui a été constaté, et où."),
    )
    requirement = _RequirementChoice(
        label=_("Exigence (critère d'audit)"),
        required=False,
        queryset=RequirementAssessment.objects.none(),
        empty_label=_("Aucune"),
    )
    criterion = forms.CharField(
        label=_("Autre critère d'audit"),
        required=False,
        max_length=4000,
        widget=TEXTAREA,
        help_text=_("Exemple : « Procédure interne de gestion des accès, §3 »."),
    )

    def __init__(self, *args, campaign: AuditCampaign, **kwargs):
        super().__init__(*args, **kwargs)
        if campaign.assessment_id is None:
            del self.fields["requirement"]
        else:
            self.fields["requirement"].queryset = selectors.requirement_choices(campaign)


class FindingFilterForm(forms.Form):
    type = forms.ChoiceField(
        label=_("Type"), required=False, choices=[("", _("Tous")), *FindingType.choices]
    )


class _FindingChoice(forms.ModelChoiceField):
    def label_from_instance(self, obj) -> str:
        return f"{obj.reference} — {obj.title}"


class EvidenceForm(forms.Form):
    file = forms.FileField(
        label=_("Fichier"),
        help_text=(
            _(
                "10 Mo au plus. Formats acceptés : PDF, images PNG et JPEG, textes (.txt, .csv, "
                ".log, .md), documents Word, Excel, PowerPoint et OpenDocument. "
                "Le contenu du fichier est contrôlé."
            )
        ),
        widget=forms.ClearableFileInput(attrs={"accept": ",".join(ACCEPTED_EXTENSIONS)}),
    )
    title = forms.CharField(
        label=_("Intitulé"),
        required=False,
        max_length=200,
        help_text=_("Facultatif : le nom du fichier est repris s'il est laissé vide."),
    )
    finding = _FindingChoice(
        label=_("Constat étayé"),
        required=False,
        queryset=AuditFinding.objects.none(),
        empty_label=_("Aucun (preuve de la campagne)"),
    )

    def __init__(self, *args, campaign: AuditCampaign, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["finding"].queryset = selectors.evidence_finding_choices(campaign)


class _MeasureChoice(forms.ModelMultipleChoiceField):
    def label_from_instance(self, obj: SecurityMeasure) -> str:
        label = f"{obj.reference} — {obj.title} ({obj.get_status_display().lower()})"
        return _("%(label)s — archivée") % {"label": label} if obj.is_archived else label


class CorrectiveActionForm(forms.Form):
    root_cause = forms.CharField(
        label=_("Cause de la non-conformité"),
        max_length=8000,
        widget=forms.Textarea(attrs={"rows": 4}),
        help_text=_("Pourquoi l'écart s'est produit : traiter la cause évite qu'il se reproduise."),
    )
    measures = _MeasureChoice(
        label=_("Actions correctives"),
        queryset=SecurityMeasure.objects.none(),
        widget=forms.CheckboxSelectMultiple,
        help_text=_("Mesures du plan de traitement qui corrigent la cause."),
    )

    def __init__(self, *args, organization: Organization, finding: AuditFinding, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["measures"].queryset = selectors.corrective_measure_choices(
            organization, finding
        )


class CloseNonconformityForm(forms.Form):
    comment = forms.CharField(
        label=_("Vérification de l'efficacité"),
        max_length=8000,
        widget=forms.Textarea(attrs={"rows": 5}),
        help_text=(
            _(
                "Ce qui a été vérifié et comment : l'écart a disparu et ne se reproduit pas. "
                "Après clôture, le suivi ne peut plus être modifié."
            )
        ),
    )
    confirm = forms.BooleanField(
        label=_("Je confirme avoir vérifié l'efficacité des actions correctives."),
    )


class NonconformityFilterForm(forms.Form):
    statut = forms.ChoiceField(
        label=_("Suivi"),
        required=False,
        choices=[("", _("Non closes")), *NcStatus.choices, ("ALL", _("Toutes"))],
    )
