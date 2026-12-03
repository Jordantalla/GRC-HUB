"""
Règles métier sur les organisations et leurs membres.

Chaque fonction :
1. vérifie que l'ACTEUR a le droit d'agir (défense en profondeur : la vue l'a
   déjà vérifié, mais le service ne fait pas confiance à son appelant) ;
2. applique les règles métier (ex. ne jamais laisser une organisation sans RSSI) ;
3. s'exécute dans une transaction (tout ou rien).

En cas de refus, on lève MembershipError avec un message destiné à l'utilisateur.
"""

from django.core.exceptions import PermissionDenied
from django.db import transaction

from apps.accounts.models import User

from .models import Membership, Nis2Category, Organization, Role
from .permissions import Perm, role_has_permission


class MembershipError(Exception):
    """Erreur métier compréhensible par l'utilisateur (affichée telle quelle)."""


def _require(actor: Membership, permission: Perm) -> None:
    if not actor.is_active or not role_has_permission(actor.role, permission):
        raise PermissionDenied


def _ensure_not_last_rssi(target: Membership) -> None:
    """
    Règle EF-02 CA4 : une organisation garde toujours au moins un RSSI actif.

    select_for_update() verrouille les lignes lues jusqu'à la fin de la
    transaction : deux RSSI qui se retireraient mutuellement au même instant
    ne peuvent pas contourner la règle (condition de concurrence).
    """
    if target.role != Role.RSSI or not target.is_active:
        return
    active_rssi = list(
        Membership.objects.select_for_update().filter(
            organization=target.organization, role=Role.RSSI, is_active=True
        )
    )
    if len(active_rssi) <= 1:
        raise MembershipError(
            "Impossible : l'organisation doit conserver au moins un RSSI actif. "
            "Désignez d'abord un autre RSSI."
        )


@transaction.atomic
def create_organization(
    *,
    name: str,
    first_rssi: User,
    sector: str = "",
    nis2_category: str = Nis2Category.NONE,
) -> Organization:
    """Crée une organisation et désigne son premier RSSI (jamais d'organisation orpheline)."""
    organization = Organization.objects.create(
        name=name, sector=sector, nis2_category=nis2_category
    )
    Membership.objects.create(user=first_rssi, organization=organization, role=Role.RSSI)
    return organization


@transaction.atomic
def add_member(*, actor: Membership, email: str, role: str) -> Membership:
    """Ajoute (ou réactive) un compte EXISTANT dans l'organisation de l'acteur."""
    _require(actor, Perm.ORG_MANAGE_MEMBERS)
    if role not in Role.values:
        raise MembershipError("Rôle inconnu.")

    # iexact : comparaison insensible à la casse ("Alice@x.fr" == "alice@x.fr")
    user = User.objects.filter(email__iexact=email.strip(), is_active=True).first()
    if user is None:
        raise MembershipError(
            "Aucun compte actif ne correspond à cette adresse. "
            "Demandez à l'administrateur de la plateforme de créer le compte."
        )

    membership = Membership.objects.filter(user=user, organization=actor.organization).first()
    if membership and membership.is_active:
        raise MembershipError("Cette personne est déjà membre de l'organisation.")
    if membership:  # ancienne adhésion désactivée : on la réactive
        membership.role = role
        membership.is_active = True
        membership.save(update_fields=["role", "is_active", "updated_at"])
        return membership
    return Membership.objects.create(user=user, organization=actor.organization, role=role)


@transaction.atomic
def change_role(*, actor: Membership, target: Membership, new_role: str) -> Membership:
    """Modifie le rôle d'un membre."""
    _require(actor, Perm.ORG_MANAGE_MEMBERS)
    if target.organization_id != actor.organization_id:
        raise PermissionDenied  # ne devrait jamais arriver : les sélecteurs filtrent déjà
    if target.user_id == actor.user_id:
        raise MembershipError("Vous ne pouvez pas modifier votre propre rôle.")
    if new_role not in Role.values:
        raise MembershipError("Rôle inconnu.")
    if not target.is_active:
        raise MembershipError("Ce membre a été retiré ; ajoutez-le de nouveau pour le réactiver.")
    if new_role != Role.RSSI:
        _ensure_not_last_rssi(target)

    target.role = new_role
    target.save(update_fields=["role", "updated_at"])
    return target


@transaction.atomic
def deactivate_member(*, actor: Membership, target: Membership) -> Membership:
    """
    Retire un membre de l'organisation.

    On DÉSACTIVE l'adhésion au lieu de la supprimer : l'historique (qui a fait
    quoi, et avec quel rôle) est conservé pour la traçabilité.
    """
    _require(actor, Perm.ORG_MANAGE_MEMBERS)
    if target.organization_id != actor.organization_id:
        raise PermissionDenied
    if target.user_id == actor.user_id:
        raise MembershipError("Vous ne pouvez pas vous retirer vous-même de l'organisation.")
    if not target.is_active:
        raise MembershipError("Ce membre a déjà été retiré.")
    _ensure_not_last_rssi(target)

    target.is_active = False
    target.save(update_fields=["is_active", "updated_at"])
    return target
