"""
Profil de contexte de l'étude (EF-102 CA1) et interrupteur « suggestions » (EF-100 CA2) :
service (droits, étude figée, validation, audit), copie dans une nouvelle version,
page et cloisonnement.
"""

import pytest
from django.core.exceptions import PermissionDenied
from django.urls import reverse

from apps.assistant import services
from apps.assistant.models import StudyContext
from apps.audit_log.models import AuditAction, AuditEvent
from apps.organizations.models import Nis2Category, Role
from apps.risk_core import services as study_services
from apps.risk_core.services import StudyError
from tests.factories import UserFactory

pytestmark = pytest.mark.django_db

SWITCH = reverse("set_assistant")
FULL = {
    "sector": "HEALTH",
    "system_types": ["WEB_PORTAL", "CLOUD"],
    "data_types": ["HEALTH"],
    "internet_exposed": True,
}


def page(study):
    return reverse(
        "assistant:context", kwargs={"org_id": study.organization_id, "study_id": study.id}
    )


def logged(client, membership, suggestions=True):
    membership.user.assistant_suggestions = suggestions
    membership.user.save(update_fields=["assistant_suggestions"])
    client.force_login(membership.user)
    return client


def freeze(study, manager, rssi):
    study_services.start_study(actor=manager, study=study)
    study_services.validate_study(actor=rssi, study=study)


# --- Service --------------------------------------------------------------------- #


class TestService:
    def test_creation_normalisee_et_tracee(self, manager, study):
        context = services.update_context(actor=manager, study=study, data=FULL)
        assert context.system_types == ["CLOUD", "WEB_PORTAL"]  # ordre des choix
        assert context.organization_id == study.organization_id
        event = AuditEvent.objects.get(action=AuditAction.STUDY_CONTEXT_UPDATED)
        assert event.changes["sector"] == {"avant": None, "après": "HEALTH"}

    def test_sans_changement_rien_n_est_trace(self, manager, study):
        services.update_context(actor=manager, study=study, data=FULL)
        services.update_context(actor=manager, study=study, data=dict(FULL))
        assert AuditEvent.objects.filter(action=AuditAction.STUDY_CONTEXT_UPDATED).count() == 1

    def test_modification_seuls_champs_changes(self, manager, study):
        services.update_context(actor=manager, study=study, data=FULL)
        services.update_context(actor=manager, study=study, data={**FULL, "sector": ""})
        last = AuditEvent.objects.filter(action=AuditAction.STUDY_CONTEXT_UPDATED).latest(
            "occurred_at"
        )
        assert set(last.changes) == {"sector"}
        assert StudyContext.objects.get(study=study).sector == ""

    @pytest.mark.parametrize(
        "data",
        [
            {"sector": "SPACE"},
            {"system_types": ["MAINFRAME"]},
            {"system_types": "CLOUD"},
            {"data_types": ["HEALTH", "DNA"]},
            {"internet_exposed": "oui"},
        ],
    )
    def test_valeurs_refusees(self, manager, study, data):
        with pytest.raises(StudyError):
            services.update_context(actor=manager, study=study, data=data)
        assert not StudyContext.objects.exists()

    def test_doublons_retires(self, manager, study):
        context = services.update_context(
            actor=manager, study=study, data={"data_types": ["HEALTH", "HEALTH"]}
        )
        assert context.data_types == ["HEALTH"]

    def test_lecteur_refuse(self, org_a, study):
        with pytest.raises(PermissionDenied):
            services.update_context(actor=org_a[1][Role.READER], study=study, data=FULL)
        assert not StudyContext.objects.exists()

    def test_etude_figee_refusee(self, manager, rssi, study):
        freeze(study, manager, rssi)
        with pytest.raises(StudyError, match="figée"):
            services.update_context(actor=manager, study=study, data=FULL)

    def test_autre_organisation_refusee(self, org_b, study):
        with pytest.raises(PermissionDenied):
            services.update_context(actor=org_b[1][Role.RSSI], study=study, data=FULL)
        assert not StudyContext.objects.exists()


class TestNouvelleVersion:
    def test_contexte_copie(self, manager, rssi, study):
        services.update_context(actor=manager, study=study, data=FULL)
        freeze(study, manager, rssi)
        v2 = study_services.create_new_version(actor=manager, study=study)
        copy = StudyContext.objects.get(study=v2)
        assert (copy.sector, copy.system_types, copy.internet_exposed) == (
            "HEALTH",
            ["CLOUD", "WEB_PORTAL"],
            True,
        )
        assert StudyContext.objects.count() == 2

    def test_sans_contexte_rien_a_copier(self, manager, rssi, study):
        freeze(study, manager, rssi)
        study_services.create_new_version(actor=manager, study=study)
        assert not StudyContext.objects.exists()


# --- Interrupteur « suggestions » ------------------------------------------------ #


class TestInterrupteur:
    def test_desactive_par_defaut(self):
        assert UserFactory().assistant_suggestions is False

    def test_activer_sans_toucher_aux_controles(self, client):
        user = UserFactory()
        client.force_login(user)
        assert client.post(SWITCH, {"suggestions": "1"}).status_code == 302
        user.refresh_from_db()
        assert user.assistant_suggestions is True and user.assistant_checks is False
        client.post(SWITCH, {"suggestions": "0"})
        user.refresh_from_db()
        assert user.assistant_suggestions is False

    @pytest.mark.parametrize(
        "data", [{}, {"suggestions": "2"}, {"checks": "1", "suggestions": "1"}, {"autre": "1"}]
    )
    def test_requetes_invalides(self, client, data):
        client.force_login(UserFactory())
        assert client.post(SWITCH, data).status_code == 400

    def test_csrf_exige(self):
        from django.test import Client

        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(UserFactory())
        assert csrf_client.post(SWITCH, {"suggestions": "1"}).status_code == 403

    def test_menu_affiche_l_etat(self, client, manager, study):
        response = logged(client, manager).get(page(study))
        assert 'name="suggestions" value="0"' in response.content.decode()


# --- Page ------------------------------------------------------------------------ #


class TestPage:
    def test_desactive_explique_et_ne_calcule_rien(self, client, manager, study):
        response = logged(client, manager, suggestions=False).get(page(study))
        assert response.status_code == 200
        assert "preview" not in response.context
        assert "Activer les suggestions" in response.content.decode()

    def test_editeur_voit_formulaire_et_apercu(self, client, manager, study):
        manager.organization.nis2_category = Nis2Category.ESSENTIAL
        manager.organization.save(update_fields=["nis2_category"])
        response = logged(client, manager).get(page(study))
        assert response.context["editable"] is True
        assert "Enregistrer le contexte" in response.content.decode()
        assert len(response.context["preview"]) == 6
        assert all(count >= 1 for _, count in response.context["preview"])
        assert "Entité essentielle" in response.content.decode()

    def test_enregistrement(self, client, manager, study):
        response = logged(client, manager).post(
            page(study),
            {"sector": "FINANCE", "system_types": ["CLOUD"], "internet_exposed": "on"},
        )
        assert response.status_code == 302 and response["Location"] == page(study)
        context = StudyContext.objects.get(study=study)
        assert (context.sector, context.system_types, context.data_types) == (
            "FINANCE",
            ["CLOUD"],
            [],
        )
        assert context.internet_exposed is True

    def test_valeur_inconnue_refusee_par_le_formulaire(self, client, manager, study):
        response = logged(client, manager).post(page(study), {"sector": "SPACE"})
        assert response.status_code == 200 and response.context["form"].errors
        assert not StudyContext.objects.exists()

    def test_lecteur_lecture_seule(self, client, org_a, study):
        reader = org_a[1][Role.READER]
        response = logged(client, reader).get(page(study))
        assert response.status_code == 200 and response.context["editable"] is False
        assert "Enregistrer le contexte" not in response.content.decode()
        assert logged(client, reader).post(page(study), FULL).status_code == 403
        assert not StudyContext.objects.exists()

    def test_etude_figee_lecture_seule(self, client, manager, rssi, study):
        freeze(study, manager, rssi)
        response = logged(client, manager).get(page(study))
        assert response.context["editable"] is False
        response = logged(client, manager).post(page(study), {"sector": "HEALTH"})
        assert response.status_code == 200 and "figée" in response.content.decode()
        assert not StudyContext.objects.exists()

    def test_cloisonnement(self, client, org_b, study):
        """Étude d'une autre organisation, même par l'URL de sa propre organisation : 404."""
        outsider = org_b[1][Role.RSSI]
        assert logged(client, outsider).get(page(study)).status_code == 404
        url = reverse(
            "assistant:context", kwargs={"org_id": outsider.organization_id, "study_id": study.id}
        )
        assert client.get(url).status_code == 404
        assert client.post(url, FULL).status_code == 404

    def test_anonyme_redirige(self, client, study):
        assert client.get(page(study)).status_code == 302

    def test_lien_depuis_la_fiche_selon_l_interrupteur(self, client, manager, study):
        detail = reverse(
            "risk_core:detail", kwargs={"org_id": study.organization_id, "study_id": study.id}
        )
        assert page(study) in logged(client, manager).get(detail).content.decode()
        assert page(study) not in logged(client, manager, False).get(detail).content.decode()
