from django.apps import AppConfig


class AssistantConfig(AppConfig):
    name = "apps.assistant"
    label = "assistant"
    verbose_name = "Assistant méthodologique"

    def ready(self):
        # Le profil de contexte suit l'étude dans sa nouvelle version (EF-102 CA1).
        from apps.risk_core.services import register_version_copier

        from .services import copy_context

        register_version_copier(copy_context)
