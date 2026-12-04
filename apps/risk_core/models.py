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
from django.utils.translation import gettext_lazy as _

from apps.organizations.models import OrganizationScopedModel

from . import scales
from .scales import RiskLevel


class StudyMethod(models.TextChoices):
    EBIOS_RM = "EBIOS_RM", _("EBIOS Risk Manager")
    MEHARI = "MEHARI", _("MEHARI")


class StudyStatus(models.TextChoices):
    DRAFT = "DRAFT", _("Brouillon")
    IN_PROGRESS = "IN_PROGRESS", _("En cours")
    VALIDATED = "VALIDATED", _("Validée")


class RiskStudy(OrganizationScopedModel):
    name = models.CharField(_("nom"), max_length=200)
    scope = models.TextField(_("périmètre"), blank=True)
    method = models.CharField(
        _("méthode"), max_length=20, choices=StudyMethod.choices, default=StudyMethod.EBIOS_RM
    )
    status = models.CharField(
        _("statut"), max_length=20, choices=StudyStatus.choices, default=StudyStatus.DRAFT
    )
    version = models.PositiveSmallIntegerField(_("version"), default=1)
    # OneToOneField : une version ne peut avoir qu'UNE version suivante. Les versions
    # forment donc une chaîne linéaire v1 -> v2 -> v3, sans embranchement.
    previous_version = models.OneToOneField(
        "self",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="next_version",
        verbose_name=_("version précédente"),
    )
    validated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        verbose_name=_("validée par"),
    )
    validated_at = models.DateTimeField(_("validée le"), null=True, blank=True)

    class Meta:
        verbose_name = _("étude de risques")
        verbose_name_plural = _("études de risques")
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
        RiskStudy, on_delete=models.PROTECT, related_name="scales", verbose_name=_("étude")
    )
    gravity_levels = models.JSONField(_("échelle de gravité"))
    likelihood_levels = models.JSONField(_("échelle de vraisemblance"))
    matrix = models.JSONField(_("matrice de risque"))
    acceptance_threshold = models.CharField(
        _("seuil d'acceptation"),
        max_length=20,
        choices=RiskLevel.choices,
        default=scales.DEFAULT_ACCEPTANCE_THRESHOLD,
    )
    updated_at = models.DateTimeField(_("modifiée le"), auto_now=True)

    class Meta:
        verbose_name = _("échelles de cotation")
        verbose_name_plural = _("échelles de cotation")
        constraints = [
            models.CheckConstraint(
                condition=Q(acceptance_threshold__in=RiskLevel.values),
                name="scales_threshold_valid",
            ),
        ]

    def __str__(self) -> str:
        return _("Échelles — %(study)s") % {"study": self.study}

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


# =========================================================================== #
# Registre des risques (EF-12, EF-24)                                         #
# =========================================================================== #
#
# Le risque est INDÉPENDANT DE LA MÉTHODE : c'est la méthode (EBIOS RM ici) qui
# pointe vers lui (ebios.StrategicScenario.risk), jamais l'inverse. MEHARI pourra
# alimenter le même registre sans modifier le noyau.


class TreatmentStrategy(models.TextChoices):
    REDUCE = "REDUCE", _("Réduire")
    TRANSFER = "TRANSFER", _("Transférer")
    AVOID = "AVOID", _("Éviter")
    ACCEPT = "ACCEPT", _("Accepter")


def _rating_range(field: str) -> Q:
    return Q(**{f"{field}__isnull": True}) | Q(
        **{f"{field}__gte": 1, f"{field}__lte": scales.LEVEL_COUNT}
    )


class ActiveRiskManager(models.Manager):
    """Risques ACTIFS du registre (un risque retiré reste en base comme preuve)."""

    def get_queryset(self):
        return super().get_queryset().filter(is_archived=False)


class Risk(OrganizationScopedModel):
    study = models.ForeignKey(
        RiskStudy, on_delete=models.PROTECT, related_name="risks", verbose_name=_("étude")
    )
    number = models.PositiveIntegerField(_("numéro"))  # R1, R2... stable dans l'étude
    name = models.CharField(_("intitulé"), max_length=200)

    # --- Évaluation initiale (alimentée par la méthode) ---
    gravity = models.PositiveSmallIntegerField(_("gravité"))
    computed_likelihood = models.PositiveSmallIntegerField(
        _("vraisemblance calculée"), null=True, blank=True
    )
    likelihood_override = models.PositiveSmallIntegerField(
        _("vraisemblance retenue"), null=True, blank=True
    )
    override_justification = models.TextField(
        _("justification de la vraisemblance retenue"), blank=True
    )
    # Valeurs DÉRIVÉES, stockées pour trier et filtrer le registre (ARCHITECTURE §7) ;
    # toujours recalculées par les services (jamais saisies).
    likelihood = models.PositiveSmallIntegerField(_("vraisemblance"), null=True, blank=True)
    level = models.CharField(
        _("niveau de risque"), max_length=10, choices=RiskLevel.choices, blank=True
    )

    # --- Traitement (atelier 5) ---
    owner = models.CharField(_("propriétaire du risque"), max_length=150, blank=True)
    treatment_strategy = models.CharField(
        _("stratégie de traitement"), max_length=10, choices=TreatmentStrategy.choices, blank=True
    )
    treatment_justification = models.TextField(_("justification de la stratégie"), blank=True)

    # --- Évaluation résiduelle (EF-31 CA1) ---
    residual_gravity = models.PositiveSmallIntegerField(
        _("gravité résiduelle"), null=True, blank=True
    )
    residual_likelihood = models.PositiveSmallIntegerField(
        _("vraisemblance résiduelle"), null=True, blank=True
    )
    residual_justification = models.TextField(_("justification du risque résiduel"), blank=True)
    residual_level = models.CharField(
        _("niveau résiduel"), max_length=10, choices=RiskLevel.choices, blank=True
    )

    class Meta:
        verbose_name = _("risque")
        verbose_name_plural = _("risques")
        ordering = ["study", "number"]
        # Gestionnaire « technique » (liens, relations) : TOUS les risques, y compris
        # retirés ; le code applicatif lit Risk.objects (risques actifs).
        default_manager_name = "all_objects"
        constraints = [
            models.UniqueConstraint(fields=["study", "number"], name="risk_number_unique"),
            models.CheckConstraint(
                condition=Q(gravity__gte=1, gravity__lte=scales.LEVEL_COUNT),
                name="risk_gravity_range",
            ),
            *[
                models.CheckConstraint(condition=_rating_range(f), name=f"risk_{f}_range")
                for f in (
                    "computed_likelihood",
                    "likelihood_override",
                    "likelihood",
                    "residual_gravity",
                    "residual_likelihood",
                )
            ],
            models.CheckConstraint(
                condition=Q(treatment_strategy="")
                | Q(treatment_strategy__in=TreatmentStrategy.values),
                name="risk_strategy_valid",
            ),
            # Évaluation résiduelle : les deux valeurs, ou aucune.
            models.CheckConstraint(
                condition=Q(residual_gravity__isnull=True, residual_likelihood__isnull=True)
                | Q(residual_gravity__isnull=False, residual_likelihood__isnull=False),
                name="risk_residual_complete",
            ),
        ]

    # Un risque retiré du registre (scénario supprimé) mais déjà ACCEPTÉ formellement
    # est archivé au lieu d'être supprimé : la preuve d'acceptation est conservée.
    objects = ActiveRiskManager()
    all_objects = models.Manager()

    def __str__(self) -> str:
        return f"R{self.number} — {self.name}"

    @property
    def reference(self) -> str:
        return f"R{self.number}"
