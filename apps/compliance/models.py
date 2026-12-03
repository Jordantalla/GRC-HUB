"""
Conformité (EF-40, EF-41).

- Framework / Requirement : référentiels GLOBAUX (communs à toutes les organisations),
  chargés depuis referentials/*.json. Ils ne contiennent que des identifiants et des
  intitulés reformulés (RM-PI-1).
- Assessment / RequirementAssessment : évaluation d'UNE organisation sur UNE version
  de référentiel (EF-40 CA2).
"""

import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q

from apps.organizations.models import OrganizationScopedModel
from apps.treatment.models import SecurityMeasure


class SourceType(models.TextChoices):
    STANDARD = "STANDARD", "Norme"
    REGULATION = "REGULATION", "Réglementation"


class Framework(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    code = models.CharField("code", max_length=30)  # ISO27001, NIS2
    version = models.CharField("version", max_length=30)  # 2022, 2022/2555
    name = models.CharField("nom", max_length=200)
    source_type = models.CharField("type de source", max_length=20, choices=SourceType.choices)
    source_url = models.URLField("source officielle")
    license_note = models.TextField("conditions de reprise")

    class Meta:
        verbose_name = "référentiel"
        verbose_name_plural = "référentiels"
        ordering = ["code", "version"]
        constraints = [
            models.UniqueConstraint(fields=["code", "version"], name="framework_code_version"),
            models.CheckConstraint(
                condition=Q(source_type__in=SourceType.values), name="framework_source_valid"
            ),
        ]

    def __str__(self) -> str:
        return self.name


class Requirement(models.Model):
    """Exigence ou THÈME (un thème regroupe des exigences et n'est pas évalué)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    framework = models.ForeignKey(
        Framework, on_delete=models.PROTECT, related_name="requirements", verbose_name="référentiel"
    )
    parent = models.ForeignKey(
        "self",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="children",
        verbose_name="thème",
    )
    ref = models.CharField("identifiant", max_length=30)  # A.5.15, 21.2.d
    title = models.CharField("intitulé reformulé", max_length=300)
    order = models.PositiveIntegerField("ordre")
    assessable = models.BooleanField("évaluable", default=True)  # False pour un thème

    class Meta:
        verbose_name = "exigence"
        verbose_name_plural = "exigences"
        ordering = ["framework", "order"]
        constraints = [
            models.UniqueConstraint(fields=["framework", "ref"], name="requirement_ref_unique"),
        ]

    def __str__(self) -> str:
        return f"{self.ref} — {self.title}"


class ComplianceStatus(models.TextChoices):
    NOT_ASSESSED = "NOT_ASSESSED", "Non évaluée"
    COMPLIANT = "COMPLIANT", "Conforme"
    PARTIAL = "PARTIAL", "Partiellement conforme"
    NON_COMPLIANT = "NON_COMPLIANT", "Non conforme"
    NOT_APPLICABLE = "NOT_APPLICABLE", "Non applicable"


class Assessment(OrganizationScopedModel):
    """Évaluation de conformité d'une organisation sur une version de référentiel."""

    framework = models.ForeignKey(
        Framework, on_delete=models.PROTECT, related_name="assessments", verbose_name="référentiel"
    )
    name = models.CharField("nom", max_length=200)
    scope = models.TextField("périmètre", blank=True)

    class Meta:
        verbose_name = "évaluation de conformité"
        verbose_name_plural = "évaluations de conformité"
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(fields=["organization", "name"], name="assessment_name_unique"),
        ]

    def __str__(self) -> str:
        return self.name


class RequirementAssessment(models.Model):
    """Évaluation d'une exigence dans une évaluation (EF-41 CA1)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    assessment = models.ForeignKey(
        Assessment, on_delete=models.PROTECT, related_name="items", verbose_name="évaluation"
    )
    requirement = models.ForeignKey(
        Requirement, on_delete=models.PROTECT, related_name="+", verbose_name="exigence"
    )
    status = models.CharField(
        "statut",
        max_length=20,
        choices=ComplianceStatus.choices,
        default=ComplianceStatus.NOT_ASSESSED,
    )
    comment = models.TextField("commentaire", blank=True)
    measures = models.ManyToManyField(
        SecurityMeasure,
        related_name="requirement_assessments",
        blank=True,
        verbose_name="mesures associées",
    )
    updated_at = models.DateTimeField("modifiée le", auto_now=True)
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        related_name="+",
        verbose_name="modifiée par",
    )

    class Meta:
        verbose_name = "évaluation d'exigence"
        verbose_name_plural = "évaluations d'exigence"
        ordering = ["requirement__order"]
        constraints = [
            models.UniqueConstraint(
                fields=["assessment", "requirement"], name="requirement_assessed_once"
            ),
            models.CheckConstraint(
                condition=Q(status__in=ComplianceStatus.values), name="compliance_status_valid"
            ),
            # « Non applicable » se justifie toujours (cohérent avec la SoA, EF-42 CA2).
            models.CheckConstraint(
                condition=~Q(status=ComplianceStatus.NOT_APPLICABLE) | ~Q(comment=""),
                name="not_applicable_justified",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.assessment} — {self.requirement.ref}"
