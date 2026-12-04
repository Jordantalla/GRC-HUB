"""
Paramètres des TESTS AUTOMATISÉS exécutés sur ORACLE (au lieu de SQLite en mémoire).

Utilisation (Oracle XE local, compte de test configuré dans .env) :
    pytest --ds=config.settings.test_oracle

Le lanceur de tests se connecte avec le compte TEST_DATABASE_URL, crée un
utilisateur et un espace de stockage temporaires, y applique toutes les
migrations, exécute les tests, puis supprime le tout. Les tables de
l'application (compte GRC_APP) ne sont jamais touchées.
"""

from .base import env
from .test import *  # noqa: F403

DATABASES = {
    # Sans valeur, django-environ lève une erreur claire : on ne bascule jamais
    # silencieusement sur une autre base.
    "default": env.db("TEST_DATABASE_URL"),
}
DATABASES["default"]["ATOMIC_REQUESTS"] = True
DATABASES["default"]["TEST"] = {
    # Taille de départ réduite : Oracle XE est limité à 12 Go de données.
    "DATAFILE_SIZE": "20M",
    "DATAFILE_TMP_SIZE": "20M",
}
