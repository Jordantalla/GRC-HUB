"""Services MEHARI : registre tenu à jour, règles, droits, cloisonnement, versions."""

import datetime

import pytest
from django.core.exceptions import PermissionDenied
from django.utils import timezone

from apps.audit_log.models import AuditAction, AuditEvent
from apps.mehari import services
from apps.mehari.models import Scenario
from apps.organizations.models import Role
from apps.risk_core import services as study_services
from apps.risk_core.models import Risk
from apps.risk_core.services import StudyError
from apps.treatment import services as treatment

from .conftest import scenario_data

pytestmark = pytest.mark.django_db


class TestRegistre:
    def test_un_scenario_cree_son_risque(self, scenario):
        """EF-25 CA2 : impact -> axe gravité, potentialité -> axe vraisemblance."""
        assert (scenario.potentiality, scenario.impact) == (2, 2)
        risk = scenario.risk
        assert risk.reference == "R1" and risk.name == scenario.name
        assert (risk.gravity, risk.computed_likelihood, risk.likelihood) == (2, 2, 2)
        assert risk.level == "MODERATE"  # matrice par défaut, case G2 / V2

    def test_trace_d_audit(self, scenario):
        event = AuditEvent.objects.get(action=AuditAction.MEHARI_SCENARIO_CREATED)
        assert event.target_id == str(scenario.pk)
        assert event.changes["risque"] == "R1"
        assert event.changes["potentialite"] == 2 and event.changes["impact"] == 2

    def test_modifier_la_cotation_met_le_risque_a_jour(self, manager, study, scenario):
        services.update_scenario(
            actor=manager,
            study=study,
            scenario=scenario,
            data=scenario_data(prevention=None, recovery=None, existing_measures=""),
        )
        risk = Risk.objects.get(pk=scenario.risk_id)
        assert (risk.gravity, risk.likelihood, risk.level) == (3, 4, "CRITICAL")
        event = AuditEvent.objects.get(action=AuditAction.MEHARI_SCENARIO_UPDATED)
        assert "prévention" in event.changes["champs"]
        assert event.changes["registre"].startswith("R1 : ")

    def test_les_decisions_du_registre_sont_conservees(self, manager, study, scenario):
        """Traitement et résiduel saisis au registre ; une hausse efface le résiduel incohérent."""
        study_services.update_risk(
            actor=manager,
            study=study,
            risk=scenario.risk,
            data={
                "owner": "DSI",
                "treatment_strategy": "REDUCE",
                "residual_gravity": 1,
                "residual_likelihood": 2,
                "residual_justification": "MDM et effacement à distance",
            },
        )
        services.update_scenario(
            actor=manager, study=study, scenario=scenario, data={"description": "Précisé"}
        )
        risk = Risk.objects.get(pk=scenario.risk_id)
        assert risk.owner == "DSI" and risk.residual_gravity == 1  # inchangé
        services.update_scenario(
            actor=manager, study=study, scenario=scenario, data={"intrinsic_impact": 1}
        )
        risk.refresh_from_db()
        assert risk.gravity == 1 and risk.residual_gravity == 1  # toujours cohérent
        assert risk.owner == "DSI"

    def test_rien_a_tracer_si_rien_ne_change(self, manager, study, scenario):
        services.update_scenario(actor=manager, study=study, scenario=scenario, data={})
        assert not AuditEvent.objects.filter(action=AuditAction.MEHARI_SCENARIO_UPDATED).exists()

    def test_supprimer_retire_le_risque(self, manager, study, scenario):
        risk_id = scenario.risk_id
        services.delete_scenario(actor=manager, study=study, scenario=scenario)
        assert not Scenario.objects.filter(pk=scenario.pk).exists()
        assert not Risk.all_objects.filter(pk=risk_id).exists()
        event = AuditEvent.objects.get(action=AuditAction.MEHARI_SCENARIO_DELETED)
        assert event.target_id == str(scenario.pk) and "retiré" in event.changes["registre"]

    def test_un_risque_accepte_est_archive_et_non_supprime(self, rssi, manager, study, scenario):
        treatment.accept_risk(
            actor=rssi,
            risk=scenario.risk,
            data={
                "review_date": timezone.localdate() + datetime.timedelta(days=90),
                "comment": "Accepté en comité",
            },
        )
        services.delete_scenario(actor=manager, study=study, scenario=scenario)
        risk = Risk.all_objects.get(pk=scenario.risk_id)
        assert risk.is_archived
        assert (
            "archivé"
            in AuditEvent.objects.get(action=AuditAction.MEHARI_SCENARIO_DELETED).changes[
                "registre"
            ]
        )

    def test_un_risque_par_scenario(self, manager, study, scenario):
        other = services.create_scenario(
            actor=manager, study=study, data=scenario_data(name="Panne du serveur")
        )
        assert other.risk.reference == "R2"
        assert Risk.objects.filter(study=study).count() == 2


class TestRegles:
    def test_mesure_efficace_sans_description(self, manager, study):
        with pytest.raises(StudyError, match="Décrivez les mesures"):
            services.create_scenario(
                actor=manager, study=study, data=scenario_data(existing_measures="  ")
            )
        assert not Risk.all_objects.filter(study=study).exists()  # transaction annulée

    def test_intitule_unique_sans_tenir_compte_de_la_casse(self, manager, study, scenario):
        with pytest.raises(StudyError, match="déjà cet intitulé"):
            services.create_scenario(
                actor=manager,
                study=study,
                data=scenario_data(name="VOL D'UN PORTABLE DE CONSULTATION"),
            )
        assert Risk.all_objects.filter(study=study).count() == 1

    @pytest.mark.parametrize(
        ("field", "value", "message"),
        [
            ("name", "  ", "intitulé"),
            ("asset", "", "actif"),
            ("criterion", "EFFICIENCY", "Critère"),
            ("natural_exposure", 5, "exposition"),
            ("prevention", 0, "efficacité"),
            ("name", "x" * 201, "trop long"),
        ],
    )
    def test_donnees_invalides(self, manager, study, field, value, message):
        with pytest.raises(StudyError, match=message):
            services.create_scenario(
                actor=manager, study=study, data=scenario_data(**{field: value})
            )

    def test_liste_blanche(self, manager, study, scenario):
        with pytest.raises(PermissionDenied):
            services.update_scenario(
                actor=manager, study=study, scenario=scenario, data={"risk": None}
            )
        with pytest.raises(PermissionDenied):
            services.create_scenario(
                actor=manager, study=study, data={**scenario_data(), "organization": None}
            )


class TestDroitsEtCloisonnement:
    @pytest.mark.parametrize("role", [Role.READER, Role.AUDITOR])
    def test_lecteur_et_auditeur_refuses(self, org_a, study, role):
        with pytest.raises(PermissionDenied):
            services.create_scenario(actor=org_a[1][role], study=study, data=scenario_data())

    def test_etude_ebios_refusee(self, manager):
        """Un scénario MEHARI ne peut pas entrer dans une étude EBIOS RM (requête forgée)."""
        ebios = study_services.create_study(actor=manager, name="Étude EBIOS")
        with pytest.raises(PermissionDenied):
            services.create_scenario(actor=manager, study=ebios, data=scenario_data())

    def test_autre_organisation(self, org_b, study, scenario):
        with pytest.raises(PermissionDenied):
            services.create_scenario(actor=org_b[1][Role.RSSI], study=study, data=scenario_data())
        with pytest.raises(PermissionDenied):
            services.delete_scenario(actor=org_b[1][Role.RSSI], study=study, scenario=scenario)
        assert Scenario.objects.filter(pk=scenario.pk).exists()

    def test_scenario_d_une_autre_etude(self, manager, study, scenario):
        other = study_services.create_study(actor=manager, name="Autre", method="MEHARI")
        with pytest.raises(PermissionDenied):
            services.update_scenario(
                actor=manager, study=other, scenario=scenario, data={"name": "Piraté"}
            )
        assert services.get_scenario(other, scenario.pk) is None

    def test_etude_validee_figee(self, manager, rssi, study, scenario):
        study_services.start_study(actor=manager, study=study)
        study_services.validate_study(actor=rssi, study=study)
        with pytest.raises(StudyError, match="figée"):
            services.update_scenario(
                actor=manager, study=study, scenario=scenario, data={"name": "Autre"}
            )
        with pytest.raises(StudyError, match="figée"):
            services.delete_scenario(actor=manager, study=study, scenario=scenario)


class TestNouvelleVersion:
    def test_scenarios_copies_et_relies_aux_risques_copies(self, manager, rssi, study, scenario):
        study_services.start_study(actor=manager, study=study)
        study_services.validate_study(actor=rssi, study=study)
        new = study_services.create_new_version(actor=manager, study=study)
        assert new.method == "MEHARI"
        copy = Scenario.objects.get(study=new)
        assert copy.pk != scenario.pk and copy.name == scenario.name
        assert copy.prevention == 4 and copy.existing_measures == scenario.existing_measures
        assert copy.risk.study_id == new.pk and copy.risk.number == scenario.risk.number
        # La version figée n'a pas bougé.
        assert Scenario.objects.get(pk=scenario.pk).risk_id == scenario.risk_id

    def test_une_etude_ebios_ne_copie_aucun_scenario(self, manager, rssi):
        ebios = study_services.create_study(actor=manager, name="Étude EBIOS")
        study_services.start_study(actor=manager, study=ebios)
        study_services.validate_study(actor=rssi, study=ebios)
        new = study_services.create_new_version(actor=manager, study=ebios)
        assert not Scenario.objects.filter(study=new).exists()
