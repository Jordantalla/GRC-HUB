"""
Pages des études de risques.

Chaque vue : contrôle d'accès (OrganizationAccessMixin + permission déclarée)
-> étude cherchée DANS l'organisation courante (sélecteur) -> formulaire ->
service -> réponse. Aucune règle métier ici.
"""

from django.contrib import messages
from django.http import Http404, HttpResponseRedirect
from django.urls import reverse
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy
from django.views import View
from django.views.generic import FormView, TemplateView

from apps.organizations.access import OrganizationAccessMixin
from apps.organizations.permissions import Perm

from . import scales, selectors, services
from .forms import RegisterFilterForm, RiskForm, ScalesForm, StudyCreateForm, StudyForm
from .models import Risk, StudyMethod, StudyStatus
from .scales import RiskLevel

# Ateliers EBIOS RM, affichés comme un parcours guidé (EF-20 à EF-24).
# Le dernier élément est le nom de la page de l'atelier (None : pas encore disponible).
# C'est un simple NOM de route (texte) : le noyau n'importe pas le code d'EBIOS RM.
WORKSHOPS = [
    (
        1,
        gettext_lazy("Cadrage et socle de sécurité"),
        gettext_lazy("Missions, valeurs métier, biens supports, événements redoutés."),
        "ebios:workshop1",
    ),
    (
        2,
        gettext_lazy("Sources de risque"),
        gettext_lazy("Qui pourrait attaquer, et dans quel but ?"),
        "ebios:workshop2",
    ),
    (
        3,
        gettext_lazy("Scénarios stratégiques"),
        gettext_lazy("Écosystème, parties prenantes et chemins d'attaque."),
        "ebios:workshop3",
    ),
    (
        4,
        gettext_lazy("Scénarios opérationnels"),
        gettext_lazy("Modes opératoires techniques et vraisemblance."),
        "ebios:workshop4",
    ),
    (
        5,
        gettext_lazy("Traitement du risque"),
        gettext_lazy("Synthèse des risques et stratégie de traitement."),
        "ebios:workshop5",
    ),
]


# Parcours MEHARI (même principe : de simples NOMS de route, aucun import).
MEHARI_STEPS = [
    (
        1,
        gettext_lazy("Scénarios de risque"),
        gettext_lazy(
            "Exposition naturelle, impact intrinsèque, mesures en place : potentialité et impact."
        ),
        "mehari:scenarios",
    ),
]

METHOD_STEPS = {StudyMethod.EBIOS_RM: WORKSHOPS, StudyMethod.MEHARI: MEHARI_STEPS}


def study_url(study, name: str = "detail") -> str:
    return reverse(
        f"risk_core:{name}", kwargs={"org_id": study.organization_id, "study_id": study.id}
    )


class StudyMixin(OrganizationAccessMixin):
    """
    Récupère l'étude ciblée EN LA CHERCHANT DANS L'ORGANISATION COURANTE (anti-IDOR).

    study_method : les pages d'une méthode (ateliers EBIOS RM, scénarios MEHARI) le
    renseignent ; une étude conduite selon une autre méthode donne alors une 404.
    """

    study_method = None

    def get_study(self):
        if not hasattr(self, "_study"):
            study = selectors.get_study(self.organization, self.kwargs["study_id"])
            if study is None or (self.study_method and study.method != self.study_method):
                raise Http404(_("Étude introuvable."))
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
                _(
                    "Cette étude n'est plus modifiable (validée ou archivée). "
                    "Pour la faire évoluer, créez une nouvelle version."
                ),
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
    form_class = StudyCreateForm

    def form_valid(self, form):
        try:
            study = services.create_study(actor=self.membership, **form.cleaned_data)
        except services.StudyError as error:
            form.add_error(None, str(error))
            return self.form_invalid(form)
        messages.success(
            self.request,
            _(
                "L'étude « %(name)s » a été créée. Vérifiez ses échelles de cotation, "
                "puis démarrez-la."
            )
            % {"name": study.name},
        )
        return HttpResponseRedirect(study_url(study))


class StudyDetailView(StudyMixin, TemplateView):
    required_permission = Perm.STUDY_VIEW
    template_name = "risk_core/study_detail.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        study = context["study"]
        context["workshops"] = METHOD_STEPS[study.method]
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
        messages.success(self.request, _("L'étude a été mise à jour."))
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
        messages.success(self.request, _("Les échelles de cotation ont été enregistrées."))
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
    success_message = gettext_lazy("L'étude est démarrée.")


class StudyNewVersionView(_StudyActionView):
    service = staticmethod(services.create_new_version)
    success_message = gettext_lazy(
        "Nouvelle version créée. Vous travaillez maintenant sur cette version."
    )


class StudyArchiveView(_StudyActionView):
    service = staticmethod(services.archive_study)
    success_message = gettext_lazy(
        "L'étude a été archivée. Vous pouvez la restaurer depuis la liste des études archivées."
    )


class StudyRestoreView(_StudyActionView):
    service = staticmethod(services.restore_study)
    success_message = gettext_lazy("L'étude a été restaurée.")


class StudyValidateView(StudyMixin, TemplateView):
    """
    Validation : action lourde de conséquences (l'étude devient figée).
    GET affiche une page de confirmation ; seul le POST valide.
    """

    required_permission = Perm.STUDY_VALIDATE
    template_name = "risk_core/study_validate.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        # Rappel de l'assistant (EF-101 CA6) : nombre de points « à corriger », pour qui
        # a activé les contrôles. La validation reste possible (RM-16).
        if self.request.user.assistant_checks:
            from apps.assistant.checks import study_report  # évite un import circulaire

            context["assistant_report"] = study_report(context["study"], context["can"])
        return context

    def post(self, request, *args, **kwargs):
        study = self.get_study()
        try:
            services.validate_study(actor=self.membership, study=study)
        except services.StudyError as error:
            messages.error(request, str(error))
        else:
            messages.success(request, _("L'étude est validée. Elle est désormais figée."))
        return HttpResponseRedirect(study_url(study))


# --------------------------------------------------------------------------- #
# Registre des risques (EF-12)                                                #
# --------------------------------------------------------------------------- #


def register_url(study) -> str:
    return study_url(study, "register")


class RegisterView(StudyMixin, TemplateView):
    """Registre d'une étude : consultation par tous les membres, filtres et tri (GET)."""

    required_permission = Perm.STUDY_VIEW
    template_name = "risk_core/register.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        study = context["study"]
        owners = sorted(
            {o for o in Risk.objects.filter(study=study).values_list("owner", flat=True) if o}
        )
        form = RegisterFilterForm(self.request.GET or None, owners=owners)
        filters = form.cleaned_data if form.is_valid() else {}
        risks = list(
            selectors.risks_of(
                study,
                level=filters.get("level", ""),
                strategy=filters.get("strategy", ""),
                owner=filters.get("owner", ""),
                sort=filters.get("sort") or "number",
            )
        )
        scale_set = study.scales
        for risk in risks:
            risk.acceptable = bool(risk.level) and scales.is_acceptable(
                risk.level, scale_set.acceptance_threshold
            )
        context.update(
            filter_form=form,
            risks=risks,
            total=Risk.objects.filter(study=study).count(),
            filtered=bool(self.request.GET),
            threshold=RiskLevel(scale_set.acceptance_threshold),
        )
        return context


class RiskUpdateView(EditableStudyMixin, FormView):
    template_name = "risk_core/risk_form.html"
    form_class = RiskForm

    def get_risk(self):
        if not hasattr(self, "_risk"):
            risk = selectors.get_risk(self.get_study(), self.kwargs["risk_id"])
            if risk is None:
                raise Http404(_("Risque introuvable."))
            self._risk = risk
        return self._risk

    def success_url(self) -> str:
        return f"{register_url(self.get_study())}#{self.get_risk().reference}"

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        risk = self.get_risk()
        kwargs["scale_set"] = self.get_study().scales
        kwargs["computed_likelihood"] = risk.computed_likelihood
        kwargs["initial"] = {f: getattr(risk, f) for f in services.RISK_EDITABLE_FIELDS}
        return kwargs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["risk"] = self.get_risk()
        context["cancel_url"] = self.success_url()
        return context

    def form_valid(self, form):
        data = {f: form.cleaned_data[f] for f in services.RISK_EDITABLE_FIELDS}
        try:
            services.update_risk(
                actor=self.membership, study=self.get_study(), risk=self.get_risk(), data=data
            )
        except services.StudyError as error:
            form.add_error(None, str(error))
            return self.form_invalid(form)
        messages.success(
            self.request,
            _("Le risque %(ref)s a été enregistré.") % {"ref": self.get_risk().reference},
        )
        return HttpResponseRedirect(self.success_url())
