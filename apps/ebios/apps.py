from django.apps import AppConfig


class EbiosConfig(AppConfig):
    name = "apps.ebios"
    label = "ebios"
    verbose_name = "EBIOS Risk Manager"

    def ready(self):
        # Le noyau des risques copiera le contenu EBIOS RM lors de chaque
        # nouvelle version d'étude (voir risk_core.services.register_version_copier).
        from apps.risk_core.services import register_version_copier

        from .services import copy_ebios_content

        register_version_copier(copy_ebios_content)
