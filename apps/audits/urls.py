from django.urls import path

from . import views

app_name = "audits"

urlpatterns = [
    path("", views.CampaignListView.as_view(), name="list"),
    path("nouvelle/", views.CampaignCreateView.as_view(), name="create"),
    path("non-conformites/", views.NonconformityListView.as_view(), name="nc_list"),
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
    path(
        "<uuid:campaign_id>/preuves/nouvelle/",
        views.EvidenceCreateView.as_view(),
        name="evidence_create",
    ),
    path(
        "<uuid:campaign_id>/preuves/<uuid:evidence_id>/telecharger/",
        views.EvidenceDownloadView.as_view(),
        name="evidence_download",
    ),
    path(
        "<uuid:campaign_id>/preuves/<uuid:evidence_id>/retirer/",
        views.EvidenceArchiveView.as_view(),
        name="evidence_archive",
    ),
    path(
        "<uuid:campaign_id>/preuves/<uuid:evidence_id>/restaurer/",
        views.EvidenceRestoreView.as_view(),
        name="evidence_restore",
    ),
    path(
        "<uuid:campaign_id>/constats/<uuid:finding_id>/suivi/",
        views.NonconformityDetailView.as_view(),
        name="nc_detail",
    ),
    path(
        "<uuid:campaign_id>/constats/<uuid:finding_id>/suivi/action-corrective/",
        views.CorrectiveActionView.as_view(),
        name="nc_action",
    ),
    path(
        "<uuid:campaign_id>/constats/<uuid:finding_id>/suivi/creer-mesure/",
        views.NonconformityMeasureCreateView.as_view(),
        name="nc_create_measure",
    ),
    path(
        "<uuid:campaign_id>/constats/<uuid:finding_id>/suivi/clore/",
        views.NonconformityCloseView.as_view(),
        name="nc_close",
    ),
]
