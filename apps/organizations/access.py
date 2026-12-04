"""
Contrôle d'accès des vues rattachées à une organisation.

Toute vue dont l'URL contient /org/<org_id>/ DOIT hériter de
OrganizationAccessMixin. Le mixin applique, dans l'ordre :

    1. Utilisateur connecté ?              non -> page de connexion
    2. Permission déclarée par la vue ?    non -> erreur de programmation (refus par défaut)
    3. Membre actif de l'organisation ?    non -> 404 (on ne révèle même pas qu'elle existe)
    4. MFA obligatoire pour ce rôle ?      non activé -> redirection vers l'activation
    5. Le rôle possède la permission ?     non -> 403 (accès interdit)

Si tout est valide, la vue dispose de `self.membership` et `self.organization`.
"""

from allauth.mfa.models import Authenticator
from allauth.mfa.utils import is_mfa_enabled
from django.contrib import messages
from django.contrib.auth.mixins import AccessMixin
from django.core.exceptions import ImproperlyConfigured, PermissionDenied
from django.http import Http404
from django.shortcuts import redirect
from django.utils.translation import gettext as _

from .models import Membership, Organization
from .permissions import ROLES_REQUIRING_MFA, Perm, role_has_permission
from .selectors import get_active_membership


class OrganizationAccessMixin(AccessMixin):
    # Chaque vue DOIT renseigner cet attribut, par exemple :
    #     required_permission = Perm.ORG_MANAGE_MEMBERS
    required_permission: Perm | None = None

    membership: Membership
    organization: Organization

    def dispatch(self, request, *args, **kwargs):
        # 1. Authentification
        if not request.user.is_authenticated:
            return self.handle_no_permission()  # redirige vers la connexion

        # 2. Refus par défaut : une vue sans permission déclarée est un bug.
        if self.required_permission is None:
            raise ImproperlyConfigured(f"{type(self).__name__} doit définir 'required_permission'.")

        # 3. Appartenance à l'organisation (anti-IDOR)
        membership = get_active_membership(request.user, kwargs.get("org_id"))
        if membership is None:
            raise Http404("Organisation introuvable.")

        # 4. Double authentification obligatoire pour certains rôles
        if membership.role in ROLES_REQUIRING_MFA and not is_mfa_enabled(
            request.user, types=[Authenticator.Type.TOTP]
        ):
            messages.warning(
                request,
                _(
                    "Votre rôle (%(role)s) exige la double authentification. "
                    "Activez-la pour accéder à cette organisation."
                )
                % {"role": membership.get_role_display()},
            )
            return redirect("mfa_activate_totp")

        # 5. Permission du rôle
        if not role_has_permission(membership.role, self.required_permission):
            raise PermissionDenied

        self.membership = membership
        self.organization = membership.organization
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["organization"] = self.organization
        context["membership"] = self.membership
        context["can"] = _PermissionChecker(self.membership)
        return context


class _PermissionChecker:
    """
    Permet d'écrire dans un gabarit : {% if can.org_manage_members %}...{% endif %}
    pour n'AFFICHER que les boutons autorisés. Attention : masquer un bouton est
    un confort d'ergonomie, PAS une protection — la vraie vérification reste
    côté serveur, dans le mixin et les services.
    """

    def __init__(self, membership: Membership):
        self._role = membership.role

    def __getattr__(self, name: str) -> bool:
        try:
            permission = Perm(name.replace("_", ".", 1))
        except ValueError:
            return False  # permission inconnue -> refus
        return role_has_permission(self._role, permission)
