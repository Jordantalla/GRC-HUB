"""
Paramètres utilisés par les TESTS AUTOMATISÉS (pytest).

Les valeurs ci-dessous sont factices et publiques : elles ne servent qu'aux tests
et ne doivent jamais être réutilisées ailleurs.
"""

from .base import *  # noqa: F403

DEBUG = False

SECRET_KEY = "cle-de-test-uniquement-non-secrete"  # noqa: S105  # nosec B105 (valeur de test publique)
# Clé Fernet factice (32 octets encodés en base64), réservée aux tests.
MFA_ENCRYPTION_KEY = "dGVzdC10ZXN0LXRlc3QtdGVzdC10ZXN0LXRlc3QtMTI="  # noqa: S105  # nosec B105
AUDIT_LOG_HMAC_KEY = "cle-hmac-de-test-uniquement"  # noqa: S105  # nosec B105

ALLOWED_HOSTS = ["testserver", "localhost"]

# Base de données SQLite en mémoire : rapide et recréée à chaque exécution.
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": ":memory:",
        "ATOMIC_REQUESTS": True,
    }
}

# Argon2 est volontairement lent (c'est ce qui le rend robuste).
# Pour les tests uniquement, on utilise un hachage rapide.
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]

# Les e-mails envoyés pendant les tests sont conservés en mémoire (mail.outbox).
MAILERS = {"default": {"BACKEND": "django.core.mail.backends.locmem.EmailBackend"}}
