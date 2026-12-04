"""
Matrice des permissions : SOURCE UNIQUE DE VÉRITÉ.

Chaque action protégée possède un nom de permission (ex. "risk.accept").
Chaque rôle reçoit une liste explicite de permissions. Tout ce qui n'est pas
listé est INTERDIT (refus par défaut / « deny by default »).

Cette table reprend docs/REQUIREMENTS.md §3. Pour modifier les droits d'un rôle,
on modifie UNIQUEMENT ce fichier : aucune vérification de rôle ne doit être
écrite ailleurs dans le code (pas de `if membership.role == "RSSI"` dispersés).
"""

from enum import StrEnum

from django.core.exceptions import PermissionDenied

from .models import Membership, Role


class Perm(StrEnum):
    """Liste des permissions. StrEnum évite les fautes de frappe dans les noms."""

    ORG_VIEW = "org.view"
    ORG_MANAGE_MEMBERS = "org.manage_members"
    STUDY_VIEW = "study.view"
    STUDY_EDIT = "study.edit"
    STUDY_VALIDATE = "study.validate"
    STUDY_REVIEW = "study.review"  # revue périodique (EF-90) : RSSI seul
    INDICATORS_RECORD = "indicators.record"  # relevé mensuel des indicateurs (EF-91)
    TREATMENT_EDIT = "treatment.edit"
    ACTION_UPDATE_ASSIGNED = "action.update_assigned"
    RISK_ACCEPT = "risk.accept"
    COMPLIANCE_EDIT = "compliance.edit"
    SOA_VALIDATE = "soa.validate"
    DELIVERABLE_EXPORT = "deliverable.export"
    AUDIT_VIEW = "audit.view"  # journal d'audit (traçabilité), à ne pas confondre avec :
    AUDITS_MANAGE = "audits.manage"  # module d'audit : campagnes, constats, preuves
    AUDITS_EVIDENCE_DOWNLOAD = "audits.evidence_download"  # télécharger les preuves (EF-73)
    # Rapport de campagne (EF-81) : permission DÉDIÉE, pour que l'auditeur exporte son
    # rapport sans recevoir les autres livrables (moindre privilège).
    AUDITS_REPORT_EXPORT = "audits.report_export"


# frozenset = ensemble non modifiable : personne ne peut ajouter une
# permission à un rôle pendant l'exécution du programme.
ROLE_PERMISSIONS: dict[str, frozenset[Perm]] = {
    Role.RSSI: frozenset(Perm),  # le RSSI possède toutes les permissions
    Role.RISK_MANAGER: frozenset(
        {
            Perm.ORG_VIEW,
            Perm.STUDY_VIEW,
            Perm.STUDY_EDIT,
            Perm.TREATMENT_EDIT,
            Perm.ACTION_UPDATE_ASSIGNED,
            Perm.COMPLIANCE_EDIT,
            Perm.INDICATORS_RECORD,
            Perm.DELIVERABLE_EXPORT,
            Perm.AUDITS_EVIDENCE_DOWNLOAD,
            Perm.AUDITS_REPORT_EXPORT,
        }
    ),
    Role.CONTRIBUTOR: frozenset(
        {
            Perm.ORG_VIEW,
            Perm.STUDY_VIEW,
            Perm.ACTION_UPDATE_ASSIGNED,
        }
    ),
    # Auditeur : gère les audits, consulte le reste en lecture seule (EF-70 CA2),
    # journal d'audit compris (EF-70 CA4, décision R3 de la recette V2).
    Role.AUDITOR: frozenset(
        {
            Perm.ORG_VIEW,
            Perm.STUDY_VIEW,
            Perm.AUDIT_VIEW,
            Perm.AUDITS_MANAGE,
            Perm.AUDITS_EVIDENCE_DOWNLOAD,
            Perm.AUDITS_REPORT_EXPORT,
        }
    ),
    Role.READER: frozenset(
        {
            Perm.ORG_VIEW,
            Perm.STUDY_VIEW,
            Perm.DELIVERABLE_EXPORT,
            Perm.AUDITS_REPORT_EXPORT,
        }
    ),
}

# Rôles pour lesquels la double authentification est OBLIGATOIRE (EF-01 CA2).
# L'auditeur aussi (EF-70 CA3) : il accède aux preuves, souvent sensibles.
ROLES_REQUIRING_MFA: frozenset[str] = frozenset({Role.RSSI, Role.AUDITOR})


def role_has_permission(role: str, permission: Perm) -> bool:
    """Vrai si le rôle possède la permission. Rôle inconnu -> refus."""
    return permission in ROLE_PERMISSIONS.get(role, frozenset())


def require_permission(actor: Membership, permission: Perm) -> None:
    """
    Vérification utilisée par les SERVICES (défense en profondeur) : même si la vue
    a déjà contrôlé l'accès, un service ne fait pas confiance à son appelant.
    """
    if not actor.is_active or not role_has_permission(actor.role, permission):
        raise PermissionDenied
