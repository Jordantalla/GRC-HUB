"""
Paramètres COMMUNS à tous les environnements (dev, test, prod).

Organisation choisie :
    base.py  -> ce qui est identique partout
    dev.py   -> poste de développement (debug activé)
    test.py  -> exécution des tests automatisés
    prod.py  -> production (sécurité maximale)

Chaque fichier spécialisé commence par `from .base import *` puis surcharge
ce qui doit l'être. Les secrets (SECRET_KEY, clé MFA) ne sont PAS définis ici :
chaque environnement les fournit, ce qui évite qu'une valeur de développement
se retrouve par erreur en production.
"""

from pathlib import Path

import environ
from django.utils.csp import CSP

# BASE_DIR = racine du projet (D:\Projet). __file__ est ce fichier :
# config/settings/base.py -> on remonte de 3 niveaux.
BASE_DIR = Path(__file__).resolve().parent.parent.parent

# `env` lit les variables d'environnement ; le fichier .env (s'il existe) est
# chargé pour éviter de devoir définir chaque variable à la main.
env = environ.Env()
if (BASE_DIR / ".env").exists():
    environ.Env.read_env(BASE_DIR / ".env")


# ---------------------------------------------------------------------------
# Applications
# ---------------------------------------------------------------------------
INSTALLED_APPS = [
    # Applications fournies par Django
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    # Bibliothèque d'authentification (connexion, mot de passe oublié, MFA)
    "allauth",
    "allauth.account",
    "allauth.mfa",
    # Nos applications (dossier apps/)
    "apps.accounts",
    "apps.organizations",
    "apps.audit_log",
    "apps.risk_core",
    "apps.ebios",
    "apps.mehari",
    "apps.treatment",
    "apps.compliance",
    "apps.dashboard",
    "apps.audits",
    "apps.exports",
    "apps.reviews",
    "apps.indicators",
    "apps.search",
    "apps.assistant",
    "apps.demo",
]

# Les middlewares s'exécutent, dans cet ordre, autour de CHAQUE requête.
# L'ordre compte : la sécurité d'abord, puis la session, puis l'authentification
# (qui a besoin de la session), etc.
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",  # en-têtes HTTPS/HSTS
    "django.middleware.csp.ContentSecurityPolicyMiddleware",  # en-tête CSP (anti-XSS)
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",  # protection CSRF
    "django.contrib.auth.middleware.AuthenticationMiddleware",  # request.user
    "apps.accounts.middleware.UserLanguageMiddleware",  # langue du compte (étape 17)
    "django.contrib.messages.middleware.MessageMiddleware",  # messages flash
    "django.middleware.clickjacking.XFrameOptionsMiddleware",  # anti-clickjacking
    "allauth.account.middleware.AccountMiddleware",
    "apps.audit_log.context.AuditContextMiddleware",  # IP / navigateur pour le journal d'audit
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        # Nos gabarits partagés (base.html, surcharges d'allauth...)
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "django.template.context_processors.csp",  # rend {{ csp_nonce }} disponible
            ],
        },
    },
]


# ---------------------------------------------------------------------------
# Base de données
# ---------------------------------------------------------------------------
# DATABASE_URL permet de passer de SQLite à Oracle (ou PostgreSQL) sans changer le code,
# par exemple : oracle://utilisateur:motdepasse@/localhost:1521/XEPDB1 (voir .env.example)
DATABASES = {
    "default": env.db("DATABASE_URL", default=f"sqlite:///{BASE_DIR / 'db.sqlite3'}"),
}
# Chaque requête HTTP est exécutée dans une transaction : si une erreur survient
# au milieu, rien n'est enregistré à moitié (intégrité des données).
DATABASES["default"]["ATOMIC_REQUESTS"] = True

# Oracle ne crée pas les contraintes d'unicité CONDITIONNELLES (avertissement
# models.W036). Les trois d'allauth sont remplacées par des index Oracle
# (apps/accounts/migrations/0002) ; tests/test_database_portability.py garantit
# qu'aucune autre ne serait masquée par cette ligne.
if DATABASES["default"]["ENGINE"] == "django.db.backends.oracle":
    SILENCED_SYSTEM_CHECKS = ["models.W036"]

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"


# ---------------------------------------------------------------------------
# Authentification et mots de passe
# ---------------------------------------------------------------------------
# Notre propre modèle d'utilisateur (connexion par e-mail). Doit être défini
# AVANT la première migration : c'est très difficile à changer ensuite.
AUTH_USER_MODEL = "accounts.User"

AUTHENTICATION_BACKENDS = [
    "django.contrib.auth.backends.ModelBackend",
    "allauth.account.auth_backends.AuthenticationBackend",
]

# Le premier algorithme de la liste sert à hacher les nouveaux mots de passe.
# Argon2 est l'algorithme recommandé par l'OWASP.
PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.Argon2PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2PasswordHasher",
]

# Règles de robustesse des mots de passe (exigence ENF-SEC-2).
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
        "OPTIONS": {"min_length": 12},
    },
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LOGIN_URL = "account_login"
LOGIN_REDIRECT_URL = "organizations:list"
LOGOUT_REDIRECT_URL = "account_login"

# --- django-allauth : compte ---
ACCOUNT_LOGIN_METHODS = {"email"}  # connexion par e-mail
ACCOUNT_SIGNUP_FIELDS = ["email*", "password1*", "password2*"]
ACCOUNT_USER_MODEL_USERNAME_FIELD = None  # notre modèle n'a pas de "username"
ACCOUNT_UNIQUE_EMAIL = True
ACCOUNT_EMAIL_VERIFICATION = "mandatory"
# Pas d'inscription libre : dans une plateforme GRC, les comptes sont créés
# par un administrateur puis rattachés à une organisation (moindre privilège).
ACCOUNT_SIGNUP_ENABLED = False
# Ne jamais révéler si une adresse e-mail possède un compte (énumération).
ACCOUNT_PREVENT_ENUMERATION = True
# Limitation des échecs de connexion (exigence EF-01 CA3) :
#   "10/m/ip"  -> 10 échecs par minute maximum depuis une même adresse IP
#   "5/300s/key" -> 5 échecs en 5 minutes maximum pour un même compte
# Au-delà, les tentatives sont refusées temporairement (anti force brute).
# Les autres limites d'allauth (réinitialisation de mot de passe, etc.)
# conservent leurs valeurs par défaut.
ACCOUNT_RATE_LIMITS = {"login_failed": "10/m/ip,5/300s/key"}
ACCOUNT_SESSION_REMEMBER = False  # la session expire à la fermeture du navigateur
ACCOUNT_LOGOUT_ON_PASSWORD_CHANGE = True
ACCOUNT_EMAIL_SUBJECT_PREFIX = "[Plateforme GRC] "

# --- django-allauth : double authentification (MFA) ---
MFA_SUPPORTED_TYPES = ["totp", "recovery_codes"]
MFA_TOTP_ISSUER = "Plateforme GRC"
# Adaptateur maison qui CHIFFRE les secrets TOTP avant de les stocker
# (par défaut, allauth les enregistre en clair). Voir apps/accounts/mfa_adapter.py.
MFA_ADAPTER = "apps.accounts.mfa_adapter.EncryptedMFAAdapter"


# ---------------------------------------------------------------------------
# Sessions et cookies
# ---------------------------------------------------------------------------
SESSION_COOKIE_HTTPONLY = True  # le cookie de session est invisible pour JavaScript
SESSION_COOKIE_SAMESITE = "Lax"  # n'est pas envoyé par les formulaires d'autres sites
SESSION_COOKIE_AGE = 60 * 60 * 8  # 8 heures maximum
CSRF_COOKIE_SAMESITE = "Lax"


# ---------------------------------------------------------------------------
# En-têtes de sécurité
# ---------------------------------------------------------------------------
X_FRAME_OPTIONS = "DENY"  # interdit d'afficher l'application dans une iframe
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
SECURE_CROSS_ORIGIN_OPENER_POLICY = "same-origin"

# Content Security Policy : liste blanche des sources autorisées.
# - Tout ce qui n'est pas listé est interdit.
# - Les scripts ne peuvent venir que de notre serveur ('self') ou porter
#   le "nonce" aléatoire généré à chaque requête : un script injecté par un
#   attaquant (XSS) ne connaît pas ce nonce et ne s'exécute donc pas.
# - img-src accepte "data:" car le QR code de la double authentification
#   est fourni sous forme d'image intégrée.
SECURE_CSP = {
    "default-src": [CSP.SELF],
    "script-src": [CSP.SELF, CSP.NONCE],
    "style-src": [CSP.SELF],
    "img-src": [CSP.SELF, "data:"],
    "font-src": [CSP.SELF],
    "connect-src": [CSP.SELF],
    "object-src": [CSP.NONE],
    "base-uri": [CSP.SELF],
    "form-action": [CSP.SELF],
    "frame-ancestors": [CSP.NONE],
}


# ---------------------------------------------------------------------------
# Internationalisation
# ---------------------------------------------------------------------------
# Français par défaut ; l'anglais est proposé par un sélecteur et mémorisé sur le compte
# (étape 17). Codes génériques « fr » / « en » : les formats de date restent ceux du pays.
LANGUAGE_CODE = "fr"
LANGUAGES = [("fr", "Français"), ("en", "English")]
LANGUAGE_COOKIE_NAME = "grc_langue"  # avant connexion seulement (page de connexion)
LANGUAGE_COOKIE_HTTPONLY = True
LANGUAGE_COOKIE_SAMESITE = "Lax"
TIME_ZONE = "Europe/Paris"
USE_I18N = True
USE_TZ = True  # les dates sont stockées en UTC et affichées dans le fuseau local
LOCALE_PATHS = [BASE_DIR / "locale"]


# ---------------------------------------------------------------------------
# Fichiers statiques (CSS, JavaScript, images de l'interface)
# ---------------------------------------------------------------------------
STATIC_URL = "static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"  # destination de "collectstatic" en production

# Pièces justificatives d'audit (EF-73) : dossier PRIVÉ, jamais servi par le serveur web
# (pas de MEDIA_URL) ; les fichiers ne sortent que par la vue de téléchargement, qui
# vérifie l'autorisation. En production : hors du dossier du code, sauvegardé avec la base.
PRIVATE_MEDIA_ROOT = Path(env("PRIVATE_MEDIA_ROOT", default=str(BASE_DIR / "private_media")))


# ---------------------------------------------------------------------------
# Journalisation
# ---------------------------------------------------------------------------
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "simple": {"format": "{asctime} {levelname} {name} : {message}", "style": "{"},
    },
    "handlers": {
        "console": {"class": "logging.StreamHandler", "formatter": "simple"},
    },
    "root": {"handlers": ["console"], "level": "INFO"},
}
