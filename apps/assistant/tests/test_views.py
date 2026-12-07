"""
Assistant (EF-100, EF-101, EF-103) dans l'application : activation personnelle,
panneau des ateliers, droits, cloisonnement, nombre de requêtes.
"""

import pytest
from django.db import connection
from django.test import Client
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from apps.ebios.tests.conftest import add
from apps.organizations.models import Role
from apps.risk_core import services as study_services
from tests.factories import UserFactory

pytestmark = pytest.mark.django_db

SWITCH = reverse("set_assistant")
PANEL = 'class="card assistant-panel"'


def w_url(study, number=1):
    return reverse(
        f"ebios:workshop{number}", kwargs={"org_id": study.organization_id, "study_id": study.id}
    )


def logged(client, membership, checks=True):
    membership.user.assistant_checks = checks
    membership.user.save(update_fields=["assistant_checks"])
    client.force_login(membership.user)
    return client


# --- EF-100 : activation au choix ------------------------------------------------ #


class TestActivation:
    def test_desactive_par_defaut(self):
        assert UserFactory().assistant_checks is False

    def test_activer_puis_desactiver(self, client):
        user = UserFactory()
        client.force_login(user)
        response = client.post(SWITCH, {"checks": "1", "next": "/org/"})
        assert response.status_code == 302 and response["Location"] == "/org/"
        user.refresh_from_db()
        assert user.assistant_checks is True
        client.post(SWITCH, {"checks": "0"})
        user.refresh_from_db()
        assert user.assistant_checks is False

    def test_choix_personnel(self, client, org_a):
        """Activer pour soi ne change rien pour les autres membres (CA1)."""
        me, other = org_a[1][Role.RISK_MANAGER].user, org_a[1][Role.RSSI].user
        client.force_login(me)
        client.post(SWITCH, {"checks": "1"})
        other.refresh_from_db()
        assert other.assistant_checks is False

    @pytest.mark.parametrize("value", ["", "2", "true", "on", "1 OR 1=1"])
    def test_valeur_inconnue_refusee(self, client, value):
        user = UserFactory()
        client.force_login(user)
        assert client.post(SWITCH, {"checks": value}).status_code == 400
        user.refresh_from_db()
        assert user.assistant_checks is False

    def test_get_refuse(self, client):
        client.force_login(UserFactory())
        assert client.get(SWITCH, {"checks": "1"}).status_code == 405

    def test_anonyme_renvoye_vers_la_connexion(self, client):
        response = client.post(SWITCH, {"checks": "1"})
        assert response.status_code == 302 and reverse("account_login") in response["Location"]

    def test_jeton_csrf_exige(self):
        csrf_client = Client(enforce_csrf_checks=True)
        user = UserFactory()
        csrf_client.force_login(user)
        assert csrf_client.post(SWITCH, {"checks": "1"}).status_code == 403
        user.refresh_from_db()
        assert user.assistant_checks is False

    @pytest.mark.parametrize("target", ["https://pirate.example/", "//pirate.example/"])
    def test_pas_de_redirection_ouverte(self, client, target):
        client.force_login(UserFactory())
        response = client.post(SWITCH, {"checks": "1", "next": target})
        assert response["Location"] == reverse("home")

    def test_etat_ecrit_dans_le_menu(self, client, org_a):
        membership = org_a[1][Role.READER]
        page = logged(client, membership, checks=False).get(reverse("organizations:list"))
        assert "Assistant : contrôles" in page.content.decode()
        assert "désactivés" in page.content.decode()
        page = logged(client, membership, checks=True).get(reverse("organizations:list"))
        assert "activés" in page.content.decode()


# --- EF-101 : panneau des ateliers ----------------------------------------------- #


class TestPanneau:
    def test_absent_si_desactive(self, client, manager, study, workshop):
        """CA3 d'EF-100 : désactivé, la page est celle d'avant."""
        page = logged(client, manager, checks=False).get(w_url(study)).content.decode()
        assert PANEL not in page

    def test_constats_de_l_atelier_1(self, client, manager, study, workshop):
        add(
            manager,
            study,
            "biens-supports",
            name="Serveur oublié",
            asset_type="HARDWARE",
            owner="DSI",
            business_values=[],
            description="",
        )
        page = logged(client, manager).get(w_url(study)).content.decode()
        assert PANEL in page
        assert "Le bien support « Serveur oublié » n&#x27;est relié à aucune valeur métier." in page
        assert "À vérifier" in page and "Pourquoi ?" in page

    def test_constats_de_l_atelier_2(self, client, manager, study, strategic):
        page = logged(client, manager).get(w_url(study, 2)).content.decode()
        assert "Aucune source de risque interne n&#x27;est envisagée." in page

    def test_aucun_constat(self, client, manager, study):
        page = logged(client, manager).get(w_url(study, 2)).content.decode()
        assert "Assistant : aucune incohérence détectée" in page

    def test_panneau_sur_les_cinq_ateliers(self, client, manager, study, strategic):
        """Étape 19b : chaque atelier a ses règles, donc son panneau."""
        logged(client, manager)
        for number in range(1, 6):
            assert PANEL in client.get(w_url(study, number)).content.decode()

    def test_lien_de_correction_pour_qui_peut_modifier(self, client, manager, study, workshop):
        workshop["event"].impacts = ""
        workshop["event"].save(update_fields=["impacts"])
        page = logged(client, manager).get(w_url(study)).content.decode()
        edit = reverse(
            "ebios:item_update",
            kwargs={
                "org_id": study.organization_id,
                "study_id": study.id,
                "kind": "evenements-redoutes",
                "item_id": workshop["event"].id,
            },
        )
        assert "À corriger" in page and f'href="{edit}"' in page

    def test_lecteur_voit_les_constats_sans_lien(self, client, org_a, manager, study, workshop):
        workshop["event"].impacts = ""
        workshop["event"].save(update_fields=["impacts"])
        page = logged(client, org_a[1][Role.READER]).get(w_url(study)).content.decode()
        assert "À corriger" in page and "assistant-edit" not in page

    def test_etude_validee_sans_lien(self, client, manager, rssi, study, workshop):
        workshop["event"].impacts = ""
        workshop["event"].save(update_fields=["impacts"])
        study_services.start_study(actor=manager, study=study)
        study_services.validate_study(actor=rssi, study=study)
        page = logged(client, manager).get(w_url(study)).content.decode()
        assert "À corriger" in page and "assistant-edit" not in page

    def test_cloisonnement(self, client, org_b, study, workshop):
        """EF-103 CA2 : l'assistant n'ouvre aucune porte vers une autre organisation."""
        assert logged(client, org_b[1][Role.RSSI]).get(w_url(study)).status_code == 404

    @pytest.mark.parametrize("number", [1, 2])
    def test_aucune_requete_supplementaire(self, client, manager, study, strategic, number):
        """EF-103 CA4 : les règles travaillent sur le contenu déjà chargé de l'atelier."""
        counts = {}
        for checks in (False, True):
            logged(client, manager, checks=checks)
            with CaptureQueriesContext(connection) as queries:
                assert client.get(w_url(study, number)).status_code == 200
            counts[checks] = len(queries)
        assert counts[True] == counts[False]


def test_panneau_en_anglais(client, manager, study, workshop):
    """EF-103 CA3 : textes traduits, y compris les pluriels et les constats."""
    manager.user.language = "en"
    manager.user.save(update_fields=["language"])
    workshop["event"].impacts = ""
    workshop["event"].save(update_fields=["impacts"])
    page = logged(client, manager).get(w_url(study)).content.decode()
    assert "To fix" in page and "Why?" in page and "points to review" in page
    assert "without a description of its impacts" in page
