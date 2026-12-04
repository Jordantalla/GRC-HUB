"""
Tests de la matrice des permissions.

Ces tests reprennent la matrice de docs/REQUIREMENTS.md §3 sous forme de
tableau INDÉPENDANT du code : si quelqu'un modifie permissions.py par erreur,
le test échoue. (On ne teste pas le code avec lui-même.)
"""

import pytest

from apps.organizations.models import Role
from apps.organizations.permissions import ROLES_REQUIRING_MFA, Perm, role_has_permission

R, M, C, A, L = Role.RSSI, Role.RISK_MANAGER, Role.CONTRIBUTOR, Role.AUDITOR, Role.READER

# permission -> rôles autorisés (copie de la matrice des exigences)
EXPECTED = {
    Perm.ORG_VIEW: {R, M, C, A, L},
    Perm.ORG_MANAGE_MEMBERS: {R},
    Perm.STUDY_VIEW: {R, M, C, A, L},
    Perm.STUDY_EDIT: {R, M},
    Perm.STUDY_VALIDATE: {R},
    Perm.STUDY_REVIEW: {R},  # EF-90 CA8
    Perm.INDICATORS_RECORD: {R, M},  # EF-91 CA3
    Perm.TREATMENT_EDIT: {R, M},
    Perm.ACTION_UPDATE_ASSIGNED: {R, M, C},
    Perm.RISK_ACCEPT: {R},
    Perm.COMPLIANCE_EDIT: {R, M},
    Perm.SOA_VALIDATE: {R},
    Perm.DELIVERABLE_EXPORT: {R, M, L},
    Perm.AUDIT_VIEW: {R, A},  # R3 : l'auditeur consulte les traces
    Perm.AUDITS_MANAGE: {R, A},
    Perm.AUDITS_EVIDENCE_DOWNLOAD: {R, M, A},
    Perm.AUDITS_REPORT_EXPORT: {R, M, A, L},  # EF-81 : pas le contributeur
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


def test_double_authentification_obligatoire_pour_rssi_et_auditeur():
    """EF-01 CA2 et EF-70 CA3."""
    assert ROLES_REQUIRING_MFA == {Role.RSSI, Role.AUDITOR}
