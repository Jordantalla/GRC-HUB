"""
Plan de traitement (EF-30) et acceptation formelle des risques (EF-31).

Une mesure appartient à l'ORGANISATION (pas à une étude) : elle peut couvrir des
risques de plusieurs études et, plus tard, des exigences de conformité (EF-30 CA2).
"""

import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils.translation import gettext_lazy as _

from apps.organizations.models import Membership, Organization, OrganizationScopedModel
from apps.risk_core.models import Risk
from apps.risk_core.scales import LEVEL_COUNT, RiskLevel


class MeasureType(models.TextChoices):
    # Catégories du guide EBIOS RM de l'ANSSI.
    GOVERNANCE = "GOVERNANCE", _("Gouvernance")
    PROTECTION = "PROTECTION", _("Protection")
    DEFENSE = "DEFENSE", _("Défense")
    RESILIENCE = "RESILIENCE", _("Résilience")


class MeasureStatus(models.TextChoices):
    TODO = "TODO", _("À faire")
    IN_PROGRESS = "IN_PROGRESS", _("En cours")
    DONE = "DONE", _("Terminée")
    ABANDONED = "ABANDONED", _("Abandonnée")


# Une mesure « ouverte » peut être en retard ; terminée ou abandonnée, elle ne l'est plus.
OPEN_STATUSES = (MeasureStatus.TODO, MeasureStatus.IN_PROGRESS)


class SecurityMeasure(OrganizationScopedModel):
    number = models.PositiveIntegerField(_("numéro"))  # M1, M2... dans l'organisation
    title = models.CharField(_("intitulé"), max_length=200)
    description = models.TextField(_("description"), blank=True)
    measure_type = models.CharField(_("type"), max_length=20, choices=MeasureType.choices)
    owner = models.ForeignKey(
        Membership,
        on_delete=models.PROTECT,
        related_name="assigned_measures",
        verbose_name=_("responsable"),
    )
    due_date = models.DateField(_("échéance"))
    estimated_cost = models.DecimalField(
        _("coût estimé (€)"), max_digits=12, decimal_places=2, null=True, blank=True
    )
    status = models.CharField(
        _("statut"), max_length=20, choices=MeasureStatus.choices, default=MeasureStatus.TODO
    )
    progress = models.PositiveSmallIntegerField(_("avancement (%)"), default=0)
    progress_note = models.TextField(_("commentaire d'avancement"), blank=True)
    risks = models.ManyToManyField(
        Risk, related_name="measures", blank=True, verbose_name=_("risques couverts")
    )

    class Meta:
        verbose_name = _("mesure de sécurité")
        verbose_name_plural = _("mesures de sécurité")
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
        Organization, on_delete=models.PROTECT, related_name="+", verbose_name=_("organisation")
    )
    risk = models.ForeignKey(
        Risk, on_delete=models.PROTECT, related_name="acceptances", verbose_name=_("risque")
    )
    accepted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="+",
        verbose_name=_("accepté par"),
    )
    accepted_at = models.DateTimeField(_("accepté le"), auto_now_add=True)
    review_date = models.DateField(_("date de revue"))
    comment = models.TextField(_("commentaire"), blank=True)
    # --- Instantané de l'évaluation acceptée ---
    residual = models.BooleanField(_("évaluation résiduelle"))  # sinon : évaluation initiale
    gravity = models.PositiveSmallIntegerField(_("gravité"))
    likelihood = models.PositiveSmallIntegerField(_("vraisemblance"))
    level = models.CharField(_("niveau"), max_length=10, choices=RiskLevel.choices)
    threshold = models.CharField(_("seuil d'acceptation"), max_length=10, choices=RiskLevel.choices)
    above_threshold = models.BooleanField(_("au-dessus du seuil"))

    objects = AppendOnlyQuerySet.as_manager()

    class Meta:
        verbose_name = _("acceptation de risque")
        verbose_name_plural = _("acceptations de risque")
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
        return _("Acceptation de %(ref)s du %(date)s") % {
            "ref": self.risk.reference,
            "date": f"{self.accepted_at:%d/%m/%Y}",
        }

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise PermissionError(
                "Une acceptation de risque est définitive : modification interdite."
            )
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise PermissionError("Une acceptation de risque est définitive : suppression interdite.")
