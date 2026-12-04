"""
Relevé mensuel des indicateurs pour toutes les organisations (EF-91 CA3).

À planifier une fois par mois (Planificateur de tâches Windows, cron) :
    python manage.py capture_indicators
Sans effet pour une organisation dont le relevé du mois existe déjà.
"""

from django.core.management.base import BaseCommand
from django.utils import timezone

from apps.indicators.services import capture_all


class Command(BaseCommand):
    help = "Enregistre le relevé d'indicateurs du mois pour chaque organisation."

    def handle(self, *args, **options):
        created, skipped = capture_all(timezone.localdate())
        self.stdout.write(
            self.style.SUCCESS(f"{created} relevé(s) créé(s), {skipped} déjà présent(s).")
        )
