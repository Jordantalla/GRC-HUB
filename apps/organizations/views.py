"""
Vues (pages) de l'application « organisations ».

Une vue reste FINE : contrôle d'accès (mixin) -> validation (formulaire)
-> règle métier (service) -> réponse. Aucune règle métier n'est écrite ici.
"""

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.http import Http404, HttpResponseRedirect
from django.shortcuts import render
from django.urls import reverse
from django.utils.translation import gettext as _
from django.views.generic import FormView, ListView, TemplateView

from . import services
from .access import OrganizationAccessMixin
from .forms import AddMemberForm, ChangeRoleForm
from .models import Role
from .permissions import Perm
from .selectors import get_membership_in_org, members_of, organizations_for_user


class OrganizationListView(LoginRequiredMixin, ListView):
    """Page d'accueil après connexion : « Mes organisations »."""

    template_name = "organizations/organization_list.html"
    context_object_name = "organizations"

    def get_queryset(self):
        # Uniquement les organisations dont l'utilisateur est membre.
        return organizations_for_user(self.request.user)


class OrganizationHomeView(OrganizationAccessMixin, TemplateView):
    required_permission = Perm.ORG_VIEW
    template_name = "organizations/organization_home.html"


class MemberListView(OrganizationAccessMixin, TemplateView):
    required_permission = Perm.ORG_MANAGE_MEMBERS
    template_name = "organizations/member_list.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["members"] = members_of(self.organization)
        context["role_choices"] = Role.choices
        return context


class MemberAddView(OrganizationAccessMixin, FormView):
    required_permission = Perm.ORG_MANAGE_MEMBERS
    template_name = "organizations/member_add.html"
    form_class = AddMemberForm

    def form_valid(self, form):
        try:
            membership = services.add_member(
                actor=self.membership,
                email=form.cleaned_data["email"],
                role=form.cleaned_data["role"],
            )
        except services.MembershipError as error:
            # L'erreur est affichée dans le formulaire ; la saisie est conservée.
            form.add_error(None, str(error))
            return self.form_invalid(form)
        messages.success(
            self.request,
            _("%(member)s a été ajouté(e) avec le rôle « %(role)s ».")
            % {"member": membership.user, "role": membership.get_role_display()},
        )
        return HttpResponseRedirect(_members_url(self.organization))


class _MemberActionMixin(OrganizationAccessMixin):
    """Récupère le membre ciblé EN LE CHERCHANT DANS L'ORGANISATION COURANTE."""

    required_permission = Perm.ORG_MANAGE_MEMBERS

    def get_target(self):
        target = get_membership_in_org(self.organization, self.kwargs["membership_id"])
        if target is None:
            raise Http404("Membre introuvable.")
        return target


class MemberRoleUpdateView(_MemberActionMixin, FormView):
    form_class = ChangeRoleForm
    http_method_names = ["post"]  # action déclenchée uniquement par un formulaire

    def form_valid(self, form):
        target = self.get_target()
        try:
            services.change_role(
                actor=self.membership, target=target, new_role=form.cleaned_data["role"]
            )
        except services.MembershipError as error:
            messages.error(self.request, str(error))
        else:
            messages.success(
                self.request,
                _("Le rôle de %(member)s est désormais « %(role)s ».")
                % {"member": target.user, "role": target.get_role_display()},
            )
        return self._respond(target)

    def form_invalid(self, form):
        messages.error(self.request, _("Rôle invalide."))
        return self._respond(self.get_target())

    def _respond(self, target):
        """
        Deux réponses possibles pour la même action :
        - requête htmx : on renvoie seulement la ligne mise à jour (+ le message) ;
        - requête classique (JavaScript désactivé) : redirection vers la liste.
        """
        if not _is_htmx(self.request):
            return HttpResponseRedirect(_members_url(self.organization))
        target.refresh_from_db()  # en cas d'erreur, on réaffiche le rôle RÉEL en base
        context = {
            "member": target,
            "organization": self.organization,
            "role_choices": Role.choices,
        }
        return render(self.request, "organizations/_member_row_htmx.html", context)


class MemberDeactivateView(_MemberActionMixin, TemplateView):
    """GET : page de confirmation. POST : retrait effectif (action sensible)."""

    template_name = "organizations/member_deactivate.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["target"] = self.get_target()
        return context

    def post(self, request, *args, **kwargs):
        target = self.get_target()
        try:
            services.deactivate_member(actor=self.membership, target=target)
        except services.MembershipError as error:
            messages.error(request, str(error))
        else:
            text = _("%(member)s a été retiré(e) de l'organisation.")
            messages.success(request, text % {"member": target.user})
        return HttpResponseRedirect(_members_url(self.organization))


def _is_htmx(request) -> bool:
    """htmx ajoute l'en-tête « HX-Request: true » à chacune de ses requêtes."""
    return request.headers.get("HX-Request") == "true"


def _members_url(organization) -> str:
    return reverse("organizations:members", kwargs={"org_id": organization.id})
