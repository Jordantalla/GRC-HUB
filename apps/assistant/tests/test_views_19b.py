"""
Étape 19b dans l'application : panneaux des ateliers 3 à 5 et de MEHARI, page
« Contrôle de l'étude » (EF-101 CA2), rappel avant validation (CA6), droits,
cloisonnement et nombre de requêtes (EF-103).
"""

import datetime

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from apps.compliance import services as compliance_services
from apps.compliance.models import ComplianceStatus, Framework, RequirementAssessment
from apps.ebios import services as ebios_services
from apps.ebios.tests.conftest import add
from apps.mehari import services as mehari_services
from apps.mehari.tests.conftest import scenario_data
from apps.organizations.models import Role
from apps.risk_core import services as study_services
from apps.risk_core.models import Risk, StudyStatus
from apps.treatment import services as treatment_services
from apps.treatment.models import SecurityMeasure

pytestmark = pytest.mark.django_db

PANEL = 'class="card assistant-panel"'


def logged(client, membership, checks=True):
    membership.user.assistant_checks = checks
    membership.user.save(update_fields=["assistant_checks"])
    client.force_login(membership.user)
    return client


def kw(study):
    return {"org_id": study.organization_id, "study_id": study.id}


def w_url(study, number):
    return reverse(f"ebios:workshop{number}", kwargs=kw(study))


def control_url(study):
    return reverse("assistant:study", kwargs=kw(study))


@pytest.fixture
def register(manager, study, strategic):
    """Ateliers 4 et 5 : un scénario opérationnel V3 mal justifié, registre à jour."""
    add(
        manager, study, "scenarios-operationnels", name="Hameçonnage",
        strategic_scenario=strategic["scenario"], operating_mode="Courriel piégé",
        supporting_assets=[], likelihood=3, likelihood_justification="Fréquent",
    )  # fmt: skip
    ebios_services.sync_register(actor=manager, study=study)
    return Risk.objects.get(study=study)


@pytest.fixture
def late_measure(org_a, manager, register):
    contributor = org_a[1][Role.CONTRIBUTOR]
    measure = treatment_services.create_measure(
        actor=manager,
        data={
            "title": "Bastion d'administration",
            "measure_type": "PROTECTION",
            "owner": contributor,
            "due_date": datetime.date.today() + datetime.timedelta(days=30),
            "risks": [register],
        },
    )
    SecurityMeasure.objects.filter(pk=measure.pk).update(
        due_date=datetime.date.today() - datetime.timedelta(days=3)
    )
    return measure


# --- Panneaux des ateliers 3 à 5 -------------------------------------------------- #


class TestPanneauxAteliers:
    def test_atelier_3(self, client, manager, study, strategic):
        strategic["scenario"].attack_path = "Par l'éditeur"
        strategic["scenario"].save(update_fields=["attack_path"])
        page = logged(client, manager).get(w_url(study, 3)).content.decode()
        assert PANEL in page and "est très succinct" in page

    def test_atelier_4(self, client, manager, study, register):
        page = logged(client, manager).get(w_url(study, 4)).content.decode()
        assert "est coté V3 avec une justification très brève" in page
        assert "Aucun scénario opérationnel ne vise le bien support « Serveur DPI »" in page

    def test_atelier_5_mesure_en_retard_et_lien(self, client, manager, study, late_measure):
        page = logged(client, manager).get(w_url(study, 5)).content.decode()
        assert "est en retard" in page
        edit = reverse(
            "treatment:update",
            kwargs={"org_id": study.organization_id, "measure_id": late_measure.id},
        )
        assert f'href="{edit}"' in page

    def test_atelier_5_strategie_manquante_et_lien_vers_le_risque(
        self, client, manager, study, register
    ):
        """G4 × V3 dépasse le seuil d'acceptation par défaut ; aucune stratégie choisie."""
        assert register.level and not register.treatment_strategy
        page = logged(client, manager).get(w_url(study, 5)).content.decode()
        assert "dépasse le seuil d&#x27;acceptation et n&#x27;a pas de stratégie" in page
        edit = reverse("risk_core:risk_update", kwargs={**kw(study), "risk_id": register.id})
        assert f'href="{edit}"' in page

    def test_lien_absent_pour_le_lecteur(self, client, org_a, study, late_measure):
        page = logged(client, org_a[1][Role.READER]).get(w_url(study, 5)).content.decode()
        assert "est en retard" in page and "assistant-edit" not in page

    @pytest.mark.parametrize("number", [3, 4, 5])
    def test_aucune_requete_supplementaire(self, client, manager, study, late_measure, number):
        counts = {}
        for checks in (False, True):
            logged(client, manager, checks=checks)
            with CaptureQueriesContext(connection) as queries:
                assert client.get(w_url(study, number)).status_code == 200
            counts[checks] = len(queries)
        assert counts[True] == counts[False]


# --- MEHARI ---------------------------------------------------------------------- #


@pytest.fixture
def mehari_study(manager):
    return study_services.create_study(actor=manager, name="Étude MEHARI", method="MEHARI")


class TestMehari:
    def test_panneau(self, client, manager, mehari_study):
        mehari_services.create_scenario(
            actor=manager,
            study=mehari_study,
            data=scenario_data(existing_measures="Chiffrement", intrinsic_impact=4, recovery=None),
        )
        url = reverse("mehari:scenarios", kwargs=kw(mehari_study))
        page = logged(client, manager).get(url).content.decode()
        assert "mesures en place sont décrites très brièvement" in page
        assert "impact intrinsèque maximal" in page

    def test_absent_si_desactive(self, client, manager, mehari_study):
        url = reverse("mehari:scenarios", kwargs=kw(mehari_study))
        assert PANEL not in logged(client, manager, checks=False).get(url).content.decode()

    def test_page_de_controle(self, client, manager, mehari_study):
        mehari_services.create_scenario(
            actor=manager, study=mehari_study, data=scenario_data(existing_measures="Chiffrement")
        )
        page = logged(client, manager).get(control_url(mehari_study)).content.decode()
        assert "Scénarios MEHARI" in page and "décrites très brièvement" in page


# --- Page « Contrôle de l'étude » ------------------------------------------------- #


class TestPageDeControle:
    def test_desactive_propose_l_activation(self, client, manager, study, strategic):
        page = logged(client, manager, checks=False).get(control_url(study)).content.decode()
        assert "Activer les contrôles" in page and "assistant-finding" not in page

    def test_regroupe_les_ateliers(self, client, manager, study, register):
        page = logged(client, manager).get(control_url(study)).content.decode()
        assert "Atelier 2" in page and "Atelier 4" in page
        assert page.index("À corriger") < page.index("Conseil")

    def test_tri_du_plus_grave_au_moins_grave(self, client, manager, study, register):
        response = logged(client, manager).get(control_url(study))
        levels = [entry.finding.level for entry in response.context["report"].entries]
        assert levels == sorted(levels) and levels

    def test_lecteur_sans_lien(self, client, org_a, study, register):
        page = logged(client, org_a[1][Role.READER]).get(control_url(study)).content.decode()
        assert "assistant-finding" in page and "assistant-edit" not in page

    def test_cloisonnement(self, client, org_b, study):
        assert logged(client, org_b[1][Role.RSSI]).get(control_url(study)).status_code == 404

    def test_anonyme(self, client, study):
        response = client.get(control_url(study))
        assert response.status_code == 302 and "login" in response["Location"]

    def test_soa_exclue_alors_que_planifiee(self, client, manager, study, late_measure):
        iso = Framework.objects.get(code="ISO27001")
        assessment = compliance_services.create_assessment(
            actor=manager, data={"framework": iso, "name": "ISO"}
        )
        item = RequirementAssessment.objects.filter(
            assessment=assessment, requirement__ref__startswith="A."
        ).first()
        compliance_services.assess_requirement(
            actor=manager,
            item=item,
            data={
                "status": ComplianceStatus.NOT_APPLICABLE,
                "justification": "Hors périmètre",
                "measures": [late_measure],
            },
        )
        page = logged(client, manager).get(control_url(study)).content.decode()
        assert f"La mesure {item.requirement.ref} est exclue" in page
        edit = reverse(
            "compliance:item",
            kwargs={
                "org_id": study.organization_id,
                "assessment_id": assessment.id,
                "item_id": item.id,
            },
        )
        assert f'href="{edit}"' in page

    def test_requetes_independantes_du_volume(self, client, manager, study, register):
        """EF-103 CA4 : ajouter des éléments ne change pas le nombre de requêtes."""

        def count():
            with CaptureQueriesContext(connection) as queries:
                assert client.get(control_url(study)).status_code == 200
            return len(queries)

        logged(client, manager)
        before = count()
        for number in range(3):
            add(
                manager, study, "biens-supports", name=f"Poste {number}",
                asset_type="HARDWARE", owner="DSI", business_values=[], description="",
            )  # fmt: skip
        assert count() == before

    def test_lien_depuis_la_fiche_seulement_si_active(self, client, manager, study):
        detail = reverse("risk_core:detail", kwargs=kw(study))
        assert control_url(study) not in (
            logged(client, manager, checks=False).get(detail).content.decode()
        )
        assert control_url(study) in logged(client, manager).get(detail).content.decode()


# --- Rappel avant validation (EF-101 CA6) ----------------------------------------- #


class TestRappelAvantValidation:
    @pytest.fixture
    def started(self, manager, study, register):
        study_services.start_study(actor=manager, study=study)
        return study

    def test_rappel_affiche(self, client, rssi, started):
        url = reverse("risk_core:validate", kwargs=kw(started))
        page = logged(client, rssi).get(url).content.decode()
        assert "signalé" in page and "à corriger" in page and control_url(started) in page

    def test_pas_de_rappel_si_desactive(self, client, rssi, started):
        url = reverse("risk_core:validate", kwargs=kw(started))
        assert (
            'alert-label">Assistant :'
            not in logged(client, rssi, checks=False).get(url).content.decode()
        )

    def test_validation_toujours_possible(self, client, rssi, started):
        """RM-16 : l'assistant informe, il ne bloque pas."""
        url = reverse("risk_core:validate", kwargs=kw(started))
        logged(client, rssi).post(url)
        started.refresh_from_db()
        assert started.status == StudyStatus.VALIDATED


def test_page_de_controle_en_anglais(client, manager, study, late_measure):
    """EF-103 CA3 : textes de l'étape 19b traduits, pluriels et dates compris."""
    manager.user.language = "en"
    manager.user.save(update_fields=["language"])
    page = logged(client, manager).get(control_url(study)).content.decode()
    assert "Study check" in page and "points to review" in page and "Workshop 4" in page
    assert "is overdue (due" in page and "has no treatment strategy" in page
