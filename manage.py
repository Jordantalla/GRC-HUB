#!/usr/bin/env python
"""
Point d'entrée des commandes Django : `python manage.py <commande>`.

Exemples : runserver (lancer le serveur), migrate (créer/mettre à jour la base),
createsuperuser, test...

Par défaut, les paramètres de DÉVELOPPEMENT sont utilisés. En production, on
définit explicitement la variable DJANGO_SETTINGS_MODULE=config.settings.prod.
"""

import os
import sys


def main() -> None:
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")
    from django.core.management import execute_from_command_line

    execute_from_command_line(sys.argv)


if __name__ == "__main__":
    main()
