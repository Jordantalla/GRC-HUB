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
from django.db.models import F, Q
from django.utils.translation import gettext_lazy as _

from apps.organizations.models import OrganizationScopedModel
from apps.risk_core.models import Risk, RiskStudy
from apps.risk_core.scales import LEVEL_COUNT


class StudyItem(OrganizationScopedModel):
    """Base abstraite : un élément d'atelier rattaché à une étude."""

    study = models.ForeignKey(
        RiskStudy, on_delete=models.PROTECT, related_name="+", verbose_name=_("étude")
    )

    class Meta:
        abstract = True


class Mission(StudyItem):
    name = models.CharField(_("intitulé"), max_length=200)
    description = models.TextField(_("description"), blank=True)

    class Meta:
        verbose_name = _("mission")
        verbose_name_plural = _("missions")
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name


class BusinessValueNature(models.TextChoices):
    PROCESS = "PROCESS", _("Processus")
    INFORMATION = "INFORMATION", _("Information")


class BusinessValue(StudyItem):
    name = models.CharField(_("intitulé"), max_length=200)
    nature = models.CharField(_("nature"), max_length=20, choices=BusinessValueNature.choices)
    description = models.TextField(_("description"), blank=True)
    # Responsable : souvent une entité (« Direction des soins ») plutôt qu'une
    # personne nommée -> texte libre (minimisation des données personnelles).
    owner = models.CharField(_("responsable"), max_length=150)
    mission = models.ForeignKey(
        Mission,
        on_delete=models.PROTECT,  # impossible de supprimer une mission encore utilisée
        null=True,
        blank=True,
        related_name="business_values",
        verbose_name=_("mission"),
    )

    class Meta:
        verbose_name = _("valeur métier")
        verbose_name_plural = _("valeurs métier")
        ordering = ["name"]
        constraints = [
            models.CheckConstraint(
                condition=Q(nature__in=BusinessValueNature.values), name="bv_nature_valid"
            ),
        ]

    def __str__(self) -> str:
        return self.name


class AssetType(models.TextChoices):
    HARDWARE = "HARDWARE", _("Matériel")
    SOFTWARE = "SOFTWARE", _("Logiciel")
    NETWORK = "NETWORK", _("Réseau")
    PERSON = "PERSON", _("Personne ou équipe")
    SITE = "SITE", _("Site ou locaux")
    PROVIDER = "PROVIDER", _("Prestataire ou service externe")


class SupportingAsset(StudyItem):
    name = models.CharField(_("intitulé"), max_length=200)
    asset_type = models.CharField(_("type"), max_length=20, choices=AssetType.choices)
    description = models.TextField(_("description"), blank=True)
    owner = models.CharField(_("responsable"), max_length=150)
    business_values = models.ManyToManyField(
        BusinessValue,
        related_name="supporting_assets",
        blank=True,
        verbose_name=_("valeurs métier supportées"),
    )

    class Meta:
        verbose_name = _("bien support")
        verbose_name_plural = _("biens supports")
        ordering = ["name"]
        constraints = [
            models.CheckConstraint(
                condition=Q(asset_type__in=AssetType.values), name="asset_type_valid"
            ),
        ]

    def __str__(self) -> str:
        return self.name


class SecurityCriterion(models.TextChoices):
    AVAILABILITY = "AVAILABILITY", _("Disponibilité")
    INTEGRITY = "INTEGRITY", _("Intégrité")
    CONFIDENTIALITY = "CONFIDENTIALITY", _("Confidentialité")
    TRACEABILITY = "TRACEABILITY", _("Traçabilité et preuve")


class ImpactCategory(models.TextChoices):
    MISSIONS = "MISSIONS", _("Missions et services")
    HUMAN = "HUMAN", _("Humains (santé, sécurité des personnes)")
    MATERIAL = "MATERIAL", _("Matériels")
    ENVIRONMENTAL = "ENVIRONMENTAL", _("Environnementaux")
    GOVERNANCE = "GOVERNANCE", _("Gouvernance et pilotage")
    FINANCIAL = "FINANCIAL", _("Financiers")
    LEGAL = "LEGAL", _("Juridiques et réglementaires")
    REPUTATION = "REPUTATION", _("Image et confiance")


class FearedEvent(StudyItem):
    business_value = models.ForeignKey(
        BusinessValue,
        on_delete=models.PROTECT,
        related_name="feared_events",
        verbose_name=_("valeur métier"),
    )
    criterion = models.CharField(
        _("critère de sécurité atteint"), max_length=20, choices=SecurityCriterion.choices
    )
    description = models.TextField(_("événement redouté"))
    # Liste de codes ImpactCategory, toujours validée par le service.
    impact_categories = models.JSONField(_("catégories d'impacts"), default=list)
    impacts = models.TextField(_("description des impacts"), blank=True)
    gravity = models.PositiveSmallIntegerField(_("gravité"))

    class Meta:
        verbose_name = _("événement redouté")
        verbose_name_plural = _("événements redoutés")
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
    STANDARD = "STANDARD", _("Norme ou référentiel")
    REGULATION = "REGULATION", _("Réglementation")
    INTERNAL = "INTERNAL", _("Règle interne ou politique")


class ApplicationStatus(models.TextChoices):
    APPLIED = "APPLIED", _("Appliqué")
    PARTIAL = "PARTIAL", _("Partiellement appliqué")
    NOT_APPLIED = "NOT_APPLIED", _("Non appliqué")


class SecurityBaselineItem(StudyItem):
    """Un référentiel du socle de sécurité (EF-20 CA3)."""

    name = models.CharField(_("référentiel"), max_length=200)
    baseline_type = models.CharField(_("type"), max_length=20, choices=BaselineType.choices)
    application_status = models.CharField(
        _("état d'application"), max_length=20, choices=ApplicationStatus.choices
    )
    gaps = models.TextField(_("écarts constatés"), blank=True)
    # Lien facultatif vers le module Conformité (EF-20 CA3) : le taux et les écarts de
    # l'évaluation s'affichent dans l'atelier 1. PROTECT : une évaluation n'est jamais
    # supprimée (elle s'archive), et on ne perd pas silencieusement le lien.
    assessment = models.ForeignKey(
        "compliance.Assessment",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="baseline_items",
        verbose_name=_("évaluation de conformité"),
    )

    class Meta:
        verbose_name = _("référentiel du socle de sécurité")
        verbose_name_plural = _("socle de sécurité")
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


# =========================================================================== #
# Atelier 2 — Sources de risque (EF-21)                                       #
# =========================================================================== #
#
# - SOURCE DE RISQUE (SR) : QUI pourrait attaquer (« cybercriminels », « employé
#   mécontent »...).
# - OBJECTIF VISÉ (OV) : CE QUE cette source cherche à obtenir (« extorquer une
#   rançon », « se venger »...).
# Le couple SR/OV est évalué (motivation, ressources, activité), puis RETENU ou
# écarté, avec une justification.


class RiskSourceCategory(models.TextChoices):
    STATE = "STATE", _("Étatique")
    ORGANIZED_CRIME = "ORGANIZED_CRIME", _("Crime organisé")
    TERRORIST = "TERRORIST", _("Terroriste")
    ACTIVIST = "ACTIVIST", _("Activiste idéologique")
    SPECIALIZED_FIRM = "SPECIALIZED_FIRM", _("Officine spécialisée")
    AMATEUR = "AMATEUR", _("Amateur")
    AVENGER = "AVENGER", _("Vengeur")
    PATHOLOGICAL = "PATHOLOGICAL", _("Malveillant pathologique")
    COMPETITOR = "COMPETITOR", _("Concurrent")
    INSIDER = "INSIDER", _("Interne malveillant")


# Libellés des cotations 1 à 4 (formulations propres à l'application).
MOTIVATION_CHOICES = [
    (1, _("1 — Faible")),
    (2, _("2 — Moyenne")),
    (3, _("3 — Forte")),
    (4, _("4 — Très forte")),
]
RESOURCES_CHOICES = [
    (1, _("1 — Limitées")),
    (2, _("2 — Significatives")),
    (3, _("3 — Importantes")),
    (4, _("4 — Illimitées")),
]
ACTIVITY_CHOICES = [
    (1, _("1 — Faible")),
    (2, _("2 — Modérée")),
    (3, _("3 — Importante")),
    (4, _("4 — Très importante")),
]


def _level_range(field: str, name: str, nullable: bool = False) -> models.CheckConstraint:
    """Contrainte en base : une cotation est comprise entre 1 et 4 (défense en profondeur)."""
    condition = Q(**{f"{field}__gte": 1, f"{field}__lte": LEVEL_COUNT})
    if nullable:
        condition |= Q(**{f"{field}__isnull": True})
    return models.CheckConstraint(condition=condition, name=name)


class RiskOriginPair(StudyItem):
    risk_source = models.CharField(_("source de risque"), max_length=200)
    source_category = models.CharField(
        _("catégorie de source"), max_length=20, choices=RiskSourceCategory.choices
    )
    target_objective = models.CharField(_("objectif visé"), max_length=300)
    motivation = models.PositiveSmallIntegerField(_("motivation"), choices=MOTIVATION_CHOICES)
    resources = models.PositiveSmallIntegerField(_("ressources"), choices=RESOURCES_CHOICES)
    activity = models.PositiveSmallIntegerField(_("activité"), choices=ACTIVITY_CHOICES)
    retained = models.BooleanField(_("retenu pour la suite de l'étude"), default=False)
    justification = models.TextField(_("justification"), blank=True)

    class Meta:
        verbose_name = _("couple source de risque / objectif visé")
        verbose_name_plural = _("couples source de risque / objectif visé")
        ordering = ["-retained", "risk_source", "target_objective"]
        constraints = [
            models.CheckConstraint(
                condition=Q(source_category__in=RiskSourceCategory.values),
                name="pair_category_valid",
            ),
            _level_range("motivation", "pair_motivation_range"),
            _level_range("resources", "pair_resources_range"),
            _level_range("activity", "pair_activity_range"),
            # Un couple retenu est toujours justifié, même en écriture directe en base.
            models.CheckConstraint(
                condition=Q(retained=False) | ~Q(justification=""),
                name="pair_retained_justified",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.risk_source} → {self.target_objective}"


# =========================================================================== #
# Atelier 3 — Scénarios stratégiques (EF-22)                                  #
# =========================================================================== #
#
# - PARTIE PRENANTE : acteur de l'écosystème (prestataire, partenaire, client...)
#   par lequel un attaquant pourrait passer.
# - Son NIVEAU DE MENACE (RM-2) = (dépendance × pénétration) / (maturité × confiance).
# - SCÉNARIO STRATÉGIQUE : chemin d'attaque d'un couple SR/OV retenu vers un
#   événement redouté, éventuellement via des parties prenantes. Sa gravité est
#   celle de l'événement redouté (RM-3).


class StakeholderCategory(models.TextChoices):
    CLIENT = "CLIENT", _("Client ou usager")
    PARTNER = "PARTNER", _("Partenaire")
    PROVIDER = "PROVIDER", _("Prestataire ou fournisseur")
    SUBSIDIARY = "SUBSIDIARY", _("Entité interne ou filiale")
    AUTHORITY = "AUTHORITY", _("Autorité ou organisme public")
    OTHER = "OTHER", _("Autre")


DEPENDENCY_CHOICES = [
    (1, _("1 — Relation non nécessaire aux missions")),
    (2, _("2 — Relation utile aux missions")),
    (3, _("3 — Relation indispensable, non exclusive")),
    (4, _("4 — Relation indispensable et exclusive")),
]
PENETRATION_CHOICES = [
    (1, _("1 — Pas d'accès, ou accès utilisateur limité")),
    (2, _("2 — Accès administrateur à des postes, ou accès physique aux locaux")),
    (3, _("3 — Accès administrateur à des serveurs métier")),
    (4, _("4 — Accès administrateur à des équipements critiques")),
]
MATURITY_CHOICES = [
    (1, _("1 — Peu ou pas de pratiques de sécurité")),
    (2, _("2 — Pratiques de sécurité non formalisées")),
    (3, _("3 — Politique de sécurité appliquée et contrôlée")),
    (4, _("4 — Sécurité intégrée, contrôlée et améliorée en continu")),
]
TRUST_CHOICES = [
    (1, _("1 — Intentions inconnues ou douteuses")),
    (2, _("2 — Intentions neutres")),
    (3, _("3 — Intentions connues et bienveillantes")),
    (4, _("4 — Relation de confiance éprouvée")),
]

# Critères d'exposition, dans l'ordre de la formule RM-2.
CRITERIA = ("dependency", "penetration", "cyber_maturity", "trust")
RESIDUAL_CRITERIA = tuple(f"residual_{name}" for name in CRITERIA)


class Stakeholder(StudyItem):
    name = models.CharField(_("partie prenante"), max_length=200)
    category = models.CharField(_("catégorie"), max_length=20, choices=StakeholderCategory.choices)
    description = models.TextField(_("rôle dans l'écosystème"), blank=True)
    dependency = models.PositiveSmallIntegerField(_("dépendance"), choices=DEPENDENCY_CHOICES)
    penetration = models.PositiveSmallIntegerField(_("pénétration"), choices=PENETRATION_CHOICES)
    cyber_maturity = models.PositiveSmallIntegerField(_("maturité cyber"), choices=MATURITY_CHOICES)
    trust = models.PositiveSmallIntegerField(_("confiance"), choices=TRUST_CHOICES)
    # Mesures de sécurité sur l'écosystème (EF-22 CA4) et cotation RÉSIDUELLE attendue
    # une fois ces mesures appliquées. Les quatre cotations résiduelles sont soit
    # toutes renseignées, soit toutes vides (contrôlé par le service et par la base).
    measures = models.TextField(_("mesures de sécurité sur l'écosystème"), blank=True)
    residual_dependency = models.PositiveSmallIntegerField(
        _("dépendance résiduelle"), choices=DEPENDENCY_CHOICES, null=True, blank=True
    )
    residual_penetration = models.PositiveSmallIntegerField(
        _("pénétration résiduelle"), choices=PENETRATION_CHOICES, null=True, blank=True
    )
    residual_cyber_maturity = models.PositiveSmallIntegerField(
        _("maturité cyber résiduelle"), choices=MATURITY_CHOICES, null=True, blank=True
    )
    residual_trust = models.PositiveSmallIntegerField(
        _("confiance résiduelle"), choices=TRUST_CHOICES, null=True, blank=True
    )

    class Meta:
        verbose_name = _("partie prenante")
        verbose_name_plural = _("parties prenantes")
        ordering = ["category", "name"]
        constraints = [
            models.CheckConstraint(
                condition=Q(category__in=StakeholderCategory.values), name="sh_category_valid"
            ),
            *[_level_range(field, f"sh_{field}_range") for field in CRITERIA],
            *[
                _level_range(field, f"sh_{field}_range", nullable=True)
                for field in RESIDUAL_CRITERIA
            ],
            # Tout ou rien : 4 cotations résiduelles renseignées, ou aucune.
            models.CheckConstraint(
                condition=Q(**{f"{f}__isnull": True for f in RESIDUAL_CRITERIA})
                | Q(**{f"{f}__isnull": False for f in RESIDUAL_CRITERIA}),
                name="sh_residual_all_or_nothing",
            ),
        ]

    def __str__(self) -> str:
        return self.name

    @property
    def has_residual(self) -> bool:
        return self.residual_dependency is not None

    def criteria(self) -> tuple[int, int, int, int]:
        return tuple(getattr(self, field) for field in CRITERIA)

    def residual_criteria(self) -> tuple[int, int, int, int] | None:
        return tuple(getattr(self, f) for f in RESIDUAL_CRITERIA) if self.has_residual else None


class StrategicScenario(StudyItem):
    name = models.CharField(_("intitulé"), max_length=200)
    risk_origin_pair = models.ForeignKey(
        RiskOriginPair,
        on_delete=models.PROTECT,
        related_name="scenarios",
        verbose_name=_("couple source de risque / objectif visé"),
    )
    feared_event = models.ForeignKey(
        FearedEvent,
        on_delete=models.PROTECT,
        related_name="scenarios",
        verbose_name=_("événement redouté visé"),
    )
    attack_path = models.TextField(_("chemin d'attaque"))
    stakeholders = models.ManyToManyField(
        Stakeholder,
        related_name="scenarios",
        blank=True,
        verbose_name=_("parties prenantes empruntées"),
    )
    # Risque du registre issu de ce scénario (atelier 5). La méthode pointe vers le
    # noyau, jamais l'inverse ; rempli par la mise à jour du registre.
    risk = models.OneToOneField(
        Risk,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="strategic_scenario",
        verbose_name=_("risque"),
    )

    class Meta:
        verbose_name = _("scénario stratégique")
        verbose_name_plural = _("scénarios stratégiques")
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name

    @property
    def gravity(self) -> int:
        """RM-3 : la gravité du scénario est celle de l'événement redouté qu'il atteint."""
        return self.feared_event.gravity


class ThreatThresholds(OrganizationScopedModel):
    """
    Seuils de zone de la cartographie de menace d'une étude (EF-22 CA2).
    Absents en base -> valeurs par défaut (threat.DEFAULT_*).
    """

    study = models.OneToOneField(
        RiskStudy,
        on_delete=models.PROTECT,
        related_name="threat_thresholds",
        verbose_name=_("étude"),
    )
    danger = models.DecimalField(_("seuil de la zone de danger"), max_digits=4, decimal_places=2)
    control = models.DecimalField(_("seuil de la zone de contrôle"), max_digits=4, decimal_places=2)

    class Meta:
        verbose_name = _("seuils de la cartographie de menace")
        verbose_name_plural = _("seuils de la cartographie de menace")
        constraints = [
            models.CheckConstraint(
                condition=Q(
                    control__gt=0, danger__gt=F("control"), danger__lte=LEVEL_COUNT * LEVEL_COUNT
                ),
                name="thresholds_ordered",
            ),
        ]

    def __str__(self) -> str:
        return _("Seuils : danger ≥ %(danger)s, contrôle ≥ %(control)s") % {
            "danger": self.danger,
            "control": self.control,
        }


# =========================================================================== #
# Atelier 4 — Scénarios opérationnels (EF-23)                                 #
# =========================================================================== #
#
# Un SCÉNARIO OPÉRATIONNEL décrit techniquement COMMENT un scénario stratégique se
# réalise : mode opératoire (étapes d'attaque) et biens supports visés. Sa
# VRAISEMBLANCE (V1 à V4) est cotée et justifiée ; le risque prendra la plus forte
# vraisemblance de ses scénarios opérationnels (RM-4).


class OperationalScenario(StudyItem):
    name = models.CharField(_("intitulé"), max_length=200)
    strategic_scenario = models.ForeignKey(
        StrategicScenario,
        on_delete=models.PROTECT,
        related_name="operational_scenarios",
        verbose_name=_("scénario stratégique"),
    )
    operating_mode = models.TextField(_("mode opératoire"))
    supporting_assets = models.ManyToManyField(
        SupportingAsset,
        related_name="operational_scenarios",
        blank=True,
        verbose_name=_("biens supports visés"),
    )
    likelihood = models.PositiveSmallIntegerField(_("vraisemblance"))
    likelihood_justification = models.TextField(_("justification de la vraisemblance"))

    class Meta:
        verbose_name = _("scénario opérationnel")
        verbose_name_plural = _("scénarios opérationnels")
        ordering = ["strategic_scenario__name", "-likelihood", "name"]
        constraints = [
            _level_range("likelihood", "op_likelihood_range"),
            models.CheckConstraint(
                condition=~Q(likelihood_justification=""), name="op_likelihood_justified"
            ),
        ]

    def __str__(self) -> str:
        return self.name
