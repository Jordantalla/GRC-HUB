"""
Vues de la revue périodique (EF-90). Fines : autorisation (mixin) → formulaire → service.
Consultation : tous les membres (study.view) ; enregistrement : RSSI (study.review).
"""

from django.contrib import messages
from django.http import HttpResponseRedirect
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext as _
from django.views.generic import FormView, TemplateView

from apps.organizations.permissions import Perm
from apps.risk_core.views import StudyMixin

from . import rules, selectors, services
from .forms import ReviewForm


def reviews_url(study) -> str:
    return reverse("reviews:list", kwargs={"org_id": study.organization_id, "study_id": study.id})


class _ReviewMixin(StudyMixin):
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        study = context["study"]
        today = timezone.localdate()
        reference = selectors.is_reference(study)
        context.update(
            is_reference=reference,
            schedule=selectors.schedule_for(study, today) if reference else None,
            to_review=selectors.acceptances_to_review(study, today) if reference else [],
        )
        return context


class ReviewListView(_ReviewMixin, TemplateView):
    required_permission = Perm.STUDY_VIEW
    template_name = "reviews/review_list.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["reviews"] = list(selectors.reviews_of(context["study"]))
        return context


class ReviewCreateView(_ReviewMixin, FormView):
    required_permission = Perm.STUDY_REVIEW
    template_name = "reviews/review_form.html"
    form_class = ReviewForm

    def get(self, request, *args, **kwargs):
        if not selectors.is_reference(self.get_study()):
            messages.info(
                request,
                _(
                    "Seule une étude de référence se revoit : validée, non archivée et sans "
                    "version suivante validée."
                ),
            )
            return HttpResponseRedirect(reviews_url(self.get_study()))
        return super().get(request, *args, **kwargs)

    def get_initial(self):
        today = timezone.localdate()
        return {
            "review_date": today,
            "next_review_date": rules.add_months(today, rules.DEFAULT_INTERVAL_MONTHS),
        }

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["cancel_url"] = reviews_url(context["study"])
        return context

    def form_valid(self, form):
        study = self.get_study()
        try:
            review = services.record_review(
                actor=self.membership, study=study, data=form.cleaned_data
            )
        except services.ReviewError as error:
            form.add_error(None, str(error))
            return self.form_invalid(form)
        messages.success(
            self.request,
            _("Revue du %(date)s enregistrée. Prochaine revue le %(next)s.")
            % {
                "date": f"{review.review_date:%d/%m/%Y}",
                "next": f"{review.next_review_date:%d/%m/%Y}",
            },
        )
        return HttpResponseRedirect(reviews_url(study))
