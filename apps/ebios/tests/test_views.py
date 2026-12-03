"""Tests des pages de l'atelier 1 : cloisonnement, droits, formulaires, accessibilité."""

import re

import pytest
from django.urls import reverse

from apps.ebios.forms import FORMS
from apps.ebios.kinds import KINDS
from apps.ebios.models import BusinessValue, Mission
from apps.organizations.models import Role
from apps.risk_core import services as study_services

pytestmark = pytest.mark.django_db


def w_url(study, name="workshop1", **kwargs):
    return reverse(
        f"ebios:{name}", kwargs={"org_id": study.organization_id, "study_id": study.id, **kwargs}
    )


def item_url(study, slug, item, action):
    return w_url(study, f"item_{action}", kind=slug, item_id=item.id)


def login(client, org_fixture, role):
    membership = org_fixture[1][role]
    client.force_login(membership.user)
    return membership


def test_les_formulaires_respectent_la_liste_blanche():
    """Un formulaire ne doit exposer QUE les champs autorisés du catalogue."""
    for slug, form_class in FORMS.items():
        assert tuple(form_class._meta.fields) == KINDS[slug].fields, slug


class TestCloisonnement:
    def test_autre_organisation_404(self, client, org_b, study, workshop):
        login(client, org_b, Role.RSSI)
        assert client.get(w_url(study)).status_code == 404
        assert client.get(w_url(study, "item_create", kind="missions")).status_code == 404
        assert (
            client.get(item_url(study, "missions", workshop["mission"], "update")).status_code
            == 404
        )
        response = client.post(item_url(study, "missions", workshop["mission"], "delete"))
        assert response.status_code == 404
        assert Mission.objects.filter(pk=workshop["mission"].pk).exists()

    def test_element_d_une_autre_etude_de_la_meme_organisation(
        self, client, org_a, manager, workshop
    ):
        """IDOR interne : URL de l'étude Y + identifiant d'un élément de l'étude X."""
        other = study_services.create_study(actor=manager, name="Autre étude")
        login(client, org_a, Role.RISK_MANAGER)
        url = item_url(other, "missions", workshop["mission"], "update")
        assert client.get(url).status_code == 404
        assert client.post(url, {"name": "Piraté"}).status_code == 404
        workshop["mission"].refresh_from_db()
        assert workshop["mission"].name == "Prendre en charge les urgences"

    def test_type_inconnu_404(self, client, org_a, study):
        login(client, org_a, Role.RISK_MANAGER)
        assert client.get(w_url(study, "item_create", kind="inexistant")).status_code == 404


class TestDroits:
    @pytest.mark.parametrize("role", Role.values)
    def test_tous_les_membres_consultent(self, client, org_a, study, workshop, role):
        login(client, org_a, role)
        assert client.get(w_url(study)).status_code == 200

    @pytest.mark.parametrize("role", [Role.CONTRIBUTOR, Role.READER])
    def test_modification_interdite(self, client, org_a, study, workshop, role):
        login(client, org_a, role)
        html = client.get(w_url(study)).content.decode()
        assert "Ajouter" not in html and "Supprimer" not in html
        assert client.get(w_url(study, "item_create", kind="missions")).status_code == 403
        response = client.post(w_url(study, "item_create", kind="missions"), {"name": "x"})
        assert response.status_code == 403
        response = client.post(item_url(study, "socle", workshop["baseline"], "delete"))
        assert response.status_code == 403


class TestFormulaires:
    def test_ajout_d_une_valeur_metier(self, client, org_a, study, workshop):
        login(client, org_a, Role.RISK_MANAGER)
        response = client.post(
            w_url(study, "item_create", kind="valeurs-metier"),
            {
                "name": "Régulation des appels",
                "nature": "PROCESS",
                "owner": "SAMU",
                "mission": workshop["mission"].id,
                "description": "",
            },
        )
        assert response.status_code == 302
        assert response["Location"].endswith("#valeurs-metier")
        assert (
            BusinessValue.objects.get(name="Régulation des appels").mission == workshop["mission"]
        )

    def test_mission_forgee_d_une_autre_etude_refusee(self, client, org_a, manager, workshop):
        other = study_services.create_study(actor=manager, name="Autre étude")
        login(client, org_a, Role.RISK_MANAGER)
        response = client.post(
            w_url(other, "item_create", kind="valeurs-metier"),
            {"name": "V", "nature": "PROCESS", "owner": "x", "mission": workshop["mission"].id},
        )
        assert response.status_code == 200  # formulaire réaffiché avec une erreur
        assert not BusinessValue.objects.filter(study=other).exists()

    def test_champs_supplementaires_ignores(self, client, org_a, org_b, study):
        """Affectation de masse : un champ « organization » ajouté à la requête est ignoré."""
        login(client, org_a, Role.RISK_MANAGER)
        client.post(
            w_url(study, "item_create", kind="missions"),
            {"name": "M", "description": "", "organization": org_b[0].id, "study": "x"},
        )
        mission = Mission.objects.get(name="M")
        assert mission.organization == study.organization and mission.study == study

    def test_gravite_proposee_avec_les_libelles_de_l_etude(self, client, org_a, study, workshop):
        config = {**study.scales.__dict__}
        study_services.update_scales(
            actor=org_a[1][Role.RISK_MANAGER],
            study=study,
            gravity_levels=[{"label": f"Niveau perso {n}", "description": ""} for n in range(1, 5)],
            likelihood_levels=config["likelihood_levels"],
            matrix=config["matrix"],
            acceptance_threshold=config["acceptance_threshold"],
        )
        login(client, org_a, Role.RISK_MANAGER)
        html = client.get(w_url(study, "item_create", kind="evenements-redoutes")).content.decode()
        assert "G3 — Niveau perso 3" in html

    def test_cases_a_cocher_regroupees_dans_un_fieldset(self, client, org_a, study, workshop):
        login(client, org_a, Role.RISK_MANAGER)
        html = client.get(w_url(study, "item_create", kind="evenements-redoutes")).content.decode()
        assert re.search(r"<fieldset[^>]*>\s*<legend>Catégories d&#x27;impacts", html)

    def test_etude_figee(self, client, org_a, manager, rssi, study, workshop):
        study_services.start_study(actor=manager, study=study)
        study_services.validate_study(actor=rssi, study=study)
        login(client, org_a, Role.RISK_MANAGER)
        response = client.get(w_url(study, "item_create", kind="missions"))
        assert response.status_code == 302
        response = client.post(
            w_url(study, "item_create", kind="missions"), {"name": "Forcée", "description": ""}
        )
        assert "figée" in response.content.decode()
        assert not Mission.objects.filter(name="Forcée").exists()
        assert "Lecture seule" in client.get(w_url(study)).content.decode()


class TestSuppression:
    def test_confirmation_avec_elements_bloquants(self, client, org_a, study, workshop):
        login(client, org_a, Role.RISK_MANAGER)
        html = client.get(item_url(study, "valeurs-metier", workshop["value"], "delete")).content
        html = html.decode()
        assert "Suppression impossible" in html and "Disponibilité — Dossier patient" in html
        assert "Supprimer définitivement" not in html

    def test_suppression_apres_confirmation(self, client, org_a, study, workshop):
        login(client, org_a, Role.RISK_MANAGER)
        url = item_url(study, "socle", workshop["baseline"], "delete")
        assert "Supprimer définitivement" in client.get(url).content.decode()
        response = client.post(url, follow=True)
        assert "Le référentiel a été supprimé." in response.content.decode()


class TestPageAtelier:
    def test_contenu_et_completude(self, client, org_a, study, workshop):
        login(client, org_a, Role.READER)
        html = client.get(w_url(study)).content.decode()
        assert "Avancement : 6 / 6 points" in html and "Atelier complet" in html
        assert "Dossier patient" in html and "Serveur DPI" in html
        assert '<span class="gravity gravity-4">G4</span> Critique' in html
        assert "Aide méthodologique" in html

    def test_etat_vide_explique(self, client, org_a, study):
        login(client, org_a, Role.RISK_MANAGER)
        html = client.get(w_url(study)).content.decode()
        assert "Avancement : 0 / 6 points" in html
        assert "Identifiez d'abord les valeurs métier" in html

    def test_lien_depuis_la_fiche_de_l_etude(self, client, org_a, study):
        login(client, org_a, Role.READER)
        detail = reverse(
            "risk_core:detail", kwargs={"org_id": study.organization_id, "study_id": study.id}
        )
        assert w_url(study) in client.get(detail).content.decode()

    def test_aucun_script_en_ligne(self, client, org_a, study, workshop):
        login(client, org_a, Role.RISK_MANAGER)
        for url in [w_url(study), w_url(study, "item_create", kind="biens-supports")]:
            tags = re.findall(r"<script\b[^>]*>", client.get(url).content.decode())
            assert tags and all("src=" in tag for tag in tags)

    def test_requetes_en_nombre_fixe(
        self, client, org_a, study, workshop, django_assert_max_num_queries
    ):
        """Pas de problème « N+1 » : le nombre de requêtes ne dépend pas du nombre de lignes."""
        login(client, org_a, Role.READER)
        client.get(w_url(study))  # échauffement (session, cache)
        with django_assert_max_num_queries(20):
            client.get(w_url(study))
