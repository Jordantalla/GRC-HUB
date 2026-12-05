"""
« À traiter » et « Prochaines échéances » du tableau de bord (étape 18b).

FONCTIONS PURES : elles reçoivent des objets déjà lus (selectors.py, filtrés par
organisation) et les mettent en forme. Aucune règle nouvelle : chaque élément reprend
un état déjà calculé ailleurs (retard d'une mesure, suivi d'une non-conformité, état
d'une revue ou d'une acceptation, avancement d'une évaluation).

Le lien de chaque élément mène à la page de l'objet : c'est elle qui vérifie les droits
et propose les actions permises. Le tableau de bord ne donne aucun droit nouveau.
"""

import datetime
from dataclasses import dataclass

from django.urls import reverse
from django.utils.translation import gettext as _
from django.utils.translation import ngettext

from apps.audits.models import CampaignStatus, NcStatus
from apps.reviews.rules import ReviewState
from apps.treatment.rules import AcceptanceState

SHOWN = 8  # éléments « À traiter » affichés
HORIZON_DAYS = 90  # fenêtre de l'échéancier
DEADLINES_SHOWN = 6

# Ordre d'urgence : en retard, puis à surveiller, puis à poursuivre.
BAD, WARN, INFO = "bad", "warn", "info"
TONE_ORDER = {BAD: 0, WARN: 1, INFO: 2}


@dataclass(frozen=True)
class Item:
    tone: str  # BAD, WARN ou INFO : repère visuel, toujours doublé d'un texte (status)
    icon: str  # identifiant du symbole SVG (templates/includes/icons.html)
    title: str
    reference: str
    context: str
    status: str
    url: str
    sort_date: datetime.date


@dataclass(frozen=True)
class Attention:
    total: int  # nombre réel d'éléments, même si tous ne sont pas affichés
    items: list[Item]

    @property
    def hidden(self) -> int:
        return self.total - len(self.items)


@dataclass(frozen=True)
class Deadline:
    date: datetime.date
    title: str
    context: str
    url: str


def _url(name: str, organization, **kwargs) -> str:
    return reverse(name, kwargs={"org_id": organization.id, **kwargs})


def attention(
    organization,
    *,
    overdue_measures: list,
    overdue_count: int,
    nonconformities: list,
    nonconformity_count: int,
    reviews: list,
    acceptances: list,
    assessments: list,
    today: datetime.date,
) -> Attention:
    """
    Éléments qui demandent une action, le plus urgent d'abord.

    overdue_measures et nonconformities peuvent être tronqués (les plus anciens) :
    overdue_count et nonconformity_count donnent leur nombre réel.
    acceptances : couples (risque, état) déjà évalués par treatment.rules.
    """
    items = []
    for measure in overdue_measures:
        items.append(
            Item(
                BAD,
                "i-clock",
                measure.title,
                measure.reference,
                _("Mesure · %(owner)s") % {"owner": measure.owner.user.get_full_name()},
                ngettext(
                    "En retard de %(days)s jour",
                    "En retard de %(days)s jours",
                    measure.overdue_days,
                )
                % {"days": measure.overdue_days},
                _url("treatment:detail", organization, measure_id=measure.id),
                measure.due_date,
            )
        )
    for finding in nonconformities:
        defined = finding.nc_status == NcStatus.ACTION_DEFINED
        items.append(
            Item(
                INFO if defined else WARN,
                "i-flag",
                _("Vérifier l'efficacité de l'action corrective")
                if defined
                else _("Définir l'action corrective"),
                finding.reference,
                f"{finding.title} · {finding.campaign.name}",
                NcStatus(finding.nc_status).label,
                _url(
                    "audits:nc_detail",
                    organization,
                    campaign_id=finding.campaign_id,
                    finding_id=finding.id,
                ),
                finding.campaign.planned_start,
            )
        )
    review_count = 0
    for row in reviews:
        if row.state == ReviewState.UP_TO_DATE:
            continue
        review_count += 1
        items.append(
            Item(
                BAD if row.state == ReviewState.OVERDUE else WARN,
                "i-risk",
                _("Revue périodique de l'étude"),
                "",
                str(row.study),
                _("%(state)s · échéance %(due)s")
                % {"state": row.state_label, "due": f"{row.due:%d/%m/%Y}"},
                _url("reviews:list", organization, study_id=row.study.id),
                row.due,
            )
        )
    for risk, state in acceptances:
        items.append(
            Item(
                WARN,
                "i-stamp",
                _("Réexaminer l'acceptation du risque"),
                risk.reference,
                f"{risk.name} · {risk.study}",
                AcceptanceState.LABELS[state],
                _url("treatment:acceptance_detail", organization, risk_id=risk.id),
                today,
            )
        )
    incomplete = [a for a in assessments if a.summary.assessed < a.summary.total]
    for assessment in incomplete:
        remaining = assessment.summary.total - assessment.summary.assessed
        items.append(
            Item(
                INFO,
                "i-shield",
                ngettext(
                    "%(count)s exigence reste à évaluer",
                    "%(count)s exigences restent à évaluer",
                    remaining,
                )
                % {"count": remaining},
                "",
                assessment.name,
                _("%(assessed)s / %(total)s évaluées")
                % {"assessed": assessment.summary.assessed, "total": assessment.summary.total},
                _url("compliance:detail", organization, assessment_id=assessment.id),
                today,
            )
        )
    items.sort(key=lambda item: (TONE_ORDER[item.tone], item.sort_date))
    total = overdue_count + nonconformity_count + review_count + len(acceptances) + len(incomplete)
    return Attention(total=total, items=items[:SHOWN])


def deadlines(
    organization,
    *,
    measures: list,
    reviews: list,
    acceptances: list,
    campaigns: list,
    today: datetime.date,
) -> list[Deadline]:
    """
    Échéances des HORIZON_DAYS prochains jours (aujourd'hui compris), la plus proche
    d'abord. Les échéances dépassées ne sont pas ici : elles sont dans « À traiter ».

    acceptances : acceptations en vigueur (risque, date de revue).
    """
    end = today + datetime.timedelta(days=HORIZON_DAYS)

    def within(day) -> bool:
        return day is not None and today <= day <= end

    result = []
    for measure in measures:
        if within(measure.due_date):
            result.append(
                Deadline(
                    measure.due_date,
                    _("Échéance de %(ref)s") % {"ref": measure.reference},
                    measure.title,
                    _url("treatment:detail", organization, measure_id=measure.id),
                )
            )
    for row in reviews:
        if within(row.due):
            result.append(
                Deadline(
                    row.due,
                    _("Revue périodique"),
                    str(row.study),
                    _url("reviews:list", organization, study_id=row.study.id),
                )
            )
    for risk, review_date in acceptances:
        if within(review_date):
            result.append(
                Deadline(
                    review_date,
                    _("Réexamen de l'acceptation de %(ref)s") % {"ref": risk.reference},
                    risk.name,
                    _url("treatment:acceptance_detail", organization, risk_id=risk.id),
                )
            )
    for campaign in campaigns:
        url = _url("audits:detail", organization, campaign_id=campaign.id)
        if within(campaign.planned_start) and campaign.status == CampaignStatus.PLANNED:
            result.append(
                Deadline(campaign.planned_start, _("Début de l'audit"), campaign.name, url)
            )
        if within(campaign.planned_end):
            result.append(
                Deadline(campaign.planned_end, _("Fin prévue de l'audit"), campaign.name, url)
            )
    result.sort(key=lambda deadline: deadline.date)
    return result[:DEADLINES_SHOWN]
