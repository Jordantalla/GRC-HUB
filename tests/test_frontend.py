"""
Tests de l'intégration front-end : bibliothèque htmx et conformité à la CSP.
"""

import base64
import hashlib
import json
import re

import pytest
from django.conf import settings
from django.urls import reverse

from apps.organizations.models import Role

pytestmark = pytest.mark.django_db

BASE_TEMPLATE = settings.BASE_DIR / "templates" / "base.html"
HTMX_FILE = settings.BASE_DIR / "static" / "js" / "vendor" / "htmx-2.0.11.min.js"


def test_empreinte_sri_conforme_au_fichier_htmx():
    """
    Si quelqu'un remplace le fichier htmx (mise à jour, altération...) sans mettre
    à jour l'empreinte SRI, le navigateur refuserait de l'exécuter : ce test le
    signale AVANT que l'application ne casse.
    """
    declared = re.search(
        r'htmx-2\.0\.11\.min\.js[^>]*integrity="(sha384-[^"]+)"', BASE_TEMPLATE.read_text("utf-8")
    ).group(1)
    actual = "sha384-" + base64.b64encode(hashlib.sha384(HTMX_FILE.read_bytes()).digest()).decode()
    assert declared == actual


def _htmx_config(html: str) -> dict:
    raw = re.search(r"<meta name=\"htmx-config\" content='([^']+)'>", html).group(1)
    return json.loads(raw)


def test_configuration_htmx_durcie(client):
    config = _htmx_config(client.get(reverse("account_login")).content.decode())
    assert config["allowEval"] is False  # aucune exécution de code dynamique
    assert config["allowScriptTags"] is False
    assert config["historyCacheSize"] == 0  # pas de données sensibles dans le localStorage
    assert config["selfRequestsOnly"] is True


def test_aucun_script_en_ligne(client, org_a):
    """La CSP interdit les scripts en ligne : toutes les balises <script> ont un attribut src."""
    org, members = org_a
    client.force_login(members[Role.RSSI].user)
    pages = [
        reverse("organizations:list"),
        reverse("organizations:members", kwargs={"org_id": org.id}),
        reverse("audit_log:organization", kwargs={"org_id": org.id}),
        reverse("risk_core:list", kwargs={"org_id": org.id}),
        reverse("risk_core:create", kwargs={"org_id": org.id}),
    ]
    for page in pages:
        html = client.get(page).content.decode()
        scripts = re.findall(r"<script\b[^>]*>", html)
        assert scripts, page
        assert all("src=" in tag for tag in scripts), (page, scripts)


def test_bibliotheques_servies_localement(client):
    """Aucune ressource chargée depuis un domaine tiers (CDN)."""
    html = client.get(reverse("account_login")).content.decode()
    assert not re.search(r'(src|href)="https?://', html)
