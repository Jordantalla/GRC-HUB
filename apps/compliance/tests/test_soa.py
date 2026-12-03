"""Tests de la déclaration d'applicabilité (EF-42, RM-6) : règles, validation, pages."""

import re

import pytest
from django.core.exceptions import PermissionDenied
from django.db import DatabaseError, connection, transaction
from django.urls import reverse
from django.utils import timezone

from apps.audit_log.models import AuditAction, AuditEvent
from apps.audit_log.services import verify_chain
from apps.compliance import selectors, services, soa
from apps.compliance.models import (
    ComplianceStatus,
    Framework,
    RequirementAssessment,
    SoAVersion,
)
from apps.organizations.models import Role
from apps.treatment import services as treatment_services

pytestmark = pytest.mark.django_db

S = ComplianceStatus


@pytest.fixture
def manager(org_a):
    return org_a[1][Role.RISK_MANAGER]


@pytest.fixture
def rssi(org_a):
    return org_a[1][Role.RSSI]


@pytest.fixture
def evaluation(manager):
    iso = Framework.objects.get(code="ISO27001")
    return services.create_assessment(actor=manager, data={"framework": iso, "name": "ISO"})


def complete(evaluation, justification="Risque R1 (rançongiciel)"):
    """Rend la SoA validable : tout conforme et justifié, A.7.1 exclue."""
    RequirementAssessment.objects.filter(assessment=evaluation).update(
        status=S.COMPLIANT, justification=justification
    )
    RequirementAssessment.objects.filter(assessment=evaluation, requirement__ref="A.7.1").update(
        status=S.NOT_APPLICABLE, justification="Hébergement externalisé, aucun local"
    )


def item_of(evaluation, ref):
    return RequirementAssessment.objects.get(assessment=evaluation, requirement__ref=ref)


def url(org, name, evaluation, **extra):
    return reverse(
        f"compliance:{name}", kwargs={"org_id": org.id, "assessment_id": evaluation.id, **extra}
    )


def login(client, org_fixture, role):
    client.force_login(org_fixture[1][role].user)


def row(ref="A.5.1", applicable=True, justification="Risque", implementation="IMPLEMENTED"):
    return {
        "ref": ref,
        "title": "T",
        "theme": "A.5 — Thème",
        "applicable": applicable,
        "justification": justification,
        "implementation": implementation,
        "measures": [],
    }


# =========================================================================== #
# Règles (fonctions pures)                                                    #
# =========================================================================== #


class TestRegles:
    def test_ligne_construite_depuis_l_evaluation(self, manager, org_a, evaluation):
        measure = treatment_services.create_measure(
            actor=manager,
            data={"title": "Politique", "measure_type": "GOVERNANCE",
                  "owner": org_a[1][Role.CONTRIBUTOR], "due_date": timezone.localdate()},
        )  # fmt: skip
        services.assess_requirement(
            actor=manager, item=item_of(evaluation, "A.5.1"),
            data={"status": S.PARTIAL, "justification": "Exigence légale", "measures": [measure]},
        )  # fmt: skip
        rows = {r["ref"]: r for r in selectors.soa_rows(evaluation)}
        assert len(rows) == 93
        assert rows["A.5.1"] == {
            "ref": "A.5.1",
            "title": rows["A.5.1"]["title"],
            "theme": "A.5 — Mesures organisationnelles",
            "applicable": True,
            "justification": "Exigence légale",
            "implementation": "PARTIAL",
            "measures": [{"ref": "M1", "title": "Politique"}],
        }
        assert rows["A.5.2"]["applicable"] is None
        assert rows["A.5.2"]["implementation"] == soa.UNDECIDED

    @pytest.mark.parametrize(
        ("status", "applicable", "label"),
        [(S.COMPLIANT, True, "Mise en œuvre"), (S.PARTIAL, True, "Partiellement mise en œuvre"),
         (S.NON_COMPLIANT, True, "Non mise en œuvre"), (S.NOT_APPLICABLE, False, "Exclue"),
         (S.NOT_ASSESSED, None, "Applicabilité à décider")],
    )  # fmt: skip
    def test_applicabilite_deduite_du_statut(self, manager, evaluation, status, applicable, label):
        RequirementAssessment.objects.filter(pk=item_of(evaluation, "A.6.1").pk).update(
            status=status, justification="J"
        )
        result = next(r for r in selectors.soa_rows(evaluation) if r["ref"] == "A.6.1")
        assert result["applicable"] is applicable
        assert soa.IMPLEMENTATION_LABELS[result["implementation"]] == label

    def test_bloquants(self):
        assert soa.blockers([row(), row("A.5.2", applicable=False, justification="Exclue")]) == []
        problems = soa.blockers(
            [row(), row("A.5.2", applicable=None, justification=""),
             row("A.5.3", justification="  "), row("A.5.4", applicable=False, justification="")]
        )  # fmt: skip
        assert problems == [
            "Applicabilité non décidée (1) : A.5.2.",
            "Justification manquante (2) : A.5.3, A.5.4.",
        ]
        assert soa.blockers([]) == ["Le référentiel ne contient aucune mesure."]

    def test_liste_abregee(self):
        rows = [row(f"A.8.{i}", applicable=None) for i in range(1, 11)]
        assert soa.blockers(rows) == [
            "Applicabilité non décidée (10) : A.8.1, A.8.2, A.8.3, A.8.4, A.8.5, A.8.6, "
            "A.8.7, A.8.8 et 2 autre(s)."
        ]

    def test_empreinte(self):
        first = soa.digest([row()])
        assert re.fullmatch(r"[0-9a-f]{64}", first)
        reordered = [dict(reversed(list(row().items())))]
        assert soa.digest(reordered) == first  # clés triées : forme canonique
        assert soa.digest([row(justification="Autre")]) != first
        assert soa.digest([row(), row("A.5.2")]) != soa.digest([row("A.5.2"), row()])

    def test_etat(self, rssi, evaluation):
        rows = [row()]
        assert soa.state(None, rows) == soa.SoAState.NONE

        class Version:
            snapshot = [row()]

        assert soa.state(Version, rows) == soa.SoAState.VALID
        assert soa.state(Version, [row(justification="Changée")]) == soa.SoAState.CHANGED

    def test_comptes_et_referentiels(self):
        rows = [row(), row(applicable=False), row(applicable=None), row()]
        assert soa.counts(rows) == (2, 1)
        assert soa.has_soa(Framework.objects.get(code="ISO27001"))
        assert not soa.has_soa(Framework.objects.get(code="NIS2"))


# =========================================================================== #
# Validation (EF-42 CA3)                                                      #
# =========================================================================== #


class TestValidation:
    def test_incomplete_refusee(self, rssi, evaluation):
        with pytest.raises(services.ComplianceError, match=r"non décidée \(93\)"):
            services.validate_soa(actor=rssi, assessment=evaluation, data={})
        complete(evaluation)
        RequirementAssessment.objects.filter(pk=item_of(evaluation, "A.8.3").pk).update(
            justification=""
        )
        with pytest.raises(
            services.ComplianceError, match=r"Justification manquante \(1\) : A.8.3"
        ):
            services.validate_soa(actor=rssi, assessment=evaluation, data={})
        assert not SoAVersion.objects.exists()

    def test_validation_figee_et_tracee(self, rssi, evaluation):
        complete(evaluation)
        version = services.validate_soa(
            actor=rssi, assessment=evaluation, data={"comment": " Comité du 03/12 "}
        )
        assert (version.number, version.validated_by, version.comment) == (
            1, rssi.user, "Comité du 03/12",
        )  # fmt: skip
        assert version.organization_id == rssi.organization_id
        assert (version.applicable_count, version.excluded_count) == (92, 1)
        assert version.snapshot == selectors.soa_rows(evaluation)
        assert version.digest == soa.digest(version.snapshot)
        event = AuditEvent.objects.get(action=AuditAction.SOA_VALIDATED)
        assert event.changes["empreinte"] == version.digest
        assert event.changes["conformite"].startswith(
            "SoA version 1 validée : 92 mesure(s) applicable(s), 1 exclue(s)"
        )
        assert verify_chain().ok

    def test_nouvelle_version_seulement_si_changement(self, rssi, manager, evaluation):
        complete(evaluation)
        first = services.validate_soa(actor=rssi, assessment=evaluation, data={})
        with pytest.raises(services.ComplianceError, match="Rien n'a changé depuis la version 1"):
            services.validate_soa(actor=rssi, assessment=evaluation, data={})
        services.assess_requirement(
            actor=manager, item=item_of(evaluation, "A.5.1"), data={"status": S.PARTIAL}
        )
        latest = selectors.soa_versions(evaluation).first()
        assert soa.state(latest, selectors.soa_rows(evaluation)) == soa.SoAState.CHANGED
        second = services.validate_soa(actor=rssi, assessment=evaluation, data={})
        assert second.number == 2
        # La version 1 n'a pas bougé : elle garde ce qui avait été validé.
        first.refresh_from_db()
        a51 = next(r for r in first.snapshot if r["ref"] == "A.5.1")
        assert a51["implementation"] == "IMPLEMENTED"
        assert first.digest == soa.digest(first.snapshot)

    @pytest.mark.parametrize("role", [Role.RISK_MANAGER, Role.CONTRIBUTOR, Role.READER])
    def test_reservee_au_rssi(self, org_a, evaluation, role):
        complete(evaluation)
        with pytest.raises(PermissionDenied):
            services.validate_soa(actor=org_a[1][role], assessment=evaluation, data={})

    def test_cloisonnement(self, org_b, evaluation):
        complete(evaluation)
        with pytest.raises(PermissionDenied):
            services.validate_soa(actor=org_b[1][Role.RSSI], assessment=evaluation, data={})
        assert not SoAVersion.objects.exists()

    def test_champ_non_autorise(self, rssi, evaluation):
        complete(evaluation)
        with pytest.raises(PermissionDenied):
            services.validate_soa(actor=rssi, assessment=evaluation, data={"number": 7})

    def test_evaluation_archivee(self, rssi, manager, evaluation):
        complete(evaluation)
        services.set_archived(actor=manager, assessment=evaluation, archived=True)
        with pytest.raises(services.ComplianceError, match="archivée"):
            services.validate_soa(actor=rssi, assessment=evaluation, data={})

    def test_referentiel_sans_soa(self, rssi):
        nis2 = Framework.objects.get(code="NIS2")
        other = services.create_assessment(actor=rssi, data={"framework": nis2, "name": "N"})
        RequirementAssessment.objects.filter(assessment=other).update(
            status=S.COMPLIANT, justification="J"
        )
        with pytest.raises(services.ComplianceError, match="pas de déclaration"):
            services.validate_soa(actor=rssi, assessment=other, data={})


class TestAjoutSeul:
    @pytest.fixture
    def version(self, rssi, evaluation):
        complete(evaluation)
        return services.validate_soa(actor=rssi, assessment=evaluation, data={})

    def test_python(self, version):
        version.comment = "falsifié"
        with pytest.raises(PermissionError):
            version.save()
        with pytest.raises(PermissionError):
            version.delete()
        with pytest.raises(PermissionError):
            SoAVersion.objects.filter(pk=version.pk).update(comment="x")
        with pytest.raises(PermissionError):
            SoAVersion.objects.all().delete()

    @pytest.mark.parametrize(
        "sql",
        ["UPDATE compliance_soaversion SET comment = 'x'", "DELETE FROM compliance_soaversion"],
    )
    def test_base_de_donnees(self, version, sql):
        with pytest.raises(DatabaseError), transaction.atomic(), connection.cursor() as cursor:
            cursor.execute(sql)
        assert SoAVersion.objects.get().comment == ""


# =========================================================================== #
# Pages                                                                       #
# =========================================================================== #


class TestPages:
    def test_soa_consultable_par_tous(self, client, org_a, evaluation):
        login(client, org_a, Role.READER)
        html = client.get(url(org_a[0], "soa", evaluation)).content.decode()
        assert "Déclaration d&#x27;applicabilité" in html or "Déclaration d'applicabilité" in html
        assert "Jamais validée" in html and "non décidée (93)" in html
        assert "Valider la SoA" not in html
        assert "/exigences/" not in html  # pas de lien « Modifier » pour un lecteur

    def test_lien_depuis_l_evaluation(self, client, org_a, manager, evaluation):
        login(client, org_a, Role.READER)
        detail = reverse(
            "compliance:detail", kwargs={"org_id": org_a[0].id, "assessment_id": evaluation.id}
        )
        assert url(org_a[0], "soa", evaluation) in client.get(detail).content.decode()
        nis2 = Framework.objects.get(code="NIS2")
        other = services.create_assessment(actor=manager, data={"framework": nis2, "name": "N"})
        detail = reverse(
            "compliance:detail", kwargs={"org_id": org_a[0].id, "assessment_id": other.id}
        )
        assert "/soa/" not in client.get(detail).content.decode()
        assert client.get(url(org_a[0], "soa", other)).status_code == 404

    def test_liens_de_modification_pour_les_editeurs(self, client, org_a, evaluation):
        complete(evaluation)  # SoA validable : seule la permission masque le bouton
        login(client, org_a, Role.RISK_MANAGER)
        html = client.get(url(org_a[0], "soa", evaluation)).content.decode()
        item = item_of(evaluation, "A.5.1")
        assert (
            reverse(
                "compliance:item",
                kwargs={"org_id": org_a[0].id, "assessment_id": evaluation.id, "item_id": item.id},
            )
            in html
        )
        assert "Valider la SoA" not in html  # le risk manager ne valide pas

    def test_autre_organisation_404(self, client, org_b, evaluation):
        login(client, org_b, Role.RSSI)
        assert client.get(url(org_b[0], "soa", evaluation)).status_code == 404
        assert client.get(url(org_b[0], "soa_validate", evaluation)).status_code == 404

    @pytest.mark.parametrize("role", [Role.RISK_MANAGER, Role.CONTRIBUTOR, Role.READER])
    def test_validation_interdite(self, client, org_a, evaluation, role):
        complete(evaluation)
        login(client, org_a, role)
        assert client.get(url(org_a[0], "soa_validate", evaluation)).status_code == 403
        assert (
            client.post(url(org_a[0], "soa_validate", evaluation), {"confirm": "on"}).status_code
            == 403
        )
        assert not SoAVersion.objects.exists()

    def test_parcours_de_validation(self, client, org_a, evaluation):
        complete(evaluation)
        login(client, org_a, Role.RSSI)
        html = client.get(url(org_a[0], "soa", evaluation)).content.decode()
        assert "Valider la SoA" in html
        response = client.post(url(org_a[0], "soa_validate", evaluation), {"comment": ""})
        assert response.status_code == 200 and "Cochez la case" in response.content.decode()
        response = client.post(
            url(org_a[0], "soa_validate", evaluation), {"confirm": "on", "comment": "Revue"}
        )
        assert response.url == url(org_a[0], "soa", evaluation)
        html = client.get(url(org_a[0], "soa", evaluation)).content.decode()
        assert "Validée, à jour" in html and "v1" in html and "Valider la SoA" not in html

    def test_validation_impossible_affiche_l_erreur(self, client, org_a, evaluation):
        login(client, org_a, Role.RSSI)
        response = client.post(url(org_a[0], "soa_validate", evaluation), {"confirm": "on"})
        assert response.status_code == 200
        assert "ne peut pas encore être validée" in response.content.decode()

    def test_version_figee_et_integrite(self, client, org_a, rssi, evaluation):
        complete(evaluation)
        version = services.validate_soa(actor=rssi, assessment=evaluation, data={})
        login(client, org_a, Role.READER)
        page = url(org_a[0], "soa_version", evaluation, number=1)
        html = client.get(page).content.decode()
        assert "Contenu intact" in html and version.digest in html
        assert "Hébergement externalisé" in html and "/exigences/" not in html
        assert client.get(url(org_a[0], "soa_version", evaluation, number=2)).status_code == 404

    def test_alteration_detectee(self, client, org_a, rssi, evaluation):
        # Version dont l'empreinte ne correspond pas au contenu (simulation d'altération).
        SoAVersion.objects.create(
            organization=evaluation.organization, assessment=evaluation, number=1,
            validated_by=rssi.user, snapshot=[row()], digest="0" * 64,
            applicable_count=1, excluded_count=0,
        )  # fmt: skip
        login(client, org_a, Role.READER)
        html = client.get(url(org_a[0], "soa_version", evaluation, number=1)).content.decode()
        assert "Contenu altéré" in html

    def test_justification_dans_le_formulaire(self, client, org_a, evaluation):
        login(client, org_a, Role.RISK_MANAGER)
        item = item_of(evaluation, "A.7.1")
        target = reverse(
            "compliance:item",
            kwargs={"org_id": org_a[0].id, "assessment_id": evaluation.id, "item_id": item.id},
        )
        client.post(target, {"status": "NOT_APPLICABLE", "justification": "Pas de locaux"})
        item.refresh_from_db()
        assert (item.status, item.justification) == (S.NOT_APPLICABLE, "Pas de locaux")

    def test_aucun_script_en_ligne(self, client, org_a, rssi, evaluation):
        complete(evaluation)
        services.validate_soa(actor=rssi, assessment=evaluation, data={})
        services.assess_requirement(
            actor=rssi, item=item_of(evaluation, "A.5.1"), data={"status": S.PARTIAL}
        )
        login(client, org_a, Role.RSSI)
        for page in (url(org_a[0], "soa", evaluation), url(org_a[0], "soa_validate", evaluation),
                     url(org_a[0], "soa_version", evaluation, number=1)):  # fmt: skip
            html = client.get(page).content.decode()
            assert all("src=" in tag for tag in re.findall(r"<script\b[^>]*>", html))
            assert "{#" not in html and " style=" not in html

    def test_requetes_en_nombre_fixe(
        self, client, org_a, rssi, evaluation, django_assert_max_num_queries
    ):
        complete(evaluation)
        services.validate_soa(actor=rssi, assessment=evaluation, data={})
        login(client, org_a, Role.RSSI)
        with django_assert_max_num_queries(15):
            client.get(url(org_a[0], "soa", evaluation))
        with django_assert_max_num_queries(12):
            client.get(url(org_a[0], "soa_version", evaluation, number=1))


def test_journal_d_audit_lisible(client, org_a, rssi, evaluation):
    complete(evaluation)
    services.validate_soa(actor=rssi, assessment=evaluation, data={})
    login(client, org_a, Role.RSSI)
    html = client.get(reverse("audit_log:organization", kwargs={"org_id": org_a[0].id})).content
    html = html.decode()
    assert "Déclaration d&#x27;applicabilité validée" in html
    assert "SoA version 1 validée : 92 mesure(s) applicable(s), 1 exclue(s)" in html
