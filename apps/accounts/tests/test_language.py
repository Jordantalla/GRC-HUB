"""Choix de la langue (étape 17) : préférence du compte, cookie avant connexion, sécurité."""

import pytest
from django.conf import settings
from django.test import Client
from django.urls import reverse

from tests.factories import UserFactory

pytestmark = pytest.mark.django_db

LOGIN = reverse("account_login")
SWITCH = reverse("set_language")


def lang(response) -> str:
    return response.content.decode().split('<html lang="', 1)[1].split('"', 1)[0]


def test_francais_par_defaut(client):
    response = client.get(LOGIN)
    assert lang(response) == "fr" and response["Content-Language"] == "fr"
    assert 'lang="en"' in response.content.decode()  # le sélecteur propose « English »


def test_langue_du_navigateur_ignoree(client):
    """Décision de l'étape 17 : l'utilisateur choisit, le navigateur ne décide pas."""
    assert lang(client.get(LOGIN, HTTP_ACCEPT_LANGUAGE="en-US,en;q=0.9")) == "fr"


def test_avant_connexion_le_cookie_retient_le_choix(client):
    response = client.post(SWITCH, {"language": "en", "next": LOGIN})
    assert response.status_code == 302 and response["Location"] == LOGIN
    cookie = response.cookies[settings.LANGUAGE_COOKIE_NAME]
    assert cookie.value == "en" and cookie["httponly"] and cookie["samesite"] == "Lax"
    page = client.get(LOGIN)
    assert lang(page) == "en" and 'lang="fr"' in page.content.decode()


def test_connecte_le_choix_est_enregistre_sur_le_compte(client):
    user = UserFactory()
    client.force_login(user)
    client.post(SWITCH, {"language": "en", "next": "/"})
    user.refresh_from_db()
    assert user.language == "en"
    other = Client()  # autre navigateur, sans cookie : la préférence du compte suit
    other.force_login(user)
    assert lang(other.get(reverse("organizations:list"))) == "en"


def test_la_preference_du_compte_prime_sur_le_cookie(client):
    user = UserFactory(language="fr")
    client.cookies[settings.LANGUAGE_COOKIE_NAME] = "en"
    client.force_login(user)
    assert lang(client.get(reverse("organizations:list"))) == "fr"


@pytest.mark.parametrize("value", ["de", "", "en-us", "../en"])
def test_langue_inconnue_refusee(client, value):
    assert client.post(SWITCH, {"language": value}).status_code == 400
    assert settings.LANGUAGE_COOKIE_NAME not in client.cookies


def test_cookie_falsifie_ignore(client):
    client.cookies[settings.LANGUAGE_COOKIE_NAME] = "<script>"
    assert lang(client.get(LOGIN)) == "fr"


@pytest.mark.parametrize(
    "target", ["https://exemple-malveillant.test/", "//exemple-malveillant.test/", ""]
)
def test_pas_de_redirection_ouverte(client, target):
    response = client.post(SWITCH, {"language": "en", "next": target})
    assert response["Location"] == reverse("home")


def test_post_seulement(client):
    assert client.get(SWITCH, {"language": "en"}).status_code == 405


def test_jeton_csrf_exige():
    client = Client(enforce_csrf_checks=True)
    assert client.post(SWITCH, {"language": "en"}).status_code == 403


def test_reponse_variable_selon_le_cookie(client):
    assert "Cookie" in client.get(LOGIN)["Vary"]
