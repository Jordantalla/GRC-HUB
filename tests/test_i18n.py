"""
Traduction de l'interface (étape 17b) : textes marqués, langue de référence des preuves.

Les catalogues anglais (.po/.mo) n'existent pas encore : chaque test injecte un
mini-catalogue en mémoire. Si le texte n'était pas marqué pour la traduction, ou si une
preuve dépendait de la langue de l'utilisateur, le test échouerait.
"""

import pytest
from django.test import Client
from django.urls import reverse
from django.utils import translation
from django.utils.translation import trans_real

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
