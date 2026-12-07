"""
Règles de l'assistant pour le plan de traitement et la déclaration d'applicabilité
(EF-101 CA5). Fonctions pures, comme les règles d'EBIOS RM.

Le responsable et l'échéance d'une mesure sont obligatoires dans le modèle : l'assistant
vérifie donc ce que la base ne peut pas garantir (responsable toujours membre, échéance
tenue).
"""

from datetime import date

from django.utils import formats, timezone
from django.utils.translation import gettext as _

from apps.treatment.models import OPEN_STATUSES

from .findings import Finding, Level


def late_measures(measures: list, today: date) -> list[Finding]:
    """Une mesure ouverte dont l'échéance est passée laisse le risque sans traitement."""
    return [
        Finding(
            Level.REVIEW,
            "TR-LATE",
            _("La mesure %(measure)s est en retard (échéance du %(due)s).")
            % {
                "measure": measure,
                "due": formats.date_format(measure.due_date, "SHORT_DATE_FORMAT"),
            },
            _(
                "Tant qu'elle n'est pas réalisée, le risque qu'elle couvre reste à son niveau "
                "initial. Mettez à jour son avancement ou replanifiez-la avec son responsable."
            ),
            "mesure",
            measure.id,
            str(measure),
        )
        for measure in measures
        if measure.status in OPEN_STATUSES and measure.due_date < today
    ]


def inactive_owners(measures: list) -> list[Finding]:
    """Le responsable a quitté l'organisation : personne ne porte plus la mesure."""
    return [
        Finding(
            Level.REVIEW,
            "TR-OWNER",
            _("Le responsable de la mesure %(measure)s n'est plus membre de l'organisation.")
            % {"measure": measure},
            _(
                "Une mesure sans porteur n'avance pas. Confiez-la à un membre actif de "
                "l'organisation."
            ),
            "mesure",
            measure.id,
            str(measure),
        )
        for measure in measures
        if measure.status in OPEN_STATUSES and not measure.owner.is_active
    ]


def measure_findings(measures: list, today: date | None = None) -> list[Finding]:
    """Tous les contrôles d'une liste de mesures (déjà chargées, responsable compris)."""
    today = today or timezone.localdate()
    return late_measures(measures, today) + inactive_owners(measures)


def excluded_but_planned(items: list) -> list[Finding]:
    """
    Une exigence déclarée non applicable dans la SoA alors qu'une mesure du plan de
    traitement s'y rattache : l'une des deux décisions est fausse.
    items : évaluations d'exigence NON APPLICABLES, avec exigence et mesures préchargées.
    """
    return [
        Finding(
            Level.FIX,
            "SOA-EXCLUDED",
            _(
                "La mesure %(requirement)s est exclue de la déclaration d'applicabilité, mais "
                "le plan de traitement s'y rattache (%(measures)s)."
            )
            % {
                "requirement": item.requirement.ref,
                "measures": ", ".join(m.reference for m in item.measures.all()),
            },
            _(
                "La déclaration d'applicabilité doit être cohérente avec le traitement des "
                "risques : si une mesure du plan met en œuvre cette exigence, elle est "
                "applicable. Sinon, détachez la mesure de l'exigence."
            ),
            "exigence",
            item.id,
            item.requirement.ref,
            item.assessment_id,
        )
        for item in items
        if item.measures.all()
    ]
