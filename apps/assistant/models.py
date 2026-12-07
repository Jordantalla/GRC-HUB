"""
Profil de contexte d'une étude (EF-102 CA1) : ce qui permet à l'assistant de proposer
des éléments pertinents (niveau 2, suggestions).

    Étude (risk_core) ──(un pour un, facultatif)── Contexte de l'étude (assistant)

Le profil appartient à l'assistant : le noyau ne le connaît pas (ADR-002). Il est
facultatif, modifiable tant que l'étude l'est, et copié dans une nouvelle version.
Le statut NIS2 n'est pas copié ici : il est lu sur l'organisation (une seule source).
"""

from django.db import models
from django.db.models import Q
from django.utils.translation import gettext_lazy as _

from apps.organizations.models import OrganizationScopedModel
from apps.risk_core.models import RiskStudy


class Sector(models.TextChoices):
    """Secteurs du catalogue initial (EF-102 CA7)."""

    HEALTH = "HEALTH", _("Santé")
    FINANCE = "FINANCE", _("Finance et assurance")
    INDUSTRY = "INDUSTRY", _("Industrie")
    PUBLIC = "PUBLIC", _("Collectivité et service public")
    SME = "SME", _("PME (tous secteurs)")


class SystemType(models.TextChoices):
    """Types de système d'information du catalogue initial (EF-102 CA7)."""

    CLOUD = "CLOUD", _("Services cloud")
    INDUSTRIAL = "INDUSTRIAL", _("Réseau industriel")
    WEB_PORTAL = "WEB_PORTAL", _("Portail web exposé")
    WORKSTATION_MAIL = "WORKSTATION_MAIL", _("Postes de travail et messagerie")
    BUSINESS_APP = "BUSINESS_APP", _("Application métier interne")
    NETWORK = "NETWORK", _("Réseau et annuaire d'entreprise")


class DataType(models.TextChoices):
    """Données sensibles traitées (EF-102 CA1)."""

    HEALTH = "HEALTH", _("Données de santé")
    PAYMENT = "PAYMENT", _("Données de paiement")
    PERSONAL = "PERSONAL", _("Données personnelles")
    INTELLECTUAL_PROPERTY = "INTELLECTUAL_PROPERTY", _("Propriété intellectuelle")


class StudyContext(OrganizationScopedModel):
    study = models.OneToOneField(
        RiskStudy,
        on_delete=models.PROTECT,
        related_name="assistant_context",
        verbose_name=_("étude"),
    )
    sector = models.CharField(_("secteur"), max_length=20, choices=Sector.choices, blank=True)
    # Listes de codes (choix multiples) : SystemType et DataType. Contrôlées par le
    # service (valeurs connues, sans doublon, dans l'ordre des choix).
    system_types = models.JSONField(_("types de système d'information"), default=list)
    data_types = models.JSONField(_("données traitées"), default=list)
    internet_exposed = models.BooleanField(_("exposé à Internet"), default=False)

    class Meta:
        verbose_name = _("contexte de l'étude")
        verbose_name_plural = _("contextes d'étude")
        constraints = [
            models.CheckConstraint(
                condition=Q(sector="") | Q(sector__in=Sector.values), name="context_sector_valid"
            ),
        ]

    def __str__(self) -> str:
        return str(_("Contexte de %(study)s") % {"study": self.study})

    @property
    def is_empty(self) -> bool:
        return not (self.sector or self.system_types or self.data_types or self.internet_exposed)

    @property
    def system_type_labels(self) -> list[str]:
        return [SystemType(code).label for code in self.system_types if code in SystemType.values]

    @property
    def data_type_labels(self) -> list[str]:
        return [DataType(code).label for code in self.data_types if code in DataType.values]
