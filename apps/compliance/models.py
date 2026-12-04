"""
Conformité (EF-40, EF-41).

- Framework / Requirement : référentiels GLOBAUX (communs à toutes les organisations),
  chargés depuis referentials/*.json. Ils ne contiennent que des identifiants et des
  intitulés reformulés (RM-PI-1).
- Assessment / RequirementAssessment : évaluation d'UNE organisation sur UNE version
  de référentiel (EF-40 CA2).
- SoAVersion : déclaration d'applicabilité VALIDÉE par le RSSI (EF-42), instantané figé
  en ajout seul.
"""

import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils.translation import gettext_lazy as _

from apps.organizations.models import Organization, OrganizationScopedModel
from apps.treatment.models import SecurityMeasure


class SourceType(models.TextChoices):
    STANDARD = "STANDARD", _("Norme")
    REGULATION = "REGULATION", _("Réglementation")


class Framework(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    code = models.CharField(_("code"), max_length=30)  # ISO27001, NIS2
    version = models.CharField(_("version"), max_length=30)  # 2022, 2022/2555
    name = models.CharField(_("nom"), max_length=200)
    source_type = models.CharField(_("type de source"), max_length=20, choices=SourceType.choices)
    source_url = models.URLField(_("source officielle"))
    license_note = models.TextField(_("conditions de reprise"))

    class Meta:
        verbose_name = _("référentiel")
        verbose_name_plural = _("référentiels")
        ordering = ["code", "version"]
        constraints = [
            models.UniqueConstraint(fields=["code", "version"], name="framework_code_version"),
            models.CheckConstraint(
                condition=Q(source_type__in=SourceType.values), name="framework_source_valid"
            ),
        ]

    def __str__(self) -> str:
        return self.name


class Requirement(models.Model):
    """Exigence ou THÈME (un thème regroupe des exigences et n'est pas évalué)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    framework = models.ForeignKey(
        Framework,
        on_delete=models.PROTECT,
        related_name="requirements",
        verbose_name=_("référentiel"),
    )
    parent = models.ForeignKey(
        "self",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="children",
        verbose_name=_("thème"),
    )
    ref = models.CharField(_("identifiant"), max_length=30)  # A.5.15, 21.2.d
    title = models.CharField(_("intitulé reformulé"), max_length=300)
    order = models.PositiveIntegerField(_("ordre"))
    assessable = models.BooleanField(_("évaluable"), default=True)  # False pour un thème
    # Exigence OBLIGATOIRE (EF-43) : clauses 4 à 10 de l'ISO 27001. Elle ne peut pas être
    # déclarée « non applicable » et ne figure pas dans la SoA (réservée à l'annexe A).
    mandatory = models.BooleanField(_("obligatoire"), default=False)

    class Meta:
        verbose_name = _("exigence")
        verbose_name_plural = _("exigences")
        ordering = ["framework", "order"]
        constraints = [
            models.UniqueConstraint(fields=["framework", "ref"], name="requirement_ref_unique"),
        ]

    def __str__(self) -> str:
        return f"{self.ref} — {self.title}"


class ComplianceStatus(models.TextChoices):
    NOT_ASSESSED = "NOT_ASSESSED", _("Non évaluée")
    COMPLIANT = "COMPLIANT", _("Conforme")
    PARTIAL = "PARTIAL", _("Partiellement conforme")
    NON_COMPLIANT = "NON_COMPLIANT", _("Non conforme")
    NOT_APPLICABLE = "NOT_APPLICABLE", _("Non applicable")


class Assessment(OrganizationScopedModel):
    """Évaluation de conformité d'une organisation sur une version de référentiel."""

    framework = models.ForeignKey(
        Framework,
        on_delete=models.PROTECT,
        related_name="assessments",
        verbose_name=_("référentiel"),
    )
    name = models.CharField(_("nom"), max_length=200)
    scope = models.TextField(_("périmètre"), blank=True)

    class Meta:
        verbose_name = _("évaluation de conformité")
        verbose_name_plural = _("évaluations de conformité")
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(fields=["organization", "name"], name="assessment_name_unique"),
        ]

    def __str__(self) -> str:
        return self.name


class RequirementAssessment(models.Model):
    """Évaluation d'une exigence dans une évaluation (EF-41 CA1)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    assessment = models.ForeignKey(
        Assessment, on_delete=models.PROTECT, related_name="items", verbose_name=_("évaluation")
    )
    requirement = models.ForeignKey(
        Requirement, on_delete=models.PROTECT, related_name="+", verbose_name=_("exigence")
    )
    status = models.CharField(
        _("statut"),
        max_length=20,
        choices=ComplianceStatus.choices,
        default=ComplianceStatus.NOT_ASSESSED,
    )
    comment = models.TextField(_("commentaire"), blank=True)
    # Déclaration d'applicabilité (EF-42 CA1) : pourquoi la mesure est retenue ou exclue.
    justification = models.TextField(_("justification d'applicabilité"), blank=True)
    measures = models.ManyToManyField(
        SecurityMeasure,
        related_name="requirement_assessments",
        blank=True,
        verbose_name=_("mesures associées"),
    )
    updated_at = models.DateTimeField(_("modifiée le"), auto_now=True)
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        related_name="+",
        verbose_name=_("modifiée par"),
    )

    class Meta:
        verbose_name = _("évaluation d'exigence")
        verbose_name_plural = _("évaluations d'exigence")
        ordering = ["requirement__order"]
        constraints = [
            models.UniqueConstraint(
                fields=["assessment", "requirement"], name="requirement_assessed_once"
            ),
            models.CheckConstraint(
                condition=Q(status__in=ComplianceStatus.values), name="compliance_status_valid"
            ),
            # Une exclusion se justifie toujours (EF-42 CA2, RM-6).
            models.CheckConstraint(
                condition=~Q(status=ComplianceStatus.NOT_APPLICABLE) | ~Q(justification=""),
                name="exclusion_justified",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.assessment} — {self.requirement.ref}"


class AppendOnlyQuerySet(models.QuerySet):
    """Interdit les modifications « en masse » (filter(...).update() / .delete())."""

    def update(self, **kwargs):
        raise PermissionError("Une SoA validée est figée : modification interdite.")

    def delete(self):
        raise PermissionError("Une SoA validée est figée : suppression interdite.")


class SoAVersion(models.Model):
    """
    Version VALIDÉE de la déclaration d'applicabilité (EF-42 CA3).

    AJOUT SEUL (code Python ET déclencheurs SQL) : le contenu est copié dans
    `snapshot` au moment de la validation ; l'évaluation peut ensuite évoluer sans
    changer ce qui a été signé. `digest` (SHA-256 du contenu) est aussi inscrit dans
    le journal d'audit chaîné : toute altération serait détectée.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(
        Organization, on_delete=models.PROTECT, related_name="+", verbose_name=_("organisation")
    )
    assessment = models.ForeignKey(
        Assessment,
        on_delete=models.PROTECT,
        related_name="soa_versions",
        verbose_name=_("évaluation"),
    )
    number = models.PositiveIntegerField(_("version"))
    validated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="+",
        verbose_name=_("validée par"),
    )
    validated_at = models.DateTimeField(_("validée le"), auto_now_add=True)
    comment = models.TextField(_("commentaire de validation"), blank=True)
    snapshot = models.JSONField(_("contenu figé"))
    digest = models.CharField(_("empreinte SHA-256"), max_length=64)
    applicable_count = models.PositiveIntegerField(_("mesures applicables"))
    excluded_count = models.PositiveIntegerField(_("mesures exclues"))

    objects = AppendOnlyQuerySet.as_manager()

    class Meta:
        verbose_name = _("version de SoA")
        verbose_name_plural = _("versions de SoA")
        ordering = ["-number"]
        constraints = [
            models.UniqueConstraint(fields=["assessment", "number"], name="soa_version_unique"),
            models.CheckConstraint(condition=Q(number__gte=1), name="soa_version_positive"),
        ]

    def __str__(self) -> str:
        return f"SoA v{self.number} — {self.assessment}"

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise PermissionError("Une SoA validée est figée : modification interdite.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise PermissionError("Une SoA validée est figée : suppression interdite.")


class RequirementMapping(models.Model):
    """
    Correspondance entre deux exigences de référentiels différents (EF-44), par exemple
    NIS2 21.2.b → ISO 27001 A.5.24. Donnée de RÉFÉRENCE globale, chargée depuis
    referentials/correspondances/*.json ; indicative, elle ne remplace pas le jugement
    de l'évaluateur.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    source = models.ForeignKey(
        Requirement,
        on_delete=models.CASCADE,
        related_name="mappings_out",
        verbose_name=_("exigence source"),
    )
    target = models.ForeignKey(
        Requirement,
        on_delete=models.CASCADE,
        related_name="mappings_in",
        verbose_name=_("exigence correspondante"),
    )

    class Meta:
        verbose_name = _("correspondance")
        verbose_name_plural = _("correspondances")
        constraints = [
            models.UniqueConstraint(fields=["source", "target"], name="mapping_unique"),
            models.CheckConstraint(
                condition=~Q(source=models.F("target")), name="mapping_distinct"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.source.ref} → {self.target.ref}"
