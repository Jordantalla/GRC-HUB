"""
Correspondances entre référentiels (EF-44) : NIS2 article 21 ↔ ISO/IEC 27001.
Une évaluation ISO 27001 SUGGÈRE le statut des mesures NIS2 ; la reprise ne concerne
que les exigences non évaluées et ne remplace jamais une saisie.
"""

import json
from io import StringIO

import pytest
from django.core.exceptions import PermissionDenied
from django.core.management import call_command
from django.urls import reverse

from apps.audit_log.models import AuditAction, AuditEvent
from apps.compliance import loader, mapping, selectors, services
from apps.compliance.models import ComplianceStatus as S
from apps.compliance.models import Framework, RequirementAssessment, RequirementMapping
from apps.organizations.models import Role

pytestmark = pytest.mark.django_db

B_TARGETS = ["A.5.24", "A.5.25", "A.5.26", "A.5.27", "A.5.28", "A.6.8"]  # 21.2.b


@pytest.fixture
def manager(org_a):
    return org_a[1][Role.RISK_MANAGER]


def _create(actor, code, name):
    framework = Framework.objects.get(code=code)
    return services.create_assessment(actor=actor, data={"framework": framework, "name": name})


@pytest.fixture
def iso(manager):
    return _create(manager, "ISO27001", "ISO")


@pytest.fixture
def nis2(manager):
    return _create(manager, "NIS2", "NIS2")


def item_of(evaluation, ref):
    return RequirementAssessment.objects.get(assessment=evaluation, requirement__ref=ref)


def set_status(evaluation, refs, status):
    RequirementAssessment.objects.filter(assessment=evaluation, requirement__ref__in=refs).update(
        status=status, justification="J"
    )


def mapping_data(**extra):
    data = {
        "schema_version": 1,
        "source": {"code": "NIS2", "version": "2022/2555"},
        "target": {"code": "ISO27001", "version": "2022"},
        "note": "Test.",
        "links": {"21.2.h": ["A.8.24"], "21.2.j": ["A.8.5", "A.5.14"]},
    }
    data.update(extra)
    return data


# =========================================================================== #
# Règle de suggestion (fonction pure)                                         #
# =========================================================================== #


@pytest.mark.parametrize(
    ("statuses", "expected"),
    [
        ([S.COMPLIANT, S.COMPLIANT], S.COMPLIANT),
        ([S.NON_COMPLIANT, S.NON_COMPLIANT], S.NON_COMPLIANT),
        ([S.COMPLIANT, S.NON_COMPLIANT], S.PARTIAL),
        ([S.PARTIAL], S.PARTIAL),
        ([S.COMPLIANT, S.NOT_APPLICABLE], S.COMPLIANT),  # « non applicable » ignorée
        ([S.COMPLIANT, S.NOT_ASSESSED], None),  # évaluation incomplète : on ne devine pas
        ([S.NOT_APPLICABLE], None),
        ([], None),
    ],
)
def test_suggestion(statuses, expected):
    assert mapping.suggest(statuses) == expected


# =========================================================================== #
# Chargement (EF-44 CA1)                                                      #
# =========================================================================== #


class TestChargement:
    def test_charge_a_l_installation(self):
        assert RequirementMapping.objects.count() == 45
        nis2 = Framework.objects.get(code="NIS2")
        for requirement in nis2.requirements.filter(assessable=True):
            assert requirement.mappings_out.exists(), requirement.ref
        refs = set(
            RequirementMapping.objects.filter(source__ref="21.2.b").values_list(
                "target__ref", flat=True
            )
        )
        assert refs == set(B_TARGETS)

    def test_clauses_et_annexe_a(self):
        """21.2.f (efficacité) renvoie aux clauses d'évaluation des performances."""
        refs = set(
            RequirementMapping.objects.filter(source__ref="21.2.f").values_list(
                "target__ref", flat=True
            )
        )
        assert {"9.1", "9.2.1", "9.3.1"} <= refs

    def test_fichier_du_depot_valide(self):
        for path in loader.mappings_dir().glob("*.json"):
            loader.parse_mappings(json.loads(path.read_text(encoding="utf-8")))

    def test_synchronisation_idempotente(self):
        before = set(RequirementMapping.objects.values_list("source_id", "target_id"))
        assert loader.load_all_mappings() == 45
        assert set(RequirementMapping.objects.values_list("source_id", "target_id")) == before

    def test_lien_retire_du_fichier_supprime(self):
        loader.load_mappings(mapping_data())
        links = RequirementMapping.objects.filter(source__ref="21.2.j")
        assert set(links.values_list("target__ref", flat=True)) == {"A.8.5", "A.5.14"}
        loader.load_mappings(mapping_data(links={"21.2.j": ["A.8.5"]}))
        assert set(links.values_list("target__ref", flat=True)) == {"A.8.5"}
        assert not RequirementMapping.objects.filter(source__ref="21.2.h").exists()

    @pytest.mark.parametrize(
        ("change", "message"),
        [
            ({"schema_version": 2}, "schéma"),
            ({"source": "NIS2"}, "source"),
            ({"target": {"code": "NIS2", "version": "2022/2555"}}, "différer"),
            ({"target": {"code": "ISO27001", "version": "2013"}}, "non chargé"),
            ({"note": ""}, "note"),
            ({"links": {}}, "aucun lien"),
            ({"links": {"21.2.z": ["A.8.5"]}}, "source inconnue"),
            ({"links": {"21.2.j": ["A.9.9"]}}, "A.9.9"),
            ({"links": {"21.2.j": ["21.2.a"]}}, "cible"),  # pas dans le référentiel cible
            ({"links": {"21.2.j": []}}, "liste"),
            ({"links": {"21.2.j": ["A.8.5", "A.8.5"]}}, "double"),
            ({"links": {"21.2": ["A.8.5"]}}, "source inconnue"),  # un thème n'est pas évaluable
        ],
    )
    def test_fichier_invalide_tout_ou_rien(self, change, message):
        before = RequirementMapping.objects.count()
        with pytest.raises(loader.ReferentialError, match=message):
            loader.load_mappings(mapping_data(**change))
        assert RequirementMapping.objects.count() == before

    def test_fichier_illisible(self, tmp_path):
        bad = tmp_path / "bad.json"
        bad.write_text("{", encoding="utf-8")
        with pytest.raises(loader.ReferentialError, match="bad.json"):
            loader.load_mappings_file(bad)

    def test_commande(self):
        out = StringIO()
        call_command("load_referentials", stdout=out)
        assert "Correspondances entre référentiels : 45 lien(s)." in out.getvalue()


# =========================================================================== #
# Lectures (EF-44 CA2)                                                        #
# =========================================================================== #


class TestLectures:
    def test_evaluations_comparables(self, org_a, org_b, manager, iso, nis2):
        other_iso = _create(manager, "ISO27001", "ISO archivée")
        services.set_archived(actor=manager, assessment=other_iso, archived=True)
        _create(org_b[1][Role.RSSI], "ISO27001", "ISO de B")
        assert list(selectors.comparable_assessments(nis2)) == [iso]
        assert list(selectors.comparable_assessments(iso)) == []  # pas de lien ISO → NIS2

    def test_correspondances_et_suggestions(self, iso, nis2):
        set_status(iso, B_TARGETS, S.COMPLIANT)
        set_status(iso, ["A.8.24"], S.NON_COMPLIANT)
        set_status(iso, ["A.8.5"], S.COMPLIANT)  # A.5.14 reste non évaluée
        found = selectors.correspondences(nis2, iso)
        b = found[item_of(nis2, "21.2.b").requirement_id]
        assert [row[0] for row in b.rows] == B_TARGETS  # ordre du référentiel cible
        assert b.suggestion == S.COMPLIANT and b.suggestion_label == "Conforme"
        assert found[item_of(nis2, "21.2.h").requirement_id].suggestion == S.NON_COMPLIANT
        j = found[item_of(nis2, "21.2.j").requirement_id]
        assert j.suggestion is None and j.suggestion_label == ""
        assert ("A.5.14", j.rows[0][1], S.NOT_ASSESSED, "Non évaluée") == j.rows[0]


# =========================================================================== #
# Reprise des suggestions (EF-44 CA3, CA4)                                    #
# =========================================================================== #


class TestReprise:
    def test_ne_remplit_que_les_exigences_non_evaluees(self, manager, iso, nis2):
        set_status(iso, B_TARGETS + ["A.8.24"], S.COMPLIANT)
        services.assess_requirement(
            actor=manager, item=item_of(nis2, "21.2.h"), data={"status": S.NON_COMPLIANT}
        )
        applied = services.apply_suggestions(actor=manager, assessment=nis2, source_id=iso.pk)
        assert applied == 1  # 21.2.b ; 21.2.h déjà évaluée, jamais écrasée
        b = item_of(nis2, "21.2.b")
        assert b.status == S.COMPLIANT
        assert "Statut repris de l'évaluation « ISO » par correspondance" in b.comment
        assert "A.5.24 conforme" in b.comment
        assert item_of(nis2, "21.2.h").status == S.NON_COMPLIANT
        assert item_of(nis2, "21.2.a").status == S.NOT_ASSESSED  # pas de suggestion

    def test_commentaire_existant_conserve(self, manager, iso, nis2):
        RequirementAssessment.objects.filter(pk=item_of(nis2, "21.2.h").pk).update(
            comment="Note de l'évaluateur"
        )
        set_status(iso, ["A.8.24"], S.PARTIAL)
        services.apply_suggestions(actor=manager, assessment=nis2, source_id=iso.pk)
        comment = item_of(nis2, "21.2.h").comment
        assert comment.startswith("Note de l'évaluateur\n") and "A.8.24 partiellement" in comment

    def test_chaque_reprise_tracee(self, manager, iso, nis2):
        set_status(iso, B_TARGETS + ["A.8.24"], S.COMPLIANT)
        services.apply_suggestions(actor=manager, assessment=nis2, source_id=iso.pk)
        events = AuditEvent.objects.filter(action=AuditAction.REQUIREMENT_ASSESSED)
        assert sorted(e.changes["conformite"][:6] for e in events) == ["21.2.b", "21.2.h"]

    def test_rien_a_reprendre(self, manager, iso, nis2):
        assert services.apply_suggestions(actor=manager, assessment=nis2, source_id=iso.pk) == 0

    @pytest.mark.parametrize("role", [Role.AUDITOR, Role.CONTRIBUTOR, Role.READER])
    def test_reserve_aux_editeurs(self, org_a, iso, nis2, role):
        with pytest.raises(PermissionDenied):
            services.apply_suggestions(actor=org_a[1][role], assessment=nis2, source_id=iso.pk)

    def test_evaluation_d_une_autre_organisation_refusee(self, org_b, manager, nis2):
        other = _create(org_b[1][Role.RSSI], "ISO27001", "ISO de B")
        set_status(other, B_TARGETS, S.COMPLIANT)
        with pytest.raises(PermissionDenied):
            services.apply_suggestions(actor=manager, assessment=nis2, source_id=other.pk)
        assert item_of(nis2, "21.2.b").status == S.NOT_ASSESSED

    def test_source_archivee_ou_incompatible_refusee(self, manager, iso, nis2):
        other_nis2 = _create(manager, "NIS2", "Autre NIS2")
        with pytest.raises(PermissionDenied):  # pas de correspondance NIS2 → NIS2
            services.apply_suggestions(actor=manager, assessment=nis2, source_id=other_nis2.pk)
        services.set_archived(actor=manager, assessment=iso, archived=True)
        with pytest.raises(PermissionDenied):
            services.apply_suggestions(actor=manager, assessment=nis2, source_id=iso.pk)

    def test_evaluation_archivee(self, manager, iso, nis2):
        services.set_archived(actor=manager, assessment=nis2, archived=True)
        with pytest.raises(services.ComplianceError, match="archivée"):
            services.apply_suggestions(actor=manager, assessment=nis2, source_id=iso.pk)


# =========================================================================== #
# Pages                                                                       #
# =========================================================================== #


def detail(org, evaluation, compare=None):
    url = reverse("compliance:detail", kwargs={"org_id": org.id, "assessment_id": evaluation.id})
    return f"{url}?comparer={compare}" if compare else url


def apply_url(org, evaluation):
    return reverse(
        "compliance:apply_suggestions", kwargs={"org_id": org.id, "assessment_id": evaluation.id}
    )


class TestPages:
    def test_comparaison_affichee(self, client, org_a, iso, nis2):
        set_status(iso, B_TARGETS, S.COMPLIANT)
        client.force_login(org_a[1][Role.READER].user)
        response = client.get(detail(org_a[0], nis2, iso.pk))
        assert response.context["compare"] == iso
        assert response.context["pending_suggestions"] == 1
        html = response.content.decode()
        assert "Selon « ISO »" in html and "A.5.24" in html and "Pas de suggestion" in html
        assert "Reprendre" not in html  # le lecteur ne modifie rien

    def test_sans_comparaison(self, client, org_a, iso, nis2):
        client.force_login(org_a[1][Role.READER].user)
        response = client.get(detail(org_a[0], nis2))
        assert response.context["compare"] is None
        assert list(response.context["comparables"]) == [iso]
        assert "Selon « " not in response.content.decode()

    @pytest.mark.parametrize("value", ["pas-un-uuid", "00000000-0000-0000-0000-000000000000"])
    def test_parametre_invalide_ignore(self, client, org_a, iso, nis2, value):
        client.force_login(org_a[1][Role.READER].user)
        response = client.get(detail(org_a[0], nis2, value))
        assert response.status_code == 200 and response.context["compare"] is None

    def test_evaluation_d_une_autre_organisation_ignoree(self, client, org_a, org_b, nis2):
        other = _create(org_b[1][Role.RSSI], "ISO27001", "ISO de B")
        client.force_login(org_a[1][Role.READER].user)
        response = client.get(detail(org_a[0], nis2, other.pk))
        assert response.context["compare"] is None
        assert "ISO de B" not in response.content.decode()

    def test_pas_de_section_pour_iso(self, client, org_a, iso, nis2):
        client.force_login(org_a[1][Role.READER].user)
        html = client.get(detail(org_a[0], iso)).content.decode()
        assert "Correspondances avec un autre référentiel" not in html

    def test_parcours_de_reprise(self, client, org_a, iso, nis2):
        set_status(iso, B_TARGETS, S.COMPLIANT)
        client.force_login(org_a[1][Role.RISK_MANAGER].user)
        html = client.get(detail(org_a[0], nis2, iso.pk)).content.decode()
        assert "Reprendre la suggestion (1)" in html
        response = client.post(apply_url(org_a[0], nis2), {"source": str(iso.pk)}, follow=True)
        assert response.redirect_chain[-1][0] == detail(org_a[0], nis2, iso.pk)
        assert "1 exigence(s) évaluée(s) d&#x27;après les correspondances" in (
            response.content.decode()
        )
        assert item_of(nis2, "21.2.b").status == S.COMPLIANT
        response = client.post(apply_url(org_a[0], nis2), {"source": str(iso.pk)}, follow=True)
        assert "Aucune exigence non évaluée n&#x27;avait de suggestion." in (
            response.content.decode()
        )

    def test_reprise_identifiant_invalide(self, client, org_a, nis2):
        client.force_login(org_a[1][Role.RISK_MANAGER].user)
        assert client.post(apply_url(org_a[0], nis2), {"source": "x"}).status_code == 400

    def test_reprise_identifiant_forge(self, client, org_a, org_b, nis2):
        other = _create(org_b[1][Role.RSSI], "ISO27001", "ISO de B")
        client.force_login(org_a[1][Role.RISK_MANAGER].user)
        response = client.post(apply_url(org_a[0], nis2), {"source": str(other.pk)})
        assert response.status_code == 403

    @pytest.mark.parametrize("role", [Role.AUDITOR, Role.READER])
    def test_reprise_interdite(self, client, org_a, iso, nis2, role):
        client.force_login(org_a[1][role].user)
        response = client.post(apply_url(org_a[0], nis2), {"source": str(iso.pk)})
        assert response.status_code == 403

    def test_reprise_get_refusee(self, client, org_a, nis2):
        client.force_login(org_a[1][Role.RISK_MANAGER].user)
        assert client.get(apply_url(org_a[0], nis2)).status_code == 405

    def test_catalogue(self, client, org_a):
        client.force_login(org_a[1][Role.READER].user)
        url = reverse("compliance:frameworks", kwargs={"org_id": org_a[0].id})
        html = client.get(url).content.decode()
        assert "Correspondances : A.5.24, A.5.25, A.5.26, A.5.27, A.5.28, A.6.8" in html
