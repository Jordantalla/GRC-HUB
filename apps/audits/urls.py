from django.urls import path

from . import views

app_name = "audits"

urlpatterns = [
    path("", views.CampaignListView.as_view(), name="list"),
    path("nouvelle/", views.CampaignCreateView.as_view(), name="create"),
    path("<uuid:campaign_id>/", views.CampaignDetailView.as_view(), name="detail"),
    path("<uuid:campaign_id>/modifier/", views.CampaignUpdateView.as_view(), name="update"),
    path("<uuid:campaign_id>/demarrer/", views.CampaignStartView.as_view(), name="start"),
    path("<uuid:campaign_id>/cloturer/", views.CampaignCloseView.as_view(), name="close"),
    path("<uuid:campaign_id>/archiver/", views.CampaignArchiveView.as_view(), name="archive"),
    path("<uuid:campaign_id>/restaurer/", views.CampaignRestoreView.as_view(), name="restore"),
    path(
        "<uuid:campaign_id>/constats/nouveau/",
        views.FindingCreateView.as_view(),
        name="finding_create",
    ),
    path(
        "<uuid:campaign_id>/constats/<uuid:finding_id>/modifier/",
        views.FindingUpdateView.as_view(),
        name="finding_update",
    ),
    path(
        "<uuid:campaign_id>/constats/<uuid:finding_id>/archiver/",
        views.FindingArchiveView.as_view(),
        name="finding_archive",
    ),
    path(
        "<uuid:campaign_id>/constats/<uuid:finding_id>/restaurer/",
        views.FindingRestoreView.as_view(),
        name="finding_restore",
    ),
]
