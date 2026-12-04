"""
Vues de conformité. Fines : autorisation (mixin) → formulaire → service.
"""

import uuid

from django.contrib import messages
from django.http import Http404, HttpResponseBadRequest, HttpResponseRedirect
from django.urls import reverse
from django.utils.translation import gettext as _
from django.views import View
from django.views.generic import FormView, TemplateView

from apps.organizations.access import OrganizationAccessMixin
from apps.organizations.permissions import Perm, role_has_permission

from . import rates, selectors, services, soa
from .forms import (
    AssessmentForm,
    ItemFilterForm,
    RequirementAssessmentForm,
    SoAValidationForm,
)
from .models import ComplianceStatus


class AssessmentListView(OrganizationAccessMixin, TemplateView):
    required_permission = Perm.ORG_VIEW
    template_name = "compliance/assessment_list.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        archived = self.request.GET.get("archivees") == "1"
        assessments = list(selectors.assessments_of(self.organization, archived=archived))
        summaries = selectors.summaries(assessments)
        for assessment in assessments:
            assessment.summary = summaries[assessment.pk]
            assessment.rate_text = rates.format_rate(assessment.summary.rate)
        context.update(assessments=assessments, archived=archived)
        return context


class FrameworkCatalogueView(OrganizationAccessMixin, TemplateView):
    required_permission = Perm.ORG_VIEW
    template_name = "compliance/frameworks.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["catalogue"] = selectors.framework_catalogue()
        return context


class AssessmentMixin(OrganizationAccessMixin):
    def get_assessment(self):
        if not hasattr(self, "_assessment"):
            assessment = selectors.get_assessment(self.organization, self.kwargs["assessment_id"])
            if assessment is None:
                raise Http404(_("Évaluation introuvable."))
            self._assessment = assessment
        return self._assessment

    def assessment_url(self) -> str:
        return reverse(
            "compliance:detail",
            kwargs={"org_id": self.organization.id, "assessment_id": self.get_assessment().id},
        )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["assessment"] = self.get_assessment()
        return context


class AssessmentDetailView(AssessmentMixin, TemplateView):
    required_permission = Perm.ORG_VIEW
    template_name = "compliance/assessment_detail.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        assessment = context["assessment"]
        # Les taux décrivent TOUTE l'évaluation ; les filtres ne changent que les lignes.
        summary, themes = selectors.assessment_overview(assessment)
        parts = selectors.parts_of(themes)  # avant les filtres : taux de TOUTE l'évaluation
        comparables, compare, pending = self._correspondences(assessment, themes)
        form = ItemFilterForm(self.request.GET or None, themes=[t.theme for t in themes])
        filters = form.cleaned_data if form.is_valid() else {}
        if filters.get("status") or filters.get("theme"):
            for theme_view in themes:
                theme_view.items = [
                    item
                    for item in theme_view.items
                    if (not filters.get("theme") or theme_view.theme.ref == filters["theme"])
                    and (not filters.get("status") or item.status == filters["status"])
                ]
        shown = sum(len(t.items) for t in themes)
        context.update(
            comparables=comparables,
            compare=compare,
            pending_suggestions=pending,
            summary=summary,
            rate_text=rates.format_rate(summary.rate),
            themes=themes,
            parts=parts,
            filter_form=form,
            filtered=bool(filters.get("status") or filters.get("theme")),
            shown=shown,
            status_labels=[
                (label, summary.counts[value]) for value, label in ComplianceStatus.choices
            ],
            gap_statuses=services.GAP_STATUSES,
            has_soa=soa.has_soa(assessment.framework),
        )
        return context

    def _correspondences(self, assessment, themes):
        """
        Évaluation choisie pour comparaison (paramètre « comparer », EF-44 CA2) : chaque
        ligne reçoit `correspondence`. Seules les évaluations de l'organisation
        proposées dans la liste sont acceptées (anti-IDOR).
        """
        comparables = list(selectors.comparable_assessments(assessment))
        try:
            wanted = uuid.UUID(self.request.GET.get("comparer", ""))
        except ValueError:
            wanted = None
        compare = next((a for a in comparables if a.pk == wanted), None)
        pending = 0
        if compare is not None:
            found = selectors.correspondences(assessment, compare)
            for theme_view in themes:
                for item in theme_view.items:
                    item.correspondence = found.get(item.requirement_id)
                    pending += bool(
                        item.status == ComplianceStatus.NOT_ASSESSED
                        and item.correspondence
                        and item.correspondence.suggestion
                    )
        return comparables, compare, pending


class AssessmentCreateView(OrganizationAccessMixin, FormView):
    required_permission = Perm.COMPLIANCE_EDIT
    template_name = "compliance/assessment_form.html"
    form_class = AssessmentForm

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(
            title=_("Nouvelle évaluation de conformité"),
            cancel_url=reverse("compliance:list", kwargs={"org_id": self.organization.id}),
        )
        return context

    def form_valid(self, form):
        data = {f: form.cleaned_data[f] for f in services.ASSESSMENT_FIELDS}
        try:
            assessment = services.create_assessment(actor=self.membership, data=data)
        except services.ComplianceError as error:
            form.add_error(None, str(error))
            return self.form_invalid(form)
        messages.success(
            self.request, _("L'évaluation « %(name)s » a été créée.") % {"name": assessment}
        )
        return HttpResponseRedirect(
            reverse(
                "compliance:detail",
                kwargs={"org_id": self.organization.id, "assessment_id": assessment.id},
            )
        )


class AssessmentUpdateView(AssessmentMixin, FormView):
    required_permission = Perm.COMPLIANCE_EDIT
    template_name = "compliance/assessment_form.html"
    form_class = AssessmentForm

    def get(self, request, *args, **kwargs):
        if self.get_assessment().is_archived:
            messages.error(request, _("Cette évaluation est archivée. Restaurez-la d'abord."))
            return HttpResponseRedirect(self.assessment_url())
        return super().get(request, *args, **kwargs)

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["editing"] = True
        return kwargs

    def get_initial(self):
        assessment = self.get_assessment()
        return {"name": assessment.name, "scope": assessment.scope}

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(
            title=_("Modifier « %(name)s »") % {"name": self.get_assessment()},
            cancel_url=self.assessment_url(),
        )
        return context

    def form_valid(self, form):
        data = {f: form.cleaned_data[f] for f in services.ASSESSMENT_EDIT_FIELDS}
        try:
            services.update_assessment(
                actor=self.membership, assessment=self.get_assessment(), data=data
            )
        except services.ComplianceError as error:
            form.add_error(None, str(error))
            return self.form_invalid(form)
        messages.success(self.request, _("L'évaluation a été enregistrée."))
        return HttpResponseRedirect(self.assessment_url())


class AssessmentArchiveView(AssessmentMixin, View):
    """Archivage ou restauration (POST uniquement)."""

    required_permission = Perm.COMPLIANCE_EDIT
    http_method_names = ["post"]
    archived = True

    def post(self, request, *args, **kwargs):
        assessment = self.get_assessment()
        try:
            services.set_archived(
                actor=self.membership, assessment=assessment, archived=self.archived
            )
        except services.ComplianceError as error:
            messages.error(request, str(error))
        else:
            text = (
                _("L'évaluation « %(name)s » a été archivée.")
                if self.archived
                else _("L'évaluation « %(name)s » a été restaurée.")
            )
            messages.success(request, text % {"name": assessment})
        return HttpResponseRedirect(self.assessment_url())


class ItemMixin(AssessmentMixin):
    def get_item(self):
        if not hasattr(self, "_item"):
            # L'évaluation est d'abord cherchée DANS l'organisation, puis la ligne
            # DANS l'évaluation : un identifiant forgé donne une 404.
            item = selectors.get_item(self.get_assessment(), self.kwargs["item_id"])
            if item is None:
                raise Http404(_("Exigence introuvable."))
            self._item = item
        return self._item

    def item_anchor_url(self) -> str:
        return f"{self.assessment_url()}#{self.get_item().requirement.ref}"


class ItemUpdateView(ItemMixin, FormView):
    """Évaluer une exigence : statut, commentaire, mesures associées (EF-41 CA1)."""

    required_permission = Perm.COMPLIANCE_EDIT
    template_name = "compliance/item_form.html"
    form_class = RequirementAssessmentForm

    def get(self, request, *args, **kwargs):
        if self.get_assessment().is_archived:
            messages.error(request, _("Cette évaluation est archivée. Restaurez-la d'abord."))
            return HttpResponseRedirect(self.assessment_url())
        return super().get(request, *args, **kwargs)

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs.update(organization=self.organization, item=self.get_item())
        return kwargs

    def get_initial(self):
        item = self.get_item()
        return {
            "status": item.status,
            "comment": item.comment,
            "justification": item.justification,
            "measures": item.measures.all(),
        }

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(item=self.get_item(), cancel_url=self.item_anchor_url())
        return context

    def form_valid(self, form):
        # « justification » est absente pour une clause obligatoire (hors SoA).
        data = {f: form.cleaned_data[f] for f in services.ITEM_FIELDS if f in form.cleaned_data}
        data["measures"] = list(data["measures"])
        try:
            services.assess_requirement(actor=self.membership, item=self.get_item(), data=data)
        except services.ComplianceError as error:
            form.add_error(None, str(error))
            return self.form_invalid(form)
        messages.success(
            self.request,
            _("L'exigence %(ref)s a été évaluée.") % {"ref": self.get_item().requirement.ref},
        )
        return HttpResponseRedirect(self.item_anchor_url())


class CreateMeasureView(ItemMixin, View):
    """Crée en un clic une mesure pour une non-conformité (EF-41 CA3), POST uniquement."""

    required_permission = Perm.COMPLIANCE_EDIT
    http_method_names = ["post"]

    def post(self, request, *args, **kwargs):
        try:
            measure = services.create_measure_for(actor=self.membership, item=self.get_item())
        except services.ComplianceError as error:
            messages.error(request, str(error))
            return HttpResponseRedirect(self.item_anchor_url())
        messages.success(
            request,
            _(
                "La mesure %(measure)s a été créée et associée à %(ref)s. "
                "Complétez-la : responsable, échéance, type."
            )
            % {"measure": measure.reference, "ref": self.get_item().requirement.ref},
        )
        return HttpResponseRedirect(
            reverse(
                "treatment:update",
                kwargs={"org_id": self.organization.id, "measure_id": measure.id},
            )
        )


class ApplySuggestionsView(AssessmentMixin, View):
    """Reprend les statuts suggérés par correspondance (EF-44 CA3), POST uniquement."""

    required_permission = Perm.COMPLIANCE_EDIT
    http_method_names = ["post"]

    def post(self, request, *args, **kwargs):
        try:
            source_id = uuid.UUID(request.POST.get("source", ""))
        except ValueError:
            return HttpResponseBadRequest(_("Évaluation de comparaison invalide."))
        try:
            applied = services.apply_suggestions(
                actor=self.membership, assessment=self.get_assessment(), source_id=source_id
            )
        except services.ComplianceError as error:
            messages.error(request, str(error))
        else:
            if applied:
                messages.success(
                    request,
                    _(
                        "%(count)s exigence(s) évaluée(s) d'après les correspondances. "
                        "Vérifiez-les : une correspondance n'est qu'une indication."
                    )
                    % {"count": applied},
                )
            else:
                messages.info(request, _("Aucune exigence non évaluée n'avait de suggestion."))
        return HttpResponseRedirect(f"{self.assessment_url()}?comparer={source_id}")


# --------------------------------------------------------------------------- #
# Déclaration d'applicabilité (EF-42)                                          #
# --------------------------------------------------------------------------- #


class SoAMixin(AssessmentMixin):
    def get_assessment(self):
        assessment = super().get_assessment()
        if not soa.has_soa(assessment.framework):
            raise Http404(_("Ce référentiel n'a pas de déclaration d'applicabilité."))
        return assessment

    def soa_url(self) -> str:
        return reverse(
            "compliance:soa",
            kwargs={"org_id": self.organization.id, "assessment_id": self.get_assessment().id},
        )

    def soa_context(self) -> dict:
        assessment = self.get_assessment()
        rows = selectors.soa_rows(assessment)
        versions = list(selectors.soa_versions(assessment))
        latest = versions[0] if versions else None
        state = soa.state(latest, rows)
        applicable, excluded = soa.counts(rows)
        item_ids = dict(
            assessment.items.values_list("requirement__ref", "id")
        )  # lien « Modifier » de chaque ligne (SoA de travail uniquement)
        return {
            "rows": [{**row, "item_id": item_ids[row["ref"]]} for row in decorate_rows(rows)],
            "versions": versions,
            "latest": latest,
            "state": state,
            "state_label": soa.SoAState.LABELS[state],
            "blockers": soa.blockers(rows),
            "applicable": applicable,
            "excluded": excluded,
            "legend": soa.measure_legend(rows),
        }


def decorate_rows(rows):
    """Ajoute le libellé de mise en œuvre (les lignes restent des dictionnaires JSON)."""
    return [
        {**row, "implementation_label": soa.IMPLEMENTATION_LABELS[row["implementation"]]}
        for row in rows
    ]


class SoAView(SoAMixin, TemplateView):
    """SoA de travail (contenu actuel) et historique des versions validées."""

    required_permission = Perm.ORG_VIEW
    template_name = "compliance/soa.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(self.soa_context())
        context["edit_links"] = (
            role_has_permission(self.membership.role, Perm.COMPLIANCE_EDIT)
            and not self.get_assessment().is_archived
        )
        return context


class SoAValidateView(SoAMixin, FormView):
    """Validation par le RSSI (EF-42 CA3)."""

    required_permission = Perm.SOA_VALIDATE
    template_name = "compliance/soa_validate.html"
    form_class = SoAValidationForm

    def get(self, request, *args, **kwargs):
        if self.get_assessment().is_archived:
            messages.error(
                request, _("Cette évaluation est archivée : sa SoA ne peut plus être validée.")
            )
            return HttpResponseRedirect(self.soa_url())
        return super().get(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(self.soa_context(), cancel_url=self.soa_url())
        return context

    def form_valid(self, form):
        try:
            version = services.validate_soa(
                actor=self.membership,
                assessment=self.get_assessment(),
                data={"comment": form.cleaned_data["comment"]},
            )
        except services.ComplianceError as error:
            form.add_error(None, str(error))
            return self.form_invalid(form)
        messages.success(
            self.request,
            _("La déclaration d'applicabilité version %(number)s est validée.")
            % {"number": version.number},
        )
        return HttpResponseRedirect(self.soa_url())


class SoAVersionView(SoAMixin, TemplateView):
    """Version validée : contenu figé et contrôle d'intégrité (empreinte recalculée)."""

    required_permission = Perm.ORG_VIEW
    template_name = "compliance/soa_version.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        version = selectors.get_soa_version(self.get_assessment(), self.kwargs["number"])
        if version is None:
            raise Http404(_("Version introuvable."))
        context.update(
            version=version,
            rows=decorate_rows(version.snapshot),
            intact=soa.digest(version.snapshot) == version.digest,
            legend=soa.measure_legend(version.snapshot),
            soa_url=self.soa_url(),
        )
        return context
