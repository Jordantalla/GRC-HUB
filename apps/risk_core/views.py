"""
Pages des études de risques.

Chaque vue : contrôle d'accès (OrganizationAccessMixin + permission déclarée)
-> étude cherchée DANS l'organisation courante (sélecteur) -> formulaire ->
service -> réponse. Aucune règle métier ici.
"""

from django.contrib import messages
from django.http import Http404, HttpResponseRedirect
from django.urls import reverse
from django.views import View
from django.views.generic import FormView, TemplateView

from apps.organizations.access import OrganizationAccessMixin
from apps.organizations.permissions import Perm

from . import selectors, services
from .forms import ScalesForm, StudyForm
from .models import StudyStatus
from .scales import RiskLevel

# Ateliers EBIOS RM, affichés comme un parcours guidé (EF-20 à EF-24).
# Le dernier élément est le nom de la page de l'atelier (None : pas encore disponible).
# C'est un simple NOM de route (texte) : le noyau n'importe pas le code d'EBIOS RM.
WORKSHOPS = [
    (
        1,
        "Cadrage et socle de sécurité",
        "Missions, valeurs métier, biens supports, événements redoutés.",
        "ebios:workshop1",
    ),
    (2, "Sources de risque", "Qui pourrait attaquer, et dans quel but ?", "ebios:workshop2"),
    (
        3,
        "Scénarios stratégiques",
        "Écosystème, parties prenantes et chemins d'attaque.",
        "ebios:workshop3",
    ),
    (4, "Scénarios opérationnels", "Modes opératoires techniques et vraisemblance.", None),
    (5, "Traitement du risque", "Synthèse des risques et stratégie de traitement.", None),
]


def study_url(study, name: str = "detail") -> str:
    return reverse(
        f"risk_core:{name}", kwargs={"org_id": study.organization_id, "study_id": study.id}
    )


class StudyMixin(OrganizationAccessMixin):
    """Récupère l'étude ciblée EN LA CHERCHANT DANS L'ORGANISATION COURANTE (anti-IDOR)."""

    def get_study(self):
        if not hasattr(self, "_study"):
            study = selectors.get_study(self.organization, self.kwargs["study_id"])
            if study is None:
                raise Http404("Étude introuvable.")
            self._study = study
        return self._study

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["study"] = self.get_study()
        return context


class EditableStudyMixin(StudyMixin):
    """Pages de modification : une étude figée renvoie vers sa fiche, avec explication."""

    required_permission = Perm.STUDY_EDIT

    def get(self, request, *args, **kwargs):
        study = self.get_study()
        if not study.is_editable:
            messages.info(
                request,
                "Cette étude n'est plus modifiable (validée ou archivée). "
                "Pour la faire évoluer, créez une nouvelle version.",
            )
            return HttpResponseRedirect(study_url(study))
        return super().get(request, *args, **kwargs)


# --------------------------------------------------------------------------- #
# Liste, création, consultation                                               #
# --------------------------------------------------------------------------- #


class StudyListView(OrganizationAccessMixin, TemplateView):
    required_permission = Perm.STUDY_VIEW
    template_name = "risk_core/study_list.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        archived = self.request.GET.get("archivees") == "1"
        context["show_archived"] = archived
        context["studies"] = selectors.studies_of(self.organization, archived=archived)
        return context


class StudyCreateView(OrganizationAccessMixin, FormView):
    required_permission = Perm.STUDY_EDIT
    template_name = "risk_core/study_form.html"
    form_class = StudyForm

    def form_valid(self, form):
        try:
            study = services.create_study(actor=self.membership, **form.cleaned_data)
        except services.StudyError as error:
            form.add_error(None, str(error))
            return self.form_invalid(form)
        messages.success(
            self.request,
            f"L'étude « {study.name} » a été créée. Vérifiez ses échelles de cotation, "
            "puis démarrez-la.",
        )
        return HttpResponseRedirect(study_url(study))


class StudyDetailView(StudyMixin, TemplateView):
    required_permission = Perm.STUDY_VIEW
    template_name = "risk_core/study_detail.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        study = context["study"]
        context["workshops"] = WORKSHOPS
        context["matrix_rows"] = study.scales.matrix_rows()
        context["likelihood_numbers"] = range(1, 5)
        context["risk_levels"] = RiskLevel
        context["StudyStatus"] = StudyStatus
        context["next_version"] = getattr(study, "next_version", None)
        return context


# --------------------------------------------------------------------------- #
# Modification                                                                #
# --------------------------------------------------------------------------- #


class StudyUpdateView(EditableStudyMixin, FormView):
    template_name = "risk_core/study_form.html"
    form_class = StudyForm

    def get_initial(self):
        study = self.get_study()
        return {"name": study.name, "scope": study.scope}

    def form_valid(self, form):
        try:
            services.update_study(
                actor=self.membership, study=self.get_study(), **form.cleaned_data
            )
        except services.StudyError as error:
            form.add_error(None, str(error))
            return self.form_invalid(form)
        messages.success(self.request, "L'étude a été mise à jour.")
        return HttpResponseRedirect(study_url(self.get_study()))


class StudyScalesView(EditableStudyMixin, FormView):
    template_name = "risk_core/study_scales.html"
    form_class = ScalesForm

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["scale_set"] = self.get_study().scales
        return kwargs

    def form_valid(self, form):
        data = form.cleaned_data
        try:
            services.update_scales(
                actor=self.membership,
                study=self.get_study(),
                gravity_levels=data["gravity_levels"],
                likelihood_levels=data["likelihood_levels"],
                matrix=data["matrix"],
                acceptance_threshold=data["acceptance_threshold"],
            )
        except services.StudyError as error:
            form.add_error(None, str(error))
            return self.form_invalid(form)
        messages.success(self.request, "Les échelles de cotation ont été enregistrées.")
        return HttpResponseRedirect(study_url(self.get_study()))


# --------------------------------------------------------------------------- #
# Actions du cycle de vie (POST uniquement)                                   #
# --------------------------------------------------------------------------- #


class _StudyActionView(StudyMixin, View):
    """
    Action déclenchée par un bouton (formulaire POST). Une requête GET est refusée
    (405) : une simple visite de lien ne doit jamais modifier de données.
    """

    http_method_names = ["post"]
    required_permission = Perm.STUDY_EDIT
    service = None  # fonction du module services, définie par chaque sous-classe
    success_message = ""

    def post(self, request, *args, **kwargs):
        study = self.get_study()
        try:
            result = type(self).service(actor=self.membership, study=study)
        except services.StudyError as error:
            messages.error(request, str(error))
            return HttpResponseRedirect(study_url(study))
        messages.success(request, self.success_message)
        return HttpResponseRedirect(study_url(result))


class StudyStartView(_StudyActionView):
    service = staticmethod(services.start_study)
    success_message = "L'étude est démarrée."


class StudyNewVersionView(_StudyActionView):
    service = staticmethod(services.create_new_version)
    success_message = "Nouvelle version créée. Vous travaillez maintenant sur cette version."


class StudyArchiveView(_StudyActionView):
    service = staticmethod(services.archive_study)
    success_message = (
        "L'étude a été archivée. Vous pouvez la restaurer depuis la liste des études archivées."
    )


class StudyRestoreView(_StudyActionView):
    service = staticmethod(services.restore_study)
    success_message = "L'étude a été restaurée."


class StudyValidateView(StudyMixin, TemplateView):
    """
    Validation : action lourde de conséquences (l'étude devient figée).
    GET affiche une page de confirmation ; seul le POST valide.
    """

    required_permission = Perm.STUDY_VALIDATE
    template_name = "risk_core/study_validate.html"

    def post(self, request, *args, **kwargs):
        study = self.get_study()
        try:
            services.validate_study(actor=self.membership, study=study)
        except services.StudyError as error:
            messages.error(request, str(error))
        else:
            messages.success(request, "L'étude est validée. Elle est désormais figée.")
        return HttpResponseRedirect(study_url(study))
