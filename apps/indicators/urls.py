"""URL des indicateurs, sous /org/<org_id>/indicateurs/."""

from django.urls import path

from . import views

app_name = "indicators"

urlpatterns = [
    path("", views.IndicatorsView.as_view(), name="index"),
    path("releve/", views.SnapshotCreateView.as_view(), name="record"),
]
