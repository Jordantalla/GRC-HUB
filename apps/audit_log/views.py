"""Page « Journal d'audit » d'une organisation (RSSI et auditeur, en lecture seule)."""

from django.views.generic import ListView

from apps.i18n import reference_language
from apps.organizations.access import OrganizationAccessMixin
from apps.organizations.models import Role
from apps.organizations.permissions import Perm

from .models import AuditEvent

ROLE_LABELS = dict(Role.choices)


def describe_changes(event: AuditEvent) -> str:
    """Transforme les détails techniques (codes) en phrase lisible.

    Toujours dans la langue de référence, comme les détails enregistrés : une phrase
    ne mélange pas « Rôle : » en français et un libellé de rôle traduit.
    """
    with reference_language():
        return str(_describe(event.changes or {}))


def _describe(changes: dict) -> str:
    if "avant" in changes and "apres" in changes:
        before = ROLE_LABELS.get(changes["avant"], changes["avant"])
        after = ROLE_LABELS.get(changes["apres"], changes["apres"])
        return f"{before} → {after}"
    if "role" in changes:
        return f"Rôle : {ROLE_LABELS.get(changes['role'], changes['role'])}"
    if "registre" in changes:
        return changes["registre"]
    if "acceptation" in changes:
        return changes["acceptation"]
    if "conformite" in changes:
        return changes["conformite"]
    if "premier_rssi" in changes:
        return f"Premier RSSI : {changes['premier_rssi']}"
    element = f"{changes['element'].capitalize()} — " if "element" in changes else ""
    if "preuve" in changes:
        target = f" (constat {changes['constat']})" if "constat" in changes else ""
        return f"{element}{changes['preuve']} — {changes['fichier']}{target}"
    if "constat" in changes:
        details = [changes["statut"]] if "statut" in changes else []
        if changes.get("mesures"):
            details.append("mesures : " + ", ".join(changes["mesures"]))
        return element + changes["constat"] + "".join(f" — {d}" for d in details)
    if "champs" in changes:
        return element + "Modifié : " + ", ".join(changes["champs"])
    if "avancement" in changes:
        return f"{element}Statut : {changes['statut']}, avancement {changes['avancement']} %"
    if changes.get("risques"):
        return element + "Risques couverts : " + ", ".join(changes["risques"])
    if element:
        return element.removesuffix(" — ")
    if "statut" in changes:
        return f"Statut : {changes['statut']}"
    if "version_precedente" in changes:
        return f"Version {changes['version']} (à partir de la v{changes['version_precedente']})"
    if "version" in changes:
        return f"Version {changes['version']}"
    return ""


class OrganizationAuditLogView(OrganizationAccessMixin, ListView):
    required_permission = Perm.AUDIT_VIEW
    template_name = "audit_log/organization_audit_log.html"
    context_object_name = "events"
    paginate_by = 25  # pagination : on ne charge jamais tout le journal d'un coup

    def get_queryset(self):
        # Uniquement les événements DE CETTE organisation (cloisonnement).
        # L'adresse IP et le navigateur ne sont volontairement pas affichés ici
        # (minimisation des données personnelles) : réservés à l'administration.
        return (
            AuditEvent.objects.filter(organization=self.organization)
            .only("sequence", "occurred_at", "actor_email", "action", "target_repr", "changes")
            .order_by("-sequence")
        )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["rows"] = [(event, describe_changes(event)) for event in context["events"]]
        return context
