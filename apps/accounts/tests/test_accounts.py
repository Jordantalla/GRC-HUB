"""Tests de l'application « comptes » : modèle utilisateur, création, chiffrement MFA."""

import pytest
from allauth.account.models import EmailAddress
from allauth.mfa.models import Authenticator
from allauth.mfa.totp.internal.auth import TOTP, generate_totp_secret
from cryptography.fernet import InvalidToken

from apps.accounts.mfa_adapter import EncryptedMFAAdapter
from apps.accounts.models import User
from apps.accounts.services import create_user

pytestmark = pytest.mark.django_db  # ces tests utilisent la base de données


class TestUserModel:
    def test_le_mot_de_passe_est_hache_et_jamais_stocke_en_clair(self):
        user = User.objects.create_user(email="alice@exemple.test", password="Secret-tres-long-1")
        assert user.password != "Secret-tres-long-1"
        assert user.check_password("Secret-tres-long-1")

    def test_le_domaine_de_l_email_est_normalise(self):
        user = User.objects.create_user(email="Alice@EXEMPLE.TEST", password=None)
        assert user.email == "Alice@exemple.test"

    def test_l_email_est_obligatoire(self):
        with pytest.raises(ValueError):
            User.objects.create_user(email="", password="x")

    def test_compte_sans_mot_de_passe_utilisable(self):
        user = User.objects.create_user(email="sans-mdp@exemple.test", password=None)
        assert not user.has_usable_password()

    def test_superutilisateur(self):
        user = User.objects.create_superuser(email="admin@exemple.test", password="x" * 12)
        assert user.is_staff and user.is_superuser

    def test_un_utilisateur_standard_n_est_pas_administrateur(self):
        user = User.objects.create_user(email="bob@exemple.test")
        assert not user.is_staff and not user.is_superuser

    def test_identifiant_uuid_non_sequentiel(self):
        a = User.objects.create_user(email="a@exemple.test")
        b = User.objects.create_user(email="b@exemple.test")
        assert a.pk != b.pk
        assert len(str(a.pk)) == 36  # format UUID


class TestCreateUserService:
    def test_cree_l_adresse_email_allauth(self):
        user = create_user(email="carla@exemple.test", password=None, email_verified=True)
        address = EmailAddress.objects.get(user=user)
        assert address.primary and address.verified

    def test_adresse_non_verifiee_par_defaut(self):
        user = create_user(email="dan@exemple.test", password=None)
        assert not EmailAddress.objects.get(user=user).verified


class TestMfaSecretEncryption:
    def test_chiffrement_puis_dechiffrement(self):
        adapter = EncryptedMFAAdapter()
        chiffre = adapter.encrypt("JBSWY3DPEHPK3PXP")
        assert chiffre != "JBSWY3DPEHPK3PXP"
        assert adapter.decrypt(chiffre) == "JBSWY3DPEHPK3PXP"

    def test_le_secret_totp_n_est_pas_stocke_en_clair_en_base(self):
        user = User.objects.create_user(email="eve@exemple.test")
        secret = generate_totp_secret()
        TOTP.activate(user, secret)
        stored = Authenticator.objects.get(user=user, type=Authenticator.Type.TOTP)
        assert stored.data["secret"] != secret
        assert secret not in str(stored.data)

    def test_un_secret_falsifie_est_rejete(self):
        """Fernet est authentifié : toute modification du texte chiffré est détectée."""
        adapter = EncryptedMFAAdapter()
        chiffre = adapter.encrypt("JBSWY3DPEHPK3PXP")
        falsifie = chiffre[:-4] + ("AAAA" if not chiffre.endswith("AAAA") else "BBBB")
        with pytest.raises(InvalidToken):
            adapter.decrypt(falsifie)
