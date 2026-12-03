"""Tests de la commande create_account."""

import pytest
from allauth.account.models import EmailAddress
from django.core.management import CommandError, call_command

from apps.accounts.models import User

pytestmark = pytest.mark.django_db


def fake_getpass(*answers):
    """Simule la saisie du mot de passe au clavier (réponses successives)."""
    iterator = iter(answers)
    return lambda prompt="": next(iterator)


def test_cree_un_compte_verifie(monkeypatch):
    monkeypatch.setattr(
        "apps.accounts.management.commands.create_account.getpass",
        fake_getpass("Tres-Long-Mdp-2026!", "Tres-Long-Mdp-2026!"),
    )
    call_command("create_account", email="gina@exemple.test", full_name="Gina")
    user = User.objects.get(email="gina@exemple.test")
    assert user.check_password("Tres-Long-Mdp-2026!") and not user.is_staff
    assert EmailAddress.objects.get(user=user).verified


def test_option_staff(monkeypatch):
    monkeypatch.setattr(
        "apps.accounts.management.commands.create_account.getpass",
        fake_getpass("Tres-Long-Mdp-2026!", "Tres-Long-Mdp-2026!"),
    )
    call_command("create_account", email="admin@exemple.test", staff=True)
    assert User.objects.get(email="admin@exemple.test").is_staff


def test_mot_de_passe_faible_refuse(monkeypatch):
    monkeypatch.setattr(
        "apps.accounts.management.commands.create_account.getpass",
        fake_getpass("azerty", "azerty"),
    )
    with pytest.raises(CommandError):
        call_command("create_account", email="h@exemple.test")
    assert not User.objects.filter(email="h@exemple.test").exists()


def test_confirmation_differente(monkeypatch):
    monkeypatch.setattr(
        "apps.accounts.management.commands.create_account.getpass",
        fake_getpass("Tres-Long-Mdp-2026!", "Autre-Mdp-2026!!"),
    )
    with pytest.raises(CommandError):
        call_command("create_account", email="i@exemple.test")


def test_compte_existant(monkeypatch):
    User.objects.create_user(email="j@exemple.test")
    with pytest.raises(CommandError):
        call_command("create_account", email="J@exemple.test")
