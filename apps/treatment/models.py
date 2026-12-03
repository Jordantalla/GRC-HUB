"""
Plan de traitement (EF-30) : mesures de sécurité reliées aux risques.

Une mesure appartient à l'ORGANISATION (pas à une étude) : elle peut couvrir des
risques de plusieurs études et, plus tard, des exigences de conformité (EF-30 CA2).
"""

from django.db import models
from django.db.models import Q

from apps.organizations.models import Membership, OrganizationScopedModel
from apps.risk_core.models import Risk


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
