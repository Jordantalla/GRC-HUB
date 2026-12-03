"""URL de l'atelier 1, sous /org/<org_id>/etudes/<study_id>/atelier-1/."""

from django.urls import path

from . import views

app_name = "ebios"

urlpatterns = [
    path("", views.Workshop1View.as_view(), name="workshop1"),
    path("<slug:kind>/ajouter/", views.ItemCreateView.as_view(), name="item_create"),
    path(
        "<slug:kind>/<uuid:item_id>/modifier/", views.ItemUpdateView.as_view(), name="item_update"
    ),
    path(
        "<slug:kind>/<uuid:item_id>/supprimer/", views.ItemDeleteView.as_view(), name="item_delete"
    ),
]
