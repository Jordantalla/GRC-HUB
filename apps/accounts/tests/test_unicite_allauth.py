"""
Unicités conditionnelles d'allauth, vérifiées EN BASE sur chaque moteur.

SQLite et PostgreSQL : contraintes créées par allauth. Oracle : index uniques sur
expression créés par la migration accounts 0002. Ces tests passent sur les deux
(pytest, puis pytest --ds=config.settings.test_oracle).
"""

import pytest
from allauth.account.models import EmailAddress
from allauth.mfa.models import Authenticator
from django.db import IntegrityError, transaction

from tests.factories import UserFactory

pytestmark = pytest.mark.django_db


def _duplicate_refused(model, **fields):
    with pytest.raises(IntegrityError), transaction.atomic():
        model.objects.bulk_create([model(**fields)])  # contourne les contrôles d'allauth


def test_une_seule_adresse_principale_par_utilisateur():
    user = UserFactory()
    EmailAddress.objects.get_or_create(user=user, primary=True, defaults={"email": user.email})
    _duplicate_refused(EmailAddress, user=user, email="b@exemple.test", primary=True)
    # Hors condition (non principale) : autorisé.
    EmailAddress.objects.create(user=user, email="c@exemple.test", primary=False)


def test_une_adresse_verifiee_pour_un_seul_compte():
    first, second = UserFactory(), UserFactory()
    EmailAddress.objects.create(user=first, email="partage@exemple.test", verified=True)
    _duplicate_refused(EmailAddress, user=second, email="partage@exemple.test", verified=True)
    # Non vérifiée : autorisé (l'unicité ne vise que les adresses vérifiées).
    EmailAddress.objects.create(user=second, email="partage@exemple.test", verified=False)


@pytest.mark.parametrize("kind", [Authenticator.Type.TOTP, Authenticator.Type.RECOVERY_CODES])
def test_un_seul_authentificateur_de_chaque_type(kind):
    user = UserFactory()
    Authenticator.objects.create(user=user, type=kind, data={})
    _duplicate_refused(Authenticator, user=user, type=kind, data={})


def test_plusieurs_cles_webauthn_autorisees():
    """Hors condition : un utilisateur peut avoir plusieurs clés de sécurité."""
    user = UserFactory()
    Authenticator.objects.create(user=user, type=Authenticator.Type.WEBAUTHN, data={})
    Authenticator.objects.create(user=user, type=Authenticator.Type.WEBAUTHN, data={})
