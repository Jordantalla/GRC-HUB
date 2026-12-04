"""Pages MEHARI : droits, cloisonnement (organisation, étude, méthode), formulaires."""

import pytest
from django.urls import reverse
from django.utils.html import escape

from apps.audit_log.models import AuditAction, AuditEvent
from apps.mehari.forms import ScenarioForm
from apps.mehari.models import Scenario
from apps.mehari.services import SCENARIO_FIELDS
from apps.organizations.models import Role
from apps.risk_core import services as study_services
from apps.risk_core.models import Risk

pytestmark = pytest.mark.django_db


def m_url(study, name="scenarios", scenario=None):
    kwargs = {"org_id": study.organization_id, "study_id": study.id}
    if scenario is not None:
        kwargs["scenario_id"] = scenario.id
    return reverse(f"mehari:{name}", kwargs=kwargs)


def login(client, org_fixture, role):
    membership = org_fixture[1][role]
    client.force_login(membership.user)
    return membership


def post_data(**overrides):
    data = {
        "name": "Rançongiciel sur le serveur de fichiers",
        "asset": "Serveur de fichiers",
        "criterion": "AVAILABILITY",
        "description": "",
        "natural_exposure": "3",
        "intrinsic_impact": "4",
        "dissuasion": "",
        "prevention": "3",
        "confinement": "",
        "palliation": "",
        "recovery": "4",
        "existing_measures": "EDR sur les postes, sauvegardes hors ligne testées.",
    }
    data.update(overrides)
    return data


def test_le_formulaire_respecte_la_liste_blanche():
    assert tuple(ScenarioForm._meta.fields) == SCENARIO_FIELDS
    assert set(ScenarioForm().fields) == set(SCENARIO_FIELDS)


class TestConsultation:
    @pytest.mark.parametrize("role", list(Role))
    def test_tous_les_membres_consultent(self, client, org_a, study, scenario, role):
        login(client, org_a, role)
        response = client.get(m_url(study))
        assert response.status_code == 200
        html = response.content.decode()
        assert escape(scenario.name) in html and "P2" in html and "I2" in html
        assert ("Ajouter un scénario" in html) == (role in (Role.RSSI, Role.RISK_MANAGER))

    def test_etat_vide(self, client, org_a, study):
        login(client, org_a, Role.READER)
        assert "Aucun scénario pour le moment" in client.get(m_url(study)).content.decode()

    def test_fiche_de_l_etude_mene_aux_scenarios(self, client, org_a, study):
        login(client, org_a, Role.READER)
        detail = reverse(
            "risk_core:detail", kwargs={"org_id": study.organization_id, "study_id": study.id}
        )
        assert m_url(study) in client.get(detail).content.decode()


class TestCloisonnement:
    def test_autre_organisation_404(self, client, org_b, study, scenario):
        login(client, org_b, Role.RSSI)
        assert client.get(m_url(study)).status_code == 404
        assert client.get(m_url(study, "create")).status_code == 404
        assert client.get(m_url(study, "update", scenario)).status_code == 404
        assert client.post(m_url(study, "delete", scenario)).status_code == 404
        assert Scenario.objects.filter(pk=scenario.pk).exists()

    def test_scenario_d_une_autre_etude_404(self, client, org_a, manager, scenario):
        other = study_services.create_study(actor=manager, name="Autre", method="MEHARI")
        login(client, org_a, Role.RISK_MANAGER)
        url = m_url(other, "update", scenario)
        assert client.get(url).status_code == 404
        assert client.post(url, post_data()).status_code == 404
        assert client.post(m_url(other, "delete", scenario)).status_code == 404

    def test_pages_mehari_sur_une_etude_ebios_404(self, client, org_a, manager):
        ebios = study_services.create_study(actor=manager, name="Étude EBIOS")
        login(client, org_a, Role.RISK_MANAGER)
        assert client.get(m_url(ebios)).status_code == 404
        assert client.post(m_url(ebios, "create"), post_data()).status_code == 404
        assert not Scenario.objects.exists()

    def test_pages_ebios_sur_une_etude_mehari_404(self, client, org_a, study):
        login(client, org_a, Role.RISK_MANAGER)
        kwargs = {"org_id": study.organization_id, "study_id": study.id}
        for name in ("workshop1", "workshop5", "thresholds"):
            assert client.get(reverse(f"ebios:{name}", kwargs=kwargs)).status_code == 404
        assert client.post(reverse("ebios:register_sync", kwargs=kwargs)).status_code == 404
        url = reverse("ebios:item_create", kwargs={**kwargs, "kind": "missions"})
        assert client.post(url, {"name": "Mission"}).status_code == 404

    def test_le_registre_mehari_ne_renvoie_pas_vers_l_atelier_5(self, client, org_a, study):
        """Le registre d'une étude MEHARI renvoie vers ses scénarios, pas vers une page 404."""
        login(client, org_a, Role.READER)
        kwargs = {"org_id": study.organization_id, "study_id": study.id}
        page = client.get(reverse("risk_core:register", kwargs=kwargs)).content.decode()
        assert reverse("ebios:workshop5", kwargs=kwargs) not in page
        assert m_url(study) in page


class TestDroits:
    @pytest.mark.parametrize("role", [Role.READER, Role.AUDITOR])
    def test_lecture_seule(self, client, org_a, study, scenario, role):
        login(client, org_a, role)
        assert client.get(m_url(study, "create")).status_code == 403
        assert client.post(m_url(study, "create"), post_data()).status_code == 403
        assert client.post(m_url(study, "delete", scenario)).status_code == 403
        assert Scenario.objects.count() == 1

    def test_anonyme_redirige(self, client, study):
        response = client.get(m_url(study))
        assert response.status_code == 302 and "/comptes/login/" in response["Location"]

    def test_etude_validee_redirige_avec_explication(self, client, org_a, manager, rssi, study):
        study_services.start_study(actor=manager, study=study)
        study_services.validate_study(actor=rssi, study=study)
        login(client, org_a, Role.RISK_MANAGER)
        response = client.get(m_url(study, "create"), follow=True)
        assert "plus modifiable" in response.content.decode()
        response = client.post(m_url(study, "create"), post_data(), follow=True)
        assert "figée" in response.content.decode()
        assert not Scenario.objects.exists()


class TestFormulaires:
    def test_ajout(self, client, org_a, study):
        login(client, org_a, Role.RISK_MANAGER)
        response = client.post(m_url(study, "create"), post_data())
        assert response.status_code == 302 and response["Location"] == m_url(study)
        scenario = Scenario.objects.get()
        assert (scenario.potentiality, scenario.impact) == (2, 2)
        assert scenario.dissuasion is None and scenario.recovery == 4
        assert scenario.risk.level == "MODERATE"
        page = client.get(m_url(study)).content.decode()
        assert "potentialité P2, impact I2" in page and "R1" in page

    def test_erreur_metier_affichee_et_saisie_conservee(self, client, org_a, study):
        login(client, org_a, Role.RISK_MANAGER)
        response = client.post(m_url(study, "create"), post_data(existing_measures=""))
        html = response.content.decode()
        assert response.status_code == 200
        assert "Décrivez les mesures" in html and "Serveur de fichiers" in html
        assert not Risk.all_objects.exists()

    def test_valeur_forgee_refusee(self, client, org_a, study):
        login(client, org_a, Role.RISK_MANAGER)
        for forged in ({"natural_exposure": "9"}, {"prevention": "7"}, {"criterion": "X"}):
            assert client.post(m_url(study, "create"), post_data(**forged)).status_code == 200
        assert not Scenario.objects.exists()

    def test_cotation_a_choisir_explicitement(self, client, org_a, study):
        login(client, org_a, Role.RISK_MANAGER)
        html = client.get(m_url(study, "create")).content.decode()
        assert '<option value="" selected>Choisir un niveau</option>' in html
        response = client.post(m_url(study, "create"), post_data(natural_exposure=""))
        assert response.status_code == 200 and not Scenario.objects.exists()

    def test_modification(self, client, org_a, study, scenario):
        login(client, org_a, Role.RISK_MANAGER)
        form_page = client.get(m_url(study, "update", scenario)).content.decode()
        assert "Portables des médecins" in form_page
        response = client.post(
            m_url(study, "update", scenario),
            post_data(name=scenario.name, prevention="", recovery="", existing_measures=""),
        )
        assert response.status_code == 302
        scenario.refresh_from_db()
        assert scenario.risk.likelihood == 3 and scenario.risk.gravity == 4

    def test_suppression_confirmee(self, client, org_a, study, scenario):
        login(client, org_a, Role.RISK_MANAGER)
        confirmation = client.get(m_url(study, "delete", scenario)).content.decode()
        assert "définitive" in confirmation and "R1" in confirmation
        response = client.post(m_url(study, "delete", scenario))
        assert response.status_code == 302
        assert not Scenario.objects.exists() and not Risk.all_objects.exists()
        assert AuditEvent.objects.filter(action=AuditAction.MEHARI_SCENARIO_DELETED).exists()

    def test_accessibilite_du_formulaire(self, client, org_a, study):
        """Groupes annoncés (fieldset/legend), libellés reliés, aides reliées."""
        login(client, org_a, Role.RISK_MANAGER)
        html = client.get(m_url(study, "create")).content.decode()
        assert html.count("<fieldset") >= 3
        assert "<legend>Sans aucune mesure</legend>" in html
        assert 'for="id_natural_exposure"' in html
        assert 'aria-describedby="id_prevention_helptext"' in html
