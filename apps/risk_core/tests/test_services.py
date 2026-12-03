"""
Tests des règles métier des études (EF-10, EF-11, RM-8) et de leur traçabilité.
"""

import pytest
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError

from apps.audit_log.models import AuditAction, AuditEvent
from apps.organizations.models import Role
from apps.risk_core import scales, services
from apps.risk_core.models import RatingScaleSet, RiskStudy, StudyStatus
from apps.risk_core.services import StudyError

pytestmark = pytest.mark.django_db


@pytest.fixture
def rssi(org_a):
    return org_a[1][Role.RSSI]


@pytest.fixture
def manager(org_a):
    return org_a[1][Role.RISK_MANAGER]


@pytest.fixture
def study(manager):
    return services.create_study(actor=manager, name="Étude SI hospitalier", scope="Urgences")


def _validated(study, manager, rssi):
    services.start_study(actor=manager, study=study)
    return services.validate_study(actor=rssi, study=study)


def _last_event():
    return AuditEvent.objects.order_by("-sequence").first()


class TestCreation:
    def test_creation_avec_echelles_par_defaut(self, study, manager):
        assert study.status == StudyStatus.DRAFT
        assert study.version == 1
        assert study.organization == manager.organization
        assert study.created_by == manager.user
        assert study.scales.matrix == scales.default_scales()["matrix"]
        event = _last_event()
        assert event.action == AuditAction.STUDY_CREATED
        assert event.target_id == str(study.id)

    @pytest.mark.parametrize("role", [Role.CONTRIBUTOR, Role.READER])
    def test_roles_sans_droit_de_creation(self, org_a, role):
        with pytest.raises(PermissionDenied):
            services.create_study(actor=org_a[1][role], name="Interdit")
        assert not RiskStudy.objects.exists()

    def test_membre_desactive_refuse(self, manager):
        manager.is_active = False
        with pytest.raises(PermissionDenied):
            services.create_study(actor=manager, name="Interdit")

    def test_nom_obligatoire(self, manager):
        with pytest.raises(StudyError, match="obligatoire"):
            services.create_study(actor=manager, name="   ")

    def test_nom_unique_dans_l_organisation(self, study, manager):
        with pytest.raises(StudyError, match="déjà ce nom"):
            services.create_study(actor=manager, name="étude si HOSPITALIER")

    def test_meme_nom_autorise_dans_une_autre_organisation(self, study, org_b):
        other = services.create_study(actor=org_b[1][Role.RSSI], name=study.name)
        assert other.organization != study.organization


class TestModification:
    def test_modification_tracee_avec_les_champs_changes(self, study, manager):
        services.update_study(actor=manager, study=study, name="Nouveau nom", scope="Urgences")
        study.refresh_from_db()
        assert study.name == "Nouveau nom"
        assert _last_event().changes == {"champs": ["nom"]}

    def test_aucune_trace_si_rien_ne_change(self, study, manager):
        count = AuditEvent.objects.count()
        services.update_study(actor=manager, study=study, name=study.name, scope=study.scope)
        assert AuditEvent.objects.count() == count

    def test_etude_d_une_autre_organisation(self, study, org_b):
        """Défense en profondeur : même si une vue se trompait, le service refuse."""
        with pytest.raises(PermissionDenied):
            services.update_study(actor=org_b[1][Role.RSSI], study=study, name="x", scope="")

    def test_modification_des_echelles(self, study, manager):
        config = scales.default_scales()
        config["gravity_levels"][0]["label"] = "Négligeable"
        config["matrix"][0][3] = "LOW"
        config["acceptance_threshold"] = "LOW"
        services.update_scales(actor=manager, study=study, **config)
        scale_set = RatingScaleSet.objects.get(study=study)
        assert scale_set.gravity_levels[0]["label"] == "Négligeable"
        assert scale_set.risk_level(1, 4) == "LOW"
        assert set(_last_event().changes["champs"]) == {
            "échelle de gravité",
            "matrice de risque",
            "seuil d'acceptation",
        }

    def test_matrice_incoherente_refusee_par_le_service(self, study, manager):
        """Le service revalide même si le formulaire a été contourné."""
        config = scales.default_scales()
        config["matrix"][3][3] = "LOW"
        with pytest.raises(StudyError, match="incohérente"):
            services.update_scales(actor=manager, study=study, **config)
        assert study.scales.matrix[3][3] == "CRITICAL"


class TestCycleDeVie:
    def test_demarrage(self, study, manager):
        services.start_study(actor=manager, study=study)
        study.refresh_from_db()
        assert study.status == StudyStatus.IN_PROGRESS
        with pytest.raises(StudyError, match="déjà démarrée"):
            services.start_study(actor=manager, study=study)

    def test_validation_reservee_au_rssi(self, study, manager):
        services.start_study(actor=manager, study=study)
        with pytest.raises(PermissionDenied):
            services.validate_study(actor=manager, study=study)

    def test_un_brouillon_ne_peut_pas_etre_valide(self, study, rssi):
        with pytest.raises(StudyError, match="en cours"):
            services.validate_study(actor=rssi, study=study)

    def test_validation_enregistre_auteur_et_date(self, study, manager, rssi):
        _validated(study, manager, rssi)
        study.refresh_from_db()
        assert study.status == StudyStatus.VALIDATED
        assert study.validated_by == rssi.user and study.validated_at is not None
        assert _last_event().action == AuditAction.STUDY_VALIDATED

    def test_double_validation_refusee(self, study, manager, rssi):
        _validated(study, manager, rssi)
        with pytest.raises(StudyError, match="figée"):
            services.validate_study(actor=rssi, study=study)

    def test_validation_utilise_l_etat_reel_en_base(self, study, manager, rssi):
        """
        L'objet passé au service est « périmé » (chargé avant le démarrage) : le
        service relit l'étude en base et voit qu'elle est en cours.
        """
        stale = RiskStudy.objects.get(pk=study.pk)
        services.start_study(actor=manager, study=study)
        services.validate_study(actor=rssi, study=stale)
        study.refresh_from_db()
        assert study.status == StudyStatus.VALIDATED


class TestEtudeFigee:
    """Règle RM-8 : une étude validée n'est plus modifiable."""

    def test_modifications_refusees(self, study, manager, rssi):
        _validated(study, manager, rssi)
        with pytest.raises(StudyError, match="figée"):
            services.update_study(actor=manager, study=study, name="x", scope="")
        with pytest.raises(StudyError, match="figée"):
            services.update_scales(actor=manager, study=study, **scales.default_scales())
        study.refresh_from_db()
        assert study.name == "Étude SI hospitalier"

    def test_meme_objet_perime_refuse(self, study, manager, rssi):
        """Un objet chargé AVANT la validation ne permet pas de contourner le gel."""
        stale = RiskStudy.objects.get(pk=study.pk)
        _validated(study, manager, rssi)
        with pytest.raises(StudyError, match="figée"):
            services.update_study(actor=manager, study=stale, name="contournement", scope="")

    def test_contrainte_en_base_validation_coherente(self, study):
        """Une étude « validée » sans auteur ni date est refusée par la base elle-même."""
        with pytest.raises(IntegrityError):
            RiskStudy.objects.filter(pk=study.pk).update(status=StudyStatus.VALIDATED)


class TestVersions:
    def test_nouvelle_version_copie_les_echelles(self, study, manager, rssi):
        services.update_scales(
            actor=manager,
            study=study,
            **{**scales.default_scales(), "acceptance_threshold": "HIGH"},
        )
        _validated(study, manager, rssi)
        v2 = services.create_new_version(actor=manager, study=study)
        assert (v2.version, v2.status, v2.previous_version) == (2, StudyStatus.DRAFT, study)
        assert v2.name == study.name and v2.scope == study.scope
        assert v2.scales.acceptance_threshold == "HIGH"
        assert v2.scales.pk != study.scales.pk  # une copie, pas un partage
        assert _last_event().changes == {"version": 2, "version_precedente": 1}

    def test_seulement_depuis_une_etude_validee(self, study, manager):
        with pytest.raises(StudyError, match="validée"):
            services.create_new_version(actor=manager, study=study)

    def test_pas_d_embranchement(self, study, manager, rssi):
        _validated(study, manager, rssi)
        services.create_new_version(actor=manager, study=study)
        with pytest.raises(StudyError, match="existe déjà"):
            services.create_new_version(actor=manager, study=study)
        assert RiskStudy.objects.filter(previous_version=study).count() == 1

    def test_lecteur_ne_peut_pas_creer_de_version(self, study, manager, rssi, org_a):
        _validated(study, manager, rssi)
        with pytest.raises(PermissionDenied):
            services.create_new_version(actor=org_a[1][Role.READER], study=study)


class TestArchivage:
    def test_archiver_puis_restaurer(self, study, manager):
        services.archive_study(actor=manager, study=study)
        study.refresh_from_db()
        assert study.is_archived and not study.is_editable
        with pytest.raises(StudyError, match="archivée"):
            services.update_study(actor=manager, study=study, name="x", scope="")
        with pytest.raises(StudyError, match="déjà archivée"):
            services.archive_study(actor=manager, study=study)

        services.restore_study(actor=manager, study=study)
        study.refresh_from_db()
        assert not study.is_archived
        assert RiskStudy.objects.filter(pk=study.pk).exists()  # jamais supprimée

    def test_restaurer_une_etude_non_archivee(self, study, manager):
        with pytest.raises(StudyError, match="n'est pas archivée"):
            services.restore_study(actor=manager, study=study)

    def test_contributeur_ne_peut_pas_archiver(self, study, org_a):
        with pytest.raises(PermissionDenied):
            services.archive_study(actor=org_a[1][Role.CONTRIBUTOR], study=study)


@pytest.mark.parametrize(
    "action",
    [
        lambda m, s: services.update_study(actor=m, study=s, name="Renommée", scope=""),
        lambda m, s: services.start_study(actor=m, study=s),
        lambda m, s: services.archive_study(actor=m, study=s),
    ],
    ids=["modification", "demarrage", "archivage"],
)
def test_pas_d_action_sans_trace(monkeypatch, study, manager, action):
    """Si le journal d'audit échoue, l'action est annulée (fail closed)."""
    before = RiskStudy.objects.values().get(pk=study.pk)

    def broken(**kwargs):
        raise RuntimeError("journal indisponible")

    monkeypatch.setattr(services, "record_event", broken)
    with pytest.raises(RuntimeError):
        action(manager, study)
    assert RiskStudy.objects.values().get(pk=study.pk) == before
