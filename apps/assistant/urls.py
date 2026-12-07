"""URL de l'assistant, sous /org/<org_id>/etudes/<study_id>/controle/."""

from django.urls import path

from . import views

app_name = "assistant"

urlpatterns = [
    path("", views.StudyChecksView.as_view(), name="study"),
]
