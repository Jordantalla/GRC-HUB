"""
Revue périodique d'une étude (EF-90) : permission → verrou → liste blanche → règles
→ enregistrement (ajout seul) → journal d'audit, dans une seule transaction.
"""

from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext as _

from apps.audit_log.models import AuditAction
from apps.audit_log.services import record_event
from apps.i18n import reference_language
from apps.locking import lock_one
from apps.organizations.models import Membership
from apps.organizations.permissions import Perm, require_permission
from apps.risk_core.models import RiskStudy

from . import rules, selectors
from .models import ReviewConclusion, StudyReview

REVIEW_FIELDS = (
    "review_date",
    "participants",
    "context_changes",
    "conclusion",
    "summary",
    "next_review_date",
)


class ReviewError(Exception):
    """Revue refusée ; le message est destiné à l'utilisateur."""


def _situation(study: RiskStudy, today) -> dict:
    """Instantané conservé avec la revue : libellés dans la langue de référence."""
    with reference_language():
        return selectors.situation(study, today)


@transaction.atomic
def record_review(*, actor: Membership, study: RiskStudy, data: dict) -> StudyReview:
    require_permission(actor, Perm.STUDY_REVIEW)
    # Verrou : l'étude ne change pas d'état (archivage, nouvelle version validée)
    # pendant l'enregistrement de sa revue.
    study = lock_one(RiskStudy.objects.filter(pk=study.pk, organization_id=actor.organization_id))
    if study is None:
        raise PermissionDenied
    if not selectors.is_reference(study):
        raise ReviewError(
            _(
                "Seule une étude de référence se revoit : validée, non archivée et sans version "
                "suivante validée."
            )
        )
    data = {key: data[key] for key in REVIEW_FIELDS if key in data}  # liste blanche
    today = timezone.localdate()
    try:
        rules.check_dates(
            review_date=data.get("review_date"),
            next_review_date=data.get("next_review_date"),
            validated_on=timezone.localtime(study.validated_at).date(),
            today=today,
        )
        participants = rules.check_text(data.get("participants"), _("Participants"))
        summary = rules.check_text(data.get("summary"), _("Synthèse et décisions"))
    except rules.ReviewRuleError as error:
        raise ReviewError(str(error)) from error
    conclusion = data.get("conclusion")
    if conclusion not in ReviewConclusion.values:
        raise ReviewError(_("Choisissez la conclusion de la revue."))
    context_changes = data.get("context_changes") or ""
    if not isinstance(context_changes, str):
        raise ReviewError(_("Évolutions du contexte : texte attendu."))

    review = StudyReview.objects.create(
        organization_id=actor.organization_id,
        study=study,
        review_date=data["review_date"],
        participants=participants,
        context_changes=context_changes.strip(),
        conclusion=conclusion,
        summary=summary,
        next_review_date=data["next_review_date"],
        snapshot=_situation(study, today),
        recorded_by=actor.user,
    )
    record_event(
        action=AuditAction.STUDY_REVIEWED,
        actor=actor.user,
        organization=actor.organization,
        target=study,
        target_repr=str(study),
        changes={
            "revue": f"{review.review_date:%d/%m/%Y}",
            "conclusion": ReviewConclusion(review.conclusion).label,
            "prochaine revue": f"{review.next_review_date:%d/%m/%Y}",
        },
    )
    return review
