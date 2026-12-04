from django.urls import path

from . import views

app_name = "compliance"

urlpatterns = [
    path("", views.AssessmentListView.as_view(), name="list"),
    path("referentiels/", views.FrameworkCatalogueView.as_view(), name="frameworks"),
    path("nouvelle/", views.AssessmentCreateView.as_view(), name="create"),
    path("<uuid:assessment_id>/", views.AssessmentDetailView.as_view(), name="detail"),
    path("<uuid:assessment_id>/modifier/", views.AssessmentUpdateView.as_view(), name="update"),
    path("<uuid:assessment_id>/archiver/", views.AssessmentArchiveView.as_view(), name="archive"),
    path(
        "<uuid:assessment_id>/restaurer/",
        views.AssessmentArchiveView.as_view(archived=False),
        name="restore",
    ),
    path(
        "<uuid:assessment_id>/exigences/<uuid:item_id>/",
        views.ItemUpdateView.as_view(),
        name="item",
    ),
    path(
        "<uuid:assessment_id>/exigences/<uuid:item_id>/creer-mesure/",
        views.CreateMeasureView.as_view(),
        name="create_measure",
    ),
    path(
        "<uuid:assessment_id>/correspondances/reprendre/",
        views.ApplySuggestionsView.as_view(),
        name="apply_suggestions",
    ),
    path("<uuid:assessment_id>/soa/", views.SoAView.as_view(), name="soa"),
    path("<uuid:assessment_id>/soa/valider/", views.SoAValidateView.as_view(), name="soa_validate"),
    path(
        "<uuid:assessment_id>/soa/v<int:number>/",
        views.SoAVersionView.as_view(),
        name="soa_version",
    ),
]
