"""
Commande : python manage.py verify_audit_log [--min-sequence N]

Vérifie l'intégrité de tout le journal d'audit (chaînage HMAC).
Code de sortie 0 si intact, 1 sinon : la commande peut donc être planifiée
(tâche quotidienne) et déclencher une alerte en cas d'échec.

Ancrage externe (contre la suppression des derniers événements) :
la commande affiche le dernier maillon. Notez-le en dehors de la plateforme
(ticket, e-mail, coffre-fort...). Lors de la vérification suivante, passez
--min-sequence avec ce numéro : si le journal a raccourci, la commande échoue.
"""

from django.core.management.base import BaseCommand, CommandError

from apps.audit_log.services import verify_chain


class Command(BaseCommand):
    help = "Vérifie l'intégrité du journal d'audit (chaînage HMAC)."

    def add_arguments(self, parser):
        parser.add_argument(
            "--min-sequence",
            type=int,
            default=0,
            help="Numéro du dernier maillon relevé lors d'une vérification précédente.",
        )

    def handle(self, *args, min_sequence, **options):
        result = verify_chain()
        if not result.ok:
            raise CommandError(
                f"INTÉGRITÉ COMPROMISE après {result.checked} événement(s) valide(s) : "
                f"{result.error}"
            )
        if result.last_sequence < min_sequence:
            raise CommandError(
                f"INTÉGRITÉ COMPROMISE : le journal s'arrête au n°{result.last_sequence} alors "
                f"qu'il contenait au moins {min_sequence} événement(s). Des événements récents "
                "ont été supprimés."
            )
        self.stdout.write(
            self.style.SUCCESS(f"Journal intègre : {result.checked} événement(s) vérifié(s).")
        )
        self.stdout.write(
            f"Dernier maillon à conserver hors de la plateforme : n°{result.last_sequence} — "
            f"empreinte {result.last_hash}"
        )
