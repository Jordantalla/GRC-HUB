"""
Pages de l'atelier 1 d'EBIOS RM.

Une page de synthèse (lecture, tous les membres) et trois pages génériques
(ajouter, modifier, supprimer) qui servent aux cinq types d'éléments : le type
est lu dans l'URL et cherché dans le catalogue KINDS (type inconnu -> 404).
"""

from django.contrib import messages
from django.http import Http404, HttpResponseRedirect
from django.urls import reverse
from django.views.generic import FormView, TemplateView

from apps.organizations.permissions import Perm
from apps.risk_core.services import StudyError
from apps.risk_core.views import EditableStudyMixin, StudyMixin

from . import services
from .forms import FORMS
from .kinds import KINDS
from .workshop1 import workshop1_content

# Aide méthodologique de chaque section (ENF-UX-5), rédigée pour l'application.
HELP = {
    "missions": "Les missions décrivent la raison d'être de l'objet étudié : ce qu'il doit "
    "accomplir pour l'organisation. Elles permettent ensuite de mesurer la gravité des atteintes.",
    "valeurs-metier": "Une valeur métier est un processus ou une information essentiel aux "
    "missions. Ce sont elles que l'on cherche à protéger ; restez à un niveau métier "
    "(« dossier patient »), pas technique (« base de données »).",
    "biens-supports": "Un bien support est un élément sur lequel reposent les valeurs métier : "
    "matériel, logiciel, réseau, personnes, locaux, prestataires. C'est par eux qu'un "
    "attaquant atteint les valeurs métier.",
    "evenements-redoutes": "Un événement redouté exprime une atteinte à une valeur métier "
    "(disponibilité, intégrité, confidentialité, traçabilité) et ses impacts. Sa gravité, "
    "cotée sur l'échelle de l'étude, sera reprise par les scénarios de risque.",
    "socle": "Le socle de sécurité recense les référentiels applicables (normes, "
    "réglementation, règles internes) et les écarts connus. Il constitue la base de défense "
    "déjà en place avant l'analyse des scénarios.",
}


def workshop1_url(study) -> str:
    return reverse(
        "ebios:workshop1", kwargs={"org_id": study.organization_id, "study_id": study.id}
    )


class Workshop1View(StudyMixin, TemplateView):
    required_permission = Perm.STUDY_VIEW
    template_name = "ebios/workshop1.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(workshop1_content(context["study"]))
        context["help"] = HELP
        # Libellé de gravité propre à l'étude (« G3 Grave ») ajouté à chaque événement.
        labels = context["study"].scales.gravity_levels
        for event in context["feared_events"]:
            event.gravity_label = labels[event.gravity - 1]["label"]
        return context


class _ItemMixin(EditableStudyMixin):
    """Type d'élément lu dans l'URL ; élément cherché DANS l'étude courante (anti-IDOR)."""

    def get_kind(self):
        kind = KINDS.get(self.kwargs["kind"])
        if kind is None:
            raise Http404("Type d'élément inconnu.")
        return kind

    def get_item(self):
        if not hasattr(self, "_item"):
            item = services.get_item(self.get_kind(), self.get_study(), self.kwargs["item_id"])
            if item is None:
                raise Http404("Élément introuvable.")
            self._item = item
        return self._item

    def success_url(self) -> str:
        return f"{workshop1_url(self.get_study())}#{self.get_kind().slug}"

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
        messages.success(self.request, self.get_kind().done(self.verb))
        return HttpResponseRedirect(self.success_url())


class ItemCreateView(_ItemFormView):
    verb = "ajouté"

    def save(self, form):
        services.create_item(
            actor=self.membership,
            study=self.get_study(),
            kind=self.get_kind(),
            data=self.cleaned_data_for_service(form),
        )


class ItemUpdateView(_ItemFormView):
    verb = "modifié"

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
            messages.success(request, self.get_kind().done("supprimé"))
        return HttpResponseRedirect(self.success_url())
