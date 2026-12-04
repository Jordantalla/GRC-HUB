from django.apps import AppConfig


class MehariConfig(AppConfig):
    name = "apps.mehari"
    label = "mehari"
    verbose_name = "MEHARI"

    def ready(self):
        # Le noyau des risques copiera les scénarios MEHARI lors de chaque nouvelle
        # version d'étude (voir risk_core.services.register_version_copier).
        from apps.risk_core.services import register_version_copier

        from .services import copy_mehari_content

        register_version_copier(copy_mehari_content)
