"""
Revue périodique d'une étude de risques (EF-90).

AJOUT SEUL (RM-14), comme l'acceptation d'un risque : une revue engage le RSSI et sert
de preuve à l'auditeur de certification (ISO/IEC 27001 §8.2, « informations
documentées »). Elle n'est jamais modifiée ni supprimée, ni par le code (ci-dessous)
ni par une requête SQL directe (déclencheurs de la migration 0002).
"""

import uuid

from django.conf import settings
from django.db import models
from django.db.models import F, Q
from django.utils.translation import gettext_lazy as _

from apps.organizations.models import Organization
from apps.risk_core.models import RiskStudy


class ReviewConclusion(models.TextChoices):
    UNCHANGED = "UNCHANGED", _("Étude toujours pertinente")
    UPDATE_REQUIRED = "UPDATE_REQUIRED", _("Mise à jour nécessaire (nouvelle version)")


class AppendOnlyQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise PermissionError("Une revue d'étude est définitive : modification interdite.")

    def delete(self):
        raise PermissionError("Une revue d'étude est définitive : suppression interdite.")


class StudyReview(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(
        Organization, on_delete=models.PROTECT, related_name="+", verbose_name=_("organisation")
    )
    study = models.ForeignKey(
        RiskStudy, on_delete=models.PROTECT, related_name="reviews", verbose_name=_("étude")
    )
    review_date = models.DateField(_("date de la revue"))
    participants = models.TextField(_("participants"))
    context_changes = models.TextField(_("évolutions du contexte"), blank=True)
    conclusion = models.CharField(_("conclusion"), max_length=20, choices=ReviewConclusion.choices)
    summary = models.TextField(_("synthèse et décisions"))
    next_review_date = models.DateField(_("prochaine revue"))
    # Instantané de la situation au moment de la revue (CA3) : la revue reste lisible
    # même si le registre évolue ensuite.
    snapshot = models.JSONField(_("situation lors de la revue"))
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="+",
        verbose_name=_("enregistrée par"),
    )
    recorded_at = models.DateTimeField(_("enregistrée le"), auto_now_add=True)

    objects = AppendOnlyQuerySet.as_manager()

    class Meta:
        verbose_name = _("revue d'étude")
        verbose_name_plural = _("revues d'étude")
        ordering = ["-review_date", "-recorded_at"]
        constraints = [
            models.CheckConstraint(
                condition=Q(conclusion__in=ReviewConclusion.values),
                name="review_conclusion_valid",
            ),
            models.CheckConstraint(
                condition=Q(next_review_date__gt=F("review_date")),
                name="review_next_after_review",
            ),
        ]
        indexes = [models.Index(fields=["study", "-review_date"])]

    def __str__(self) -> str:
        return _("Revue du %(date)s — %(study)s") % {
            "date": f"{self.review_date:%d/%m/%Y}",
            "study": self.study,
        }

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise PermissionError("Une revue d'étude est définitive : modification interdite.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise PermissionError("Une revue d'étude est définitive : suppression interdite.")
