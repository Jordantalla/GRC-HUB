"""
URL des études de risques, toutes sous /org/<org_id>/etudes/.
<uuid:...> : tout identifiant qui n'est pas un UUID valide donne une erreur 404.
"""

from django.urls import path

from . import views

app_name = "risk_core"

urlpatterns = [
    path("", views.StudyListView.as_view(), name="list"),
    path("nouvelle/", views.StudyCreateView.as_view(), name="create"),
    path("<uuid:study_id>/", views.StudyDetailView.as_view(), name="detail"),
    path("<uuid:study_id>/modifier/", views.StudyUpdateView.as_view(), name="update"),
    path("<uuid:study_id>/echelles/", views.StudyScalesView.as_view(), name="scales"),
    path("<uuid:study_id>/demarrer/", views.StudyStartView.as_view(), name="start"),
    path("<uuid:study_id>/valider/", views.StudyValidateView.as_view(), name="validate"),
    path(
        "<uuid:study_id>/nouvelle-version/", views.StudyNewVersionView.as_view(), name="new_version"
    ),
    path("<uuid:study_id>/archiver/", views.StudyArchiveView.as_view(), name="archive"),
    path("<uuid:study_id>/restaurer/", views.StudyRestoreView.as_view(), name="restore"),
    path("<uuid:study_id>/registre/", views.RegisterView.as_view(), name="register"),
    path(
        "<uuid:study_id>/registre/<uuid:risk_id>/modifier/",
        views.RiskUpdateView.as_view(),
        name="risk_update",
    ),
]
