from django.urls import path

from . import views

app_name = "audit_log"

# Inclus sous /org/<org_id>/journal/ (voir config/urls.py)
urlpatterns = [
    path("", views.OrganizationAuditLogView.as_view(), name="organization"),
]
