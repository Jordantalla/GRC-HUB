"""
URL de l'application « organisations ».

<uuid:org_id> : Django refuse automatiquement (404) tout ce qui n'est pas un UUID
valide — première validation de l'entrée, avant même d'arriver dans la vue.
"""

from django.urls import path

from . import views

app_name = "organizations"  # permet d'écrire reverse("organizations:list")

urlpatterns = [
    path("", views.OrganizationListView.as_view(), name="list"),
    path("<uuid:org_id>/", views.OrganizationHomeView.as_view(), name="home"),
    path("<uuid:org_id>/membres/", views.MemberListView.as_view(), name="members"),
    path("<uuid:org_id>/membres/ajouter/", views.MemberAddView.as_view(), name="member_add"),
    path(
        "<uuid:org_id>/membres/<uuid:membership_id>/role/",
        views.MemberRoleUpdateView.as_view(),
        name="member_role",
    ),
    path(
        "<uuid:org_id>/membres/<uuid:membership_id>/retirer/",
        views.MemberDeactivateView.as_view(),
        name="member_deactivate",
    ),
]
