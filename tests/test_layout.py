"""
Structure commune des pages (étape 18a) : menu latéral, menu du compte, thème.

Ces tests vérifient des EXIGENCES de l'interface, pas son apparence :
- la navigation n'affiche que les liens permis (le serveur vérifie de toute façon) ;
- la déconnexion reste un POST protégé par le jeton CSRF ;
- le thème s'applique avant l'affichage, sans script écrit dans la page (CSP stricte) ;
- une page publique (connexion) n'expose aucun menu.
"""

import re

import pytest
from django.urls import reverse

from apps.organizations.models import Role

pytestmark = pytest.mark.django_db


def home(org):
    return reverse("organizations:home", kwargs={"org_id": org.id})


def page_of(client, org_fixture, role):
    client.force_login(org_fixture[1][role].user)
    return client.get(home(org_fixture[0])).content.decode()


class TestMenuLateral:
    def test_navigation_groupee_par_domaine(self, client, org_a):
        html = page_of(client, org_a, Role.READER)
        for group in ("Pilotage", "Risques", "Conformité et audit"):
            assert f">{group}</p>" in html
        assert 'aria-current="page"' in html  # page active signalée aux lecteurs d'écran
        assert "Organisation A" in html and "Changer d'organisation" in html

    @pytest.mark.parametrize(
        ("role", "members", "journal"),
        [
            (Role.RSSI, True, True),
            (Role.AUDITOR, False, True),
            (Role.RISK_MANAGER, False, False),
            (Role.READER, False, False),
        ],
    )
    def test_liens_selon_les_droits(self, client, org_a, role, members, journal):
        html = page_of(client, org_a, role)
        org_id = org_a[0].id
        assert (reverse("organizations:members", kwargs={"org_id": org_id}) in html) == members
        assert (">Administration</p>" in html) == members
        assert (reverse("audit_log:organization", kwargs={"org_id": org_id}) in html) == journal

    def test_icones_decoratives_masquees(self, client, org_a):
        html = page_of(client, org_a, Role.READER)
        icons = re.findall(r'<svg class="ic[^"]*"[^>]*>', html)
        assert icons and all('aria-hidden="true"' in icon for icon in icons)


class TestMenuDuCompte:
    def test_deconnexion_par_post_avec_jeton(self, client, org_a):
        html = page_of(client, org_a, Role.READER)
        form = re.search(r'<form method="post" action="/comptes/logout/">(.*?)</form>', html, re.S)
        assert form and "csrfmiddlewaretoken" in form.group(1)
        assert reverse("mfa_index") in html and reverse("account_change_password") in html

    def test_identite_de_l_utilisateur(self, client, org_a):
        user = org_a[1][Role.READER].user
        html = page_of(client, org_a, Role.READER)
        assert user.email in html


class TestTheme:
    def test_theme_applique_avant_les_styles_sans_script_en_ligne(self, client, org_a):
        html = page_of(client, org_a, Role.READER)
        init, css = html.index("js/theme-init.js"), html.index("css/app.css")
        assert init < css  # le thème est posé avant le premier affichage
        tag = re.search(r"<script[^>]*theme-init\.js[^>]*>", html).group(0)
        assert "defer" not in tag and "async" not in tag
        assert all("src=" in t for t in re.findall(r"<script\b[^>]*>", html))

    def test_bascule_presente_mais_masquee_sans_javascript(self, client, org_a):
        html = page_of(client, org_a, Role.READER)
        toggle = re.search(r"<button[^>]*data-theme-toggle[^>]*>", html, re.S).group(0)
        assert "hidden" in toggle and 'aria-pressed="false"' in toggle


class TestPagePublique:
    def test_connexion_sans_menu(self, client):
        html = client.get(reverse("account_login")).content.decode()
        assert 'class="is-public"' in html
        assert 'id="sidebar"' not in html and "Se déconnecter" not in html
        assert "GRC-HUB" in html
