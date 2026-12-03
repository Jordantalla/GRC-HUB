"""
Services de l'application « comptes ».

Un « service » regroupe une règle métier dans une fonction, indépendamment
des pages web. Avantages : la même logique est réutilisée partout (interface,
commandes, tests) et elle se teste facilement.
"""

from allauth.account.models import EmailAddress
from django.db import transaction

from .models import User


@transaction.atomic  # tout ou rien : l'utilisateur ET son adresse, ou aucun des deux
def create_user(
    *,
    email: str,
    password: str | None,
    full_name: str = "",
    email_verified: bool = False,
) -> User:
    """
    Crée un compte et enregistre son adresse e-mail auprès d'allauth.

    `email_verified=True` est réservé aux comptes créés par un administrateur ou
    par le jeu de démonstration : l'adresse est alors considérée comme confirmée.
    Sinon, l'utilisateur devra confirmer son adresse à la première connexion.

    Le `*` dans la signature oblige à nommer les arguments à l'appel
    (create_user(email=..., password=...)) : c'est plus lisible et évite
    d'inverser deux paramètres par erreur.
    """
    user = User.objects.create_user(email=email, password=password, full_name=full_name)
    EmailAddress.objects.create(user=user, email=user.email, primary=True, verified=email_verified)
    return user
