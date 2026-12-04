"""
Tests du journal d'audit.

Ils vérifient les trois propriétés annoncées dans models.py :
ajout seul, chaînage infalsifiable, et traçabilité effective des actions.
"""

import importlib

import pytest
from allauth.mfa import signals as mfa_signals
from allauth.mfa.models import Authenticator
from django.core.management import CommandError, call_command
from django.db import DatabaseError, connection, transaction
from django.test import override_settings
from django.urls import reverse

from apps.audit_log.models import AuditAction, AuditEvent
from apps.audit_log.services import GENESIS_HASH, _lock_last_event, record_event, verify_chain
from apps.organizations import services as org_services
from apps.organizations.models import Role
from tests.factories import TEST_PASSWORD, UserFactory

pytestmark = pytest.mark.django_db


def make_events(n=3):
    return [record_event(action=AuditAction.ORG_CREATED, target_repr=f"e{i}") for i in range(n)]


# Sous Oracle, DROP TRIGGER est une commande de structure (DDL) qui valide
# immédiatement la transaction en cours : la suppression ne peut donc pas être
# annulée en fin de test. Les tests qui l'utilisent passent alors en mode
# « transactionnel » (tables vidées à la fin) et la fixture recrée les déclencheurs.
SIMULATES_ATTACK = pytest.mark.django_db(transaction=connection.vendor == "oracle")


@pytest.fixture
def drop_trigger():
    """Simule un attaquant ayant accès à la base qui supprime une protection.

    SQLite : annulé automatiquement avec la transaction du test.
    Oracle : les déclencheurs sont recréés après le test (voir SIMULATES_ATTACK).
    """
    dropped = []

    def _drop(name):
        with connection.cursor() as cursor:
            cursor.execute(f"DROP TRIGGER {name}")
        dropped.append(name)

    yield _drop
    if dropped and connection.vendor == "oracle":
        triggers = importlib.import_module("apps.audit_log.migrations.0002_append_only_triggers")
        with connection.cursor() as cursor:
            for sql in triggers.ORACLE_CREATE:
                cursor.execute(sql)


# ---------------------------------------------------------------------------
# Chaînage
# ---------------------------------------------------------------------------
class TestChain:
    def test_les_evenements_sont_chaines(self):
        first, second, third = make_events(3)
        assert (first.sequence, second.sequence, third.sequence) == (1, 2, 3)
        assert first.previous_hash == GENESIS_HASH
        assert second.previous_hash == first.hash
        assert third.previous_hash == second.hash

    def test_verrouille_le_dernier_maillon(self):
        make_events(3)
        assert _lock_last_event().sequence == 3

    def test_journal_vide_rien_a_verrouiller(self):
        assert _lock_last_event() is None

    def test_reprend_si_un_maillon_est_ajoute_pendant_l_attente(self, monkeypatch):
        """Un autre écrivain ajoute un maillon pendant qu'on attend le verrou :
        on doit s'accrocher au NOUVEAU dernier, sinon la chaîne se dédoublerait."""
        make_events(2)
        real_select_for_update = AuditEvent.objects.select_for_update
        raced = []

        def concurrent_writer():
            if not raced:
                raced.append(True)
                record_event(action=AuditAction.ORG_CREATED, target_repr="concurrent")
            return real_select_for_update()

        monkeypatch.setattr(AuditEvent.objects, "select_for_update", concurrent_writer)
        assert _lock_last_event().sequence == 3

    def test_journal_intact(self):
        make_events(5)
        result = verify_chain()
        assert result.ok and result.checked == 5

    def test_journal_vide(self):
        assert verify_chain().ok

    @SIMULATES_ATTACK
    def test_detection_d_une_modification_directe_en_base(self, drop_trigger):
        make_events(3)
        drop_trigger("audit_log_no_update")
        with connection.cursor() as cursor:
            cursor.execute(
                "UPDATE audit_log_auditevent SET target_repr = 'falsifié' WHERE sequence = 2"
            )
        result = verify_chain()
        assert not result.ok
        assert "n°2" in result.error

    @SIMULATES_ATTACK
    def test_detection_d_une_suppression(self, drop_trigger):
        make_events(3)
        drop_trigger("audit_log_no_delete")
        with connection.cursor() as cursor:
            cursor.execute("DELETE FROM audit_log_auditevent WHERE sequence = 2")
        result = verify_chain()
        assert not result.ok
        assert "manquant" in result.error

    def test_sans_la_cle_impossible_de_forger_des_empreintes(self):
        """Un attaquant qui recalcule les empreintes avec une AUTRE clé est détecté."""
        with override_settings(AUDIT_LOG_HMAC_KEY="cle-de-l-attaquant"):
            make_events(2)  # chaîne « cohérente », mais signée avec la mauvaise clé
        assert not verify_chain().ok


# ---------------------------------------------------------------------------
# Ajout seul
# ---------------------------------------------------------------------------
class TestAppendOnly:
    def test_modification_refusee_par_le_code(self):
        event = make_events(1)[0]
        event.target_repr = "autre"
        with pytest.raises(PermissionError):
            event.save()

    def test_suppression_refusee_par_le_code(self):
        event = make_events(1)[0]
        with pytest.raises(PermissionError):
            event.delete()

    def test_modifications_en_masse_refusees(self):
        make_events(2)
        with pytest.raises(PermissionError):
            AuditEvent.objects.all().update(target_repr="x")
        with pytest.raises(PermissionError):
            AuditEvent.objects.all().delete()

    @pytest.mark.parametrize(
        "sql",
        [
            "UPDATE audit_log_auditevent SET target_repr = 'x'",
            "DELETE FROM audit_log_auditevent",
        ],
    )
    def test_sql_direct_bloque_par_la_base(self, sql):
        make_events(1)
        with pytest.raises(DatabaseError), transaction.atomic(), connection.cursor() as cursor:
            cursor.execute(sql)
        assert AuditEvent.objects.count() == 1

    def test_un_utilisateur_present_dans_le_journal_ne_peut_pas_etre_supprime(self):
        from django.db.models import ProtectedError

        user = UserFactory()
        record_event(action=AuditAction.LOGIN, actor=user)
        with pytest.raises(ProtectedError):
            user.delete()


# ---------------------------------------------------------------------------
# Événements de sécurité (signaux)
# ---------------------------------------------------------------------------
class TestSecurityEvents:
    def test_connexion_reussie_avec_adresse_ip(self, client):
        user = UserFactory()
        client.post(reverse("account_login"), {"login": user.email, "password": TEST_PASSWORD})
        event = AuditEvent.objects.get(action=AuditAction.LOGIN)
        assert event.actor == user
        assert event.ip_address == "127.0.0.1"

    def test_echec_de_connexion_sans_mot_de_passe(self, client):
        user = UserFactory()
        client.post(
            reverse("account_login"), {"login": user.email, "password": "secret-saisi-par-erreur"}
        )
        event = AuditEvent.objects.get(action=AuditAction.LOGIN_FAILED)
        assert event.changes["identifiant_saisi"] == user.email
        # Le mot de passe saisi n'apparaît NULLE PART dans l'événement.
        assert "secret-saisi-par-erreur" not in str(event.__dict__)

    def test_deconnexion(self, client):
        user = UserFactory()
        client.force_login(user)
        client.post(reverse("account_logout"))
        assert AuditEvent.objects.filter(action=AuditAction.LOGOUT, actor=user).exists()

    def test_activation_mfa_sans_le_secret(self):
        user = UserFactory()
        authenticator = Authenticator.objects.create(
            user=user, type=Authenticator.Type.TOTP, data={"secret": "SECRET-TOTP"}
        )
        mfa_signals.authenticator_added.send(
            sender=Authenticator, request=None, user=user, authenticator=authenticator
        )
        event = AuditEvent.objects.get(action=AuditAction.MFA_ADDED)
        assert event.changes == {"type": "totp"}
        assert "SECRET-TOTP" not in str(event.__dict__)


# ---------------------------------------------------------------------------
# Actions métier
# ---------------------------------------------------------------------------
class TestBusinessEvents:
    def test_ajout_de_membre(self, org_a):
        org, members = org_a
        newcomer = UserFactory()
        org_services.add_member(actor=members[Role.RSSI], email=newcomer.email, role=Role.READER)
        event = AuditEvent.objects.get(action=AuditAction.MEMBER_ADDED)
        assert event.organization == org
        assert event.actor == members[Role.RSSI].user
        assert event.target_repr == newcomer.email
        assert event.changes == {"role": Role.READER}

    def test_changement_de_role_trace_avant_apres(self, org_a):
        _, members = org_a
        org_services.change_role(
            actor=members[Role.RSSI], target=members[Role.READER], new_role=Role.RISK_MANAGER
        )
        event = AuditEvent.objects.get(action=AuditAction.MEMBER_ROLE_CHANGED)
        assert event.changes == {"avant": Role.READER, "apres": Role.RISK_MANAGER}

    def test_retrait_et_reactivation(self, org_a):
        _, members = org_a
        target = members[Role.READER]
        org_services.deactivate_member(actor=members[Role.RSSI], target=target)
        org_services.add_member(actor=members[Role.RSSI], email=target.user.email, role=Role.READER)
        actions = list(AuditEvent.objects.order_by("sequence").values_list("action", flat=True))
        assert actions == [AuditAction.MEMBER_REMOVED, AuditAction.MEMBER_REACTIVATED]

    def test_creation_d_organisation(self):
        rssi = UserFactory()
        org = org_services.create_organization(name="Clinique fictive", first_rssi=rssi)
        event = AuditEvent.objects.get(action=AuditAction.ORG_CREATED)
        assert event.organization == org
        assert event.changes["premier_rssi"] == rssi.email

    def test_une_action_refusee_n_est_pas_tracee(self, org_a):
        _, members = org_a
        rssi = members[Role.RSSI]
        with pytest.raises(org_services.MembershipError):
            org_services.change_role(actor=rssi, target=rssi, new_role=Role.READER)
        assert not AuditEvent.objects.exists()

    @pytest.mark.parametrize("operation", ["add", "change_role", "deactivate"])
    def test_pas_d_action_sans_trace(self, org_a, monkeypatch, operation):
        """Si le journal ne peut pas être écrit, l'action métier est ANNULÉE (fail closed)."""
        org, members = org_a
        rssi, target = members[Role.RSSI], members[Role.READER]
        newcomer = UserFactory()

        def broken_record_event(**kwargs):
            raise DatabaseError("journal indisponible")

        monkeypatch.setattr(org_services, "record_event", broken_record_event)
        with pytest.raises(DatabaseError):
            if operation == "add":
                org_services.add_member(actor=rssi, email=newcomer.email, role=Role.READER)
            elif operation == "change_role":
                org_services.change_role(actor=rssi, target=target, new_role=Role.RISK_MANAGER)
            else:
                org_services.deactivate_member(actor=rssi, target=target)

        # Rien n'a changé : ni nouveau membre, ni rôle modifié, ni retrait.
        target.refresh_from_db()
        assert target.role == Role.READER and target.is_active
        assert not newcomer.memberships.exists()


# ---------------------------------------------------------------------------
# Page « Journal d'audit »
# ---------------------------------------------------------------------------
def audit_url(org):
    return reverse("audit_log:organization", kwargs={"org_id": org.id})


class TestAuditLogPage:
    def test_le_rssi_voit_les_evenements_de_son_organisation_uniquement(self, client, org_a, org_b):
        org, members = org_a
        org_b_obj, members_b = org_b
        org_services.change_role(
            actor=members[Role.RSSI], target=members[Role.READER], new_role=Role.CONTRIBUTOR
        )
        org_services.deactivate_member(actor=members_b[Role.RSSI], target=members_b[Role.READER])

        client.force_login(members[Role.RSSI].user)
        content = client.get(audit_url(org)).content.decode()
        assert members[Role.READER].user.email in content
        assert "Lecteur → Contributeur" in content
        assert members_b[Role.READER].user.email not in content  # événement de l'organisation B

    def test_adresse_ip_non_affichee(self, client, org_a):
        org, members = org_a
        client.force_login(members[Role.RSSI].user)  # crée un événement de connexion avec IP
        org_services.change_role(
            actor=members[Role.RSSI], target=members[Role.READER], new_role=Role.CONTRIBUTOR
        )
        assert "127.0.0.1" not in client.get(audit_url(org)).content.decode()

    @pytest.mark.parametrize("role", [Role.RISK_MANAGER, Role.CONTRIBUTOR, Role.READER])
    def test_reserve_au_rssi_et_a_l_auditeur(self, client, org_a, role):
        org, members = org_a
        client.force_login(members[role].user)
        assert client.get(audit_url(org)).status_code == 403

    def test_l_auditeur_consulte_le_journal_en_lecture_seule(self, client, org_a):
        """Décision R3 (recette V2) : l'auditeur examine les traces, sans rien modifier."""
        org, members = org_a
        org_services.change_role(
            actor=members[Role.RSSI], target=members[Role.READER], new_role=Role.CONTRIBUTOR
        )
        client.force_login(members[Role.AUDITOR].user)
        response = client.get(audit_url(org))
        assert response.status_code == 200
        assert "Lecteur → Contributeur" in response.content.decode()
        assert client.post(audit_url(org)).status_code == 405  # aucune écriture possible

    def test_journal_d_une_autre_organisation(self, client, org_a, org_b):
        org, _ = org_a
        _, members_b = org_b
        client.force_login(members_b[Role.RSSI].user)
        assert client.get(audit_url(org)).status_code == 404

    def test_pagination(self, client, org_a):
        org, members = org_a
        for _ in range(30):
            record_event(action=AuditAction.ORG_CREATED, organization=org)
        client.force_login(members[Role.RSSI].user)
        response = client.get(audit_url(org))
        assert len(response.context["rows"]) == 25
        assert client.get(audit_url(org) + "?page=2").status_code == 200


# ---------------------------------------------------------------------------
# Commande de vérification
# ---------------------------------------------------------------------------
class TestVerifyCommand:
    def test_journal_intact(self, capsys):
        make_events(2)
        call_command("verify_audit_log")
        assert "2 événement(s) vérifié(s)" in capsys.readouterr().out

    def test_ancre_affichee(self, capsys):
        events = make_events(2)
        call_command("verify_audit_log")
        out = capsys.readouterr().out
        assert f"n°2 — empreinte {events[-1].hash}" in out

    @SIMULATES_ATTACK
    def test_troncature_detectee_grace_a_l_ancre(self, drop_trigger):
        """
        Supprimer les DERNIERS événements laisse une chaîne cohérente : seule
        l'ancre relevée précédemment (--min-sequence) permet de le détecter.
        """
        make_events(3)
        drop_trigger("audit_log_no_delete")
        with connection.cursor() as cursor:
            cursor.execute("DELETE FROM audit_log_auditevent WHERE sequence = 3")
        assert verify_chain().ok  # limite connue de tout chaînage
        with pytest.raises(CommandError, match="supprimés"):
            call_command("verify_audit_log", min_sequence=3)

    @SIMULATES_ATTACK
    def test_journal_compromis(self, drop_trigger):
        make_events(2)
        drop_trigger("audit_log_no_update")
        with connection.cursor() as cursor:
            cursor.execute("UPDATE audit_log_auditevent SET actor_email = 'x' WHERE sequence = 1")
        with pytest.raises(CommandError, match="INTÉGRITÉ COMPROMISE"):
            call_command("verify_audit_log")
