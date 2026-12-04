"""Tests du verrouillage compatible avec tous les moteurs (apps/locking.py)."""

import pytest
from django.db import transaction

from apps.locking import lock_one
from apps.organizations.models import Organization

pytestmark = pytest.mark.django_db


def test_renvoie_la_ligne_designee():
    org = Organization.objects.create(name="Alpha")
    with transaction.atomic():
        assert lock_one(Organization.objects.filter(pk=org.pk)) == org


def test_renvoie_none_si_aucune_ligne():
    with transaction.atomic():
        assert lock_one(Organization.objects.filter(name="inexistante")) is None


def test_refuse_plusieurs_lignes():
    """Le contrat : une seule ligne. Plusieurs lignes trahissent un filtre trop large."""
    Organization.objects.create(name="Alpha")
    Organization.objects.create(name="Beta")
    with pytest.raises(Organization.MultipleObjectsReturned), transaction.atomic():
        lock_one(Organization.objects.all())
