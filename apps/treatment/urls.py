from django.urls import path

from . import views

app_name = "treatment"

urlpatterns = [
    path("", views.PlanView.as_view(), name="plan"),
    path("mes-actions/", views.MyActionsView.as_view(), name="my_actions"),
    path("nouvelle/", views.MeasureCreateView.as_view(), name="create"),
    path("<uuid:measure_id>/", views.MeasureDetailView.as_view(), name="detail"),
    path("<uuid:measure_id>/modifier/", views.MeasureUpdateView.as_view(), name="update"),
    path("<uuid:measure_id>/avancement/", views.MeasureProgressView.as_view(), name="progress"),
    path("<uuid:measure_id>/archiver/", views.MeasureArchiveView.as_view(), name="archive"),
    path(
        "<uuid:measure_id>/restaurer/",
        views.MeasureArchiveView.as_view(archived=False),
        name="restore",
    ),
]
