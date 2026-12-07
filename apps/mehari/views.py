"""
Pages des scénarios MEHARI : liste (tous les membres), ajout, modification et
suppression (analystes). Aucune règle métier ici : tout passe par services.py.
"""

from django.contrib import messages
from django.http import Http404, HttpResponseRedirect
from django.urls import reverse
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy
from django.views.generic import FormView, TemplateView

from apps.assistant.checks import mehari_findings, present
from apps.organizations.permissions import Perm
from apps.risk_core.models import StudyMethod
from apps.risk_core.services import StudyError
from apps.risk_core.views import EditableStudyMixin, StudyMixin

from . import rules, services
from .forms import ScenarioForm
from .models import Scenario

HELP = gettext_lazy(
    "MEHARI cote chaque scénario deux fois. D'abord SANS mesure : son exposition "
    "naturelle et son impact intrinsèque. Puis AVEC les mesures en place : dissuasion et "
    "prévention réduisent la potentialité, confinement, palliation et récupération "
    "réduisent l'impact. Potentialité et impact placent le scénario dans la matrice de "
    "l'étude, et le registre des risques est mis à jour à chaque enregistrement."
)


def scenarios_url(study) -> str:
    return reverse(
        "mehari:scenarios", kwargs={"org_id": study.organization_id, "study_id": study.id}
    )


class MehariStudyMixin(StudyMixin):
    """Pages de MEHARI : une étude EBIOS RM donne une 404."""

    study_method = StudyMethod.MEHARI

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["help_text"] = HELP
        return context


class ScenarioListView(MehariStudyMixin, TemplateView):
    required_permission = Perm.STUDY_VIEW
    template_name = "mehari/scenarios.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        study = context["study"]
        scale_set = study.scales
        scenarios = list(Scenario.objects.filter(study=study).select_related("risk"))
        for scenario in scenarios:
            scenario.level = scale_set.risk_level(scenario.impact, scenario.potentiality)
            scenario.reductions = {
                "potentiality": scenario.natural_exposure - scenario.potentiality,
                "impact": scenario.intrinsic_impact - scenario.impact,
            }
        context["scenarios"] = scenarios
        context["efficacy_labels"] = rules.EFFICACY_LABELS
        # Assistant (EF-101 CA4) : seulement si la personne l'a activé, sur les scénarios
        # déjà chargés (aucune requête de plus).
        if self.request.user.assistant_checks:
            findings = mehari_findings({"scenarios": scenarios})
            context["assistant_entries"] = present(findings, study, context["can"])
        return context


class _ScenarioMixin(MehariStudyMixin, EditableStudyMixin):
    def get_scenario(self):
        if not hasattr(self, "_scenario"):
            scenario = services.get_scenario(self.get_study(), self.kwargs["scenario_id"])
            if scenario is None:
                raise Http404(_("Scénario introuvable."))
            self._scenario = scenario
        return self._scenario

    def success_url(self) -> str:
        return scenarios_url(self.get_study())

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["cancel_url"] = self.success_url()
        return context


class _ScenarioFormView(_ScenarioMixin, FormView):
    template_name = "mehari/scenario_form.html"
    form_class = ScenarioForm

    def form_valid(self, form):
        data = {field: form.cleaned_data[field] for field in services.SCENARIO_FIELDS}
        try:
            scenario = self.save(data)
        except StudyError as error:
            form.add_error(None, str(error))
            return self.form_invalid(form)
        messages.success(
            self.request,
            self.success_message
            % {
                "name": scenario.name,
                "p": scenario.potentiality,
                "i": scenario.impact,
                "ref": scenario.risk.reference,
            },
        )
        return HttpResponseRedirect(self.success_url())


class ScenarioCreateView(_ScenarioFormView):
    success_message = gettext_lazy(
        "Scénario « %(name)s » ajouté : potentialité P%(p)s, impact I%(i)s. "
        "Le registre (%(ref)s) est à jour."
    )

    def save(self, data):
        return services.create_scenario(actor=self.membership, study=self.get_study(), data=data)


class ScenarioUpdateView(_ScenarioFormView):
    success_message = gettext_lazy(
        "Scénario « %(name)s » enregistré : potentialité P%(p)s, impact I%(i)s. "
        "Le registre (%(ref)s) est à jour."
    )

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["instance"] = self.get_scenario()
        return kwargs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["scenario"] = self.get_scenario()
        return context

    def save(self, data):
        return services.update_scenario(
            actor=self.membership, study=self.get_study(), scenario=self.get_scenario(), data=data
        )


class ScenarioDeleteView(_ScenarioMixin, TemplateView):
    """GET : confirmation. POST : suppression (et retrait du risque du registre)."""

    template_name = "mehari/scenario_delete.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["scenario"] = self.get_scenario()
        return context

    def post(self, request, *args, **kwargs):
        scenario = self.get_scenario()
        try:
            services.delete_scenario(
                actor=self.membership, study=self.get_study(), scenario=scenario
            )
        except StudyError as error:
            messages.error(request, str(error))
        else:
            messages.success(
                request, _("Scénario « %(name)s » supprimé.") % {"name": scenario.name}
            )
        return HttpResponseRedirect(self.success_url())
