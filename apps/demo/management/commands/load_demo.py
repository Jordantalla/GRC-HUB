"""
Charge le jeu de démonstration (EF-60) :

    python manage.py load_demo
    python manage.py load_demo --output C:/chemin/hors/du/projet/identifiants.txt

Les mots de passe ne sont JAMAIS affichés : ils sont ajoutés au fichier indiqué.
"""

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from apps.demo import builder
from apps.demo.credentials import (
    CredentialsError,
    append_credentials,
    check_output_path,
    default_path,
)


class Command(BaseCommand):
    help = "Crée une organisation FICTIVE complète et un compte de démonstration par rôle."

    def add_arguments(self, parser):
        parser.add_argument(
            "--output",
            help="Fichier où AJOUTER les identifiants (défaut : demo_credentials.txt, "
            "ignoré par git). Ailleurs dans le projet : refusé.",
        )

    def handle(self, *args, **options):
        # Des comptes aux mots de passe connus n'ont rien à faire en production.
        if not settings.DEBUG:
            raise CommandError("Jeu de démonstration réservé au développement (DEBUG=True).")
        try:
            path = check_output_path(options["output"] or default_path())
            # Une seule transaction : en cas d'échec (y compris à l'écriture du fichier),
            # aucun compte ni aucune donnée ne subsiste.
            with transaction.atomic():
                result = builder.build(today=timezone.localdate())
                append_credentials(path, result.organization.name, result.credentials)
        except (builder.DemoError, CredentialsError, OSError) as error:
            raise CommandError(str(error)) from error

        self.stdout.write(self.style.SUCCESS(f"Organisation créée : {result.organization}"))
        for credential in result.credentials:
            self.stdout.write(f"  {credential.role:<13} {credential.email}")
        self.stdout.write(f"Mots de passe ajoutés au fichier : {path}")
        self.stdout.write("Le RSSI devra activer la double authentification à sa connexion.")
