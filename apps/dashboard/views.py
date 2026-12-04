"""Tableau de bord de l'organisation (EF-50) : consultation par tous les membres."""

import uuid

from django.utils import timezone
from django.views.generic import TemplateView

from apps.audits import selectors as audit_selectors
from apps.organizations.access import OrganizationAccessMixin
from apps.organizations.permissions import Perm
from apps.reviews import selectors as review_selectors

from . import selectors


def _uuid_or_none(value):
    try:
        return uuid.UUID(str(value))
    except (TypeError, ValueError):
        return None


class DashboardView(OrganizationAccessMixin, TemplateView):
    required_permission = Perm.ORG_VIEW
    template_name = "dashboard/dashboard.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        studies = selectors.studies(self.organization)
        # ?etude=<id> : uniquement parmi les études de CETTE organisation (sinon ignoré).
        wanted = _uuid_or_none(self.request.GET.get("etude"))
        study = next((s for s in studies if s.pk == wanted), studies[0] if studies else None)
        context.update(
            studies=studies,
            study=study,
            risks=selectors.risk_section(study) if study else None,
            assessments=selectors.compliance_section(self.organization),
            treatment=selectors.treatment_section(self.organization, timezone.localdate()),
            nonconformities=audit_selectors.nonconformity_summary(self.organization),
            reviews=review_selectors.schedule(self.organization, timezone.localdate()),
        )
        return context
