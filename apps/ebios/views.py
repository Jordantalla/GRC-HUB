"""
Pages des ateliers 1 à 3 d'EBIOS RM.

Une page de synthèse par atelier (lecture, tous les membres) et trois pages
génériques (ajouter, modifier, supprimer) qui servent à tous les types
d'éléments : le type est lu dans l'URL et cherché dans le catalogue KINDS
(type inconnu -> 404).
"""

from django.contrib import messages
from django.http import Http404, HttpResponseRedirect
from django.urls import reverse
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy
from django.views import View
from django.views.generic import FormView, TemplateView

from apps.assistant.checks import RULES, present, workshop_findings
from apps.organizations.permissions import Perm
from apps.risk_core.models import StudyMethod
from apps.risk_core.services import StudyError
from apps.risk_core.views import EditableStudyMixin, StudyMixin

from . import services
from .forms import FORMS, ThresholdsForm
from .kinds import KINDS
from .workshop1 import workshop1_content
from .workshop2 import workshop2_content
from .workshop3 import workshop3_content
from .workshop4 import workshop4_content
from .workshop5 import workshop5_content

# Aide méthodologique de chaque section (ENF-UX-5), rédigée pour l'application.
HELP = {
    "missions": gettext_lazy(
        "Les missions décrivent la raison d'être de l'objet étudié : ce qu'il doit "
        "accomplir pour l'organisation. Elles permettent ensuite de mesurer la gravité des "
        "atteintes."
    ),
    "valeurs-metier": gettext_lazy(
        "Une valeur métier est un processus ou une information essentiel aux "
        "missions. Ce sont elles que l'on cherche à protéger ; restez à un niveau métier "
        "(« dossier patient »), pas technique (« base de données »)."
    ),
    "biens-supports": gettext_lazy(
        "Un bien support est un élément sur lequel reposent les valeurs métier : "
        "matériel, logiciel, réseau, personnes, locaux, prestataires. C'est par eux qu'un "
        "attaquant atteint les valeurs métier."
    ),
    "evenements-redoutes": gettext_lazy(
        "Un événement redouté exprime une atteinte à une valeur métier "
        "(disponibilité, intégrité, confidentialité, traçabilité) et ses impacts. Sa gravité, "
        "cotée sur l'échelle de l'étude, sera reprise par les scénarios de risque."
    ),
    "socle": gettext_lazy(
        "Le socle de sécurité recense les référentiels applicables (normes, "
        "réglementation, règles internes) et les écarts connus. Il constitue la base de défense "
        "déjà en place avant l'analyse des scénarios."
    ),
    "sources-de-risque": gettext_lazy(
        "Une source de risque (qui ?) poursuit un objectif visé (quoi ?). "
        "Évaluez chaque couple selon la motivation, les ressources et l'activité de la source, "
        "puis "
        "retenez les plus pertinents : eux seuls seront étudiés aux ateliers suivants. Le score "
        "affiché (somme des trois cotations) est une aide, pas une décision."
    ),
    "parties-prenantes": gettext_lazy(
        "Les parties prenantes sont les acteurs de l'écosystème (prestataires, "
        "partenaires, clients...) par lesquels un attaquant peut passer. Leur niveau de menace "
        "vaut "
        "(dépendance × pénétration) / (maturité cyber × confiance). Les mesures sur l'écosystème "
        "visent à réduire ce niveau : indiquez la cotation résiduelle attendue."
    ),
    "scenarios-strategiques": gettext_lazy(
        "Un scénario stratégique décrit, à haut niveau, comment un couple "
        "source de risque / objectif visé retenu atteint un événement redouté, directement ou via "
        "des parties prenantes. Sa gravité est celle de l'événement redouté visé."
    ),
    "scenarios-operationnels": gettext_lazy(
        "Un scénario opérationnel décrit techniquement comment un "
        "scénario stratégique se réalise : mode opératoire et biens supports visés. Sa "
        "vraisemblance (V1 à V4) doit être justifiée ; le risque reprendra la plus forte "
        "vraisemblance de ses scénarios opérationnels."
    ),
}


class EbiosStudyMixin(StudyMixin):
    """Pages d'EBIOS RM : une étude MEHARI donne une 404."""

    study_method = StudyMethod.EBIOS_RM


def workshop_url(study, number: int) -> str:
    return reverse(
        f"ebios:workshop{number}", kwargs={"org_id": study.organization_id, "study_id": study.id}
    )


class _WorkshopView(EbiosStudyMixin, TemplateView):
    """Page de synthèse d'un atelier (consultation : tous les membres)."""

    required_permission = Perm.STUDY_VIEW
    number: int
    content = staticmethod(lambda study: {})

    def get_template_names(self):
        return [f"ebios/workshop{self.number}.html"]

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(self.content(context["study"]))
        context["help"] = HELP
        context["workshop_number"] = self.number
        # Assistant (EF-100, EF-101) : seulement si la personne l'a activé ; calculé sur
        # le contenu déjà chargé, sans requête supplémentaire. Un atelier sans règle
        # n'affiche pas de panneau (il laisserait croire que tout est cohérent).
        if self.request.user.assistant_checks and self.number in RULES:
            findings = workshop_findings(self.number, context)
            context["assistant_entries"] = present(findings, context["study"], context["can"])
        return context


class Workshop1View(_WorkshopView):
    number = 1
    content = staticmethod(workshop1_content)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        # Libellé de gravité propre à l'étude (« G3 Grave ») ajouté à chaque événement.
        labels = context["study"].scales.gravity_levels
        for event in context["feared_events"]:
            event.gravity_label = labels[event.gravity - 1]["label"]
        return context


class Workshop2View(_WorkshopView):
    number = 2
    content = staticmethod(workshop2_content)


class Workshop3View(_WorkshopView):
    number = 3
    content = staticmethod(workshop3_content)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        labels = context["study"].scales.gravity_levels
        for scenario in context["scenarios"]:
            scenario.gravity_label = labels[scenario.gravity - 1]["label"]
        return context


class Workshop4View(_WorkshopView):
    number = 4
    content = staticmethod(workshop4_content)


class Workshop5View(_WorkshopView):
    number = 5
    content = staticmethod(workshop5_content)


class RegisterSyncView(EbiosStudyMixin, EditableStudyMixin, View):
    """POST uniquement : applique le plan de mise à jour affiché sur la page de l'atelier 5."""

    http_method_names = ["post"]

    def post(self, request, *args, **kwargs):
        try:
            summary = services.sync_register(actor=self.membership, study=self.get_study())
        except StudyError as error:
            messages.error(request, str(error))
        else:
            messages.success(
                request,
                _(
                    "Registre mis à jour : %(created)s risque(s) créé(s), %(updated)s mis à jour, "
                    "%(removed)s retiré(s)."
                )
                % {
                    "created": len(summary["crees"]),
                    "updated": len(summary["mis_a_jour"]),
                    "removed": len(summary["retires"]),
                },
            )
        return HttpResponseRedirect(f"{workshop_url(self.get_study(), 5)}#registre")


class ThresholdsView(EbiosStudyMixin, EditableStudyMixin, FormView):
    """Modification des seuils de zone de la cartographie de menace (EF-22 CA2)."""

    template_name = "ebios/thresholds.html"
    form_class = ThresholdsForm

    def success_url(self) -> str:
        return f"{workshop_url(self.get_study(), 3)}#cartographie"

    def get_initial(self):
        danger, control = services.get_thresholds(self.get_study())
        return {"danger": danger, "control": control}

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["cancel_url"] = self.success_url()
        return context

    def form_valid(self, form):
        try:
            services.update_thresholds(
                actor=self.membership,
                study=self.get_study(),
                danger=form.cleaned_data["danger"],
                control=form.cleaned_data["control"],
            )
        except StudyError as error:
            form.add_error(None, str(error))
            return self.form_invalid(form)
        messages.success(self.request, _("Les seuils de la cartographie ont été enregistrés."))
        return HttpResponseRedirect(self.success_url())


class _ItemMixin(EbiosStudyMixin, EditableStudyMixin):
    """Type d'élément lu dans l'URL ; élément cherché DANS l'étude courante (anti-IDOR)."""

    def get_kind(self):
        kind = KINDS.get(self.kwargs["kind"])
        if kind is None:
            raise Http404(_("Type d'élément inconnu."))
        return kind

    def get_item(self):
        if not hasattr(self, "_item"):
            item = services.get_item(self.get_kind(), self.get_study(), self.kwargs["item_id"])
            if item is None:
                raise Http404(_("Élément introuvable."))
            self._item = item
        return self._item

    def success_url(self) -> str:
        kind = self.get_kind()
        return f"{workshop_url(self.get_study(), kind.workshop)}#{kind.slug}"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["kind"] = self.get_kind()
        context["help_text"] = HELP[self.get_kind().slug]
        context["cancel_url"] = self.success_url()
        return context


class _ItemFormView(_ItemMixin, FormView):
    template_name = "ebios/item_form.html"

    def get_form_class(self):
        return FORMS[self.get_kind().slug]

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["study"] = self.get_study()
        return kwargs

    def cleaned_data_for_service(self, form) -> dict:
        # Uniquement les champs de la liste blanche.
        return {field: form.cleaned_data[field] for field in self.get_kind().fields}

    def form_valid(self, form):
        try:
            self.save(form)
        except StudyError as error:
            form.add_error(None, str(error))
            return self.form_invalid(form)
        messages.success(self.request, self.get_kind().done(self.action))
        return HttpResponseRedirect(self.success_url())


class ItemCreateView(_ItemFormView):
    action = "added"

    def save(self, form):
        services.create_item(
            actor=self.membership,
            study=self.get_study(),
            kind=self.get_kind(),
            data=self.cleaned_data_for_service(form),
        )


class ItemUpdateView(_ItemFormView):
    action = "updated"

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["instance"] = self.get_item()
        return kwargs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["item"] = self.get_item()
        return context

    def save(self, form):
        services.update_item(
            actor=self.membership,
            study=self.get_study(),
            kind=self.get_kind(),
            item=self.get_item(),
            data=self.cleaned_data_for_service(form),
        )


class ItemDeleteView(_ItemMixin, TemplateView):
    """GET : confirmation (avec les éléments qui bloquent). POST : suppression."""

    template_name = "ebios/item_delete.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["item"] = self.get_item()
        context["dependents"] = services.dependents_of(self.get_item())
        return context

    def post(self, request, *args, **kwargs):
        try:
            services.delete_item(
                actor=self.membership,
                study=self.get_study(),
                kind=self.get_kind(),
                item=self.get_item(),
            )
        except StudyError as error:
            messages.error(request, str(error))
        else:
            messages.success(request, self.get_kind().done("deleted"))
        return HttpResponseRedirect(self.success_url())
