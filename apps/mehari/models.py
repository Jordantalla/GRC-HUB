"""
MEHARI — scénarios de risque (EF-25).

    Étude (méthode MEHARI) ──< Scénario ──(un pour un)── Risque du registre

Chaque scénario est coté (exposition naturelle, impact intrinsèque, efficacité des
mesures par type) ; potentialité et impact en sont DÉDUITS (rules.py) et alimentent
le registre commun. La méthode pointe vers le noyau, jamais l'inverse (ADR-002).
"""

from django.db import models
from django.db.models import Q

from apps.organizations.models import OrganizationScopedModel
from apps.risk_core.models import Risk, RiskStudy
from apps.risk_core.scales import LEVEL_COUNT

from . import rules


class Criterion(models.TextChoices):
    AVAILABILITY = "AVAILABILITY", "Disponibilité"
    INTEGRITY = "INTEGRITY", "Intégrité"
    CONFIDENTIALITY = "CONFIDENTIALITY", "Confidentialité"


def _level_field(label: str, *, optional: bool = False):
    if optional:
        return models.PositiveSmallIntegerField(label, null=True, blank=True)
    return models.PositiveSmallIntegerField(label)


def _range(field: str, *, optional: bool = False) -> Q:
    within = Q(**{f"{field}__gte": 1, f"{field}__lte": LEVEL_COUNT})
    return (Q(**{f"{field}__isnull": True}) | within) if optional else within


class Scenario(OrganizationScopedModel):
    study = models.ForeignKey(
        RiskStudy, on_delete=models.PROTECT, related_name="+", verbose_name="étude"
    )
    name = models.CharField("intitulé", max_length=200)
    asset = models.CharField("actif concerné", max_length=200)
    criterion = models.CharField("critère atteint", max_length=20, choices=Criterion.choices)
    description = models.TextField("description", blank=True)

    natural_exposure = _level_field("exposition naturelle")
    intrinsic_impact = _level_field("impact intrinsèque")

    dissuasion = _level_field("dissuasion", optional=True)
    prevention = _level_field("prévention", optional=True)
    confinement = _level_field("confinement", optional=True)
    palliation = _level_field("palliation", optional=True)
    recovery = _level_field("récupération", optional=True)
    existing_measures = models.TextField("mesures en place", blank=True)

    # Risque du registre issu de ce scénario, créé et tenu à jour par les services.
    risk = models.OneToOneField(
        Risk,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="mehari_scenario",
        verbose_name="risque",
    )

    class Meta:
        verbose_name = "scénario MEHARI"
        verbose_name_plural = "scénarios MEHARI"
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(fields=["study", "name"], name="mehari_scenario_unique"),
            models.CheckConstraint(
                condition=Q(criterion__in=Criterion.values), name="mehari_criterion_valid"
            ),
            *[
                models.CheckConstraint(condition=_range(f), name=f"mehari_{f}_range")
                for f in ("natural_exposure", "intrinsic_impact")
            ],
            *[
                models.CheckConstraint(condition=_range(f, optional=True), name=f"mehari_{f}_range")
                for f in rules.MEASURE_FIELDS
            ],
        ]

    def __str__(self) -> str:
        return self.name

    @property
    def potentiality(self) -> int:
        return rules.potentiality(self.natural_exposure, self.dissuasion, self.prevention)

    @property
    def impact(self) -> int:
        return rules.impact(self.intrinsic_impact, self.confinement, self.palliation, self.recovery)
