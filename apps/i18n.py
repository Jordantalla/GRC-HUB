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

from decimal import Decimal

from django.conf import settings
from django.utils import translation
from django.utils.formats import get_format, number_format
from django.utils.translation import gettext as _


def reference_language():
    """Contexte d'exécution dans la langue de référence (libellés, dates, nombres)."""
    return translation.override(settings.LANGUAGE_CODE)


def decimal_text(value: Decimal | int, places: int | None = None) -> str:
    """Nombre au format de la langue active : « 2,25 » en français, « 2.25 » en anglais.

    `value` doit déjà être arrondi : seul le séparateur décimal change selon la langue.
    """
    return number_format(value, decimal_pos=places, use_l10n=True)


def percent_text(value: Decimal | int, places: int | None = None) -> str:
    """Pourcentage : « 62,5 % » en français (espace insécable avant %), « 62.5% » en anglais."""
    return _("%(value)s %%") % {"value": decimal_text(value, places)}


def amount_text(value: Decimal | int) -> str:
    """Montant en euros : « 12 500,00 € » (fr), « €12,500.00 » (en).

    Les milliers sont toujours séparés. Un séparateur « espace » de la langue (espace
    fine, par exemple) devient une espace insécable : le montant ne se coupe pas en fin
    de ligne, et le caractère existe dans les polices standard des PDF.
    """
    decimal = get_format("DECIMAL_SEPARATOR")
    thousand = get_format("THOUSAND_SEPARATOR")
    if not thousand.strip():
        thousand = " "
    digits = f"{Decimal(value):,.2f}".replace(",", "\x00").replace(".", decimal)
    return _("%(amount)s €") % {"amount": digits.replace("\x00", thousand)}
