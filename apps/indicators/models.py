"""
Relevé mensuel des indicateurs (EF-91 CA3, RM-15).

Un relevé FIGE les valeurs d'un mois : c'est lui qui permet de suivre une tendance
(ISO/IEC 27001 §9.1). Un par organisation et par mois (contrainte d'unicité), jamais
modifié ni supprimé par l'application.
"""

import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils.translation import gettext_lazy as _

from apps.organizations.models import Organization


class AppendOnlyQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise PermissionError("Un relevé d'indicateurs est définitif : modification interdite.")

    def delete(self):
        raise PermissionError("Un relevé d'indicateurs est définitif : suppression interdite.")


class IndicatorSnapshot(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(
        Organization, on_delete=models.PROTECT, related_name="+", verbose_name=_("organisation")
    )
    period = models.DateField(_("mois"))  # toujours le 1er du mois
    values = models.JSONField(_("valeurs"))
    taken_at = models.DateTimeField(_("relevé le"), auto_now_add=True)
    # Vide : relevé automatique (commande capture_indicators).
    taken_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        verbose_name=_("relevé par"),
    )

    objects = AppendOnlyQuerySet.as_manager()

    class Meta:
        verbose_name = _("relevé d'indicateurs")
        verbose_name_plural = _("relevés d'indicateurs")
        ordering = ["-period"]
        constraints = [
            models.UniqueConstraint(
                fields=["organization", "period"], name="indicator_snapshot_one_per_month"
            ),
            models.CheckConstraint(condition=Q(period__day=1), name="indicator_period_first_day"),
        ]

    def __str__(self) -> str:
        return _("Relevé de %(period)s") % {"period": f"{self.period:%m/%Y}"}

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise PermissionError("Un relevé d'indicateurs est définitif : modification interdite.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise PermissionError("Un relevé d'indicateurs est définitif : suppression interdite.")
