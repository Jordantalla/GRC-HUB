from django.apps import AppConfig


class AccountsConfig(AppConfig):
    """Déclaration de l'application « comptes » auprès de Django."""

    name = "apps.accounts"  # chemin Python du module
    label = "accounts"  # nom court utilisé dans AUTH_USER_MODEL = "accounts.User"
    verbose_name = "Comptes utilisateurs"
