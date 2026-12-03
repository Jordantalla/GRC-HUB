from django.apps import AppConfig


class AuditLogConfig(AppConfig):
    name = "apps.audit_log"
    label = "audit_log"
    verbose_name = "Journal d'audit"

    def ready(self):
        # ready() est appelé une fois au démarrage de Django. On y importe le
        # module qui « écoute » les signaux (connexion, MFA...) pour qu'il soit
        # enregistré. L'import suffit : les décorateurs @receiver font le reste.
        from . import receivers  # noqa: F401
