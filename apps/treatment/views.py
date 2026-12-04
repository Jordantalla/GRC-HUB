"""
Vues du plan de traitement. Fines : autorisation (mixin) → formulaire → service.
"""

import uuid

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpResponseRedirect
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext as _
from django.views import View
from django.views.generic import FormView, TemplateView

from apps.organizations.access import OrganizationAccessMixin
from apps.organizations.permissions import Perm, role_has_permission
from apps.risk_core.scales import RiskLevel, is_acceptable

from . import rules, selectors, services
from .forms import (
    AcceptanceFilterForm,
    AcceptanceForm,
    MeasureForm,
    PlanFilterForm,
    ProgressForm,
)
from .models import OPEN_STATUSES


def plan_url(organization) -> str:
    return reverse("treatment:plan", kwargs={"org_id": organization.id})


def decorate(measures, today):
    """Ajoute à chaque mesure son retard (en jours) pour l'affichage (EF-30 CA4)."""
    measures = list(measures)
    for measure in measures:
        measure.overdue_days = rules.days_overdue(measure.status, measure.due_date, today)
    return measures


class MeasureMixin(OrganizationAccessMixin):
    def get_measure(self):
        if not hasattr(self, "_measure"):
            measure = selectors.get_measure(self.organization, self.kwargs["measure_id"])
            if measure is None:
                raise Http404(_("Mesure introuvable."))
            self._measure = measure
        return self._measure

    def measure_url(self) -> str:
        return reverse(
            "treatment:detail",
            kwargs={"org_id": self.organization.id, "measure_id": self.get_measure().id},
        )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["measure"] = self.get_measure()
        return context


def can_update_progress(membership, measure) -> bool:
    """Même règle que le service : le responsable, ou un rôle qui définit le plan."""
    return role_has_permission(membership.role, Perm.ACTION_UPDATE_ASSIGNED) and (
        measure.owner_id == membership.pk
        or role_has_permission(membership.role, Perm.TREATMENT_EDIT)
    )


class PlanView(OrganizationAccessMixin, TemplateView):
    """Plan de traitement de l'organisation : consultation par tous les membres."""

    required_permission = Perm.ORG_VIEW
    template_name = "treatment/plan.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        today = timezone.localdate()
        form = PlanFilterForm(self.request.GET or None, organization=self.organization)
        filters = form.cleaned_data if form.is_valid() else {}
        owner = filters.get("owner")
        measures = selectors.measures_of(
            self.organization,
            today=today,
            status=filters.get("status", ""),
            owner_id=owner.pk if owner else None,
            measure_type=filters.get("measure_type", ""),
            overdue=filters.get("overdue", False),
            archived=filters.get("archived", False),
            sort=filters.get("sort") or "due_date",
        )
        context.update(
            filter_form=form,
            measures=decorate(measures, today),
            summary=selectors.plan_summary(self.organization, today),
            filtered=bool(self.request.GET),
            archived=filters.get("archived", False),
        )
        return context


class MyActionsView(OrganizationAccessMixin, TemplateView):
    """« Mes actions » (EF-30 CA3) : mesures dont le membre connecté est responsable."""

    required_permission = Perm.ACTION_UPDATE_ASSIGNED
    template_name = "treatment/my_actions.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        measures = decorate(selectors.assigned_to(self.membership), timezone.localdate())
        context["overdue"] = [m for m in measures if m.overdue_days]
        context["open"] = [m for m in measures if not m.overdue_days and m.status in OPEN_STATUSES]
        context["closed"] = [m for m in measures if m.status not in OPEN_STATUSES]
        return context


class MeasureDetailView(MeasureMixin, TemplateView):
    required_permission = Perm.ORG_VIEW
    template_name = "treatment/measure_detail.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        measure = context["measure"]
        measure.overdue_days = rules.days_overdue(
            measure.status, measure.due_date, timezone.localdate()
        )
        context["can_update_progress"] = can_update_progress(self.membership, measure)
        # Exigences de conformité couvertes (lien inverse défini par l'application
        # compliance), évaluations non archivées de l'organisation uniquement.
        context["requirements"] = (
            measure.requirement_assessments.filter(
                assessment__organization=self.organization, assessment__is_archived=False
            )
            .select_related("requirement", "assessment")
            .order_by("assessment__name", "requirement__order")
        )
        return context


class _MeasureFormView(OrganizationAccessMixin, FormView):
    required_permission = Perm.TREATMENT_EDIT
    template_name = "treatment/measure_form.html"
    form_class = MeasureForm
    measure = None

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["organization"] = self.organization
        kwargs["measure"] = self.measure
        return kwargs

    def data_from(self, form) -> dict:
        data = {f: form.cleaned_data[f] for f in services.MEASURE_FIELDS}
        data["risks"] = list(data["risks"])
        return data


class MeasureCreateView(_MeasureFormView):
    def get_initial(self):
        # Lien direct depuis l'atelier 5 (EF-24 CA3) : ?risque=<id> pré-coche le risque,
        # uniquement s'il appartient à l'organisation (sinon ignoré).
        risk = (
            selectors.linkable_risks(self.organization)
            .filter(pk=_uuid_or_none(self.request.GET.get("risque")))
            .first()
        )
        return {"status": "TODO", "risks": [risk] if risk else []}

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(title=_("Nouvelle mesure"), cancel_url=plan_url(self.organization))
        return context

    def form_valid(self, form):
        try:
            measure = services.create_measure(actor=self.membership, data=self.data_from(form))
        except services.MeasureError as error:
            form.add_error(None, str(error))
            return self.form_invalid(form)
        messages.success(
            self.request, _("La mesure %(ref)s a été créée.") % {"ref": measure.reference}
        )
        return HttpResponseRedirect(
            reverse(
                "treatment:detail",
                kwargs={"org_id": self.organization.id, "measure_id": measure.id},
            )
        )


class MeasureUpdateView(MeasureMixin, _MeasureFormView):
    def get_form_kwargs(self):
        self.measure = self.get_measure()
        return super().get_form_kwargs()

    def get(self, request, *args, **kwargs):
        if self.get_measure().is_archived:
            messages.error(request, _("Cette mesure est archivée. Restaurez-la d'abord."))
            return HttpResponseRedirect(self.measure_url())
        return super().get(request, *args, **kwargs)

    def get_initial(self):
        measure = self.get_measure()
        initial = {f: getattr(measure, f) for f in services.MEASURE_FIELDS if f != "risks"}
        initial["risks"] = list(measure.risks.all())
        return initial

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(
            title=_("Modifier %(ref)s") % {"ref": self.get_measure().reference},
            cancel_url=self.measure_url(),
        )
        return context

    def form_valid(self, form):
        try:
            services.update_measure(
                actor=self.membership, measure=self.get_measure(), data=self.data_from(form)
            )
        except services.MeasureError as error:
            form.add_error(None, str(error))
            return self.form_invalid(form)
        messages.success(
            self.request,
            _("La mesure %(ref)s a été enregistrée.") % {"ref": self.get_measure().reference},
        )
        return HttpResponseRedirect(self.measure_url())


class MeasureProgressView(MeasureMixin, FormView):
    required_permission = Perm.ACTION_UPDATE_ASSIGNED
    template_name = "treatment/progress_form.html"
    form_class = ProgressForm

    def get_form(self, form_class=None):
        # Contrôle de propriété dès l'AFFICHAGE (le service le refait à l'écriture).
        if not can_update_progress(self.membership, self.get_measure()):
            raise PermissionDenied
        return super().get_form(form_class)

    def get_initial(self):
        measure = self.get_measure()
        return {f: getattr(measure, f) for f in services.PROGRESS_FIELDS}

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["cancel_url"] = self.measure_url()
        return context

    def form_valid(self, form):
        data = {f: form.cleaned_data[f] for f in services.PROGRESS_FIELDS}
        try:
            services.update_progress(actor=self.membership, measure=self.get_measure(), data=data)
        except services.MeasureError as error:
            form.add_error(None, str(error))
            return self.form_invalid(form)
        messages.success(
            self.request,
            _("L'avancement de %(ref)s a été enregistré.") % {"ref": self.get_measure().reference},
        )
        return HttpResponseRedirect(self.measure_url())


class MeasureArchiveView(MeasureMixin, View):
    """Archivage ou restauration (POST uniquement)."""

    required_permission = Perm.TREATMENT_EDIT
    http_method_names = ["post"]
    archived = True

    def post(self, request, *args, **kwargs):
        measure = self.get_measure()
        try:
            services.set_archived(actor=self.membership, measure=measure, archived=self.archived)
        except services.MeasureError as error:
            messages.error(request, str(error))
        else:
            text = (
                _("La mesure %(ref)s a été archivée.")
                if self.archived
                else _("La mesure %(ref)s a été restaurée.")
            )
            messages.success(request, text % {"ref": measure.reference})
        return HttpResponseRedirect(self.measure_url())


def _uuid_or_none(value):
    try:
        return uuid.UUID(str(value))
    except (TypeError, ValueError):
        return None


# --------------------------------------------------------------------------- #
# Acceptation formelle des risques (EF-31 CA2-CA3)                             #
# --------------------------------------------------------------------------- #

REVIEW_STATES = (rules.AcceptanceState.CHANGED, rules.AcceptanceState.REVIEW_DUE)


def describe_acceptance(risk, today):
    """Ajoute à un risque son évaluation à accepter, sa dernière acceptation et son état."""
    risk.evaluation = rules.evaluation_to_accept(risk)
    history = list(risk.acceptances.all())  # préchargées, la plus récente d'abord
    risk.history = history
    risk.latest = history[0] if history else None
    risk.state = rules.acceptance_state(risk.latest, risk.evaluation, today)
    risk.state_label = rules.AcceptanceState.LABELS[risk.state]
    threshold = risk.study.scales.acceptance_threshold
    risk.threshold = RiskLevel(threshold)
    risk.above = bool(risk.evaluation) and not is_acceptable(risk.evaluation.level, threshold)
    return risk


class AcceptanceListView(OrganizationAccessMixin, TemplateView):
    """Vue d'ensemble des acceptations : consultation par tous les membres."""

    required_permission = Perm.ORG_VIEW
    template_name = "treatment/acceptances.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        today = timezone.localdate()
        risks = [
            describe_acceptance(r, today) for r in selectors.acceptance_overview(self.organization)
        ]
        form = AcceptanceFilterForm(self.request.GET or None)
        filters = form.cleaned_data if form.is_valid() else {}
        shown = risks
        state = filters.get("state")
        if state == "REVIEW":
            shown = [r for r in shown if r.state in REVIEW_STATES]
        elif state:
            shown = [r for r in shown if r.state == state]
        if filters.get("above"):
            shown = [r for r in shown if r.above]
        context.update(
            filter_form=form,
            risks=shown,
            total=len(risks),
            to_review=sum(r.state in REVIEW_STATES for r in risks),
            not_accepted_above=sum(r.state == "NONE" and r.above for r in risks),
            filtered=bool(self.request.GET),
        )
        return context


class _AcceptanceRiskMixin(OrganizationAccessMixin):
    def get_risk(self):
        if not hasattr(self, "_risk"):
            risk = selectors.get_risk_for_acceptance(self.organization, self.kwargs["risk_id"])
            if risk is None:
                raise Http404(_("Risque introuvable."))
            self._risk = describe_acceptance(risk, timezone.localdate())
        return self._risk

    def history_url(self) -> str:
        return reverse(
            "treatment:acceptance_detail",
            kwargs={"org_id": self.organization.id, "risk_id": self.get_risk().id},
        )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["risk"] = self.get_risk()
        return context


class AcceptanceDetailView(_AcceptanceRiskMixin, TemplateView):
    """Historique des acceptations d'un risque (preuve consultable par tous)."""

    required_permission = Perm.ORG_VIEW
    template_name = "treatment/acceptance_detail.html"


class AcceptRiskView(_AcceptanceRiskMixin, FormView):
    """Acceptation formelle : RSSI uniquement (RM-5)."""

    required_permission = Perm.RISK_ACCEPT
    template_name = "treatment/acceptance_form.html"
    form_class = AcceptanceForm

    def get(self, request, *args, **kwargs):
        if self.get_risk().evaluation is None:
            messages.error(
                request, _("Ce risque n'est pas encore évalué : il ne peut pas être accepté.")
            )
            return HttpResponseRedirect(self.history_url())
        return super().get(request, *args, **kwargs)

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["above_threshold"] = self.get_risk().above
        return kwargs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["cancel_url"] = self.history_url()
        return context

    def form_valid(self, form):
        data = {f: form.cleaned_data[f] for f in services.ACCEPTANCE_FIELDS}
        try:
            services.accept_risk(actor=self.membership, risk=self.get_risk(), data=data)
        except services.MeasureError as error:
            form.add_error(None, str(error))
            return self.form_invalid(form)
        messages.success(
            self.request,
            _("Le risque %(ref)s a été formellement accepté.") % {"ref": self.get_risk().reference},
        )
        return HttpResponseRedirect(self.history_url())
