"""
Commande :
    python manage.py create_account --email alice@exemple.fr --full-name "Alice Martin" [--staff]

Crée un compte dont l'adresse e-mail est considérée comme vérifiée.
Le mot de passe est demandé de façon interactive (il n'apparaît ni à l'écran,
ni dans l'historique des commandes) et soumis aux règles de robustesse.
"""

from getpass import getpass

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError

from apps.accounts.models import User
from apps.accounts.services import create_user


class Command(BaseCommand):
    help = "Crée un compte utilisateur (adresse e-mail vérifiée)."

    def add_arguments(self, parser):
        parser.add_argument("--email", required=True)
        parser.add_argument("--full-name", default="")
        parser.add_argument(
            "--staff",
            action="store_true",
            help="Administrateur de plateforme (accès à l'administration technique).",
        )

    def handle(self, *args, email, full_name, staff, **options):
        if User.objects.filter(email__iexact=email).exists():
            raise CommandError(f"Un compte existe déjà pour {email}.")

        password = getpass("Mot de passe : ")
        if password != getpass("Confirmation : "):
            raise CommandError("Les deux mots de passe ne correspondent pas.")
        try:
            # Même règles que dans l'interface : 12 caractères minimum, pas de mot courant...
            validate_password(password, user=User(email=email, full_name=full_name))
        except ValidationError as error:
            raise CommandError(" ".join(error.messages)) from error

        user = create_user(email=email, password=password, full_name=full_name, email_verified=True)
        if staff:
            user.is_staff = True
            user.is_superuser = True
            user.save(update_fields=["is_staff", "is_superuser"])

        self.stdout.write(self.style.SUCCESS(f"Compte créé : {user.email}"))
