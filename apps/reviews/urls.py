"""URL des revues, sous /org/<org_id>/etudes/<study_id>/revues/."""

from django.urls import path

from . import views

app_name = "reviews"

urlpatterns = [
    path("", views.ReviewListView.as_view(), name="list"),
    path("nouvelle/", views.ReviewCreateView.as_view(), name="create"),
]
