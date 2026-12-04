"""URL des livrables, sous /org/<org_id>/livrables/. Format : « pdf » ou « word »."""

from django.urls import path

from . import views

app_name = "exports"

urlpatterns = [
    path(
        "etudes/<uuid:study_id>/registre/<slug:fmt>/",
        views.RiskRegisterExportView.as_view(),
        name="risk_register",
    ),
    path(
        "conformite/<uuid:assessment_id>/soa/<int:number>/<slug:fmt>/",
        views.SoAVersionExportView.as_view(),
        name="soa_version",
    ),
    path(
        "audits/<uuid:campaign_id>/rapport/<slug:fmt>/",
        views.AuditReportExportView.as_view(),
        name="audit_report",
    ),
    path(
        "plan-de-traitement/<slug:fmt>/",
        views.TreatmentPlanExportView.as_view(),
        name="treatment_plan",
    ),
]
