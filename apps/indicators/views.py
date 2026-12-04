"""
Page « Indicateurs » (EF-91) : valeurs actuelles, historique des relevés, évolution.
Consultation : tous les membres (org.view) ; relevé : indicators.record.
"""

from dataclasses import dataclass

from django.contrib import messages
from django.http import HttpResponseRedirect
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext as _
from django.views import View
from django.views.generic import TemplateView

from apps.organizations.access import OrganizationAccessMixin
from apps.organizations.permissions import Perm

from . import collect, rules, services
from .definitions import INDICATORS, Indicator
from .models import IndicatorSnapshot

HISTORY = 6  # relevés affichés (CA4)


@dataclass(frozen=True)
class Row:
    indicator: Indicator
    current: str
    history: list[str]
    evolution: rules.Evolution
    delta: str


def indicators_url(organization) -> str:
    return reverse("indicators:index", kwargs={"org_id": organization.id})


class IndicatorsView(OrganizationAccessMixin, TemplateView):
    required_permission = Perm.ORG_VIEW
    template_name = "indicators/indicators.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        today = timezone.localdate()
        current = collect.compute(self.organization, today)
        snapshots = list(
            IndicatorSnapshot.objects.filter(organization=self.organization).order_by("-period")[
                :HISTORY
            ]
        )[::-1]  # du plus ancien au plus récent
        last = snapshots[-1] if snapshots else None
        rows = []
        for indicator in INDICATORS:
            previous = last.values.get(indicator.code) if last else None
            evolution = rules.evolution(indicator, previous, current[indicator.code])
            rows.append(
                Row(
                    indicator=indicator,
                    current=rules.display(indicator, current[indicator.code]),
                    history=[
                        rules.display(indicator, s.values.get(indicator.code)) for s in snapshots
                    ],
                    evolution=evolution,
                    delta=rules.format_delta(indicator, evolution.delta),
                )
            )
        context.update(
            rows=rows,
            snapshots=snapshots,
            last=last,
            month_recorded=bool(last and last.period == rules.month_of(today)),
            today=today,
        )
        return context


class SnapshotCreateView(OrganizationAccessMixin, View):
    required_permission = Perm.INDICATORS_RECORD
    http_method_names = ["post"]

    def post(self, request, *args, **kwargs):
        try:
            snapshot = services.record_snapshot(actor=self.membership)
        except services.SnapshotError as error:
            messages.error(request, str(error))
        else:
            messages.success(
                request,
                _("Relevé de %(period)s enregistré.") % {"period": f"{snapshot.period:%m/%Y}"},
            )
        return HttpResponseRedirect(indicators_url(self.organization))
