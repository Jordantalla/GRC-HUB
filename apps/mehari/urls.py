"""URL du module MEHARI, sous /org/<org_id>/etudes/<study_id>/mehari/."""

from django.urls import path

from . import views

app_name = "mehari"

urlpatterns = [
    path("", views.ScenarioListView.as_view(), name="scenarios"),
    path("ajouter/", views.ScenarioCreateView.as_view(), name="create"),
    path("<uuid:scenario_id>/modifier/", views.ScenarioUpdateView.as_view(), name="update"),
    path("<uuid:scenario_id>/supprimer/", views.ScenarioDeleteView.as_view(), name="delete"),
]
