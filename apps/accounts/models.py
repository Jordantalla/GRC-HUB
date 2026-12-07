"""
Modèle d'utilisateur de la plateforme.

Pourquoi un modèle personnalisé plutôt que celui fourni par Django ?
- On se connecte avec l'ADRESSE E-MAIL (pas de « nom d'utilisateur »).
- Django recommande de définir son propre modèle dès le début du projet :
  le changer après la première migration est très difficile.
- L'identifiant est un UUID aléatoire plutôt qu'un numéro (1, 2, 3...), ce qui
  évite d'exposer le nombre d'utilisateurs ou de deviner les identifiants.
"""

import uuid

from django.conf import settings
from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _


class UserManager(BaseUserManager):
    """
    Le « manager » est l'objet `User.objects` : il sait créer des utilisateurs.
    On redéfinit la création car notre identifiant de connexion est l'e-mail.
    """

    use_in_migrations = True

    def _create_user(self, email: str, password: str | None, **extra_fields):
        if not email:
            raise ValueError("L'adresse e-mail est obligatoire.")
        # normalize_email met le domaine en minuscules : "Alice@EXEMPLE.fr" -> "Alice@exemple.fr"
        email = self.normalize_email(email)
        user = self.model(email=email, **extra_fields)
        # set_password HACHE le mot de passe (Argon2) : il n'est jamais stocké en clair.
        # Avec password=None, le compte n'a pas de mot de passe utilisable.
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_user(self, email: str, password: str | None = None, **extra_fields):
        extra_fields.setdefault("is_staff", False)
        extra_fields.setdefault("is_superuser", False)
        return self._create_user(email, password, **extra_fields)

    def create_superuser(self, email: str, password: str | None = None, **extra_fields):
        extra_fields["is_staff"] = True
        extra_fields["is_superuser"] = True
        return self._create_user(email, password, **extra_fields)


class User(AbstractBaseUser, PermissionsMixin):
    """
    Un compte de la plateforme.

    AbstractBaseUser fournit : mot de passe haché, dernière connexion.
    PermissionsMixin fournit : is_superuser, groupes et permissions Django
    (utilisés uniquement pour l'interface d'administration ; les droits métier
    sont gérés PAR ORGANISATION dans l'application `organizations`).
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    email = models.EmailField(_("adresse e-mail"), unique=True)
    full_name = models.CharField(_("nom complet"), max_length=150, blank=True)
    is_active = models.BooleanField(
        _("actif"),
        default=True,
        help_text=_("Décocher pour désactiver le compte sans le supprimer."),
    )
    is_staff = models.BooleanField(
        _("administrateur de plateforme"),
        default=False,
        help_text=_("Autorise l'accès à l'interface d'administration technique."),
    )
    date_joined = models.DateTimeField(_("date de création"), default=timezone.now)
    # Langue de l'interface (étape 17), choisie avec le sélecteur de l'en-tête.
    language = models.CharField(_("langue"), max_length=8, choices=settings.LANGUAGES, default="fr")
    # Assistant méthodologique (EF-100) : choix personnel, désactivé par défaut. Un expert
    # s'en passe ; un débutant l'active depuis le menu du compte.
    assistant_checks = models.BooleanField(
        _("contrôles de cohérence de l'assistant"), default=False
    )
    # Second interrupteur, indépendant (EF-100 CA2) : suggestions selon le contexte.
    assistant_suggestions = models.BooleanField(_("suggestions de l'assistant"), default=False)

    objects = UserManager()

    USERNAME_FIELD = "email"  # champ utilisé pour se connecter
    EMAIL_FIELD = "email"
    REQUIRED_FIELDS: list[str] = []  # champs demandés en plus par `createsuperuser`

    class Meta:
        verbose_name = "utilisateur"
        verbose_name_plural = "utilisateurs"
        ordering = ["email"]

    def __str__(self) -> str:
        return self.full_name or self.email

    def get_full_name(self) -> str:
        return self.full_name or self.email

    def get_short_name(self) -> str:
        return self.full_name.split(" ")[0] if self.full_name else self.email

    @property
    def initials(self) -> str:
        """Deux lettres pour l'avatar : initiales du nom, sinon début de l'adresse."""
        words = self.full_name.split()
        if len(words) >= 2:
            return (words[0][0] + words[-1][0]).upper()
        return (words[0] if words else self.email)[:2].upper()
