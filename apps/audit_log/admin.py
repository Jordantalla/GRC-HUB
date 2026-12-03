"""
Consultation du journal d'audit par l'administrateur de plateforme : LECTURE SEULE.
Aucun bouton d'ajout, de modification ou de suppression.
"""

from django.contrib import admin

from .models import AuditEvent


@admin.register(AuditEvent)
class AuditEventAdmin(admin.ModelAdmin):
    list_display = (
        "sequence",
        "occurred_at",
        "action",
        "actor_email",
        "organization",
        "ip_address",
    )
    list_filter = ("action", "organization")
    search_fields = ("actor_email", "target_repr")
    date_hierarchy = "occurred_at"
    list_select_related = ("organization",)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False  # l'écran de détail reste consultable (permission « voir »)

    def has_delete_permission(self, request, obj=None):
        return False
