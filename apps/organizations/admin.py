"""
Administration technique des organisations (réservée à l'administrateur de plateforme).

Créer une organisation depuis l'administration : ajoutez immédiatement au moins
une adhésion RSSI dans le tableau « Adhésions » en bas de la page.
"""

from django.contrib import admin

from .models import Membership, Organization


class MembershipInline(admin.TabularInline):
    model = Membership
    extra = 1
    fields = ("user", "role", "is_active")
    autocomplete_fields = ("user",)


@admin.register(Organization)
class OrganizationAdmin(admin.ModelAdmin):
    list_display = ("name", "sector", "nis2_category", "is_archived", "created_at")
    list_filter = ("nis2_category", "is_archived")
    search_fields = ("name",)
    inlines = [MembershipInline]
    # Pas de suppression depuis l'administration : on archive (ENF-SEC-8).
    actions = None

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Membership)
class MembershipAdmin(admin.ModelAdmin):
    list_display = ("user", "organization", "role", "is_active")
    list_filter = ("role", "is_active", "organization")
    search_fields = ("user__email", "organization__name")

    def has_delete_permission(self, request, obj=None):
        return False
