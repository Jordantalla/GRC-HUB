"""
Formulaires du module d'audit. Les listes ne proposent que des objets autorisés
(évaluations et membres de l'organisation, exigences de l'évaluation auditée) ;
le service refait tous les contrôles.
"""

from django import forms
from django.db.models import Q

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
        return f"{obj.name} (archivée)" if obj.is_archived else obj.name


class _RequirementChoice(forms.ModelChoiceField):
    def label_from_instance(self, obj: RequirementAssessment) -> str:
        return f"{obj.requirement.ref} — {obj.requirement.title}"


class CampaignForm(forms.Form):
    name = forms.CharField(
        label="Nom", max_length=200, help_text="Exemple : « Audit interne ISO 27001 — 2027 »."
    )
    audit_type = forms.ChoiceField(label="Type", choices=AuditType.choices)
    scope = forms.CharField(
        label="Périmètre",
        max_length=4000,
        widget=TEXTAREA,
        help_text="Sites, processus, systèmes couverts par l'audit.",
    )
    objectives = forms.CharField(
        label="Objectifs", required=False, max_length=4000, widget=TEXTAREA
    )
    assessment = _AssessmentChoice(
        label="Évaluation de conformité auditée",
        required=False,
        queryset=Assessment.objects.none(),
        empty_label="Aucune (critères saisis librement)",
        help_text="Facultatif : ses exigences pourront être citées comme critères des constats.",
    )
    lead_auditor = _MemberChoice(
        label="Auditeur responsable",
        queryset=Membership.objects.none(),
        empty_label="— Choisir —",
        help_text="Un membre ayant le rôle Auditeur ou RSSI.",
    )
    planned_start = forms.DateField(label="Début prévu", widget=DATE)
    planned_end = forms.DateField(label="Fin prévue", widget=DATE)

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
            self.add_error("planned_end", "La fin prévue ne peut pas précéder le début.")
        return cleaned


class CloseCampaignForm(forms.Form):
    conclusion = forms.CharField(
        label="Conclusion de l'audit",
        max_length=8000,
        widget=forms.Textarea(attrs={"rows": 6}),
        help_text=(
            "Synthèse : atteinte des objectifs, principaux constats, avis sur l'efficacité "
            "du système de management. Après clôture, les constats ne sont plus modifiables."
        ),
    )
    confirm = forms.BooleanField(
        label="Je confirme la clôture : la campagne et ses constats seront figés.",
    )


class FindingForm(forms.Form):
    finding_type = forms.ChoiceField(label="Type de constat", choices=FindingType.choices)
    title = forms.CharField(label="Intitulé", max_length=200)
    description = forms.CharField(
        label="Description",
        required=False,
        max_length=8000,
        widget=forms.Textarea(attrs={"rows": 5}),
        help_text="Obligatoire pour une non-conformité : ce qui a été constaté, et où.",
    )
    requirement = _RequirementChoice(
        label="Exigence (critère d'audit)",
        required=False,
        queryset=RequirementAssessment.objects.none(),
        empty_label="Aucune",
    )
    criterion = forms.CharField(
        label="Autre critère d'audit",
        required=False,
        max_length=4000,
        widget=TEXTAREA,
        help_text="Exemple : « Procédure interne de gestion des accès, §3 ».",
    )

    def __init__(self, *args, campaign: AuditCampaign, **kwargs):
        super().__init__(*args, **kwargs)
        if campaign.assessment_id is None:
            del self.fields["requirement"]
        else:
            self.fields["requirement"].queryset = selectors.requirement_choices(campaign)


class FindingFilterForm(forms.Form):
    type = forms.ChoiceField(
        label="Type", required=False, choices=[("", "Tous"), *FindingType.choices]
    )


class _FindingChoice(forms.ModelChoiceField):
    def label_from_instance(self, obj) -> str:
        return f"{obj.reference} — {obj.title}"


class EvidenceForm(forms.Form):
    file = forms.FileField(
        label="Fichier",
        help_text=(
            "10 Mo au plus. Formats acceptés : PDF, images PNG et JPEG, textes (.txt, .csv, "
            ".log, .md), documents Word, Excel, PowerPoint et OpenDocument. "
            "Le contenu du fichier est contrôlé."
        ),
        widget=forms.ClearableFileInput(attrs={"accept": ",".join(ACCEPTED_EXTENSIONS)}),
    )
    title = forms.CharField(
        label="Intitulé",
        required=False,
        max_length=200,
        help_text="Facultatif : le nom du fichier est repris s'il est laissé vide.",
    )
    finding = _FindingChoice(
        label="Constat étayé",
        required=False,
        queryset=AuditFinding.objects.none(),
        empty_label="Aucun (preuve de la campagne)",
    )

    def __init__(self, *args, campaign: AuditCampaign, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["finding"].queryset = selectors.evidence_finding_choices(campaign)


class _MeasureChoice(forms.ModelMultipleChoiceField):
    def label_from_instance(self, obj: SecurityMeasure) -> str:
        label = f"{obj.reference} — {obj.title} ({obj.get_status_display().lower()})"
        return f"{label} — archivée" if obj.is_archived else label


class CorrectiveActionForm(forms.Form):
    root_cause = forms.CharField(
        label="Cause de la non-conformité",
        max_length=8000,
        widget=forms.Textarea(attrs={"rows": 4}),
        help_text="Pourquoi l'écart s'est produit : traiter la cause évite qu'il se reproduise.",
    )
    measures = _MeasureChoice(
        label="Actions correctives",
        queryset=SecurityMeasure.objects.none(),
        widget=forms.CheckboxSelectMultiple,
        help_text="Mesures du plan de traitement qui corrigent la cause.",
    )

    def __init__(self, *args, organization: Organization, finding: AuditFinding, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["measures"].queryset = selectors.corrective_measure_choices(
            organization, finding
        )


class CloseNonconformityForm(forms.Form):
    comment = forms.CharField(
        label="Vérification de l'efficacité",
        max_length=8000,
        widget=forms.Textarea(attrs={"rows": 5}),
        help_text=(
            "Ce qui a été vérifié et comment : l'écart a disparu et ne se reproduit pas. "
            "Après clôture, le suivi ne peut plus être modifié."
        ),
    )
    confirm = forms.BooleanField(
        label="Je confirme avoir vérifié l'efficacité des actions correctives.",
    )


class NonconformityFilterForm(forms.Form):
    statut = forms.ChoiceField(
        label="Suivi",
        required=False,
        choices=[("", "Non closes"), *NcStatus.choices, ("ALL", "Toutes")],
    )
