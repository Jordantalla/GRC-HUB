"""
Tests de sécurité transverses : en-têtes HTTP, authentification, administration.
(docs/THREAT_MODEL.md : S1, I2, I3, E2 ; REQUIREMENTS.md : EF-01, ENF-SEC-3)
"""

import pytest
from django.core import mail
from django.urls import reverse

from tests.factories import TEST_PASSWORD, UserFactory

pytestmark = pytest.mark.django_db


class TestSecurityHeaders:
    def test_en_tetes_de_securite_presents(self, client):
        response = client.get(reverse("account_login"))
        assert response["X-Frame-Options"] == "DENY"
        assert response["X-Content-Type-Options"] == "nosniff"
        assert response["Referrer-Policy"] == "same-origin"
        csp = response["Content-Security-Policy"]
        assert "default-src 'self'" in csp
        assert "frame-ancestors 'none'" in csp
        assert "'unsafe-inline'" not in csp  # aucun script en ligne autorisé

    def test_cookie_de_session_inaccessible_au_javascript(self, client):
        user = UserFactory()
        client.post(reverse("account_login"), {"login": user.email, "password": TEST_PASSWORD})
        assert client.cookies["sessionid"]["httponly"]


class TestAuthentication:
    def test_connexion_par_email(self, client):
        user = UserFactory()
        response = client.post(
            reverse("account_login"), {"login": user.email, "password": TEST_PASSWORD}
        )
        assert response.status_code == 302
        assert client.session["_auth_user_id"] == str(user.pk)

    def test_mauvais_mot_de_passe(self, client):
        user = UserFactory()
        client.post(reverse("account_login"), {"login": user.email, "password": "faux"})
        assert "_auth_user_id" not in client.session

    def test_blocage_apres_5_echecs(self, client):
        """Anti force brute : après 5 échecs, même le BON mot de passe est refusé un temps."""
        user = UserFactory()
        for _ in range(5):
            client.post(reverse("account_login"), {"login": user.email, "password": "faux"})
        client.post(reverse("account_login"), {"login": user.email, "password": TEST_PASSWORD})
        assert "_auth_user_id" not in client.session

    def test_inscription_libre_desactivee(self, client):
        response = client.get(reverse("account_signup"))
        assert 'name="password1"' not in response.content.decode()

    def test_reinitialisation_sans_enumeration(self, client):
        """La réponse est identique, que l'adresse existe ou non."""
        user = UserFactory()
        r1 = client.post(reverse("account_reset_password"), {"email": user.email})
        r2 = client.post(reverse("account_reset_password"), {"email": "absent@exemple.test"})
        assert r1.status_code == r2.status_code == 302
        assert r1["Location"] == r2["Location"]
        # Un e-mail de réinitialisation part bien vers le compte existant.
        assert any(user.email in message.to for message in mail.outbox)

    def test_mot_de_passe_trop_court_refuse(self):
        from django.contrib.auth.password_validation import validate_password
        from django.core.exceptions import ValidationError

        with pytest.raises(ValidationError):
            validate_password("Court-1!")


class TestAdmin:
    def test_la_connexion_admin_passe_par_allauth(self, client):
        """L'ancienne page de connexion de l'administration (sans MFA) n'est plus utilisable."""
        response = client.get(reverse("admin:login"))
        assert response.status_code == 302
        assert reverse("account_login") in response["Location"]

    def test_utilisateur_non_administrateur_refuse(self, client):
        client.force_login(UserFactory())
        assert client.get(reverse("admin:index")).status_code in (302, 403)


class TestErrorPages:
    def test_page_404_sans_detail_technique(self, client):
        client.force_login(UserFactory())
        response = client.get("/page-inexistante/")
        assert response.status_code == 404
        content = response.content.decode()
        assert "Page introuvable" in content
        assert "Traceback" not in content
