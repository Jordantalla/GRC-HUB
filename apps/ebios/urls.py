"""
URL des ateliers EBIOS RM, sous /org/<org_id>/etudes/<study_id>/.

Les pages d'éléments sont communes à tous les ateliers (« elements/<type>/... ») :
le type d'élément connaît son atelier.
"""

from django.urls import path

from . import views

app_name = "ebios"

urlpatterns = [
    path("atelier-1/", views.Workshop1View.as_view(), name="workshop1"),
    path("atelier-2/", views.Workshop2View.as_view(), name="workshop2"),
    path("atelier-3/", views.Workshop3View.as_view(), name="workshop3"),
    path("atelier-3/seuils/", views.ThresholdsView.as_view(), name="thresholds"),
    path("atelier-4/", views.Workshop4View.as_view(), name="workshop4"),
    path("atelier-5/", views.Workshop5View.as_view(), name="workshop5"),
    path("atelier-5/mettre-a-jour/", views.RegisterSyncView.as_view(), name="register_sync"),
    path("elements/<slug:kind>/ajouter/", views.ItemCreateView.as_view(), name="item_create"),
    path(
        "elements/<slug:kind>/<uuid:item_id>/modifier/",
        views.ItemUpdateView.as_view(),
        name="item_update",
    ),
    path(
        "elements/<slug:kind>/<uuid:item_id>/supprimer/",
        views.ItemDeleteView.as_view(),
        name="item_delete",
    ),
]
