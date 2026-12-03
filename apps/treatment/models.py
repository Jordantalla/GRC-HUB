"""
Plan de traitement (EF-30) et acceptation formelle des risques (EF-31).

Une mesure appartient à l'ORGANISATION (pas à une étude) : elle peut couvrir des
risques de plusieurs études et, plus tard, des exigences de conformité (EF-30 CA2).
"""

import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q

from apps.organizations.models import Membership, Organization, OrganizationScopedModel
from apps.risk_core.models import Risk
from apps.risk_core.scales import LEVEL_COUNT, RiskLevel


class MeasureType(models.TextChoices):
    # Catégories du guide EBIOS RM de l'ANSSI.
    GOVERNANCE = "GOVERNANCE", "Gouvernance"
    PROTECTION = "PROTECTION", "Protection"
    DEFENSE = "DEFENSE", "Défense"
    RESILIENCE = "RESILIENCE", "Résilience"


class MeasureStatus(models.TextChoices):
    TODO = "TODO", "À faire"
    IN_PROGRESS = "IN_PROGRESS", "En cours"
    DONE = "DONE", "Terminée"
    ABANDONED = "ABANDONED", "Abandonnée"


# Une mesure « ouverte » peut être en retard ; terminée ou abandonnée, elle ne l'est plus.
OPEN_STATUSES = (MeasureStatus.TODO, MeasureStatus.IN_PROGRESS)


class SecurityMeasure(OrganizationScopedModel):
    number = models.PositiveIntegerField("numéro")  # M1, M2... dans l'organisation
    title = models.CharField("intitulé", max_length=200)
    description = models.TextField("description", blank=True)
    measure_type = models.CharField("type", max_length=20, choices=MeasureType.choices)
    owner = models.ForeignKey(
        Membership,
        on_delete=models.PROTECT,
        related_name="assigned_measures",
        verbose_name="responsable",
    )
    due_date = models.DateField("échéance")
    estimated_cost = models.DecimalField(
        "coût estimé (€)", max_digits=12, decimal_places=2, null=True, blank=True
    )
    status = models.CharField(
        "statut", max_length=20, choices=MeasureStatus.choices, default=MeasureStatus.TODO
    )
    progress = models.PositiveSmallIntegerField("avancement (%)", default=0)
    progress_note = models.TextField("commentaire d'avancement", blank=True)
    risks = models.ManyToManyField(
        Risk, related_name="measures", blank=True, verbose_name="risques couverts"
    )

    class Meta:
        verbose_name = "mesure de sécurité"
        verbose_name_plural = "mesures de sécurité"
        ordering = ["number"]
        constraints = [
            models.UniqueConstraint(
                fields=["organization", "number"], name="measure_number_unique"
            ),
            models.CheckConstraint(
                condition=Q(measure_type__in=MeasureType.values), name="measure_type_valid"
            ),
            models.CheckConstraint(
                condition=Q(status__in=MeasureStatus.values), name="measure_status_valid"
            ),
            models.CheckConstraint(condition=Q(progress__lte=100), name="measure_progress_range"),
            models.CheckConstraint(
                condition=Q(estimated_cost__isnull=True) | Q(estimated_cost__gte=0),
                name="measure_cost_positive",
            ),
            # Cohérence statut / avancement (défense en profondeur, voir rules.py).
            models.CheckConstraint(
                condition=~Q(status=MeasureStatus.DONE) | Q(progress=100),
                name="measure_done_complete",
            ),
            models.CheckConstraint(
                condition=~Q(status=MeasureStatus.TODO) | Q(progress=0),
                name="measure_todo_not_started",
            ),
            models.CheckConstraint(
                condition=~Q(status=MeasureStatus.ABANDONED) | ~Q(progress_note=""),
                name="measure_abandon_justified",
            ),
        ]
        indexes = [models.Index(fields=["organization", "status", "due_date"])]

    def __str__(self) -> str:
        return f"{self.reference} — {self.title}"

    @property
    def reference(self) -> str:
        return f"M{self.number}"


class AppendOnlyQuerySet(models.QuerySet):
    """Interdit les modifications « en masse » (filter(...).update() / .delete())."""

    def update(self, **kwargs):
        raise PermissionError("Une acceptation de risque est définitive : modification interdite.")

    def delete(self):
        raise PermissionError("Une acceptation de risque est définitive : suppression interdite.")


class RiskAcceptance(models.Model):
    """
    Acceptation FORMELLE d'un risque par le RSSI (EF-31 CA2, RM-5).

    AJOUT SEUL : une acceptation n'est jamais modifiée ni supprimée (code Python ET
    déclencheurs SQL). La renouveler = en enregistrer une nouvelle ; l'historique
    complet reste consultable. L'évaluation acceptée est COPIÉE (instantané) : si le
    risque est réévalué ensuite, l'écart est détecté et signalé.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(
        Organization, on_delete=models.PROTECT, related_name="+", verbose_name="organisation"
    )
    risk = models.ForeignKey(
        Risk, on_delete=models.PROTECT, related_name="acceptances", verbose_name="risque"
    )
    accepted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="+",
        verbose_name="accepté par",
    )
    accepted_at = models.DateTimeField("accepté le", auto_now_add=True)
    review_date = models.DateField("date de revue")
    comment = models.TextField("commentaire", blank=True)
    # --- Instantané de l'évaluation acceptée ---
    residual = models.BooleanField("évaluation résiduelle")  # sinon : évaluation initiale
    gravity = models.PositiveSmallIntegerField("gravité")
    likelihood = models.PositiveSmallIntegerField("vraisemblance")
    level = models.CharField("niveau", max_length=10, choices=RiskLevel.choices)
    threshold = models.CharField("seuil d'acceptation", max_length=10, choices=RiskLevel.choices)
    above_threshold = models.BooleanField("au-dessus du seuil")

    objects = AppendOnlyQuerySet.as_manager()

    class Meta:
        verbose_name = "acceptation de risque"
        verbose_name_plural = "acceptations de risque"
        ordering = ["-accepted_at"]
        constraints = [
            models.CheckConstraint(
                condition=Q(gravity__gte=1, gravity__lte=LEVEL_COUNT)
                & Q(likelihood__gte=1, likelihood__lte=LEVEL_COUNT),
                name="acceptance_rating_range",
            ),
            models.CheckConstraint(
                condition=Q(level__in=RiskLevel.values) & Q(threshold__in=RiskLevel.values),
                name="acceptance_levels_valid",
            ),
            # CA3 : au-dessus du seuil, le commentaire est obligatoire.
            models.CheckConstraint(
                condition=Q(above_threshold=False) | ~Q(comment=""),
                name="acceptance_above_threshold_commented",
            ),
        ]
        indexes = [models.Index(fields=["risk", "-accepted_at"])]

    def __str__(self) -> str:
        return f"Acceptation de {self.risk.reference} du {self.accepted_at:%d/%m/%Y}"

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise PermissionError(
                "Une acceptation de risque est définitive : modification interdite."
            )
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise PermissionError("Une acceptation de risque est définitive : suppression interdite.")
