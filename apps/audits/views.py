"""
Vues du module d'audit. Fines : autorisation (mixin) → formulaire → service.
Consultation : tous les membres (org.view) ; gestion : audits.manage (auditeur, RSSI).
"""

from django.contrib import messages
from django.http import Http404, HttpResponseRedirect
from django.urls import reverse
from django.views import View
from django.views.generic import FormView, TemplateView

from apps.organizations.access import OrganizationAccessMixin
from apps.organizations.permissions import Perm

from . import selectors, services
from .forms import CampaignForm, CloseCampaignForm, FindingFilterForm, FindingForm
from .models import CampaignStatus, FindingType


class CampaignListView(OrganizationAccessMixin, TemplateView):
    required_permission = Perm.ORG_VIEW
    template_name = "audits/campaign_list.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        archived = self.request.GET.get("archivees") == "1"
        context.update(
            campaigns=selectors.campaigns_of(self.organization, archived=archived),
            archived=archived,
        )
        return context


class CampaignMixin(OrganizationAccessMixin):
    def get_campaign(self):
        if not hasattr(self, "_campaign"):
            campaign = selectors.get_campaign(self.organization, self.kwargs["campaign_id"])
            if campaign is None:
                raise Http404("Campagne introuvable.")
            self._campaign = campaign
        return self._campaign

    def campaign_url(self) -> str:
        return reverse(
            "audits:detail",
            kwargs={"org_id": self.organization.id, "campaign_id": self.get_campaign().id},
        )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["campaign"] = self.get_campaign()
        return context


class CampaignDetailView(CampaignMixin, TemplateView):
    required_permission = Perm.ORG_VIEW
    template_name = "audits/campaign_detail.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        campaign = context["campaign"]
        show_archived = self.request.GET.get("archives") == "1"
        findings = selectors.findings_of(campaign, archived=show_archived)
        form = FindingFilterForm(self.request.GET or None)
        selected = form.cleaned_data.get("type") if form.is_valid() else ""
        if selected:
            findings = findings.filter(finding_type=selected)
        counts = selectors.summaries([campaign])[campaign.pk]
        context.update(
            findings=list(findings),
            filter_form=form,
            selected_type=selected,
            show_archived=show_archived,
            type_counts=[(value, label, counts[value]) for value, label in FindingType.choices],
            total=sum(counts.values()),
            findings_open=campaign.status == CampaignStatus.IN_PROGRESS
            and not campaign.is_archived,
        )
        return context


class _CampaignFormView(OrganizationAccessMixin, FormView):
    required_permission = Perm.AUDITS_MANAGE
    template_name = "audits/form.html"
    form_class = CampaignForm
    campaign = None

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs.update(organization=self.organization, campaign=self.campaign)
        return kwargs

    def data_from(self, form) -> dict:
        return {f: form.cleaned_data[f] for f in services.CAMPAIGN_FIELDS}


class CampaignCreateView(_CampaignFormView):
    def get_initial(self):
        # Proposer l'utilisateur lui-même comme responsable, s'il peut l'être.
        return {"lead_auditor": self.membership.pk} if services.can_lead(self.membership) else {}

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(
            title="Nouvelle campagne d'audit",
            cancel_url=reverse("audits:list", kwargs={"org_id": self.organization.id}),
        )
        return context

    def form_valid(self, form):
        try:
            campaign = services.create_campaign(actor=self.membership, data=self.data_from(form))
        except services.AuditError as error:
            form.add_error(None, str(error))
            return self.form_invalid(form)
        messages.success(self.request, f"La campagne « {campaign} » a été créée.")
        return HttpResponseRedirect(
            reverse(
                "audits:detail", kwargs={"org_id": self.organization.id, "campaign_id": campaign.id}
            )  # fmt: skip
        )


class CampaignUpdateView(CampaignMixin, _CampaignFormView):
    def get_form_kwargs(self):
        self.campaign = self.get_campaign()
        return super().get_form_kwargs()

    def get(self, request, *args, **kwargs):
        campaign = self.get_campaign()
        if campaign.is_archived or campaign.is_closed:
            messages.error(request, "Cette campagne n'est plus modifiable.")
            return HttpResponseRedirect(self.campaign_url())
        return super().get(request, *args, **kwargs)

    def get_initial(self):
        campaign = self.get_campaign()
        return {f: getattr(campaign, f) for f in services.CAMPAIGN_FIELDS}

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(title=f"Modifier « {self.get_campaign()} »", cancel_url=self.campaign_url())
        return context

    def form_valid(self, form):
        try:
            services.update_campaign(
                actor=self.membership, campaign=self.get_campaign(), data=self.data_from(form)
            )
        except services.AuditError as error:
            form.add_error(None, str(error))
            return self.form_invalid(form)
        messages.success(self.request, "La campagne a été enregistrée.")
        return HttpResponseRedirect(self.campaign_url())


class _CampaignActionView(CampaignMixin, View):
    """Action simple en POST (démarrer, archiver, restaurer)."""

    required_permission = Perm.AUDITS_MANAGE
    http_method_names = ["post"]
    success_message = ""

    def act(self, campaign):  # pragma: no cover - redéfinie
        raise NotImplementedError

    def post(self, request, *args, **kwargs):
        try:
            self.act(self.get_campaign())
        except services.AuditError as error:
            messages.error(request, str(error))
        else:
            messages.success(request, self.success_message)
        return HttpResponseRedirect(self.campaign_url())


class CampaignStartView(_CampaignActionView):
    success_message = "La campagne est démarrée : vous pouvez enregistrer les constats."

    def act(self, campaign):
        services.start_campaign(actor=self.membership, campaign=campaign)


class CampaignArchiveView(_CampaignActionView):
    archived = True

    @property
    def success_message(self):
        return "La campagne a été archivée." if self.archived else "La campagne a été restaurée."

    def act(self, campaign):
        services.set_campaign_archived(
            actor=self.membership, campaign=campaign, archived=self.archived
        )


class CampaignRestoreView(CampaignArchiveView):
    archived = False


class CampaignCloseView(CampaignMixin, FormView):
    required_permission = Perm.AUDITS_MANAGE
    template_name = "audits/campaign_close.html"
    form_class = CloseCampaignForm

    def form_valid(self, form):
        try:
            services.close_campaign(
                actor=self.membership,
                campaign=self.get_campaign(),
                data={"conclusion": form.cleaned_data["conclusion"]},
            )
        except services.AuditError as error:
            form.add_error(None, str(error))
            return self.form_invalid(form)
        messages.success(self.request, "La campagne est clôturée.")
        return HttpResponseRedirect(self.campaign_url())


# --------------------------------------------------------------------------- #
# Constats                                                                    #
# --------------------------------------------------------------------------- #


class _FindingFormView(CampaignMixin, FormView):
    required_permission = Perm.AUDITS_MANAGE
    template_name = "audits/form.html"
    form_class = FindingForm

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["campaign"] = self.get_campaign()
        return kwargs

    def data_from(self, form) -> dict:
        return {f: form.cleaned_data[f] for f in services.FINDING_FIELDS if f in form.fields}

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["cancel_url"] = self.campaign_url()
        return context


class FindingCreateView(_FindingFormView):
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["title"] = f"Nouveau constat — {self.get_campaign()}"
        return context

    def form_valid(self, form):
        try:
            finding = services.create_finding(
                actor=self.membership, campaign=self.get_campaign(), data=self.data_from(form)
            )
        except services.AuditError as error:
            form.add_error(None, str(error))
            return self.form_invalid(form)
        messages.success(self.request, f"Le constat {finding.reference} a été enregistré.")
        return HttpResponseRedirect(self.campaign_url())


class FindingMixin(CampaignMixin):
    def get_finding(self):
        if not hasattr(self, "_finding"):
            finding = selectors.get_finding(self.get_campaign(), self.kwargs["finding_id"])
            if finding is None:
                raise Http404("Constat introuvable.")
            self._finding = finding
        return self._finding


class FindingUpdateView(FindingMixin, _FindingFormView):
    def get_initial(self):
        finding = self.get_finding()
        return {f: getattr(finding, f) for f in services.FINDING_FIELDS}

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["title"] = f"Modifier le constat {self.get_finding().reference}"
        return context

    def form_valid(self, form):
        try:
            services.update_finding(
                actor=self.membership, finding=self.get_finding(), data=self.data_from(form)
            )
        except services.AuditError as error:
            form.add_error(None, str(error))
            return self.form_invalid(form)
        messages.success(
            self.request, f"Le constat {self.get_finding().reference} a été enregistré."
        )
        return HttpResponseRedirect(self.campaign_url())


class FindingArchiveView(FindingMixin, View):
    required_permission = Perm.AUDITS_MANAGE
    http_method_names = ["post"]
    archived = True

    def post(self, request, *args, **kwargs):
        finding = self.get_finding()
        try:
            services.set_finding_archived(
                actor=self.membership, finding=finding, archived=self.archived
            )
        except services.AuditError as error:
            messages.error(request, str(error))
        else:
            verb = "archivé" if self.archived else "restauré"
            messages.success(request, f"Le constat {finding.reference} a été {verb}.")
        return HttpResponseRedirect(self.campaign_url())


class FindingRestoreView(FindingArchiveView):
    archived = False
