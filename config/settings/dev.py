"""
Paramètres du poste de DÉVELOPPEMENT.

Le mode debug affiche des pages d'erreur détaillées : très pratique pour
développer, mais DANGEREUX en production (il expose le code et la configuration).
"""

from .base import *  # noqa: F403  (on importe volontairement tous les paramètres communs)
from .base import env

DEBUG = True

# env("NOM") lève une erreur claire si la variable est absente du fichier .env :
# on préfère un échec immédiat et explicite à une configuration silencieusement fausse.
SECRET_KEY = env("SECRET_KEY")
MFA_ENCRYPTION_KEY = env("MFA_ENCRYPTION_KEY")
AUDIT_LOG_HMAC_KEY = env("AUDIT_LOG_HMAC_KEY")

ALLOWED_HOSTS = ["localhost", "127.0.0.1", "[::1]"]

# En développement, les e-mails (ex. réinitialisation du mot de passe)
# sont affichés dans le terminal au lieu d'être réellement envoyés.
MAILERS = {"default": {"BACKEND": "django.core.mail.backends.console.EmailBackend"}}
