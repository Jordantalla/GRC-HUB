"""Tests des règles métier de l'atelier 1 (EF-20)."""

import pytest
from django.core.exceptions import PermissionDenied

from apps.audit_log.models import AuditAction, AuditEvent
from apps.ebios import services
from apps.ebios.kinds import KINDS
from apps.ebios.models import BusinessValue, FearedEvent, Mission, SupportingAsset
from apps.ebios.workshop1 import evaluate_completeness, workshop1_content
from apps.organizations.models import Role
from apps.risk_core import services as study_services
from apps.risk_core.services import StudyError

from .conftest import add

pytestmark = pytest.mark.django_db


def _last_event():
    return AuditEvent.objects.order_by("-sequence").first()


def _freeze(study, manager, rssi):
    study_services.start_study(actor=manager, study=study)
    study_services.validate_study(actor=rssi, study=study)


class TestCreation:
    def test_jeu_complet_cree_et_trace(self, workshop, study):
        assert workshop["value"].mission == workshop["mission"]
        assert list(workshop["asset"].business_values.all()) == [workshop["value"]]
        for item in workshop.values():
            assert item.study == study and item.organization == study.organization
        event = _last_event()
        assert event.action == AuditAction.WORKSHOP_ITEM_CREATED
        assert event.changes == {"element": "référentiel"}

    def test_categories_normalisees(self, workshop):
        """Ordre stable, quel que soit l'ordre de saisie."""
        assert workshop["event"].impact_categories == ["MISSIONS", "HUMAN"]

    @pytest.mark.parametrize("role", [Role.CONTRIBUTOR, Role.READER])
    def test_roles_sans_droit(self, org_a, study, role):
        with pytest.raises(PermissionDenied):
            add(org_a[1][role], study, "missions", name="Interdit", description="")
        assert not Mission.objects.exists()

    def test_nom_unique_dans_l_etude_sans_tenir_compte_de_la_casse(self, manager, workshop, study):
        with pytest.raises(StudyError, match="existe déjà"):
            add(
                manager, study, "valeurs-metier", name="DOSSIER PATIENT", nature="PROCESS",
                owner="x", mission=None, description="",
            )  # fmt: skip

    def test_meme_nom_dans_une_autre_etude(self, manager, workshop):
        other = study_services.create_study(actor=manager, name="Autre étude")
        add(manager, other, "missions", name="Prendre en charge les urgences", description="")


class TestCloisonnementDesRelations:
    """Un élément ne peut être relié qu'à des éléments de la MÊME étude."""

    def test_mission_d_une_autre_etude(self, manager, workshop):
        other = study_services.create_study(actor=manager, name="Autre étude")
        with pytest.raises(PermissionDenied):
            add(
                manager, other, "valeurs-metier", name="V", nature="PROCESS", owner="x",
                mission=workshop["mission"], description="",
            )  # fmt: skip

    def test_valeur_metier_d_une_autre_organisation(self, org_b, workshop):
        rssi_b = org_b[1][Role.RSSI]
        study_b = study_services.create_study(actor=rssi_b, name="Étude B")
        with pytest.raises(PermissionDenied):
            add(
                rssi_b, study_b, "biens-supports", name="Serveur", asset_type="HARDWARE",
                owner="x", business_values=[workshop["value"]], description="",
            )  # fmt: skip
        assert not SupportingAsset.objects.filter(study=study_b).exists()

    def test_champ_hors_liste_blanche_refuse(self, manager, study, org_b):
        """Affectation de masse : impossible d'imposer l'organisation ou l'étude."""
        with pytest.raises(PermissionDenied):
            add(manager, study, "missions", name="M", description="", organization=org_b[0])

    def test_element_d_une_autre_etude_introuvable(self, manager, workshop):
        other = study_services.create_study(actor=manager, name="Autre étude")
        assert services.get_item(KINDS["missions"], other, workshop["mission"].pk) is None


class TestEvenementRedoute:
    def _data(self, workshop, **overrides):
        data = {
            "business_value": workshop["value"],
            "criterion": "INTEGRITY",
            "description": "Altération",
            "impact_categories": ["LEGAL"],
            "impacts": "",
            "gravity": 2,
        }
        return {**data, **overrides}

    @pytest.mark.parametrize("gravity", [0, 5, -1, True, "3", None])
    def test_gravite_hors_echelle(self, manager, study, workshop, gravity):
        with pytest.raises(StudyError, match="gravité"):
            add(manager, study, "evenements-redoutes", **self._data(workshop, gravity=gravity))

    @pytest.mark.parametrize("categories", [[], ["INVENTEE"], "LEGAL"])
    def test_categories_invalides(self, manager, study, workshop, categories):
        with pytest.raises(StudyError):
            add(
                manager,
                study,
                "evenements-redoutes",
                **self._data(workshop, impact_categories=categories),
            )

    def test_critere_inconnu_refuse_par_la_validation_du_modele(self, manager, study, workshop):
        with pytest.raises(StudyError):
            add(manager, study, "evenements-redoutes", **self._data(workshop, criterion="X"))


class TestModificationEtSuppression:
    def test_modification_tracee(self, manager, study, workshop):
        kind = KINDS["biens-supports"]
        data = {f: getattr(workshop["asset"], f) for f in kind.fields if f != "business_values"}
        data["owner"] = "Prestataire infogérance"
        data["business_values"] = []
        services.update_item(
            actor=manager, study=study, kind=kind, item=workshop["asset"], data=data
        )
        workshop["asset"].refresh_from_db()
        assert workshop["asset"].owner == "Prestataire infogérance"
        assert not workshop["asset"].business_values.exists()
        assert set(_last_event().changes["champs"]) == {"responsable", "valeurs métier supportées"}

    def test_aucune_trace_sans_changement(self, manager, study, workshop):
        kind = KINDS["missions"]
        count = AuditEvent.objects.count()
        data = {f: getattr(workshop["mission"], f) for f in kind.fields}
        services.update_item(
            actor=manager, study=study, kind=kind, item=workshop["mission"], data=data
        )
        assert AuditEvent.objects.count() == count

    def test_suppression_bloquee_si_element_utilise(self, manager, study, workshop):
        count = AuditEvent.objects.count()
        with pytest.raises(StudyError, match="encore utilisé"):
            services.delete_item(
                actor=manager, study=study, kind=KINDS["valeurs-metier"], item=workshop["value"]
            )
        assert BusinessValue.objects.filter(pk=workshop["value"].pk).exists()
        assert AuditEvent.objects.count() == count  # rien n'est tracé : rien n'a eu lieu

    def test_suppression_tracee(self, manager, study, workshop):
        event_id = workshop["event"].pk
        services.delete_item(
            actor=manager, study=study, kind=KINDS["evenements-redoutes"], item=workshop["event"]
        )
        assert not FearedEvent.objects.filter(pk=event_id).exists()
        last = _last_event()
        assert last.action == AuditAction.WORKSHOP_ITEM_DELETED
        assert last.target_id == str(event_id)  # la trace survit à la suppression

    def test_etude_figee(self, manager, rssi, study, workshop):
        _freeze(study, manager, rssi)
        with pytest.raises(StudyError, match="figée"):
            add(manager, study, "missions", name="Nouvelle", description="")
        with pytest.raises(StudyError, match="figée"):
            services.delete_item(
                actor=manager, study=study, kind=KINDS["socle"], item=workshop["baseline"]
            )


class TestNouvelleVersion:
    def test_copie_complete_avec_liens_reconstruits(self, manager, rssi, study, workshop):
        _freeze(study, manager, rssi)
        v2 = study_services.create_new_version(actor=manager, study=study)

        value = BusinessValue.objects.get(study=v2)
        mission = Mission.objects.get(study=v2)
        asset = SupportingAsset.objects.get(study=v2)
        event = FearedEvent.objects.get(study=v2)
        # Ce sont de NOUVEAUX objets...
        assert value.pk != workshop["value"].pk
        # ...reliés entre eux, et non aux éléments de la version figée.
        assert value.mission == mission
        assert list(asset.business_values.all()) == [value]
        assert event.business_value == value
        assert (event.gravity, event.impact_categories) == (4, ["MISSIONS", "HUMAN"])
        assert workshop1_content(v2)["done_count"] == workshop1_content(study)["done_count"]
        # La version 1 est inchangée.
        assert BusinessValue.objects.filter(study=study).count() == 1

    def test_echec_de_copie_annule_la_version(self, monkeypatch, manager, rssi, study, workshop):
        _freeze(study, manager, rssi)

        def broken(**kwargs):
            raise RuntimeError("panne")

        monkeypatch.setattr(BusinessValue.objects, "create", broken)
        with pytest.raises(RuntimeError):
            study_services.create_new_version(actor=manager, study=study)
        assert not study.__class__.objects.filter(previous_version=study).exists()


def test_pas_d_action_sans_trace(monkeypatch, manager, study):
    def broken(**kwargs):
        raise RuntimeError("journal indisponible")

    monkeypatch.setattr(services, "record_event", broken)
    with pytest.raises(RuntimeError):
        add(manager, study, "missions", name="M", description="")
    assert not Mission.objects.exists()


class TestCompletude:
    def test_atelier_vide(self):
        checks = evaluate_completeness(
            missions=0, assets=0, baseline=0, values_with_assets=[], values_with_events=[]
        )
        assert not any(check.ok for check in checks)

    def test_atelier_complet(self):
        checks = evaluate_completeness(
            missions=1, assets=2, baseline=1, values_with_assets=[True], values_with_events=[True]
        )
        assert all(check.ok for check in checks)

    def test_une_valeur_metier_sans_evenement_suffit_a_signaler(self):
        checks = evaluate_completeness(
            missions=1,
            assets=1,
            baseline=1,
            values_with_assets=[True, True],
            values_with_events=[True, False],
        )
        failed = [check.label for check in checks if not check.ok]
        assert failed == ["Chaque valeur métier a au moins un événement redouté"]

    def test_contenu_reel(self, workshop, study):
        assert workshop1_content(study)["complete"] is True
