"""
Sélecteurs : les SEULES fonctions autorisées à lire les organisations et
adhésions depuis les vues.

Pourquoi ? La faille la plus grave pour cette application est l'IDOR
(Insecure Direct Object Reference) : un utilisateur modifie un identifiant
dans l'URL et accède aux données d'une AUTRE organisation (THREAT_MODEL T1/I1).
En centralisant les lectures ici, chacune filtre systématiquement par
utilisateur / organisation : impossible d'oublier le filtre dans une vue.
"""

from django.db.models import QuerySet

from apps.accounts.models import User

from .models import Membership, Organization


def organizations_for_user(user: User) -> QuerySet[Organization]:
    """Organisations (non archivées) dont l'utilisateur est membre actif."""
    return Organization.objects.filter(
        memberships__user=user,
        memberships__is_active=True,
        is_archived=False,
    ).distinct()


def get_active_membership(user: User, organization_id) -> Membership | None:
    """
    Adhésion active de l'utilisateur dans l'organisation demandée, ou None.

    `select_related` charge l'organisation dans la MÊME requête SQL
    (évite une requête supplémentaire plus tard).
    """
    if not user.is_authenticated:
        return None
    return (
        Membership.objects.select_related("organization")
        .filter(
            user=user,
            organization_id=organization_id,
            is_active=True,
            organization__is_archived=False,
        )
        .first()
    )


def members_of(organization: Organization) -> QuerySet[Membership]:
    """Adhésions d'une organisation (actives en premier)."""
    return (
        Membership.objects.select_related("user")
        .filter(organization=organization)
        .order_by("-is_active", "user__email")
    )


def get_membership_in_org(organization: Organization, membership_id) -> Membership | None:
    """Une adhésion PRÉCISE, uniquement si elle appartient à cette organisation."""
    return (
        Membership.objects.select_related("user")
        .filter(organization=organization, id=membership_id)
        .first()
    )
