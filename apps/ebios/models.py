"""
EBIOS Risk Manager — atelier 1 : cadrage et socle de sécurité (EF-20).

Vocabulaire de la méthode (ANSSI), reformulé :

- MISSION : raison d'être de l'objet étudié (ex. « prendre en charge les urgences »).
- VALEUR MÉTIER : ce qui a de la valeur pour accomplir les missions ; un PROCESSUS
  (ex. « régulation des appels ») ou une INFORMATION (ex. « dossier patient »).
- BIEN SUPPORT : ce sur quoi reposent les valeurs métier (serveur, logiciel,
  réseau, équipe, locaux, prestataire...). C'est lui que l'attaquant vise.
- ÉVÉNEMENT REDOUTÉ : atteinte à une valeur métier (ex. « indisponibilité du
  dossier patient pendant plus de 4 h ») avec ses impacts et sa GRAVITÉ.
- SOCLE DE SÉCURITÉ : référentiels applicables (normes, réglementation, règles
  internes) et leurs écarts.

    Mission ──< Valeur métier >──< Bien support
                     │
                     └──< Événement redouté (gravité G1..G4)

Chaque élément appartient à UNE étude (et donc à une organisation).
"""

from django.db import models
from django.db.models import Q

from apps.organizations.models import OrganizationScopedModel
from apps.risk_core.models import RiskStudy
from apps.risk_core.scales import LEVEL_COUNT


class StudyItem(OrganizationScopedModel):
    """Base abstraite : un élément d'atelier rattaché à une étude."""

    study = models.ForeignKey(
        RiskStudy, on_delete=models.PROTECT, related_name="+", verbose_name="étude"
    )

    class Meta:
        abstract = True


class Mission(StudyItem):
    name = models.CharField("intitulé", max_length=200)
    description = models.TextField("description", blank=True)

    class Meta:
        verbose_name = "mission"
        verbose_name_plural = "missions"
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name


class BusinessValueNature(models.TextChoices):
    PROCESS = "PROCESS", "Processus"
    INFORMATION = "INFORMATION", "Information"


class BusinessValue(StudyItem):
    name = models.CharField("intitulé", max_length=200)
    nature = models.CharField("nature", max_length=20, choices=BusinessValueNature.choices)
    description = models.TextField("description", blank=True)
    # Responsable : souvent une entité (« Direction des soins ») plutôt qu'une
    # personne nommée -> texte libre (minimisation des données personnelles).
    owner = models.CharField("responsable", max_length=150)
    mission = models.ForeignKey(
        Mission,
        on_delete=models.PROTECT,  # impossible de supprimer une mission encore utilisée
        null=True,
        blank=True,
        related_name="business_values",
        verbose_name="mission",
    )

    class Meta:
        verbose_name = "valeur métier"
        verbose_name_plural = "valeurs métier"
        ordering = ["name"]
        constraints = [
            models.CheckConstraint(
                condition=Q(nature__in=BusinessValueNature.values), name="bv_nature_valid"
            ),
        ]

    def __str__(self) -> str:
        return self.name


class AssetType(models.TextChoices):
    HARDWARE = "HARDWARE", "Matériel"
    SOFTWARE = "SOFTWARE", "Logiciel"
    NETWORK = "NETWORK", "Réseau"
    PERSON = "PERSON", "Personne ou équipe"
    SITE = "SITE", "Site ou locaux"
    PROVIDER = "PROVIDER", "Prestataire ou service externe"


class SupportingAsset(StudyItem):
    name = models.CharField("intitulé", max_length=200)
    asset_type = models.CharField("type", max_length=20, choices=AssetType.choices)
    description = models.TextField("description", blank=True)
    owner = models.CharField("responsable", max_length=150)
    business_values = models.ManyToManyField(
        BusinessValue,
        related_name="supporting_assets",
        blank=True,
        verbose_name="valeurs métier supportées",
    )

    class Meta:
        verbose_name = "bien support"
        verbose_name_plural = "biens supports"
        ordering = ["name"]
        constraints = [
            models.CheckConstraint(
                condition=Q(asset_type__in=AssetType.values), name="asset_type_valid"
            ),
        ]

    def __str__(self) -> str:
        return self.name


class SecurityCriterion(models.TextChoices):
    AVAILABILITY = "AVAILABILITY", "Disponibilité"
    INTEGRITY = "INTEGRITY", "Intégrité"
    CONFIDENTIALITY = "CONFIDENTIALITY", "Confidentialité"
    TRACEABILITY = "TRACEABILITY", "Traçabilité et preuve"


class ImpactCategory(models.TextChoices):
    MISSIONS = "MISSIONS", "Missions et services"
    HUMAN = "HUMAN", "Humains (santé, sécurité des personnes)"
    MATERIAL = "MATERIAL", "Matériels"
    ENVIRONMENTAL = "ENVIRONMENTAL", "Environnementaux"
    GOVERNANCE = "GOVERNANCE", "Gouvernance et pilotage"
    FINANCIAL = "FINANCIAL", "Financiers"
    LEGAL = "LEGAL", "Juridiques et réglementaires"
    REPUTATION = "REPUTATION", "Image et confiance"


class FearedEvent(StudyItem):
    business_value = models.ForeignKey(
        BusinessValue,
        on_delete=models.PROTECT,
        related_name="feared_events",
        verbose_name="valeur métier",
    )
    criterion = models.CharField(
        "critère de sécurité atteint", max_length=20, choices=SecurityCriterion.choices
    )
    description = models.TextField("événement redouté")
    # Liste de codes ImpactCategory, toujours validée par le service.
    impact_categories = models.JSONField("catégories d'impacts", default=list)
    impacts = models.TextField("description des impacts", blank=True)
    gravity = models.PositiveSmallIntegerField("gravité")

    class Meta:
        verbose_name = "événement redouté"
        verbose_name_plural = "événements redoutés"
        ordering = ["-gravity", "business_value__name"]
        constraints = [
            # La gravité doit être un niveau de l'échelle, même en écriture directe en base.
            models.CheckConstraint(
                condition=Q(gravity__gte=1, gravity__lte=LEVEL_COUNT), name="fe_gravity_range"
            ),
            models.CheckConstraint(
                condition=Q(criterion__in=SecurityCriterion.values), name="fe_criterion_valid"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.get_criterion_display()} — {self.business_value}"

    def impact_labels(self) -> list[str]:
        labels = dict(ImpactCategory.choices)
        return [labels[code] for code in self.impact_categories if code in labels]


class BaselineType(models.TextChoices):
    STANDARD = "STANDARD", "Norme ou référentiel"
    REGULATION = "REGULATION", "Réglementation"
    INTERNAL = "INTERNAL", "Règle interne ou politique"


class ApplicationStatus(models.TextChoices):
    APPLIED = "APPLIED", "Appliqué"
    PARTIAL = "PARTIAL", "Partiellement appliqué"
    NOT_APPLIED = "NOT_APPLIED", "Non appliqué"


class SecurityBaselineItem(StudyItem):
    """Un référentiel du socle de sécurité (EF-20 CA3)."""

    name = models.CharField("référentiel", max_length=200)
    baseline_type = models.CharField("type", max_length=20, choices=BaselineType.choices)
    application_status = models.CharField(
        "état d'application", max_length=20, choices=ApplicationStatus.choices
    )
    gaps = models.TextField("écarts constatés", blank=True)

    class Meta:
        verbose_name = "référentiel du socle de sécurité"
        verbose_name_plural = "socle de sécurité"
        ordering = ["name"]
        constraints = [
            models.CheckConstraint(
                condition=Q(baseline_type__in=BaselineType.values), name="baseline_type_valid"
            ),
            models.CheckConstraint(
                condition=Q(application_status__in=ApplicationStatus.values),
                name="baseline_status_valid",
            ),
        ]

    def __str__(self) -> str:
        return self.name
