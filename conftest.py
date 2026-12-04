"""
Fixtures pytest partagées par tous les tests.

Une « fixture » prépare un contexte de test (ex. une organisation avec ses
membres). Un test la reçoit simplement en la nommant en paramètre :
    def test_quelque_chose(org_a): ...
"""

import pytest
from allauth.mfa.totp.internal.auth import TOTP, generate_totp_secret
from django.core.cache import cache

from apps.organizations.models import Role
from apps.organizations.permissions import ROLES_REQUIRING_MFA
from tests.factories import MembershipFactory, OrganizationFactory


@pytest.fixture(autouse=True)
def _clear_cache():
    """Vide le cache entre les tests (il mémorise les tentatives de connexion échouées)."""
    cache.clear()
    yield
    cache.clear()


@pytest.fixture(autouse=True)
def _private_media(settings, tmp_path):
    """Pièces justificatives des tests : dossier temporaire, jamais dans le projet."""
    settings.PRIVATE_MEDIA_ROOT = tmp_path / "private_media"


def enable_totp(user):
    """Active la double authentification TOTP pour un utilisateur de test."""
    TOTP.activate(user, generate_totp_secret())
    return user


@pytest.fixture
def org_a(db):
    """
    Organisation A avec un membre de chaque rôle.
    Le RSSI et l'auditeur ont activé la double authentification (obligatoire pour leur rôle).
    """
    org = OrganizationFactory(name="Organisation A")
    members = {role: MembershipFactory(organization=org, role=role) for role in Role.values}
    for role in ROLES_REQUIRING_MFA:
        enable_totp(members[role].user)
    return org, members


@pytest.fixture
def org_b(db):
    """Organisation B : sert à vérifier le cloisonnement avec l'organisation A."""
    org = OrganizationFactory(name="Organisation B")
    rssi = MembershipFactory(organization=org, role=Role.RSSI)
    enable_totp(rssi.user)
    reader = MembershipFactory(organization=org, role=Role.READER)
    return org, {Role.RSSI: rssi, Role.READER: reader}
