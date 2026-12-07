"""
Page « Contrôle de l'étude » (EF-101 CA2) : tous les constats d'une étude, du plus
grave au moins grave, avec leur section et leur lien de correction.

Lecture seule, ouverte à tout membre qui voit l'étude (STUDY_VIEW) ; étude cherchée
dans l'organisation de l'URL (anti-IDOR). Assistant désactivé, la page explique comment
l'activer au lieu de calculer quoi que ce soit (EF-100 CA3).
"""

from django.views.generic import TemplateView

from apps.organizations.permissions import Perm
from apps.risk_core.views import StudyMixin

from .checks import study_report


class StudyChecksView(StudyMixin, TemplateView):
    required_permission = Perm.STUDY_VIEW
    template_name = "assistant/study.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        if self.request.user.assistant_checks:
            context["report"] = study_report(context["study"], context["can"])
        return context
