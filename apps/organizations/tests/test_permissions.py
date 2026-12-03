"""
Tests de la matrice des permissions.

Ces tests reprennent la matrice de docs/REQUIREMENTS.md §3 sous forme de
tableau INDÉPENDANT du code : si quelqu'un modifie permissions.py par erreur,
le test échoue. (On ne teste pas le code avec lui-même.)
"""

import pytest

from apps.organizations.models import Role
from apps.organizations.permissions import Perm, role_has_permission

R, M, C, L = Role.RSSI, Role.RISK_MANAGER, Role.CONTRIBUTOR, Role.READER

# permission -> rôles autorisés (copie de la matrice des exigences)
EXPECTED = {
    Perm.ORG_VIEW: {R, M, C, L},
    Perm.ORG_MANAGE_MEMBERS: {R},
    Perm.STUDY_VIEW: {R, M, C, L},
    Perm.STUDY_EDIT: {R, M},
    Perm.STUDY_VALIDATE: {R},
    Perm.TREATMENT_EDIT: {R, M},
    Perm.ACTION_UPDATE_ASSIGNED: {R, M, C},
    Perm.RISK_ACCEPT: {R},
    Perm.COMPLIANCE_EDIT: {R, M},
    Perm.SOA_VALIDATE: {R},
    Perm.DELIVERABLE_EXPORT: {R, M, L},
    Perm.AUDIT_VIEW: {R},
}


def test_chaque_permission_est_couverte_par_le_test():
    assert set(EXPECTED) == set(Perm)


# parametrize : pytest exécute ce test une fois pour CHAQUE couple (rôle, permission).
@pytest.mark.parametrize("permission", list(Perm))
@pytest.mark.parametrize("role", Role.values)
def test_matrice_des_permissions(role, permission):
    assert role_has_permission(role, permission) == (role in EXPECTED[permission])


def test_un_role_inconnu_n_a_aucune_permission():
    assert not any(role_has_permission("PIRATE", p) for p in Perm)


def test_seul_le_rssi_peut_accepter_un_risque():
    autorises = {role for role in Role.values if role_has_permission(role, Perm.RISK_ACCEPT)}
    assert autorises == {Role.RSSI}
