"""
Tests de la recherche globale et de la palette Ctrl K (étape 18c).

Exigences vérifiées :
- cloisonnement : seule l'organisation de l'URL est explorée, après contrôle d'accès ;
- refus par défaut : une page qu'un rôle ne peut pas ouvrir n'apparaît pas ;
- entrées hostiles : texte borné, requêtes paramétrées, résultat échappé ;
- amélioration progressive : la même adresse sert la palette (htmx) et une page complète.
"""

import datetime
import re

import pytest
from django.urls import reverse

from apps.audits import services as audit_services
from apps.audits.tests.test_audits import add_finding, new_campaign
from apps.compliance import services as compliance_services
from apps.compliance.models import Framework
from apps.ebios.tests.conftest import strategic, study, workshop  # noqa: F401 (fixtures)
from apps.organizations.models import Role
from apps.risk_core import services as study_services
from apps.search import search
from apps.treatment import services as treatment_services
from apps.treatment.tests.conftest import risk  # noqa: F401 (fixture)

pytestmark = pytest.mark.django_db


def search_url(org):
    return reverse("search:search", kwargs={"org_id": org.id})


def login(client, org_fixture, role):
    client.force_login(org_fixture[1][role].user)


def titles(groups):
    return {group.label: [r.title for r in group.results] for group in groups}


@pytest.fixture
def manager(org_a):
    return org_a[1][Role.RISK_MANAGER]


@pytest.fixture
def owner(org_a):
    return org_a[1][Role.CONTRIBUTOR]


def new_measure(manager, owner, title):
    return treatment_services.create_measure(
        actor=manager,
        data={
            "title": title,
            "measure_type": "PROTECTION",
            "owner": owner,
            "due_date": datetime.date(2030, 1, 31),
        },
    )


# =========================================================================== #
# Fonctions pures                                                             #
# =========================================================================== #


class TestTexteCherche:
    def test_normalisation_et_longueur_bornee(self):
        assert search.normalize("  sauvegarde   hors  ligne ") == "sauvegarde hors ligne"
        assert search.normalize(None) == ""
        assert len(search.normalize("x" * 500)) == search.MAX_LENGTH

    def test_sans_accents_ni_majuscules(self):
        assert search.fold("Conformité") == search.fold("CONFORMITE") == "conformite"

    @pytest.mark.parametrize(
        ("query", "expected"),
        [("M3", 3), ("m 12", 12), ("M", None), ("Mesure 3", None), ("R3", None)],
    )
    def test_reference(self, query, expected):
        assert search.reference_number(query, "M") == expected


# =========================================================================== #
# Pages selon le rôle                                                         #
# =========================================================================== #


class TestPages:
    @pytest.mark.parametrize(
        ("role", "members", "journal", "actions"),
        [
            (Role.RSSI, True, True, True),
            (Role.RISK_MANAGER, False, False, True),
            (Role.CONTRIBUTOR, False, False, True),
            (Role.AUDITOR, False, True, False),
            (Role.READER, False, False, False),
        ],
    )
    def test_pages_permises_seulement(self, org_a, role, members, journal, actions):
        labels = [r.title for r in search.pages(org_a[1][role], "").results]
        assert ("Membres" in labels) == members
        assert ("Journal d'audit" in labels) == journal
        assert ("Mes actions" in labels) == actions
        assert "Tableau de bord" in labels

    def test_filtre_sans_accent(self, org_a):
        results = search.pages(org_a[1][Role.READER], "conformite").results
        assert [r.title for r in results] == ["Conformité", "Non-conformités"]
        assert results[0].url == reverse("compliance:list", kwargs={"org_id": org_a[0].id})


# =========================================================================== #
# Objets métier                                                               #
# =========================================================================== #


class TestObjets:
    def test_mesure_par_intitule_ou_reference(self, org_a, manager, owner):
        measure = new_measure(manager, owner, "Sauvegardes hors ligne")
        reader = org_a[1][Role.READER]
        assert titles(search.search(reader, "sauvegardes"))["Mesures de sécurité"] == [
            "Sauvegardes hors ligne"
        ]
        found = search.search(reader, measure.reference)
        assert titles(found)["Mesures de sécurité"] == ["Sauvegardes hors ligne"]

    def test_etude_risque_evaluation_audit(self, org_a, manager):
        study_services.create_study(actor=manager, name="Système clinique")
        rssi = org_a[1][Role.RSSI]
        compliance_services.create_assessment(
            actor=rssi,
            data={"framework": Framework.objects.get(code="ISO27001"), "name": "Évaluation 2026"},
        )
        auditor = org_a[1][Role.AUDITOR]
        campaign = audit_services.start_campaign(actor=auditor, campaign=new_campaign(auditor))
        add_finding(auditor, campaign)
        reader = org_a[1][Role.READER]
        assert titles(search.search(reader, "clinique"))["Études de risques"] == [
            "Système clinique (v1)"
        ]
        assert (
            "Évaluation 2026" in titles(search.search(reader, "2026"))["Évaluations de conformité"]
        )
        assert titles(search.search(reader, campaign.name[:6]))["Campagnes d'audit"]
        assert titles(search.search(reader, "C1"))["Constats d'audit"]

    def test_risque_vers_sa_ligne_du_registre(self, org_a, risk):  # noqa: F811 (fixture)
        reader = org_a[1][Role.READER]
        for query in (risk.reference, risk.name[:6]):
            [result] = [
                r for g in search.search(reader, query) if g.label == "Risques" for r in g.results
            ]
            assert result.title == risk.name and result.reference == risk.reference
            assert (
                result.url
                == reverse(
                    "risk_core:register", kwargs={"org_id": org_a[0].id, "study_id": risk.study_id}
                )
                + f"#{risk.reference}"
            )

    def test_cloisonnement_entre_organisations(self, org_a, org_b, manager, owner):
        new_measure(manager, owner, "Chiffrement des postes")
        rssi_b = org_b[1][Role.RSSI]
        assert "Mesures de sécurité" not in titles(search.search(rssi_b, "chiffrement"))

    def test_elements_archives_exclus(self, org_a, manager, owner):
        measure = new_measure(manager, owner, "Ancienne mesure")
        treatment_services.set_archived(actor=manager, measure=measure, archived=True)
        assert "Mesures de sécurité" not in titles(search.search(manager, "ancienne"))

    def test_un_caractere_seulement_les_pages(self, org_a, manager, owner):
        new_measure(manager, owner, "A")
        groups = search.search(manager, "a")
        assert [g.label for g in groups] == ["Aller à"]

    def test_nombre_de_resultats_borne(self, org_a, manager, owner):
        for i in range(8):
            new_measure(manager, owner, f"Mesure de test {i}")
        found = titles(search.search(manager, "mesure de test"))["Mesures de sécurité"]
        assert len(found) == search.PER_SOURCE


# =========================================================================== #
# Page et palette                                                             #
# =========================================================================== #


class TestVue:
    def test_page_complete_sans_javascript(self, client, org_a, manager, owner):
        new_measure(manager, owner, "Sauvegardes hors ligne")
        login(client, org_a, Role.READER)
        response = client.get(search_url(org_a[0]), {"q": "sauvegardes"})
        html = response.content.decode()
        assert response.status_code == 200 and "<html" in html
        assert 'role="search"' in html and "Sauvegardes hors ligne" in html
        assert "no-cache" in response["Cache-Control"] and "HX-Request" in response["Vary"]

    def test_fragment_pour_la_palette(self, client, org_a, manager, owner):
        new_measure(manager, owner, "Sauvegardes hors ligne")
        login(client, org_a, Role.READER)
        response = client.get(search_url(org_a[0]), {"q": "sauvegardes"}, HTTP_HX_REQUEST="true")
        html = response.content.decode()
        assert "<html" not in html and 'role="listbox"' in html and 'data-count="1"' in html
        assert re.search(r'<a class="cmdk-option" role="option" id="cmdk-o1-1"', html)

    def test_aucun_resultat(self, client, org_a):
        login(client, org_a, Role.READER)
        html = client.get(
            search_url(org_a[0]), {"q": "introuvable"}, HTTP_HX_REQUEST="true"
        ).content.decode()
        assert 'data-count="0"' in html and "Aucun résultat pour « introuvable »" in html

    def test_cloisonnement_et_connexion(self, client, org_a, org_b):
        login(client, org_b, Role.READER)
        assert client.get(search_url(org_a[0]), {"q": "x"}).status_code == 404
        client.logout()
        response = client.get(search_url(org_a[0]), {"q": "x"})
        assert response.status_code == 302 and "/comptes/" in response.url

    @pytest.mark.parametrize("query", ["' OR 1=1 --", "%", "_", "\\", "R1; DROP TABLE x"])
    def test_texte_hostile_sans_effet(self, client, org_a, manager, owner, query):
        new_measure(manager, owner, "Sauvegardes hors ligne")
        login(client, org_a, Role.READER)
        response = client.get(search_url(org_a[0]), {"q": query}, HTTP_HX_REQUEST="true")
        assert response.status_code == 200 and 'data-count="0"' in response.content.decode()

    def test_texte_echappe(self, client, org_a):
        login(client, org_a, Role.READER)
        html = client.get(
            search_url(org_a[0]), {"q": "<script>alert(1)</script>"}, HTTP_HX_REQUEST="true"
        ).content.decode()
        assert "<script>" not in html and "&lt;script&gt;" in html


class TestPalette:
    def test_palette_sur_les_pages_de_l_organisation(self, client, org_a):
        login(client, org_a, Role.READER)
        html = client.get(
            reverse("organizations:home", kwargs={"org_id": org_a[0].id})
        ).content.decode()
        dialog = re.search(r'<dialog class="cmdk".*?</dialog>', html, re.S).group(0)
        assert f'hx-get="{search_url(org_a[0])}"' in dialog
        assert 'role="combobox"' in dialog and 'aria-controls="cmdk-results"' in dialog
        assert 'aria-live="polite"' in dialog
        # Sans JavaScript : formulaire classique ; le bouton de la palette est masqué.
        assert re.search(
            r'<form class="sidebar-search" method="get" action="[^"]+" role="search">', html
        )
        assert re.search(
            r'<button type="button" class="search-trigger" data-cmdk-open hidden', html
        )
        assert all("src=" in tag for tag in re.findall(r"<script\b[^>]*>", html))

    def test_pas_de_palette_hors_organisation(self, client, org_a):
        login(client, org_a, Role.READER)
        html = client.get(reverse("organizations:list")).content.decode()
        assert 'id="cmdk"' not in html
