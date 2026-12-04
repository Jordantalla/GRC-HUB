"""
Tests des pages des études : cloisonnement, droits par rôle et parcours.
"""

import pytest
from django.urls import reverse

from apps.organizations.models import Role
from apps.risk_core import scales, services
from apps.risk_core.models import RiskStudy, StudyStatus

pytestmark = pytest.mark.django_db

STUDY_PAGES = ["detail", "update", "scales", "validate"]  # pages accessibles en GET
STUDY_ACTIONS = ["start", "new_version", "archive", "restore"]  # boutons : POST uniquement


def list_url(org, name="list"):
    return reverse(f"risk_core:{name}", kwargs={"org_id": org.id})


def study_url(study, name="detail"):
    return reverse(
        f"risk_core:{name}", kwargs={"org_id": study.organization_id, "study_id": study.id}
    )


@pytest.fixture
def study(org_a):
    return services.create_study(actor=org_a[1][Role.RISK_MANAGER], name="Étude A")


def login(client, org_fixture, role):
    membership = org_fixture[1][role]
    client.force_login(membership.user)
    return membership


class TestCloisonnement:
    def test_etude_invisible_depuis_une_autre_organisation(self, client, study, org_b):
        login(client, org_b, Role.RSSI)
        assert study.name not in client.get(list_url(org_b[0])).content.decode()

    def test_404_sur_toutes_les_pages_et_actions(self, client, study, org_b):
        """RSSI de B, URL de A : l'organisation A n'existe pas pour lui."""
        login(client, org_b, Role.RSSI)
        for name in STUDY_PAGES:
            assert client.get(study_url(study, name)).status_code == 404, name
        for name in [*STUDY_ACTIONS, "validate"]:
            assert client.post(study_url(study, name)).status_code == 404, name

    def test_idor_etude_de_a_avec_l_organisation_de_b(self, client, study, org_b):
        """URL de MON organisation + identifiant d'une étude d'une AUTRE organisation."""
        login(client, org_b, Role.RSSI)
        kwargs = {"org_id": org_b[0].id, "study_id": study.id}
        assert client.get(reverse("risk_core:detail", kwargs=kwargs)).status_code == 404
        response = client.post(
            reverse("risk_core:update", kwargs=kwargs), {"name": "Piratée", "scope": ""}
        )
        assert response.status_code == 404
        assert client.post(reverse("risk_core:archive", kwargs=kwargs)).status_code == 404
        study.refresh_from_db()
        assert study.name == "Étude A" and not study.is_archived


class TestDroitsParRole:
    @pytest.mark.parametrize("role", Role.values)
    def test_tous_les_membres_consultent(self, client, study, org_a, role):
        login(client, org_a, role)
        assert client.get(list_url(org_a[0])).status_code == 200
        assert client.get(study_url(study)).status_code == 200

    @pytest.mark.parametrize("role", [Role.CONTRIBUTOR, Role.READER])
    def test_modification_interdite(self, client, study, org_a, role):
        login(client, org_a, role)
        assert client.get(list_url(org_a[0], "create")).status_code == 403
        for name in ["update", "scales"]:
            assert client.get(study_url(study, name)).status_code == 403, name
        for name in STUDY_ACTIONS:
            assert client.post(study_url(study, name)).status_code == 403, name
        assert client.post(list_url(org_a[0], "create"), {"name": "x"}).status_code == 403

    @pytest.mark.parametrize("role", [Role.RISK_MANAGER, Role.CONTRIBUTOR, Role.READER])
    def test_validation_reservee_au_rssi(self, client, study, org_a, role):
        services.start_study(actor=org_a[1][Role.RISK_MANAGER], study=study)
        login(client, org_a, role)
        assert client.get(study_url(study, "validate")).status_code == 403
        assert client.post(study_url(study, "validate")).status_code == 403
        study.refresh_from_db()
        assert study.status == StudyStatus.IN_PROGRESS

    def test_boutons_masques_pour_un_lecteur(self, client, study, org_a):
        login(client, org_a, Role.READER)
        html = client.get(study_url(study)).content.decode()
        assert study_url(study, "update") not in html
        assert study_url(study, "archive") not in html
        assert "Nouvelle étude" not in client.get(list_url(org_a[0])).content.decode()

    def test_les_actions_refusent_get(self, client, study, org_a):
        login(client, org_a, Role.RSSI)
        for name in STUDY_ACTIONS:
            assert client.get(study_url(study, name)).status_code == 405, name


class TestParcours:
    def test_creation(self, client, org_a):
        login(client, org_a, Role.RISK_MANAGER)
        response = client.post(
            list_url(org_a[0], "create"),
            {"name": "Nouvelle étude", "scope": "Périmètre", "method": "EBIOS_RM"},
        )
        study = RiskStudy.objects.get(name="Nouvelle étude")
        assert response.status_code == 302 and response["Location"] == study_url(study)
        assert study.method == "EBIOS_RM"

    def test_creation_mehari(self, client, org_a):
        login(client, org_a, Role.RISK_MANAGER)
        response = client.post(
            list_url(org_a[0], "create"), {"name": "Étude MEHARI", "method": "MEHARI"}
        )
        study = RiskStudy.objects.get(name="Étude MEHARI")
        assert response.status_code == 302 and study.method == "MEHARI"
        html = client.get(study_url(study)).content.decode()
        assert "Parcours MEHARI" in html and "Scénarios de risque" in html
        assert "Atelier 1" not in html

    def test_methode_obligatoire_et_controlee(self, client, org_a):
        login(client, org_a, Role.RISK_MANAGER)
        for data in ({"name": "Sans méthode"}, {"name": "Forgée", "method": "OCTAVE"}):
            assert client.post(list_url(org_a[0], "create"), data).status_code == 200
        assert not RiskStudy.objects.filter(name__in=["Sans méthode", "Forgée"]).exists()

    def test_erreur_metier_affichee_et_saisie_conservee(self, client, study, org_a):
        login(client, org_a, Role.RISK_MANAGER)
        response = client.post(
            list_url(org_a[0], "create"), {"name": "Étude A", "scope": "Gardé", "method": "MEHARI"}
        )
        html = response.content.decode()
        assert response.status_code == 200
        assert "déjà ce nom" in html and "Gardé" in html

    def test_etat_vide(self, client, org_a):
        login(client, org_a, Role.READER)
        assert "Aucune étude" in client.get(list_url(org_a[0])).content.decode()

    def test_parcours_complet_jusqu_a_la_nouvelle_version(self, client, study, org_a):
        login(client, org_a, Role.RSSI)
        client.post(study_url(study, "start"))
        client.post(study_url(study, "validate"))
        study.refresh_from_db()
        assert study.status == StudyStatus.VALIDATED

        response = client.post(study_url(study, "new_version"))
        v2 = RiskStudy.objects.get(previous_version=study)
        assert response["Location"] == study_url(v2)

    def test_etude_figee_redirige_avec_explication(self, client, study, org_a):
        rssi = login(client, org_a, Role.RSSI)
        services.start_study(actor=rssi, study=study)
        services.validate_study(actor=rssi, study=study)
        response = client.get(study_url(study, "update"), follow=True)
        assert response.redirect_chain[-1][0] == study_url(study)
        assert "plus modifiable" in response.content.decode()
        # Un POST direct (sans passer par la page) est refusé par le service.
        response = client.post(study_url(study, "update"), {"name": "Forcée", "scope": ""})
        assert "figée" in response.content.decode()
        study.refresh_from_db()
        assert study.name == "Étude A"

    def test_archivage_et_liste_des_archives(self, client, study, org_a):
        login(client, org_a, Role.RISK_MANAGER)
        client.post(study_url(study, "archive"))
        assert "Étude A" not in client.get(list_url(org_a[0])).content.decode()
        assert "Étude A" in client.get(list_url(org_a[0]) + "?archivees=1").content.decode()


class TestFormulaireEchelles:
    def _post_data(self, study, **overrides):
        """Reconstitue les données envoyées par le formulaire des échelles."""
        scale_set = study.scales
        data = {"acceptance_threshold": scale_set.acceptance_threshold}
        for key in ("gravity", "likelihood"):
            for n, level in enumerate(getattr(scale_set, f"{key}_levels"), start=1):
                data[f"{key}_label_{n}"] = level["label"]
                data[f"{key}_description_{n}"] = level["description"]
        for g in range(1, 5):
            for v in range(1, 5):
                data[f"cell_{g}_{v}"] = scale_set.matrix[g - 1][v - 1]
        data.update(overrides)
        return data

    def test_affichage_accessible(self, client, study, org_a):
        login(client, org_a, Role.RISK_MANAGER)
        html = client.get(study_url(study, "scales")).content.decode()
        # Chaque case de la matrice a un libellé explicite pour les lecteurs d'écran.
        assert 'for="id_cell_4_1"' in html
        assert "Niveau de risque pour la gravité G4 et la vraisemblance V1" in html

    def test_enregistrement(self, client, study, org_a):
        login(client, org_a, Role.RISK_MANAGER)
        response = client.post(
            study_url(study, "scales"),
            self._post_data(study, gravity_label_1="Négligeable", cell_1_4="LOW"),
        )
        assert response.status_code == 302
        study.scales.refresh_from_db()
        assert study.scales.gravity_levels[0]["label"] == "Négligeable"
        assert study.scales.matrix[0][3] == "LOW"

    def test_matrice_incoherente_message_explicite(self, client, study, org_a):
        login(client, org_a, Role.RISK_MANAGER)
        response = client.post(study_url(study, "scales"), self._post_data(study, cell_4_4="LOW"))
        html = response.content.decode()
        assert response.status_code == 200
        assert "Matrice incohérente" in html
        study.scales.refresh_from_db()
        assert study.scales.matrix == scales.default_scales()["matrix"]

    def test_valeur_inventee_refusee(self, client, study, org_a):
        login(client, org_a, Role.RISK_MANAGER)
        response = client.post(
            study_url(study, "scales"), self._post_data(study, cell_1_1="TRES_BAS")
        )
        assert response.status_code == 200
        study.scales.refresh_from_db()
        assert study.scales.matrix[0][0] == "LOW"

    def test_matrice_affichee_avec_libelles(self, client, study, org_a):
        """Le niveau de risque est écrit en toutes lettres, pas seulement en couleur."""
        login(client, org_a, Role.READER)
        html = client.get(study_url(study)).content.decode()
        assert '<span class="risk risk-CRITICAL">Critique</span>' in html


def test_evenements_lisibles_dans_le_journal(client, study, org_a):
    """Le RSSI lit dans le journal d'audit qui a validé l'étude et créé la version 2."""
    rssi = login(client, org_a, Role.RSSI)
    services.start_study(actor=rssi, study=study)
    services.validate_study(actor=rssi, study=study)
    services.create_new_version(actor=rssi, study=study)
    html = client.get(reverse("audit_log:organization", kwargs={"org_id": org_a[0].id})).content
    html = html.decode()
    assert "Étude validée" in html and "Statut : Validée" in html
    assert "Version 2 (à partir de la v1)" in html
