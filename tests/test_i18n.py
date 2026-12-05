"""
Traduction de l'interface (étapes 17b et 17c) : textes marqués, catalogue anglais,
langue de référence des preuves.

Les premiers tests injectent un mini-catalogue en mémoire (fixture `english`) : ils
vérifient le MARQUAGE des textes, indépendamment du contenu du catalogue. Les tests de
l'étape 17c utilisent le vrai catalogue compilé (locale/en/LC_MESSAGES/django.mo).
"""

import re
from decimal import Decimal
from fractions import Fraction
from pathlib import Path

import pytest
from django.conf import settings
from django.test import Client
from django.urls import reverse
from django.utils import translation
from django.utils.translation import gettext, ngettext, trans_real

from apps.audit_log.models import AuditAction, AuditEvent
from apps.organizations import services as org_services
from apps.organizations.models import Role
from apps.reviews import services as review_services
from apps.reviews.tests.test_reviews import data as review_data
from apps.reviews.tests.test_reviews import validated_study
from apps.risk_core.models import StudyStatus

pytestmark = pytest.mark.django_db

ENGLISH = {
    "Mes organisations": "My organisations",
    "Validée": "Validated",
    "Critique": "Critical",
    "Vous ne pouvez pas modifier votre propre rôle.": "You cannot change your own role.",
    "Revue du %(date)s enregistrée. Prochaine revue le %(next)s.": (
        "Review of %(date)s recorded. Next review on %(next)s."
    ),
}


@pytest.fixture
def english(monkeypatch):
    """Catalogue anglais minimal, jeté après le test (cache des traductions isolé)."""
    monkeypatch.setattr(trans_real, "_translations", {})
    monkeypatch.setattr(trans_real, "_default", None)
    catalog = trans_real.translation("en")
    for msgid, msgstr in ENGLISH.items():
        catalog._catalog[msgid] = msgstr
    return catalog


def test_libelle_de_choix_traduit(english):
    with translation.override("en"):
        assert str(StudyStatus.VALIDATED.label) == "Validated"
    with translation.override("fr"):
        assert str(StudyStatus.VALIDATED.label) == "Validée"


def test_page_traduite_selon_la_preference(english, org_a):
    user = org_a[1][Role.READER].user
    user.language = "en"
    user.save()
    client = Client()
    client.force_login(user)
    content = client.get(reverse("organizations:list")).content.decode()
    assert "My organisations" in content and "Mes organisations" not in content


def test_message_d_erreur_traduit(english, org_a):
    rssi = org_a[1][Role.RSSI]
    with translation.override("en"), pytest.raises(org_services.MembershipError) as error:
        org_services.change_role(actor=rssi, target=rssi, new_role=Role.READER)
    assert str(error.value) == "You cannot change your own role."


def test_journal_d_audit_en_langue_de_reference(english, org_a):
    """Une preuve ne change pas de langue selon la personne qui agit."""
    manager, rssi = org_a[1][Role.RISK_MANAGER], org_a[1][Role.RSSI]
    with translation.override("en"):
        validated_study(manager, rssi)
    event = AuditEvent.objects.filter(action=AuditAction.STUDY_VALIDATED).get()
    assert event.changes["statut"] == "Validée"


def test_instantane_de_revue_en_langue_de_reference(english, org_a):
    manager, rssi = org_a[1][Role.RISK_MANAGER], org_a[1][Role.RSSI]
    study = validated_study(manager, rssi)
    with translation.override("en"):
        review = review_services.record_review(actor=rssi, study=study, data=review_data())
    assert "Critique" in review.snapshot["par_niveau"]
    assert "Critical" not in review.snapshot["par_niveau"]


def test_message_de_succes_traduit(english, org_a):
    manager, rssi = org_a[1][Role.RISK_MANAGER], org_a[1][Role.RSSI]
    study = validated_study(manager, rssi)
    rssi.user.language = "en"
    rssi.user.save()
    client = Client()
    client.force_login(rssi.user)
    url = reverse("reviews:create", kwargs={"org_id": study.organization_id, "study_id": study.id})
    values = review_data()
    form = {**values, "review_date": values["review_date"].isoformat()}
    form["next_review_date"] = values["next_review_date"].isoformat()
    page = client.post(url, form, follow=True).content.decode()
    assert "Review of" in page and "Next review on" in page


# --- Étape 17c : catalogue anglais réel -------------------------------------------- #

PO_FILE = Path(settings.BASE_DIR) / "locale" / "en" / "LC_MESSAGES" / "django.po"


def test_catalogue_anglais_compile_et_charge():
    """Le .mo est présent et chargé : sans lui, l'anglais retomberait sur le français."""
    with translation.override("en"):
        assert gettext("Plan de traitement") == "Treatment plan"
        assert gettext("Déclaration d'applicabilité") == "Statement of applicability"


def test_pluriels_anglais():
    singular, plural = "%(shown)s exigence affichée.", "%(shown)s exigences affichées."
    with translation.override("en"):
        assert ngettext(singular, plural, 1) % {"shown": 1} == "1 requirement shown."
        assert ngettext(singular, plural, 3) % {"shown": 3} == "3 requirements shown."
    with translation.override("fr"):
        assert ngettext(singular, plural, 3) % {"shown": 3} == "3 exigences affichées."


def test_meme_mot_deux_sens_selon_le_contexte():
    """« Conformité » : le module (Compliance) n'est pas le type de constat (Conformity)."""
    from apps.audits.models import FindingType

    with translation.override("en"):
        assert gettext("Conformité") == "Compliance"
        assert str(FindingType.CONFORMITY.label) == "Conformity"


def test_nombres_au_format_de_la_langue():
    from apps.compliance.rates import format_rate
    from apps.ebios.threat import format_level
    from apps.i18n import percent_text

    with translation.override("fr"):
        assert format_rate(Fraction(5, 8)) == "62,5 %"
        assert format_level(Fraction(9, 4)) == "2,25"
    with translation.override("en"):
        assert format_rate(Fraction(5, 8)) == "62.5%"
        assert format_level(Fraction(9, 4)) == "2.25"
        assert percent_text(Decimal(100)) == "100%"


def test_catalogue_complet_et_sans_traduction_floue():
    """Chaque texte marqué a une traduction anglaise (relancer makemessages puis traduire)."""
    text = PO_FILE.read_text(encoding="utf-8")
    entries = text.split("\n\n")[1:]  # la première entrée est l'en-tête
    untranslated = [
        entry.splitlines()[-2:]
        for entry in entries
        if re.search(r'^msgstr(\[\d\])? ""$', entry, re.M)
        and not re.search(r'^msgstr(\[\d\])? ""\n"', entry, re.M)
    ]
    fuzzy = [entry for entry in entries if "#, fuzzy" in entry]
    assert len(entries) > 1500
    assert not untranslated, untranslated[:5]
    assert not fuzzy, fuzzy[:3]


# --- Recette V3 --------------------------------------------------------------------- #


def test_journal_d_audit_affiche_sans_melange_de_langues():
    """La description d'un événement reste entière dans la langue de référence (écart V3-3)."""
    from types import SimpleNamespace

    from apps.audit_log.views import describe_changes

    event = SimpleNamespace(changes={"role": Role.AUDITOR})
    with translation.override("en"):
        assert describe_changes(event) == "Rôle : Auditeur"


def test_situation_d_une_revue_en_anglais(org_a):
    """Une entrée de catalogue par ligne, sans phrase découpée (écart V3-2)."""
    manager, rssi = org_a[1][Role.RISK_MANAGER], org_a[1][Role.RSSI]
    study = validated_study(manager, rssi)
    review_services.record_review(actor=rssi, study=study, data=review_data())
    rssi.user.language = "en"
    rssi.user.save(update_fields=["language"])
    client = Client()
    client.force_login(rssi.user)
    url = reverse("reviews:list", kwargs={"org_id": study.organization_id, "study_id": study.id})
    page = client.get(url).content.decode()
    assert "Risks: " in page and "Acceptances to review: 0" in page
    assert "threshold: " in page
    assert "Critique: " in page  # instantané enregistré en langue de référence
