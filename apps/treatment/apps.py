from django.apps import AppConfig


class TreatmentConfig(AppConfig):
    name = "apps.treatment"
    label = "treatment"
    verbose_name = "Plan de traitement"

    def ready(self):
        # Lors d'une nouvelle version d'étude, les mesures couvrant un risque couvrent
        # aussi sa copie (voir risk_core.services.register_version_copier).
        from apps.risk_core.services import register_version_copier

        from .services import copy_measure_links

        register_version_copier(copy_measure_links)
