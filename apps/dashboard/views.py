"""Tableau de bord de l'organisation (EF-50 ; refonte étape 18b) : tous les membres."""

import uuid

from django.utils import timezone
from django.utils.translation import gettext as _
from django.views.generic import TemplateView

from apps.audits import selectors as audit_selectors
from apps.indicators import collect
from apps.organizations.access import OrganizationAccessMixin
from apps.organizations.permissions import Perm, role_has_permission
from apps.reviews import selectors as review_selectors

from . import attention, kpis, selectors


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
        organization = self.organization
        today = timezone.localdate()
        studies = selectors.studies(organization)
        # ?etude=<id> : uniquement parmi les études de CETTE organisation (sinon ignoré).
        wanted = _uuid_or_none(self.request.GET.get("etude"))
        study = next((s for s in studies if s.pk == wanted), studies[0] if studies else None)

        assessments = selectors.compliance_section(organization)
        treatment = selectors.treatment_section(organization, today)
        nonconformities = audit_selectors.nonconformity_summary(organization)
        reviews = review_selectors.schedule(organization, today)
        to_review, valid_acceptances = selectors.acceptance_situation(organization, today)

        context.update(
            today=today,
            studies=studies,
            study=study,
            risks=selectors.risk_section(study) if study else None,
            assessments=assessments,
            treatment=treatment,
            nonconformities=nonconformities,
            reviews=reviews,
            kpis=kpis.build(
                collect.compute(organization, today),
                selectors.snapshots(organization, kpis.POINTS - 1),
                _("Aujourd'hui"),
            ),
            attention=attention.attention(
                organization,
                overdue_measures=treatment["overdue"],
                overdue_count=treatment["overdue_count"],
                nonconformities=nonconformities["oldest"],
                nonconformity_count=nonconformities["total"],
                reviews=reviews,
                acceptances=to_review,
                assessments=assessments,
                today=today,
            ),
            deadlines=attention.deadlines(
                organization,
                measures=selectors.upcoming_measures(
                    organization, today, attention.HORIZON_DAYS, attention.DEADLINES_SHOWN
                ),
                reviews=reviews,
                acceptances=valid_acceptances,
                campaigns=selectors.active_campaigns(organization),
                today=today,
            ),
            horizon=attention.HORIZON_DAYS,
            activity=None,
        )
        # Fil d'activité : extrait du journal d'audit, donc réservé aux rôles qui
        # peuvent le consulter (même permission que la page « Journal d'audit »).
        if role_has_permission(self.membership.role, Perm.AUDIT_VIEW):
            context["activity"] = selectors.recent_activity(organization)
        return context
