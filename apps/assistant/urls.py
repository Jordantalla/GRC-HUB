"""URL de l'assistant, sous /org/<org_id>/etudes/<study_id>/."""

from django.urls import path

from . import views

app_name = "assistant"

urlpatterns = [
    path("controle/", views.StudyChecksView.as_view(), name="study"),
    path("contexte/", views.StudyContextView.as_view(), name="context"),
]
