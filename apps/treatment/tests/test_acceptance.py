"""Tests de l'acceptation formelle des risques (EF-31 CA2-CA3, RM-5)."""

import datetime
import re
from types import SimpleNamespace

import pytest
from django.core.exceptions import PermissionDenied
from django.db import DatabaseError, IntegrityError, connection, transaction
from django.urls import reverse
from django.utils import timezone

from apps.audit_log.models import AuditAction, AuditEvent
from apps.audit_log.services import verify_chain
from apps.ebios import services as ebios_services
from apps.ebios.kinds import KINDS
from apps.ebios.models import OperationalScenario, StrategicScenario
from apps.organizations.models import Role
from apps.risk_core import services as core
from apps.risk_core.models import Risk
from apps.treatment import rules, services
from apps.treatment.models import RiskAcceptance

from .conftest import add

pytestmark = pytest.mark.django_db

TODAY = datetime.date(2026, 12, 3)


def in_days(days: int) -> datetime.date:
    return timezone.localdate() + datetime.timedelta(days=days)


def accept(actor, risk, **data):
    data = {"review_date": in_days(365), "comment": "Risque assumé", **data}
    return services.accept_risk(actor=actor, risk=risk, data=data)


def url(org, name, risk=None):
    kwargs = {"org_id": org.id}
    if risk is not None:
        kwargs["risk_id"] = risk.id
    return reverse(f"treatment:{name}", kwargs=kwargs)


def login(client, org_fixture, role):
    client.force_login(org_fixture[1][role].user)


def snapshot(level="HIGH", gravity=4, likelihood=2, residual=False, review=TODAY):
    return SimpleNamespace(
        residual=residual, gravity=gravity, likelihood=likelihood, level=level, review_date=review
    )


# =========================================================================== #
# Règles (fonctions pures)                                                    #
# =========================================================================== #


class TestRegles:
    def test_evaluation_residuelle_prioritaire(self):
        risk = SimpleNamespace(
            residual_level="MODERATE", residual_gravity=4, residual_likelihood=1,
            level="CRITICAL", gravity=4, likelihood=3,
        )  # fmt: skip
        assert rules.evaluation_to_accept(risk) == rules.Evaluation(True, 4, 1, "MODERATE")
        risk.residual_level = ""
        assert rules.evaluation_to_accept(risk) == rules.Evaluation(False, 4, 3, "CRITICAL")
        risk.level = ""
        assert rules.evaluation_to_accept(risk) is None

    @pytest.mark.parametrize(
        ("delta", "ok"),
        [(-1, False), (0, False), (1, True), (3 * 365, True), (3 * 365 + 1, False)],
    )
    def test_date_de_revue(self, delta, ok):
        review = TODAY + datetime.timedelta(days=delta)
        if ok:
            rules.check_review_date(review, TODAY)
        else:
            with pytest.raises(rules.MeasureRuleError):
                rules.check_review_date(review, TODAY)

    def test_date_de_revue_absente(self):
        with pytest.raises(rules.MeasureRuleError, match="date de revue"):
            rules.check_review_date(None, TODAY)

    def test_commentaire_au_dessus_du_seuil(self):
        with pytest.raises(rules.MeasureRuleError, match="seuil"):
            rules.check_acceptance_comment(True, "  ")
        rules.check_acceptance_comment(True, "Coût des mesures disproportionné")
        rules.check_acceptance_comment(False, "")

    def test_etats(self):
        current = rules.Evaluation(False, 4, 2, "HIGH")
        state = rules.acceptance_state
        assert state(None, current, TODAY) == "NONE"
        valid = snapshot(review=TODAY + datetime.timedelta(days=1))
        assert state(valid, current, TODAY) == "VALID"
        # Le jour même de la date de revue : la revue est à faire.
        assert state(snapshot(review=TODAY), current, TODAY) == "REVIEW_DUE"
        # Réévaluation : niveau, cotation ou nature (résiduel) différents.
        assert state(valid, rules.Evaluation(False, 4, 3, "CRITICAL"), TODAY) == "CHANGED"
        assert state(valid, rules.Evaluation(True, 4, 2, "HIGH"), TODAY) == "CHANGED"
        assert state(valid, None, TODAY) == "CHANGED"


# =========================================================================== #
# Service                                                                     #
# =========================================================================== #


class TestAcceptation:
    def test_acceptation_au_dessus_du_seuil(self, rssi, risk):
        """G4 × V3 = Critique, au-dessus du seuil par défaut (Modéré) : commentaire exigé."""
        with pytest.raises(services.MeasureError, match="commentaire est obligatoire"):
            accept(rssi, risk, comment="")
        acceptance = accept(rssi, risk, comment="Plan de reprise en cours de financement")
        assert (acceptance.level, acceptance.gravity, acceptance.likelihood) == ("CRITICAL", 4, 3)
        assert acceptance.above_threshold and not acceptance.residual
        assert acceptance.threshold == "MODERATE" and acceptance.accepted_by == rssi.user
        event = AuditEvent.objects.order_by("-sequence").first()
        assert event.action == AuditAction.RISK_ACCEPTED
        assert event.changes["acceptation"].startswith("Accepté au niveau Critique (initial")
        assert verify_chain().ok

    def test_acceptation_du_residuel_sous_le_seuil(self, manager, rssi, study, risk):
        core.update_risk(
            actor=manager, study=study, risk=risk,
            data={"residual_gravity": 2, "residual_likelihood": 1,
                  "residual_justification": "Sauvegardes"},
        )  # fmt: skip
        acceptance = accept(rssi, risk, comment="")
        assert acceptance.residual and acceptance.level == "LOW"
        assert not acceptance.above_threshold

    @pytest.mark.parametrize("role", [Role.RISK_MANAGER, Role.CONTRIBUTOR, Role.READER])
    def test_rssi_uniquement(self, org_a, risk, role):
        with pytest.raises(PermissionDenied):
            accept(org_a[1][role], risk)
        assert not RiskAcceptance.objects.exists()

    def test_rssi_d_une_autre_organisation(self, org_b, risk):
        with pytest.raises(PermissionDenied):
            accept(org_b[1][Role.RSSI], risk)

    def test_champ_hors_liste_blanche(self, rssi, risk):
        with pytest.raises(PermissionDenied):
            accept(rssi, risk, level="LOW")

    def test_risque_non_evalue(self, manager, rssi, study, workshop, strategic):
        add(
            manager, study, "scenarios-strategiques", name="Sans scénario opérationnel",
            risk_origin_pair=strategic["pair"], feared_event=workshop["event"],
            attack_path="x", stakeholders=[],
        )  # fmt: skip
        ebios_services.sync_register(actor=manager, study=study)
        unevaluated = Risk.objects.get(study=study, name="Sans scénario opérationnel")
        with pytest.raises(services.MeasureError, match="pas encore évalué"):
            accept(rssi, unevaluated)

    def test_etude_archivee(self, manager, rssi, study, risk):
        core.archive_study(actor=manager, study=study)
        with pytest.raises(services.MeasureError, match="archivée"):
            accept(rssi, risk)

    def test_date_de_revue_passee(self, rssi, risk):
        with pytest.raises(services.MeasureError, match="postérieure"):
            accept(rssi, risk, review_date=in_days(0))

    def test_reevaluation_puis_renouvellement(self, manager, rssi, study, risk):
        accept(rssi, risk)
        core.update_risk(
            actor=manager, study=study, risk=risk,
            data={"likelihood_override": 1, "override_justification": "MFA en place"},
        )  # fmt: skip
        risk.refresh_from_db()
        latest = risk.acceptances.first()
        current = rules.evaluation_to_accept(risk)
        assert rules.acceptance_state(latest, current, timezone.localdate()) == "CHANGED"
        accept(rssi, risk, comment="")  # G4 V1 = Modéré : sous le seuil
        assert risk.acceptances.count() == 2
        assert risk.acceptances.first().level == "MODERATE"


class TestAjoutSeul:
    def test_ni_modification_ni_suppression_en_python(self, rssi, risk):
        acceptance = accept(rssi, risk)
        acceptance.comment = "Réécrit"
        with pytest.raises(PermissionError):
            acceptance.save()
        with pytest.raises(PermissionError):
            acceptance.delete()
        with pytest.raises(PermissionError):
            RiskAcceptance.objects.filter(pk=acceptance.pk).update(comment="X")
        with pytest.raises(PermissionError):
            RiskAcceptance.objects.all().delete()

    @pytest.mark.parametrize(
        "sql",
        [
            "UPDATE treatment_riskacceptance SET comment = 'X'",
            "DELETE FROM treatment_riskacceptance",
        ],
    )
    def test_declencheurs_sql(self, rssi, risk, sql):
        """Même une requête SQL directe est refusée par la base (défense en profondeur)."""
        accept(rssi, risk)
        with pytest.raises(DatabaseError), transaction.atomic(), connection.cursor() as cursor:
            cursor.execute(sql)
        assert RiskAcceptance.objects.get().comment == "Risque assumé"

    def test_contrainte_commentaire_en_base(self, rssi, risk):
        with pytest.raises(IntegrityError), transaction.atomic():
            RiskAcceptance.objects.create(
                organization=risk.organization, risk=risk, accepted_by=rssi.user,
                review_date=in_days(30), comment="", residual=False, gravity=4,
                likelihood=3, level="CRITICAL", threshold="MODERATE", above_threshold=True,
            )  # fmt: skip


class TestRetraitDuRegistre:
    def _remove_scenario(self, manager, study):
        kinds = KINDS
        for item in OperationalScenario.objects.filter(study=study):
            ebios_services.delete_item(
                actor=manager, study=study, kind=kinds["scenarios-operationnels"], item=item
            )
        scenario = StrategicScenario.objects.get(study=study)
        ebios_services.delete_item(
            actor=manager, study=study, kind=kinds["scenarios-strategiques"], item=scenario
        )
        return ebios_services.sync_register(actor=manager, study=study)

    def test_risque_accepte_archive_et_non_supprime(self, manager, rssi, study, risk):
        accept(rssi, risk)
        summary = self._remove_scenario(manager, study)
        assert "acceptation formelle conservée" in summary["retires"][0]
        assert not Risk.objects.filter(study=study).exists()  # plus dans le registre
        archived = Risk.all_objects.get(pk=risk.pk)
        assert archived.is_archived and archived.acceptances.count() == 1

    def test_risque_non_accepte_supprime(self, manager, study, risk):
        self._remove_scenario(manager, study)
        assert not Risk.all_objects.filter(pk=risk.pk).exists()

    def test_numero_jamais_reutilise(self, manager, rssi, study, risk, workshop, strategic):
        accept(rssi, risk)
        self._remove_scenario(manager, study)
        add(
            manager, study, "scenarios-strategiques", name="Nouveau scénario",
            risk_origin_pair=strategic["pair"], feared_event=workshop["event"],
            attack_path="x", stakeholders=[],
        )  # fmt: skip
        ebios_services.sync_register(actor=manager, study=study)
        assert Risk.objects.get(study=study).number == 2

    def test_nouvelle_version_sans_acceptation(self, manager, rssi, study, risk):
        """Une nouvelle version est une nouvelle analyse : ses risques sont à accepter."""
        accept(rssi, risk)
        core.start_study(actor=manager, study=study)
        core.validate_study(actor=rssi, study=study)
        v2 = core.create_new_version(actor=manager, study=study)
        new_risk = Risk.objects.get(study=v2)
        assert not new_risk.acceptances.exists()


# =========================================================================== #
# Pages                                                                       #
# =========================================================================== #


class TestPages:
    @pytest.mark.parametrize("role", Role.values)
    def test_consultation_par_tous(self, client, org_a, rssi, risk, role):
        accept(rssi, risk)
        login(client, org_a, role)
        html = client.get(url(org_a[0], "acceptances")).content.decode()
        assert "Accepté" in html
        assert client.get(url(org_a[0], "acceptance_detail", risk)).status_code == 200
        # Le lien « Accepter » n'est affiché qu'au RSSI (et le risque est déjà accepté).
        assert url(org_a[0], "accept", risk) not in html

    @pytest.mark.parametrize("role", [Role.RISK_MANAGER, Role.CONTRIBUTOR, Role.READER])
    def test_acceptation_interdite(self, client, org_a, risk, role):
        login(client, org_a, role)
        # Risque NON accepté : le lien « Accepter » n'est pourtant pas proposé.
        html = client.get(url(org_a[0], "acceptances")).content.decode()
        assert "Non accepté" in html and url(org_a[0], "accept", risk) not in html
        assert client.get(url(org_a[0], "accept", risk)).status_code == 403
        response = client.post(
            url(org_a[0], "accept", risk),
            {"review_date": in_days(30).isoformat(), "comment": "x", "confirm": "on"},
        )
        assert response.status_code == 403
        assert not RiskAcceptance.objects.exists()

    def test_autre_organisation_404(self, client, org_a, org_b, risk):
        login(client, org_b, Role.RSSI)
        assert client.get(url(org_a[0], "acceptances")).status_code == 404
        for name in ("acceptance_detail", "accept"):
            assert client.get(url(org_b[0], name, risk)).status_code == 404

    def test_parcours_rssi(self, client, org_a, risk):
        login(client, org_a, Role.RSSI)
        html = client.get(url(org_a[0], "acceptances")).content.decode()
        assert url(org_a[0], "accept", risk) in html and "Non accepté" in html
        # Sans confirmation ni commentaire : erreurs sous les champs.
        html = client.post(
            url(org_a[0], "accept", risk), {"review_date": in_days(30).isoformat()}
        ).content.decode()
        assert 'id="id_confirm_error"' in html and 'id="id_comment_error"' in html
        response = client.post(
            url(org_a[0], "accept", risk),
            {"review_date": in_days(30).isoformat(), "comment": "Assumé", "confirm": "on"},
        )
        assert response.status_code == 302
        html = client.get(response["Location"]).content.decode()
        assert "Historique des acceptations" in html and "Assumé" in html

    def test_risque_non_evalue_redirige(self, client, org_a, manager, study, workshop, strategic):
        add(
            manager, study, "scenarios-strategiques", name="Sans scénario opérationnel",
            risk_origin_pair=strategic["pair"], feared_event=workshop["event"],
            attack_path="x", stakeholders=[],
        )  # fmt: skip
        ebios_services.sync_register(actor=manager, study=study)
        unevaluated = Risk.objects.get(study=study, name="Sans scénario opérationnel")
        login(client, org_a, Role.RSSI)
        assert client.get(url(org_a[0], "accept", unevaluated)).status_code == 302

    def test_risque_retire_introuvable(self, client, org_a, rssi, manager, study, risk):
        accept(rssi, risk)
        TestRetraitDuRegistre()._remove_scenario(manager, study)
        login(client, org_a, Role.RSSI)
        assert client.get(url(org_a[0], "acceptance_detail", risk)).status_code == 404

    def test_filtres(self, client, org_a, rssi, risk):
        login(client, org_a, Role.READER)
        html = client.get(url(org_a[0], "acceptances"), {"state": "NONE"}).content.decode()
        assert "1 risque affiché sur 1" in html
        html = client.get(url(org_a[0], "acceptances"), {"above": "on"}).content.decode()
        assert "1 risque affiché sur 1" in html  # Critique > Modéré
        accept(rssi, risk)
        html = client.get(url(org_a[0], "acceptances"), {"state": "NONE"}).content.decode()
        assert "0 risques affichés sur 1" in html
        html = client.get(url(org_a[0], "acceptances"), {"state": "VALID"}).content.decode()
        assert "1 risque affiché sur 1" in html

    def test_aucun_script_en_ligne(self, client, org_a, risk):
        login(client, org_a, Role.RSSI)
        for name, target in [("acceptances", None), ("acceptance_detail", risk), ("accept", risk)]:
            html = client.get(url(org_a[0], name, target)).content.decode()
            assert all("src=" in tag for tag in re.findall(r"<script\b[^>]*>", html))
            assert "{#" not in html and " style=" not in html

    def test_requetes_en_nombre_fixe(
        self, client, org_a, rssi, risk, django_assert_max_num_queries
    ):
        accept(rssi, risk)
        login(client, org_a, Role.READER)
        with django_assert_max_num_queries(12):
            client.get(url(org_a[0], "acceptances"))
