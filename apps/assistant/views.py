"""
Page « Contrôle de l'étude » (EF-101 CA2) : tous les constats d'une étude, du plus
grave au moins grave, avec leur section et leur lien de correction.

Lecture seule, ouverte à tout membre qui voit l'étude (STUDY_VIEW) ; étude cherchée
dans l'organisation de l'URL (anti-IDOR). Assistant désactivé, la page explique comment
l'activer au lieu de calculer quoi que ce soit (EF-100 CA3).
"""

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.http import HttpResponseRedirect
from django.urls import reverse
from django.utils.translation import gettext as _
from django.views.generic import FormView, TemplateView

from apps.organizations.permissions import Perm, role_has_permission
from apps.risk_core.services import StudyError
from apps.risk_core.views import StudyMixin

from . import catalogue, services
from .checks import study_report
from .forms import StudyContextForm


class StudyChecksView(StudyMixin, TemplateView):
    required_permission = Perm.STUDY_VIEW
    template_name = "assistant/study.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        if self.request.user.assistant_checks:
            context["report"] = study_report(context["study"], context["can"])
        return context


class StudyContextView(StudyMixin, FormView):
    """
    Page « Contexte de l'étude » (EF-102 CA1) : secteur, types de système, données
    traitées, exposition à Internet. Tout membre qui voit l'étude la consulte ; seuls
    ceux qui peuvent modifier l'étude, tant qu'elle est modifiable, enregistrent.
    Le statut NIS2 est lu sur l'organisation, jamais saisi ici.
    """

    required_permission = Perm.STUDY_VIEW
    template_name = "assistant/context.html"
    form_class = StudyContextForm

    def can_edit(self) -> bool:
        return (
            role_has_permission(self.membership.role, Perm.STUDY_EDIT)
            and self.get_study().is_editable
        )

    def get_profile(self):
        if not hasattr(self, "_profile"):
            self._profile = services.get_context(self.get_study())
        return self._profile

    def get_initial(self):
        profile = self.get_profile()
        if profile is None:
            return {}
        return {field: getattr(profile, field) for field in services.FIELDS}

    def post(self, request, *args, **kwargs):
        # Contrôle côté serveur : masquer le formulaire n'est qu'un confort d'affichage.
        if not role_has_permission(self.membership.role, Perm.STUDY_EDIT):
            raise PermissionDenied
        return super().post(request, *args, **kwargs)

    def form_valid(self, form):
        study = self.get_study()
        try:
            services.update_context(actor=self.membership, study=study, data=form.cleaned_data)
        except StudyError as error:
            form.add_error(None, str(error))
            return self.form_invalid(form)
        messages.success(self.request, _("Le contexte de l'étude a été enregistré."))
        return HttpResponseRedirect(
            reverse(
                "assistant:context",
                kwargs={"org_id": self.organization.id, "study_id": study.id},
            )
        )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        profile = self.get_profile()
        context["profile"] = profile
        context["editable"] = self.can_edit()
        if self.request.user.assistant_suggestions:
            engine_profile = catalogue.from_context(profile, self.organization)
            context["preview"] = [
                (label, len(catalogue.suggest(engine_profile, target)))
                for target, label in catalogue.TARGETS.items()
            ]
        return context
