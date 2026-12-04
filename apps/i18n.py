"""
Langue des textes ENREGISTRÉS (étape 17).

L'interface s'affiche dans la langue de l'utilisateur, mais ce qui est conservé comme
preuve (journal d'audit chaîné, instantanés de revue, textes générés en base) reste
dans la langue de référence de la plateforme (`settings.LANGUAGE_CODE`, le français).
Sinon le même registre mélangerait les langues selon la personne qui a agi, et une
recherche ou une comparaison dans le journal deviendrait peu fiable.

    with reference_language():
        changes = {"statut": campaign.get_status_display()}   # toujours en français
"""

from django.conf import settings
from django.utils import translation


def reference_language():
    """Contexte d'exécution dans la langue de référence (libellés, dates, nombres)."""
    return translation.override(settings.LANGUAGE_CODE)
