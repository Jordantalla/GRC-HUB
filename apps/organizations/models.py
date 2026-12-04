"""
Organisations et adhésions.

Principe de cloisonnement (multi-organisation)
----------------------------------------------
Toutes les données métier (études, risques, mesures...) appartiendront à UNE
organisation. Un utilisateur n'accède à une organisation que s'il possède une
ADHÉSION (Membership) active, et ses droits dépendent du RÔLE de cette adhésion.

    User ──< Membership >── Organization
                 │
                 └── role : RSSI | RISK_MANAGER | CONTRIBUTOR | READER

Le même utilisateur peut être RSSI d'une organisation et simple lecteur d'une autre.
"""

import uuid

from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _


class Role(models.TextChoices):
    """
    Rôles métier (voir docs/REQUIREMENTS.md §3).

    TextChoices associe une valeur stockée en base ("RSSI") à un libellé
    affiché à l'utilisateur ("Responsable (RSSI)").
    """

    RSSI = "RSSI", _("Responsable (RSSI)")
    RISK_MANAGER = "RISK_MANAGER", _("Risk manager")
    CONTRIBUTOR = "CONTRIBUTOR", _("Contributeur")
    AUDITOR = "AUDITOR", _("Auditeur")  # V2 : module d'audit (EF-70)
    READER = "READER", _("Lecteur")


class Nis2Category(models.TextChoices):
    """Catégorie de l'entité au sens de la directive NIS2 (art. 3)."""

    ESSENTIAL = "ESSENTIAL", _("Entité essentielle")
    IMPORTANT = "IMPORTANT", _("Entité importante")
    NONE = "NONE", _("Non concernée / non déterminée")


class Organization(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(_("nom"), max_length=200)
    sector = models.CharField(_("secteur d'activité"), max_length=150, blank=True)
    nis2_category = models.CharField(
        _("catégorie NIS2"),
        max_length=20,
        choices=Nis2Category.choices,
        default=Nis2Category.NONE,
    )
    is_archived = models.BooleanField(_("archivée"), default=False)
    created_at = models.DateTimeField(_("créée le"), auto_now_add=True)
    updated_at = models.DateTimeField(_("modifiée le"), auto_now=True)

    class Meta:
        verbose_name = "organisation"
        verbose_name_plural = "organisations"
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name


class Membership(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    # on_delete=PROTECT : impossible de supprimer un utilisateur ou une organisation
    # qui a encore des adhésions. On évite ainsi les suppressions en cascade
    # accidentelles ; on préfère DÉSACTIVER (is_active=False).
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="memberships",
        verbose_name="utilisateur",
    )
    organization = models.ForeignKey(
        Organization,
        on_delete=models.PROTECT,
        related_name="memberships",
        verbose_name=_("organisation"),
    )
    role = models.CharField(_("rôle"), max_length=20, choices=Role.choices)
    is_active = models.BooleanField("active", default=True)
    created_at = models.DateTimeField(_("créée le"), auto_now_add=True)
    updated_at = models.DateTimeField(_("modifiée le"), auto_now=True)

    class Meta:
        verbose_name = _("adhésion")
        verbose_name_plural = _("adhésions")
        ordering = ["organization__name", "user__email"]
        constraints = [
            # Contrainte en BASE DE DONNÉES (pas seulement dans le code) :
            # un utilisateur a au plus une adhésion par organisation.
            models.UniqueConstraint(
                fields=["user", "organization"], name="unique_membership_per_org"
            ),
            # Le rôle doit être l'une des valeurs autorisées, même en cas
            # d'écriture directe en base sans passer par l'application.
            models.CheckConstraint(
                condition=models.Q(role__in=Role.values), name="membership_role_valid"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.user} — {self.organization} ({self.get_role_display()})"


class OrganizationScopedModel(models.Model):
    """
    Modèle ABSTRAIT dont héritent toutes les données métier (études, risques,
    mesures...). « abstract = True » : Django ne crée pas de table pour lui ; ses
    champs sont recopiés dans la table de chaque modèle enfant.

    Il impose à chaque objet métier :
    - une organisation propriétaire (obligatoire) : base du cloisonnement ;
    - un identifiant UUID, non devinable dans les URL ;
    - une traçabilité minimale (créé / modifié, par qui, quand) ;
    - l'archivage (suppression logique, ENF-SEC-8) plutôt que la suppression.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    # related_name="+" : pas de lien inverse automatique (organization.xxx_set),
    # chaque application passe par ses propres sélecteurs filtrés.
    organization = models.ForeignKey(
        Organization, on_delete=models.PROTECT, related_name="+", verbose_name=_("organisation")
    )
    created_at = models.DateTimeField(_("créé le"), auto_now_add=True)
    updated_at = models.DateTimeField(_("modifié le"), auto_now=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        related_name="+",
        verbose_name=_("créé par"),
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        related_name="+",
        verbose_name=_("modifié par"),
    )
    is_archived = models.BooleanField(_("archivé"), default=False)

    class Meta:
        abstract = True
