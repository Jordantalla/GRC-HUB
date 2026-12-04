"""
Vues du module d'audit. Fines : autorisation (mixin) → formulaire → service.
Consultation : tous les membres (org.view) ; gestion : audits.manage (auditeur, RSSI).
"""

from django.contrib import messages
from django.http import FileResponse, Http404, HttpResponseRedirect
from django.urls import reverse
from django.utils.translation import gettext as _
from django.views import View
from django.views.generic import FormView, TemplateView

from apps.organizations.access import OrganizationAccessMixin
from apps.organizations.permissions import Perm

from . import selectors, services
from .forms import (
    CampaignForm,
    CloseCampaignForm,
    CloseNonconformityForm,
    CorrectiveActionForm,
    EvidenceForm,
    FindingFilterForm,
    FindingForm,
    NonconformityFilterForm,
)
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
                raise Http404(_("Campagne introuvable."))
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
            evidence_open=not campaign.is_archived and not campaign.is_closed,
        )
        # Preuves : la liste (noms de fichiers compris) n'est montrée qu'aux rôles qui
        # peuvent les télécharger ; les autres voient seulement leur nombre.
        show_retired = self.request.GET.get("preuves") == "retirees"
        if context["can"].audits_evidence_download:
            context.update(
                evidence=list(selectors.evidence_of(campaign, archived=show_retired)),
                show_retired_evidence=show_retired,
            )
        else:
            context["evidence_total"] = selectors.evidence_count(campaign)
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
            title=_("Nouvelle campagne d'audit"),
            cancel_url=reverse("audits:list", kwargs={"org_id": self.organization.id}),
        )
        return context

    def form_valid(self, form):
        try:
            campaign = services.create_campaign(actor=self.membership, data=self.data_from(form))
        except services.AuditError as error:
            form.add_error(None, str(error))
            return self.form_invalid(form)
        messages.success(
            self.request, _("La campagne « %(name)s » a été créée.") % {"name": campaign}
        )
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
            messages.error(request, _("Cette campagne n'est plus modifiable."))
            return HttpResponseRedirect(self.campaign_url())
        return super().get(request, *args, **kwargs)

    def get_initial(self):
        campaign = self.get_campaign()
        return {f: getattr(campaign, f) for f in services.CAMPAIGN_FIELDS}

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(
            title=_("Modifier « %(name)s »") % {"name": self.get_campaign()},
            cancel_url=self.campaign_url(),
        )
        return context

    def form_valid(self, form):
        try:
            services.update_campaign(
                actor=self.membership, campaign=self.get_campaign(), data=self.data_from(form)
            )
        except services.AuditError as error:
            form.add_error(None, str(error))
            return self.form_invalid(form)
        messages.success(self.request, _("La campagne a été enregistrée."))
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
    success_message = _("La campagne est démarrée : vous pouvez enregistrer les constats.")

    def act(self, campaign):
        services.start_campaign(actor=self.membership, campaign=campaign)


class CampaignArchiveView(_CampaignActionView):
    archived = True

    @property
    def success_message(self):
        return (
            _("La campagne a été archivée.") if self.archived else _("La campagne a été restaurée.")
        )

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
        messages.success(self.request, _("La campagne est clôturée."))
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
        context["title"] = _("Nouveau constat — %(name)s") % {"name": self.get_campaign()}
        return context

    def form_valid(self, form):
        try:
            finding = services.create_finding(
                actor=self.membership, campaign=self.get_campaign(), data=self.data_from(form)
            )
        except services.AuditError as error:
            form.add_error(None, str(error))
            return self.form_invalid(form)
        messages.success(
            self.request, _("Le constat %(ref)s a été enregistré.") % {"ref": finding.reference}
        )
        return HttpResponseRedirect(self.campaign_url())


class FindingMixin(CampaignMixin):
    def get_finding(self):
        if not hasattr(self, "_finding"):
            finding = selectors.get_finding(self.get_campaign(), self.kwargs["finding_id"])
            if finding is None:
                raise Http404(_("Constat introuvable."))
            self._finding = finding
        return self._finding


class FindingUpdateView(FindingMixin, _FindingFormView):
    def get_initial(self):
        finding = self.get_finding()
        return {f: getattr(finding, f) for f in services.FINDING_FIELDS}

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["title"] = _("Modifier le constat %(ref)s") % {"ref": self.get_finding().reference}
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
            self.request,
            _("Le constat %(ref)s a été enregistré.") % {"ref": self.get_finding().reference},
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
            text = (
                _("Le constat %(ref)s a été archivé.")
                if self.archived
                else _("Le constat %(ref)s a été restauré.")
            )
            messages.success(request, text % {"ref": finding.reference})
        return HttpResponseRedirect(self.campaign_url())


class FindingRestoreView(FindingArchiveView):
    archived = False


# --------------------------------------------------------------------------- #
# Preuves (EF-73)                                                             #
# --------------------------------------------------------------------------- #


class EvidenceCreateView(CampaignMixin, FormView):
    required_permission = Perm.AUDITS_MANAGE
    template_name = "audits/form.html"
    form_class = EvidenceForm

    def evidence_url(self) -> str:
        return self.campaign_url() + "#preuves"

    def get(self, request, *args, **kwargs):
        campaign = self.get_campaign()
        if campaign.is_archived or campaign.is_closed:
            messages.error(
                request, _("Cette campagne est figée : aucune preuve ne peut être jointe.")
            )
            return HttpResponseRedirect(self.evidence_url())
        return super().get(request, *args, **kwargs)

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["campaign"] = self.get_campaign()
        return kwargs

    def get_initial(self):
        # Lien « Joindre une preuve » depuis un constat : ?constat=<id> le présélectionne.
        return {"finding": self.request.GET.get("constat") or None}

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(
            title=_("Joindre une preuve — %(name)s") % {"name": self.get_campaign()},
            cancel_url=self.evidence_url(),
            submit_label=_("Joindre"),
        )
        return context

    def form_valid(self, form):
        try:
            evidence = services.add_evidence(
                actor=self.membership,
                campaign=self.get_campaign(),
                data={"title": form.cleaned_data["title"], "finding": form.cleaned_data["finding"]},
                upload=form.cleaned_data["file"],
            )
        except services.AuditError as error:
            field = "file" if isinstance(error, services.EvidenceFileError) else None
            form.add_error(field, str(error))
            return self.form_invalid(form)
        messages.success(
            self.request, _("La preuve « %(name)s » a été jointe.") % {"name": evidence}
        )
        return HttpResponseRedirect(self.evidence_url())


class EvidenceMixin(CampaignMixin):
    def get_evidence(self):
        evidence = selectors.get_evidence(self.get_campaign(), self.kwargs["evidence_id"])
        if evidence is None:
            raise Http404(_("Preuve introuvable."))
        return evidence


class EvidenceDownloadView(EvidenceMixin, View):
    """Le fichier ne sort QUE par ici : autorisation et intégrité vérifiées à chaque fois."""

    required_permission = Perm.AUDITS_EVIDENCE_DOWNLOAD
    http_method_names = ["get"]

    def get(self, request, *args, **kwargs):
        try:
            evidence, handle = services.open_evidence(
                actor=self.membership, evidence=self.get_evidence()
            )
        except services.AuditError as error:
            messages.error(request, str(error))
            return HttpResponseRedirect(self.campaign_url() + "#preuves")
        response = FileResponse(
            handle,
            as_attachment=True,  # jamais affiché dans la page : téléchargé
            filename=evidence.original_name,
            content_type=evidence.content_type,
        )
        # Défense en profondeur si le navigateur l'ouvrait malgré tout : aucun script,
        # aucune ressource, origine isolée. Pas de copie dans un cache partagé.
        response["Content-Security-Policy"] = "default-src 'none'; sandbox"
        response["Cache-Control"] = "private, no-store"
        return response


class EvidenceArchiveView(EvidenceMixin, View):
    required_permission = Perm.AUDITS_MANAGE
    http_method_names = ["post"]
    archived = True

    def post(self, request, *args, **kwargs):
        evidence = self.get_evidence()
        try:
            services.set_evidence_archived(
                actor=self.membership, evidence=evidence, archived=self.archived
            )
        except services.AuditError as error:
            messages.error(request, str(error))
        else:
            text = (
                _("La preuve « %(name)s » a été retirée.")
                if self.archived
                else _("La preuve « %(name)s » a été restaurée.")
            )
            messages.success(request, text % {"name": evidence})
        return HttpResponseRedirect(self.campaign_url() + "#preuves")


class EvidenceRestoreView(EvidenceArchiveView):
    archived = False


# --------------------------------------------------------------------------- #
# Suivi des non-conformités (EF-74)                                           #
# --------------------------------------------------------------------------- #


class NonconformityListView(OrganizationAccessMixin, TemplateView):
    required_permission = Perm.ORG_VIEW
    template_name = "audits/nc_list.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        form = NonconformityFilterForm(self.request.GET or None)
        status = form.cleaned_data["statut"] if form.is_valid() else ""
        context.update(
            filter_form=form,
            status=status,
            nonconformities=list(selectors.nonconformities_of(self.organization, status=status)),
        )
        return context


class NonconformityMixin(FindingMixin):
    def get_finding(self):
        finding = super().get_finding()
        if not finding.is_nonconformity:
            raise Http404(_("Ce constat n'est pas une non-conformité."))
        return finding

    def nc_url(self) -> str:
        return reverse(
            "audits:nc_detail",
            kwargs={
                "org_id": self.organization.id,
                "campaign_id": self.get_campaign().id,
                "finding_id": self.get_finding().id,
            },
        )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["finding"] = self.get_finding()
        return context


class NonconformityDetailView(NonconformityMixin, TemplateView):
    required_permission = Perm.ORG_VIEW
    template_name = "audits/nc_detail.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        finding = context["finding"]
        followable = (
            finding.nc_is_open and not finding.is_archived and not finding.campaign.is_archived
        )
        context.update(
            measures=list(finding.measures.select_related("owner__user").order_by("number")),
            followable=followable,
            blockers=services.closure_blockers(finding) if followable else [],
        )
        return context


class _FollowableMixin(NonconformityMixin):
    """Formulaires de suivi : inutiles si la non-conformité n'est plus suivie."""

    def get(self, request, *args, **kwargs):
        finding = self.get_finding()
        if not finding.nc_is_open or finding.is_archived or finding.campaign.is_archived:
            messages.error(request, _("Cette non-conformité n'est plus en cours de suivi."))
            return HttpResponseRedirect(self.nc_url())
        return super().get(request, *args, **kwargs)


class CorrectiveActionView(_FollowableMixin, FormView):
    required_permission = Perm.TREATMENT_EDIT
    template_name = "audits/form.html"
    form_class = CorrectiveActionForm

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs.update(organization=self.organization, finding=self.get_finding())
        return kwargs

    def get_initial(self):
        finding = self.get_finding()
        return {"root_cause": finding.root_cause, "measures": list(finding.measures.all())}

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(
            title=_("Action corrective — %(ref)s") % {"ref": self.get_finding().reference},
            cancel_url=self.nc_url(),
        )
        return context

    def form_valid(self, form):
        try:
            services.define_corrective_action(
                actor=self.membership,
                finding=self.get_finding(),
                data={
                    "root_cause": form.cleaned_data["root_cause"],
                    "measures": list(form.cleaned_data["measures"]),
                },
            )
        except services.AuditError as error:
            form.add_error(None, str(error))
            return self.form_invalid(form)
        messages.success(self.request, _("L'action corrective est enregistrée."))
        return HttpResponseRedirect(self.nc_url())


class NonconformityMeasureCreateView(NonconformityMixin, View):
    """Crée en un clic une mesure pour la non-conformité (POST uniquement)."""

    required_permission = Perm.TREATMENT_EDIT
    http_method_names = ["post"]

    def post(self, request, *args, **kwargs):
        try:
            measure = services.create_measure_for_nonconformity(
                actor=self.membership, finding=self.get_finding()
            )
        except services.AuditError as error:
            messages.error(request, str(error))
        else:
            messages.success(
                request,
                _(
                    "La mesure %(ref)s a été créée et associée : complétez-la "
                    "dans le plan de traitement."
                )
                % {"ref": measure.reference},
            )
        return HttpResponseRedirect(self.nc_url())


class NonconformityCloseView(_FollowableMixin, FormView):
    required_permission = Perm.AUDITS_MANAGE
    template_name = "audits/nc_close.html"
    form_class = CloseNonconformityForm

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(
            blockers=services.closure_blockers(self.get_finding()), cancel_url=self.nc_url()
        )
        return context

    def form_valid(self, form):
        try:
            services.close_nonconformity(
                actor=self.membership,
                finding=self.get_finding(),
                data={"comment": form.cleaned_data["comment"]},
            )
        except services.AuditError as error:
            form.add_error(None, str(error))
            return self.form_invalid(form)
        messages.success(self.request, _("La non-conformité est close."))
        return HttpResponseRedirect(self.nc_url())
