"""
Module d'audit (V2, EF-70 à EF-74).

Vocabulaire (ISO 19011, lignes directrices pour l'audit) :
- CAMPAGNE : un audit planifié (périmètre, objectifs, dates, auditeur responsable) ;
- CONSTAT : ce que l'auditeur relève en comparant la réalité à un CRITÈRE d'audit (une
  exigence de référentiel, une règle interne...) ;
- NON-CONFORMITÉ : constat de non-respect d'une exigence, majeure ou mineure.

Le module ne remplace pas l'évaluation de conformité : l'évaluation est l'auto-diagnostic
de l'organisation ; l'audit en est la vérification indépendante, preuves à l'appui.
"""

from django.conf import settings
from django.db import models
from django.db.models import F, Q
from django.utils.translation import gettext_lazy as _
from django.utils.translation import pgettext_lazy

from apps.organizations.models import OrganizationScopedModel


class AuditType(models.TextChoices):
    INTERNAL = "INTERNAL", _("Audit interne")
    EXTERNAL = "EXTERNAL", _("Audit externe")


class CampaignStatus(models.TextChoices):
    PLANNED = "PLANNED", _("Planifiée")
    IN_PROGRESS = "IN_PROGRESS", _("En cours")
    CLOSED = "CLOSED", _("Clôturée")


class FindingType(models.TextChoices):
    # Ordre d'affichage : du plus grave au plus favorable.
    MAJOR_NC = "MAJOR_NC", _("Non-conformité majeure")
    MINOR_NC = "MINOR_NC", _("Non-conformité mineure")
    OBSERVATION = "OBSERVATION", _("Observation")
    IMPROVEMENT = "IMPROVEMENT", _("Piste d'amélioration")
    CONFORMITY = "CONFORMITY", pgettext_lazy("type de constat", "Conformité")


NC_TYPES = (FindingType.MAJOR_NC, FindingType.MINOR_NC)


class NcStatus(models.TextChoices):
    """Suivi d'une non-conformité (EF-74, ISO/IEC 27001 §10.2)."""

    OPEN = "OPEN", _("Ouverte")
    ACTION_DEFINED = "ACTION_DEFINED", _("Action corrective définie")
    CLOSED = "CLOSED", _("Close")


NC_OPEN_STATUSES = (NcStatus.OPEN, NcStatus.ACTION_DEFINED)


class AuditCampaign(OrganizationScopedModel):
    """Une campagne d'audit (EF-71)."""

    name = models.CharField(_("nom"), max_length=200)
    audit_type = models.CharField(_("type"), max_length=20, choices=AuditType.choices)
    scope = models.TextField(_("périmètre"))
    objectives = models.TextField(_("objectifs"), blank=True)
    # Facultatif : l'évaluation de conformité auditée (ses exigences servent de critères).
    assessment = models.ForeignKey(
        "compliance.Assessment",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="audit_campaigns",
        verbose_name=_("évaluation de conformité auditée"),
    )
    lead_auditor = models.ForeignKey(
        "organizations.Membership",
        on_delete=models.PROTECT,
        related_name="+",
        verbose_name=_("auditeur responsable"),
    )
    planned_start = models.DateField(_("début prévu"))
    planned_end = models.DateField(_("fin prévue"))
    status = models.CharField(
        _("statut"), max_length=20, choices=CampaignStatus.choices, default=CampaignStatus.PLANNED
    )
    conclusion = models.TextField(_("conclusion"), blank=True)
    closed_at = models.DateTimeField(_("clôturée le"), null=True, blank=True)
    closed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        verbose_name=_("clôturée par"),
    )

    class Meta:
        verbose_name = _("campagne d'audit")
        verbose_name_plural = _("campagnes d'audit")
        ordering = ["-planned_start", "name"]
        constraints = [
            models.UniqueConstraint(fields=["organization", "name"], name="campaign_name_unique"),
            models.CheckConstraint(
                condition=Q(planned_end__gte=F("planned_start")), name="campaign_dates_ordered"
            ),
            models.CheckConstraint(
                condition=Q(audit_type__in=AuditType.values), name="campaign_type_valid"
            ),
            models.CheckConstraint(
                condition=Q(status__in=CampaignStatus.values), name="campaign_status_valid"
            ),
            # Une campagne clôturée a TOUJOURS une conclusion et une date de clôture.
            models.CheckConstraint(
                condition=~Q(status=CampaignStatus.CLOSED)
                | (~Q(conclusion="") & Q(closed_at__isnull=False)),
                name="campaign_closed_complete",
            ),
        ]

    def __str__(self) -> str:
        return self.name

    @property
    def is_closed(self) -> bool:
        return self.status == CampaignStatus.CLOSED


class AuditFinding(OrganizationScopedModel):
    """Un constat d'audit (EF-72)."""

    campaign = models.ForeignKey(
        AuditCampaign, on_delete=models.PROTECT, related_name="findings", verbose_name=_("campagne")
    )
    number = models.PositiveIntegerField(_("numéro"))
    finding_type = models.CharField(
        _("type de constat"), max_length=20, choices=FindingType.choices
    )
    title = models.CharField(_("intitulé"), max_length=200)
    description = models.TextField(_("description"), blank=True)
    # Critère d'audit : une exigence de l'évaluation auditée OU un texte libre.
    requirement = models.ForeignKey(
        "compliance.RequirementAssessment",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="audit_findings",
        verbose_name=_("exigence (critère d'audit)"),
    )
    criterion = models.TextField(_("autre critère d'audit"), blank=True)

    # Suivi des non-conformités (EF-74) : vide pour les autres types de constat.
    nc_status = models.CharField(
        _("suivi de la non-conformité"), max_length=20, choices=NcStatus.choices, blank=True
    )
    root_cause = models.TextField(_("cause"), blank=True)
    measures = models.ManyToManyField(
        "treatment.SecurityMeasure",
        related_name="audit_findings",
        blank=True,
        verbose_name=_("actions correctives"),
    )
    nc_closure_comment = models.TextField(_("vérification de l'efficacité"), blank=True)
    nc_closed_at = models.DateTimeField(_("close le"), null=True, blank=True)
    nc_closed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        verbose_name=_("close par"),
    )

    class Meta:
        verbose_name = _("constat d'audit")
        verbose_name_plural = _("constats d'audit")
        ordering = ["campaign", "number"]
        constraints = [
            models.UniqueConstraint(fields=["campaign", "number"], name="finding_number_unique"),
            models.CheckConstraint(
                condition=Q(finding_type__in=FindingType.values), name="finding_type_valid"
            ),
            # RM-10 : une non-conformité a une description et un critère.
            models.CheckConstraint(
                condition=~Q(finding_type__in=NC_TYPES)
                | (~Q(description="") & (Q(requirement__isnull=False) | ~Q(criterion=""))),
                name="finding_nc_documented",
            ),
            # Une non-conformité est suivie ; un autre constat ne l'est pas.
            # « isnull=False » est explicite : Oracle enregistre le texte vide comme NULL,
            # et « NULL IN (...) » vaut « inconnu », qu'une contrainte CHECK laisse passer.
            models.CheckConstraint(
                condition=(
                    Q(finding_type__in=NC_TYPES)
                    & Q(nc_status__isnull=False)
                    & Q(nc_status__in=NcStatus.values)
                )
                | (~Q(finding_type__in=NC_TYPES) & Q(nc_status="")),
                name="finding_nc_status_valid",
            ),
            # Action définie ou close : la cause est connue.
            models.CheckConstraint(
                condition=Q(nc_status=NcStatus.OPEN) | Q(nc_status="") | ~Q(root_cause=""),
                name="finding_nc_cause_known",
            ),
            # Close : vérification de l'efficacité, date et auteur renseignés.
            models.CheckConstraint(
                condition=~Q(nc_status=NcStatus.CLOSED)
                | (
                    ~Q(nc_closure_comment="")
                    & Q(nc_closed_at__isnull=False)
                    & Q(nc_closed_by__isnull=False)
                ),
                name="finding_nc_closed_complete",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.reference} — {self.title}"

    @property
    def reference(self) -> str:
        return f"C{self.number}"

    @property
    def is_nonconformity(self) -> bool:
        return self.finding_type in NC_TYPES

    @property
    def nc_is_open(self) -> bool:
        return self.nc_status in NC_OPEN_STATUSES


class EvidenceKind(models.TextChoices):
    """Types acceptés ; le contrôle du contenu est dans evidence.py."""

    PDF = "PDF", _("PDF")
    PNG = "PNG", _("Image PNG")
    JPEG = "JPEG", _("Image JPEG")
    TEXT = "TEXT", _("Texte")
    DOCX = "DOCX", _("Document Word")
    XLSX = "XLSX", _("Classeur Excel")
    PPTX = "PPTX", _("Présentation PowerPoint")
    ODT = "ODT", _("Texte OpenDocument")
    ODS = "ODS", _("Classeur OpenDocument")
    ODP = "ODP", _("Présentation OpenDocument")


EVIDENCE_MAX_SIZE = 10 * 1024 * 1024  # 10 Mo (EF-73 CA1)


class AuditEvidence(OrganizationScopedModel):
    """
    Une pièce justificative (EF-73). JAMAIS modifiée : on ne peut que la retirer
    (archiver) et la restaurer. Le fichier est dans un dossier privé, sous un nom
    aléatoire (`storage_name`) ; `original_name` ne sert qu'à l'affichage.
    """

    campaign = models.ForeignKey(
        AuditCampaign, on_delete=models.PROTECT, related_name="evidence", verbose_name=_("campagne")
    )
    # Facultatif : la preuve peut étayer un constat précis de la campagne.
    finding = models.ForeignKey(
        AuditFinding,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="evidence",
        verbose_name=_("constat"),
    )
    title = models.CharField(_("intitulé"), max_length=200)
    original_name = models.CharField(_("nom du fichier"), max_length=255)
    kind = models.CharField(_("type de fichier"), max_length=10, choices=EvidenceKind.choices)
    content_type = models.CharField(_("type MIME"), max_length=120)
    size = models.PositiveIntegerField(_("taille (octets)"))
    sha256 = models.CharField(_("empreinte SHA-256"), max_length=64)
    storage_name = models.CharField(
        _("nom de stockage"), max_length=120, unique=True, editable=False
    )

    class Meta:
        verbose_name = _("preuve d'audit")
        verbose_name_plural = _("preuves d'audit")
        ordering = ["campaign", "-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=Q(size__gt=0) & Q(size__lte=EVIDENCE_MAX_SIZE), name="evidence_size"
            ),
            models.CheckConstraint(
                condition=Q(kind__in=EvidenceKind.values), name="evidence_kind_valid"
            ),
        ]

    def __str__(self) -> str:
        return self.title
