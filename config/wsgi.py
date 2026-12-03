"""
Point d'entrée WSGI, utilisé par un serveur d'application en production
(ex. gunicorn, waitress). Utilise les paramètres de PRODUCTION par défaut.
"""

import os

from django.core.wsgi import get_wsgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.prod")

application = get_wsgi_application()
