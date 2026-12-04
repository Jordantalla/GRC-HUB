"""
python manage.py load_referentials

(Re)charge les référentiels de referentials/*.json, puis ajoute aux évaluations
existantes les lignes des exigences nouvellement apparues (statut « non évaluée »),
et enfin resynchronise les correspondances (referentials/correspondances/*.json).
"""

from django.core.management.base import BaseCommand, CommandError

from apps.compliance.loader import ReferentialError, load_all, load_all_mappings
from apps.compliance.services import add_missing_items


class Command(BaseCommand):
    help = "Charge ou met à jour les référentiels de conformité (dossier referentials/)."

    def handle(self, *args, **options):
        try:
            frameworks = load_all()
        except ReferentialError as error:
            raise CommandError(str(error)) from error
        for framework in frameworks:
            added = add_missing_items(framework)
            self.stdout.write(
                f"{framework} : {framework.requirements.filter(assessable=True).count()} "
                f"exigences ; {added} ligne(s) ajoutée(s) aux évaluations existantes."
            )
        try:
            links = load_all_mappings()
        except ReferentialError as error:
            raise CommandError(str(error)) from error
        self.stdout.write(f"Correspondances entre référentiels : {links} lien(s).")
