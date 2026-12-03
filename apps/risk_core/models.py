"""
Noyau commun des risques : études et échelles de cotation.

Ce noyau est INDÉPENDANT de la méthode (docs/ARCHITECTURE.md §5.2) : EBIOS RM
aujourd'hui, MEHARI en V2 s'appuieront sur les mêmes études, échelles et matrice.

Cycle de vie d'une étude (EF-10, règle RM-8) :

    Brouillon ──démarrer──> En cours ──valider (RSSI)──> Validée (FIGÉE)
                                                            │
                               nouvelle version (v+1) <─────┘

L'archivage (is_archived) est indépendant du statut : on peut archiver une étude
quel que soit son statut, et la restaurer.
"""

import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q

from apps.organizations.models import OrganizationScopedModel

from . import scales
from .scales import RiskLevel


class StudyMethod(models.TextChoices):
    EBIOS_RM = "EBIOS_RM", "EBIOS Risk Manager"


class StudyStatus(models.TextChoices):
    DRAFT = "DRAFT", "Brouillon"
    IN_PROGRESS = "IN_PROGRESS", "En cours"
    VALIDATED = "VALIDATED", "Validée"


class RiskStudy(OrganizationScopedModel):
    name = models.CharField("nom", max_length=200)
    scope = models.TextField("périmètre", blank=True)
    method = models.CharField(
        "méthode", max_length=20, choices=StudyMethod.choices, default=StudyMethod.EBIOS_RM
    )
    status = models.CharField(
        "statut", max_length=20, choices=StudyStatus.choices, default=StudyStatus.DRAFT
    )
    version = models.PositiveSmallIntegerField("version", default=1)
    # OneToOneField : une version ne peut avoir qu'UNE version suivante. Les versions
    # forment donc une chaîne linéaire v1 -> v2 -> v3, sans embranchement.
    previous_version = models.OneToOneField(
        "self",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="next_version",
        verbose_name="version précédente",
    )
    validated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        verbose_name="validée par",
    )
    validated_at = models.DateTimeField("validée le", null=True, blank=True)

    class Meta:
        verbose_name = "étude de risques"
        verbose_name_plural = "études de risques"
        ordering = ["name", "-version"]
        constraints = [
            models.UniqueConstraint(
                fields=["organization", "name", "version"], name="unique_study_name_version"
            ),
            models.CheckConstraint(
                condition=Q(status__in=StudyStatus.values), name="study_status_valid"
            ),
            models.CheckConstraint(
                condition=Q(method__in=StudyMethod.values), name="study_method_valid"
            ),
            models.CheckConstraint(condition=Q(version__gte=1), name="study_version_positive"),
            # Une étude est validée SI ET SEULEMENT SI on sait par qui et quand.
            models.CheckConstraint(
                condition=(
                    Q(
                        status=StudyStatus.VALIDATED,
                        validated_by__isnull=False,
                        validated_at__isnull=False,
                    )
                    | (
                        ~Q(status=StudyStatus.VALIDATED)
                        & Q(validated_by__isnull=True, validated_at__isnull=True)
                    )
                ),
                name="study_validation_consistent",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.name} (v{self.version})"

    @property
    def is_editable(self) -> bool:
        """Règle RM-8 : une étude validée (ou archivée) n'est plus modifiable."""
        return self.status != StudyStatus.VALIDATED and not self.is_archived


class RatingScaleSet(models.Model):
    """
    Échelles de gravité et de vraisemblance, matrice de risque et seuil
    d'acceptation PROPRES à une étude (EF-11).

    Stockage en JSON : la structure (4 niveaux, matrice 4×4) est toujours vérifiée
    par les fonctions de scales.py avant enregistrement, jamais saisie telle quelle.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    study = models.OneToOneField(
        RiskStudy, on_delete=models.PROTECT, related_name="scales", verbose_name="étude"
    )
    gravity_levels = models.JSONField("échelle de gravité")
    likelihood_levels = models.JSONField("échelle de vraisemblance")
    matrix = models.JSONField("matrice de risque")
    acceptance_threshold = models.CharField(
        "seuil d'acceptation",
        max_length=20,
        choices=RiskLevel.choices,
        default=scales.DEFAULT_ACCEPTANCE_THRESHOLD,
    )
    updated_at = models.DateTimeField("modifiée le", auto_now=True)

    class Meta:
        verbose_name = "échelles de cotation"
        verbose_name_plural = "échelles de cotation"
        constraints = [
            models.CheckConstraint(
                condition=Q(acceptance_threshold__in=RiskLevel.values),
                name="scales_threshold_valid",
            ),
        ]

    def __str__(self) -> str:
        return f"Échelles — {self.study}"

    def risk_level(self, gravity: int, likelihood: int) -> RiskLevel:
        return scales.risk_level(self.matrix, gravity, likelihood)

    def matrix_rows(self) -> list[dict]:
        """
        Lignes de la matrice prêtes pour l'affichage : gravité la plus forte EN HAUT,
        comme dans les représentations habituelles d'une matrice de risque.
        """
        rows = []
        for g in range(scales.LEVEL_COUNT, 0, -1):
            rows.append(
                {
                    "gravity": g,
                    "label": self.gravity_levels[g - 1]["label"],
                    "cells": [
                        {"likelihood": v, "level": RiskLevel(self.matrix[g - 1][v - 1])}
                        for v in range(1, scales.LEVEL_COUNT + 1)
                    ],
                }
            )
        return rows
