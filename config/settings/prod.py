"""
Paramètres de PRODUCTION.

Principe de « défaillance sûre » (fail securely) : si un paramètre de sécurité
obligatoire manque, l'application REFUSE de démarrer au lieu de tourner avec
une configuration faible.
"""

from .base import *  # noqa: F403
from .base import env

DEBUG = False

SECRET_KEY = env("SECRET_KEY")
MFA_ENCRYPTION_KEY = env("MFA_ENCRYPTION_KEY")
AUDIT_LOG_HMAC_KEY = env("AUDIT_LOG_HMAC_KEY")
ALLOWED_HOSTS = env.list("ALLOWED_HOSTS")  # obligatoire : aucune valeur par défaut

# --- HTTPS obligatoire ---
SECURE_SSL_REDIRECT = True  # redirige toute requête HTTP vers HTTPS
SESSION_COOKIE_SECURE = True  # cookies transmis uniquement en HTTPS
CSRF_COOKIE_SECURE = True
LANGUAGE_COOKIE_SECURE = True  # cookie de langue (avant connexion), étape 17
# HSTS : le navigateur retient qu'il ne doit utiliser QUE le HTTPS pour ce site.
SECURE_HSTS_SECONDS = 60 * 60 * 24 * 365  # 1 an
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_HSTS_PRELOAD = True

# Envoi réel des e-mails (format MAILERS de Django 6.1) : serveur SMTP
# et identifiants à configurer lors du déploiement (V3).
MAILERS = {
    "default": {
        "BACKEND": env("EMAIL_BACKEND", default="django.core.mail.backends.smtp.EmailBackend"),
    }
}

# La limitation des tentatives de connexion d'allauth s'appuie sur le cache.
# En production avec plusieurs processus, un cache partagé (ex. Redis) sera
# nécessaire : voir DEPLOYMENT.md (V3).
