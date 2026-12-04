"""Tests de la conformité (EF-40, EF-41, RM-7) : taux, chargeur, services, pages."""

import datetime
import json
import re
from fractions import Fraction
from io import StringIO

import pytest
from django.core.exceptions import PermissionDenied
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.urls import reverse
from django.utils import timezone

from apps.audit_log.models import AuditAction, AuditEvent
from apps.audit_log.services import verify_chain
from apps.compliance import loader, rates, selectors, services
from apps.compliance.models import (
    Assessment,
    ComplianceStatus,
    Framework,
    Requirement,
    RequirementAssessment,
)
from apps.organizations.models import Role
from apps.treatment import services as treatment_services
from apps.treatment.models import SecurityMeasure

pytestmark = pytest.mark.django_db

S = ComplianceStatus


# --------------------------------------------------------------------------- #
# Outils                                                                      #
# --------------------------------------------------------------------------- #


@pytest.fixture
def manager(org_a):
    return org_a[1][Role.RISK_MANAGER]


@pytest.fixture
def rssi(org_a):
    return org_a[1][Role.RSSI]


@pytest.fixture
def iso():
    return Framework.objects.get(code="ISO27001", version="2022")


@pytest.fixture
def nis2():
    return Framework.objects.get(code="NIS2")


@pytest.fixture
def assessment(manager, nis2):
    return services.create_assessment(
        actor=manager, data={"framework": nis2, "name": "Évaluation NIS2", "scope": "SI"}
    )


def item_of(assessment, ref):
    return RequirementAssessment.objects.get(assessment=assessment, requirement__ref=ref)


def new_measure(actor, owner, title="Sauvegardes"):
    return treatment_services.create_measure(
        actor=actor,
        data={
            "title": title,
            "measure_type": "RESILIENCE",
            "owner": owner,
            "due_date": timezone.localdate() + datetime.timedelta(days=30),
        },
    )


def framework_data(**extra):
    data = {
        "schema_version": 1,
        "code": "TEST",
        "version": "1",
        "name": "Référentiel de test",
        "source_type": "STANDARD",
        "source_url": "https://exemple.test/ref",
        "license_note": "Fictif.",
        "themes": [
            {
                "ref": "T1",
                "title": "Thème 1",
                "requirements": [{"ref": "T1.1", "title": "Un"}, {"ref": "T1.2", "title": "Deux"}],
            }
        ],
    }
    data.update(extra)
    return data


def url(org, name, assessment=None, item=None):
    kwargs = {"org_id": org.id}
    if assessment is not None:
        kwargs["assessment_id"] = assessment.id
    if item is not None:
        kwargs["item_id"] = item.id
    return reverse(f"compliance:{name}", kwargs=kwargs)


def login(client, org_fixture, role):
    client.force_login(org_fixture[1][role].user)


# =========================================================================== #
# Taux de conformité (RM-7, fonctions pures)                                  #
# =========================================================================== #


class TestTaux:
    def test_formule_rm7(self):
        statuses = [S.COMPLIANT] * 4 + [S.PARTIAL] * 2 + [S.NON_COMPLIANT, S.NOT_APPLICABLE]
        statuses.append(S.NOT_ASSESSED)
        summary = rates.summarize(statuses)
        # (4 + 2 × ½) / 8 applicables (la « non applicable » est exclue)
        assert summary.rate == Fraction(5, 8)
        assert (summary.total, summary.applicable, summary.assessed) == (9, 8, 8)
        assert summary.counts[S.PARTIAL] == 2
        assert rates.format_rate(summary.rate) == "62,5 %"

    def test_non_evaluee_compte_pour_zero(self):
        assert rates.summarize([S.COMPLIANT, S.NOT_ASSESSED]).rate == Fraction(1, 2)

    def test_non_applicable_exclue(self):
        assert rates.summarize([S.COMPLIANT, S.NOT_APPLICABLE]).rate == 1

    @pytest.mark.parametrize("statuses", [[], [S.NOT_APPLICABLE, S.NOT_APPLICABLE]])
    def test_rien_d_applicable(self, statuses):
        summary = rates.summarize(statuses)
        assert summary.rate is None
        assert rates.format_rate(summary.rate) == "—"

    def test_statut_inconnu(self):
        with pytest.raises(ValueError, match="inconnu"):
            rates.summarize(["OK"])

    @pytest.mark.parametrize(
        ("rate", "text"),
        [(Fraction(0), "0"), (Fraction(1), "100"), (Fraction(2, 3), "66,7"),
         (Fraction(1, 16), "6,3"), (Fraction(1, 3), "33,3"), (Fraction(999, 1000), "99,9")],
    )  # fmt: skip
    def test_format_francais_arrondi_exact(self, rate, text):
        # 1/16 = 6,25 % → 6,3 % (arrondi au plus proche, pas d'arrondi « bancaire »)
        assert rates.format_rate(rate) == f"{text} %"


# =========================================================================== #
# Chargeur de référentiels (EF-40 CA1)                                        #
# =========================================================================== #


class TestChargeur:
    def test_referentiels_charges_a_l_installation(self, iso, nis2):
        assert Requirement.objects.filter(framework=iso, assessable=True).count() == 123
        themes = Requirement.objects.filter(framework=iso, assessable=False)
        assert list(themes.values_list("ref", flat=True)) == [
            "4", "5", "6", "7", "8", "9", "10", "A.5", "A.6", "A.7", "A.8"
        ]  # fmt: skip
        counts = [t.children.count() for t in themes]
        assert counts == [4, 3, 5, 7, 3, 6, 2, 37, 8, 14, 34]
        refs = list(nis2.requirements.filter(assessable=True).values_list("ref", flat=True))
        assert refs == [f"21.2.{c}" for c in "abcdefghij"]

    def test_clauses_4_a_10_obligatoires(self, iso, nis2):
        """EF-43 CA1 : clauses (thèmes compris) obligatoires ; annexe A et NIS2 non."""
        clauses = Requirement.objects.filter(framework=iso, mandatory=True)
        assert clauses.filter(assessable=True).count() == 30
        assert {"6.1.3", "9.2.1", "9.3.1", "10.2"} <= set(clauses.values_list("ref", flat=True))
        assert not clauses.filter(ref__startswith="A.").exists()
        assert not nis2.requirements.filter(mandatory=True).exists()

    def test_obligatoire_doit_etre_un_booleen(self):
        data = framework_data()
        data["themes"][0]["mandatory"] = "oui"
        with pytest.raises(loader.ReferentialError, match="true ou false"):
            loader.load(data)

    def test_exigence_devenue_obligatoire(self, manager):
        """Exigence déjà « non applicable » quelque part : chargement refusé, tout ou rien."""
        framework = loader.load(framework_data())
        evaluation = services.create_assessment(
            actor=manager, data={"framework": framework, "name": "T"}
        )
        data = framework_data()
        data["themes"][0]["mandatory"] = True
        loader.load(data)  # aucune ligne « non applicable » : accepté
        assert Requirement.objects.get(framework=framework, ref="T1.1").mandatory
        data["themes"][0]["mandatory"] = False
        loader.load(data)  # redevenir facultative ne pose aucun problème
        RequirementAssessment.objects.filter(assessment=evaluation, requirement__ref="T1.2").update(
            status=S.NOT_APPLICABLE, justification="Hors périmètre"
        )
        data["themes"][0]["mandatory"] = True
        with pytest.raises(loader.ReferentialError, match="T1.2"):
            loader.load(data)
        assert not Requirement.objects.filter(framework=framework, mandatory=True).exists()

    def test_fichiers_du_depot_valides(self):
        for path in sorted(loader.referentials_dir().glob("*.json")):
            framework, rows = loader.parse(json.loads(path.read_text(encoding="utf-8")))
            assert framework["source_url"].startswith("https://")
            assert framework["license_note"]
            assert all(row["title"] for row in rows)

    def test_mention_de_propriete_intellectuelle_iso(self, iso):
        # RM-PI-1 : intitulés reformulés, aucun extrait de la norme.
        assert "REFORMULÉS" in iso.license_note and "RM-PI-1" in iso.license_note

    def test_idempotent(self, iso):
        before = Requirement.objects.count()
        loader.load_all()
        loader.load_all()
        assert Requirement.objects.count() == before

    def test_nouveau_referentiel_et_correction_d_intitule(self):
        framework = loader.load(framework_data())
        assert [r.ref for r in framework.requirements.all()] == ["T1", "T1.1", "T1.2"]
        assert Requirement.objects.get(ref="T1.1").parent.ref == "T1"
        data = framework_data()
        data["themes"][0]["requirements"][0]["title"] = "Un (corrigé)"
        data["themes"][0]["requirements"].append({"ref": "T1.3", "title": "Trois"})
        loader.load(data)
        assert Requirement.objects.get(framework=framework, ref="T1.1").title == "Un (corrigé)"
        assert Requirement.objects.get(framework=framework, ref="T1.3").order == 4

    def test_exigence_disparue_jamais_supprimee(self):
        loader.load(framework_data())
        data = framework_data()
        data["themes"][0]["requirements"].pop()
        data["name"] = "Nom modifié"
        with pytest.raises(loader.ReferentialError, match="T1.2"):
            loader.load(data)
        # Tout ou rien : ni suppression, ni modification partielle.
        assert Framework.objects.get(code="TEST").name == "Référentiel de test"
        assert Requirement.objects.filter(ref="T1.2").exists()

    def test_theme_ne_devient_pas_exigence(self):
        loader.load(framework_data())
        data = framework_data(themes=[{"ref": "T0", "title": "Zéro", "requirements": [
            {"ref": "T1", "title": "ancien thème"}, {"ref": "T1.1", "title": "Un"},
            {"ref": "T1.2", "title": "Deux"}]}])  # fmt: skip
        with pytest.raises(loader.ReferentialError, match="thème"):
            loader.load(data)
        assert not Requirement.objects.filter(ref="T0").exists()

    @pytest.mark.parametrize(
        ("change", "message"),
        [
            ({"schema_version": 2}, "schéma"),
            ({"code": ""}, "code"),
            ({"source_type": "BLOG"}, "type de source"),
            ({"source_url": "http://exemple.test"}, "https"),
            ({"themes": []}, "aucun thème"),
            ({"themes": [{"ref": "T1", "title": "Vide", "requirements": []}]}, "aucune exigence"),
            ({"themes": [{"ref": "T1", "title": "x", "requirements": [{"ref": "T1"}]}]},
             "double"),
            ({"themes": [{"ref": "T1", "title": "x", "requirements": [{"ref": "T1.1"}]}]},
             "title"),
            ({"name": "x" * 201}, "200"),
        ],
    )  # fmt: skip
    def test_fichier_invalide(self, change, message):
        with pytest.raises(loader.ReferentialError, match=message):
            loader.load(framework_data(**change))
        assert not Framework.objects.filter(code="TEST").exists()

    def test_fichier_illisible(self, tmp_path):
        bad = tmp_path / "bad.json"
        bad.write_text("{ pas du json", encoding="utf-8")
        with pytest.raises(loader.ReferentialError, match="bad.json"):
            loader.load_file(bad)
        with pytest.raises(loader.ReferentialError, match="objet JSON"):
            loader.load([])

    def test_commande_ajoute_les_lignes_manquantes(self, manager, settings, tmp_path):
        loader.load(framework_data())
        test_fw = Framework.objects.get(code="TEST")
        evaluation = services.create_assessment(
            actor=manager, data={"framework": test_fw, "name": "Test"}
        )
        assert evaluation.items.count() == 2
        data = framework_data()
        data["themes"][0]["requirements"].append({"ref": "T1.3", "title": "Trois"})
        (tmp_path / "test.json").write_text(json.dumps(data), encoding="utf-8")
        settings.BASE_DIR = tmp_path
        (tmp_path / "referentials").mkdir()
        (tmp_path / "test.json").rename(tmp_path / "referentials" / "test.json")
        out = StringIO()
        call_command("load_referentials", stdout=out)
        assert "1 ligne(s) ajoutée(s)" in out.getvalue()
        new_item = evaluation.items.get(requirement__ref="T1.3")
        assert new_item.status == S.NOT_ASSESSED
        call_command("load_referentials", stdout=StringIO())  # relancer n'ajoute rien
        assert evaluation.items.count() == 3

    def test_commande_signale_une_erreur(self, settings, tmp_path):
        (tmp_path / "referentials").mkdir()
        (tmp_path / "referentials" / "x.json").write_text("{}", encoding="utf-8")
        settings.BASE_DIR = tmp_path
        from django.core.management.base import CommandError

        with pytest.raises(CommandError, match="schéma"):
            call_command("load_referentials", stdout=StringIO())


# =========================================================================== #
# Services                                                                    #
# =========================================================================== #


class TestEvaluation:
    def test_creation_toutes_les_exigences_non_evaluees(self, manager, iso):
        evaluation = services.create_assessment(
            actor=manager, data={"framework": iso, "name": "  ISO 2026  "}
        )
        assert evaluation.name == "ISO 2026"  # espaces retirés
        assert evaluation.organization_id == manager.organization_id
        assert evaluation.items.count() == 123  # clauses 4 à 10 (30) et annexe A (93)
        assert set(evaluation.items.values_list("status", flat=True)) == {S.NOT_ASSESSED}
        assert not evaluation.items.filter(requirement__assessable=False).exists()
        event = AuditEvent.objects.get(action=AuditAction.ASSESSMENT_CREATED)
        assert "ISO/IEC 27001" in event.changes["conformite"]

    @pytest.mark.parametrize("role", [Role.CONTRIBUTOR, Role.READER])
    def test_creation_reservee(self, org_a, nis2, role):
        with pytest.raises(PermissionDenied):
            services.create_assessment(actor=org_a[1][role], data={"framework": nis2, "name": "X"})

    def test_rssi_peut_evaluer(self, rssi, nis2):
        assert services.create_assessment(actor=rssi, data={"framework": nis2, "name": "X"})

    @pytest.mark.parametrize(
        ("data", "message"),
        [({"name": "X"}, "référentiel"), ({"name": ""}, "référentiel"),
         ({"framework": "NIS2", "name": "X"}, "référentiel")],
    )  # fmt: skip
    def test_referentiel_obligatoire(self, manager, data, message):
        with pytest.raises(services.ComplianceError, match=message):
            services.create_assessment(actor=manager, data=data)

    def test_nom_obligatoire_et_unique_par_organisation(self, manager, org_b, nis2, assessment):
        with pytest.raises(services.ComplianceError, match="nom"):
            services.create_assessment(actor=manager, data={"framework": nis2, "name": " "})
        with pytest.raises(services.ComplianceError, match="déjà ce nom"):
            services.create_assessment(
                actor=manager, data={"framework": nis2, "name": "Évaluation NIS2"}
            )
        with pytest.raises(services.ComplianceError, match="200"):
            services.create_assessment(actor=manager, data={"framework": nis2, "name": "x" * 201})
        # Même nom dans une AUTRE organisation : autorisé.
        services.create_assessment(
            actor=org_b[1][Role.RSSI], data={"framework": nis2, "name": "Évaluation NIS2"}
        )

    def test_unicite_garantie_en_base(self, assessment):
        with pytest.raises(IntegrityError), transaction.atomic():
            Assessment.objects.create(
                organization=assessment.organization,
                framework=assessment.framework,
                name=assessment.name,
            )

    def test_champ_non_autorise(self, manager, nis2):
        with pytest.raises(PermissionDenied):
            services.create_assessment(
                actor=manager, data={"framework": nis2, "name": "X", "organization": None}
            )

    def test_modification(self, manager, iso, assessment):
        services.update_assessment(
            actor=manager, assessment=assessment, data={"name": "NIS2 — 2026", "scope": ""}
        )
        assessment.refresh_from_db()
        assert (assessment.name, assessment.scope) == ("NIS2 — 2026", "")
        event = AuditEvent.objects.get(action=AuditAction.ASSESSMENT_UPDATED)
        assert event.changes["champs"] == ["nom", "périmètre"]
        # Le référentiel ne change jamais (EF-40 CA2).
        with pytest.raises(PermissionDenied):
            services.update_assessment(
                actor=manager, assessment=assessment, data={"framework": iso}
            )

    def test_modification_sans_changement_non_tracee(self, manager, assessment):
        services.update_assessment(
            actor=manager, assessment=assessment, data={"name": "Évaluation NIS2"}
        )
        assert not AuditEvent.objects.filter(action=AuditAction.ASSESSMENT_UPDATED).exists()

    def test_renommage_vers_un_nom_pris(self, manager, nis2, assessment):
        services.create_assessment(actor=manager, data={"framework": nis2, "name": "Autre"})
        with pytest.raises(services.ComplianceError, match="déjà ce nom"):
            services.update_assessment(actor=manager, assessment=assessment, data={"name": "Autre"})

    def test_archivage_et_restauration(self, manager, assessment):
        services.set_archived(actor=manager, assessment=assessment, archived=True)
        assessment.refresh_from_db()
        assert assessment.is_archived
        with pytest.raises(services.ComplianceError, match="déjà archivée"):
            services.set_archived(actor=manager, assessment=assessment, archived=True)
        with pytest.raises(services.ComplianceError, match="archivée"):
            services.update_assessment(actor=manager, assessment=assessment, data={"name": "Y"})
        with pytest.raises(services.ComplianceError, match="archivée"):
            services.assess_requirement(
                actor=manager, item=item_of(assessment, "21.2.a"), data={"status": S.COMPLIANT}
            )
        services.set_archived(actor=manager, assessment=assessment, archived=False)
        with pytest.raises(services.ComplianceError, match="n'est pas archivée"):
            services.set_archived(actor=manager, assessment=assessment, archived=False)
        actions = list(AuditEvent.objects.values_list("action", flat=True))
        assert AuditAction.ASSESSMENT_ARCHIVED in actions
        assert AuditAction.ASSESSMENT_RESTORED in actions

    def test_cloisonnement(self, org_b, assessment):
        """Le RSSI de B a tous les droits... dans B seulement (anti-IDOR)."""
        rssi_b = org_b[1][Role.RSSI]
        item = item_of(assessment, "21.2.a")
        with pytest.raises(PermissionDenied):
            services.assess_requirement(actor=rssi_b, item=item, data={"status": S.COMPLIANT})
        with pytest.raises(PermissionDenied):
            services.update_assessment(actor=rssi_b, assessment=assessment, data={"name": "B"})
        with pytest.raises(PermissionDenied):
            services.set_archived(actor=rssi_b, assessment=assessment, archived=True)
        with pytest.raises(PermissionDenied):
            services.create_measure_for(actor=rssi_b, item=item)
        item.refresh_from_db()
        assert item.status == S.NOT_ASSESSED


class TestEvaluationExigence:
    def test_statut_commentaire_et_trace(self, manager, assessment):
        item = item_of(assessment, "21.2.b")
        services.assess_requirement(
            actor=manager, item=item, data={"status": S.PARTIAL, "comment": " Procédure en cours "}
        )
        item.refresh_from_db()
        assert (item.status, item.comment, item.updated_by) == (
            S.PARTIAL, "Procédure en cours", manager.user,
        )  # fmt: skip
        event = AuditEvent.objects.get(action=AuditAction.REQUIREMENT_ASSESSED)
        assert event.changes["conformite"] == (
            "21.2.b : Non évaluée → Partiellement conforme (commentaire modifié)"
        )
        assert event.target_repr == "Évaluation NIS2"
        assert verify_chain().ok

    def test_sans_changement_non_trace(self, manager, assessment):
        item = item_of(assessment, "21.2.b")
        services.assess_requirement(actor=manager, item=item, data={"status": S.NOT_ASSESSED})
        assert not AuditEvent.objects.filter(action=AuditAction.REQUIREMENT_ASSESSED).exists()

    def test_non_applicable_justifiee(self, manager, assessment):
        """Une exclusion exige une JUSTIFICATION (EF-42 CA2) ; un commentaire ne suffit pas."""
        item = item_of(assessment, "21.2.c")
        for data in ({"justification": "  "}, {"comment": "Pas de sous-traitant"}):
            with pytest.raises(services.ComplianceError, match="Justifiez"):
                services.assess_requirement(
                    actor=manager, item=item, data={"status": S.NOT_APPLICABLE, **data}
                )
        services.assess_requirement(
            actor=manager, item=item,
            data={"status": S.NOT_APPLICABLE, "justification": " Pas de sous-traitant "},
        )  # fmt: skip
        item.refresh_from_db()
        assert item.justification == "Pas de sous-traitant"
        event = AuditEvent.objects.get(action=AuditAction.REQUIREMENT_ASSESSED)
        assert "justification modifiée" in event.changes["conformite"]
        # La justification ne peut plus être vidée tant que l'exigence est exclue.
        with pytest.raises(services.ComplianceError, match="Justifiez"):
            services.assess_requirement(actor=manager, item=item, data={"justification": ""})

    def test_contrainte_en_base(self, assessment):
        item = item_of(assessment, "21.2.c")
        item.status = S.NOT_APPLICABLE
        with pytest.raises(IntegrityError), transaction.atomic():
            item.save()

    def test_statut_inconnu(self, manager, assessment):
        with pytest.raises(services.ComplianceError, match="inconnu"):
            services.assess_requirement(
                actor=manager, item=item_of(assessment, "21.2.a"), data={"status": "OK"}
            )

    @pytest.mark.parametrize("role", [Role.CONTRIBUTOR, Role.READER])
    def test_reserve_aux_editeurs(self, org_a, assessment, role):
        with pytest.raises(PermissionDenied):
            services.assess_requirement(
                actor=org_a[1][role],
                item=item_of(assessment, "21.2.a"),
                data={"status": "COMPLIANT"},
            )

    def test_champ_non_autorise(self, manager, assessment):
        with pytest.raises(PermissionDenied):
            services.assess_requirement(
                actor=manager, item=item_of(assessment, "21.2.a"), data={"requirement": None}
            )

    def test_mesures_associees(self, manager, org_a, assessment):
        contributor = org_a[1][Role.CONTRIBUTOR]
        m1, m2 = new_measure(manager, contributor), new_measure(manager, contributor, "PCA")
        item = item_of(assessment, "21.2.c")
        services.assess_requirement(
            actor=manager, item=item, data={"status": S.PARTIAL, "measures": [m1, m2]}
        )
        assert set(item.measures.all()) == {m1, m2}
        event = AuditEvent.objects.get(action=AuditAction.REQUIREMENT_ASSESSED)
        assert "2 mesure(s) associée(s)" in event.changes["conformite"]
        # Une mesure archivée DÉJÀ associée reste ; on ne peut pas en AJOUTER une.
        treatment_services.set_archived(actor=manager, measure=m1, archived=True)
        services.assess_requirement(actor=manager, item=item, data={"comment": "Suivi"})
        m3 = new_measure(manager, contributor, "Archivée")
        treatment_services.set_archived(actor=manager, measure=m3, archived=True)
        with pytest.raises(services.ComplianceError, match="archivée"):
            services.assess_requirement(actor=manager, item=item, data={"measures": [m1, m3]})
        services.assess_requirement(actor=manager, item=item, data={"measures": []})
        assert not item.measures.exists()

    def test_mesure_d_une_autre_organisation(self, manager, org_b, assessment):
        rssi_b = org_b[1][Role.RSSI]
        foreign = new_measure(rssi_b, rssi_b)
        with pytest.raises(PermissionDenied):
            services.assess_requirement(
                actor=manager, item=item_of(assessment, "21.2.a"), data={"measures": [foreign]}
            )


class TestMesureEnUnClic:
    @pytest.mark.parametrize("status", [S.NON_COMPLIANT, S.PARTIAL])
    def test_creation_et_association(self, manager, assessment, status):
        item = item_of(assessment, "21.2.d")
        services.assess_requirement(actor=manager, item=item, data={"status": status})
        measure = services.create_measure_for(actor=manager, item=item)
        assert measure.organization_id == manager.organization_id
        assert measure.title.startswith("21.2.d — Sécurité de la chaîne")
        assert measure.owner == manager
        assert measure.due_date == timezone.localdate() + datetime.timedelta(days=90)
        assert measure.measure_type == "PROTECTION" and measure.status == "TODO"
        assert "Évaluation NIS2" in measure.description
        assert list(item.measures.all()) == [measure]
        event = AuditEvent.objects.filter(action=AuditAction.REQUIREMENT_ASSESSED).latest(
            "sequence"
        )
        assert (
            event.changes["conformite"] == f"21.2.d : mesure {measure.reference} créée et associée"
        )
        assert AuditEvent.objects.filter(action=AuditAction.MEASURE_CREATED).exists()

    @pytest.mark.parametrize("status", [S.NOT_ASSESSED, S.COMPLIANT])
    def test_seulement_pour_une_non_conformite(self, manager, assessment, status):
        item = item_of(assessment, "21.2.d")
        services.assess_requirement(actor=manager, item=item, data={"status": status})
        with pytest.raises(services.ComplianceError, match="non conforme"):
            services.create_measure_for(actor=manager, item=item)
        assert not SecurityMeasure.objects.exists()

    def test_reserve_aux_editeurs(self, org_a, manager, assessment):
        item = item_of(assessment, "21.2.d")
        services.assess_requirement(actor=manager, item=item, data={"status": S.NON_COMPLIANT})
        with pytest.raises(PermissionDenied):
            services.create_measure_for(actor=org_a[1][Role.CONTRIBUTOR], item=item)

    def test_intitule_tronque(self, manager, iso):
        evaluation = services.create_assessment(actor=manager, data={"framework": iso, "name": "I"})
        requirement = Requirement.objects.get(framework=iso, ref="A.5.1")
        Requirement.objects.filter(pk=requirement.pk).update(title="x" * 300)
        item = item_of(evaluation, "A.5.1")
        services.assess_requirement(actor=manager, item=item, data={"status": S.NON_COMPLIANT})
        assert len(services.create_measure_for(actor=manager, item=item).title) == 200


class TestLectures:
    def test_taux_par_theme(self, manager, iso):
        evaluation = services.create_assessment(actor=manager, data={"framework": iso, "name": "I"})
        for ref, status in [("A.5.1", S.COMPLIANT), ("A.5.2", S.PARTIAL), ("A.6.1", S.COMPLIANT)]:
            services.assess_requirement(
                actor=manager, item=item_of(evaluation, ref), data={"status": status}
            )
        summary, themes = selectors.assessment_overview(evaluation)
        assert summary.rate == Fraction(5, 2) / 123
        annex = themes[7:]
        assert [t.theme.ref for t in annex] == ["A.5", "A.6", "A.7", "A.8"]
        assert annex[0].summary.rate == Fraction(3, 2) / 37
        assert annex[1].rate_text == "12,5 %"  # 1 / 8
        assert [len(t.items) for t in annex] == [37, 8, 14, 34]
        assert selectors.summaries([evaluation])[evaluation.pk].rate == summary.rate

    def test_exigences_d_une_mesure(self, manager, org_a, assessment):
        measure = new_measure(manager, org_a[1][Role.CONTRIBUTOR])
        services.assess_requirement(
            actor=manager, item=item_of(assessment, "21.2.a"), data={"measures": [measure]}
        )
        assert [i.requirement.ref for i in selectors.requirements_for_measure(measure)] == [
            "21.2.a"
        ]
        services.set_archived(actor=manager, assessment=assessment, archived=True)
        assert not selectors.requirements_for_measure(measure).exists()

    def test_liste_par_organisation(self, org_b, assessment):
        assert list(selectors.assessments_of(assessment.organization)) == [assessment]
        assert not selectors.assessments_of(org_b[0]).exists()
        assert selectors.get_assessment(org_b[0], assessment.id) is None


# =========================================================================== #
# Pages                                                                       #
# =========================================================================== #


class TestPages:
    def test_consultation_par_tous_les_membres(self, client, org_a, assessment):
        login(client, org_a, Role.READER)
        for name in ("list", "frameworks"):
            assert client.get(url(org_a[0], name)).status_code == 200
        html = client.get(url(org_a[0], "detail", assessment)).content.decode()
        assert "Évaluation NIS2" in html and "21.2.j" in html
        assert "Évaluer" not in html and "Créer une mesure" not in html
        assert url(org_a[0], "create") not in client.get(url(org_a[0], "list")).content.decode()

    @pytest.mark.parametrize("role", [Role.CONTRIBUTOR, Role.READER])
    def test_ecriture_interdite(self, client, org_a, assessment, role):
        login(client, org_a, role)
        item = item_of(assessment, "21.2.a")
        assert client.get(url(org_a[0], "create")).status_code == 403
        assert client.get(url(org_a[0], "update", assessment)).status_code == 403
        assert client.get(url(org_a[0], "item", assessment, item)).status_code == 403
        assert client.post(url(org_a[0], "create_measure", assessment, item)).status_code == 403
        assert client.post(url(org_a[0], "archive", assessment)).status_code == 403

    def test_autre_organisation_404(self, client, org_a, org_b, assessment):
        login(client, org_b, Role.RSSI)
        assert client.get(url(org_b[0], "detail", assessment)).status_code == 404
        item = item_of(assessment, "21.2.a")
        assert client.get(url(org_b[0], "item", assessment, item)).status_code == 404

    def test_ligne_d_une_autre_evaluation_404(self, client, org_a, manager, nis2, assessment):
        other = services.create_assessment(actor=manager, data={"framework": nis2, "name": "B"})
        login(client, org_a, Role.RISK_MANAGER)
        foreign_item = item_of(other, "21.2.a")
        response = client.get(url(org_a[0], "item", assessment, foreign_item))
        assert response.status_code == 404

    def test_parcours_creation_et_evaluation(self, client, org_a, nis2):
        login(client, org_a, Role.RISK_MANAGER)
        response = client.post(
            url(org_a[0], "create"), {"framework": nis2.id, "name": "NIS2 2026", "scope": ""}
        )
        evaluation = Assessment.objects.get(name="NIS2 2026")
        assert response.url == url(org_a[0], "detail", evaluation)
        item = item_of(evaluation, "21.2.e")
        response = client.post(
            url(org_a[0], "item", evaluation, item), {"status": "NON_COMPLIANT", "comment": ""}
        )
        assert response.url == url(org_a[0], "detail", evaluation) + "#21.2.e"
        html = client.get(url(org_a[0], "detail", evaluation)).content.decode()
        assert "Non conforme" in html and "Créer une mesure" in html
        assert "0 %" in html

    def test_erreur_non_applicable_affichee(self, client, org_a, assessment):
        login(client, org_a, Role.RISK_MANAGER)
        item = item_of(assessment, "21.2.a")
        response = client.post(
            url(org_a[0], "item", assessment, item),
            {"status": "NOT_APPLICABLE", "comment": "Constat", "justification": ""},
        )
        assert response.status_code == 200
        assert "Justifiez" in response.content.decode()

    def test_doublon_de_nom_affiche(self, client, org_a, nis2, assessment):
        login(client, org_a, Role.RISK_MANAGER)
        response = client.post(
            url(org_a[0], "create"), {"framework": nis2.id, "name": "Évaluation NIS2"}
        )
        assert response.status_code == 200 and "déjà ce nom" in response.content.decode()

    def test_mesure_en_un_clic(self, client, org_a, manager, assessment):
        item = item_of(assessment, "21.2.f")
        services.assess_requirement(actor=manager, item=item, data={"status": S.NON_COMPLIANT})
        login(client, org_a, Role.RISK_MANAGER)
        target = url(org_a[0], "create_measure", assessment, item)
        assert client.get(target).status_code == 405  # POST uniquement
        response = client.post(target)
        measure = SecurityMeasure.objects.get()
        assert response.url == reverse(
            "treatment:update", kwargs={"org_id": org_a[0].id, "measure_id": measure.id}
        )
        detail = reverse(
            "treatment:detail", kwargs={"org_id": org_a[0].id, "measure_id": measure.id}
        )
        html = client.get(detail).content.decode()
        assert "21.2.f" in html and "Évaluation NIS2" in html

    def test_bouton_mesure_seulement_pour_une_non_conformite(
        self, client, org_a, manager, assessment
    ):
        """Éditeur : bouton seulement sur une exigence (partiellement) non conforme."""
        services.assess_requirement(
            actor=manager, item=item_of(assessment, "21.2.a"), data={"status": S.COMPLIANT}
        )
        login(client, org_a, Role.RISK_MANAGER)
        html = client.get(url(org_a[0], "detail", assessment)).content.decode()
        assert "Évaluer" in html and "Créer une mesure" not in html
        services.assess_requirement(
            actor=manager, item=item_of(assessment, "21.2.b"), data={"status": S.PARTIAL}
        )
        html = client.get(url(org_a[0], "detail", assessment)).content.decode()
        assert html.count("Créer une mesure<span") == 1
        assert url(org_a[0], "create_measure", assessment, item_of(assessment, "21.2.b")) in html

    def test_mesure_refusee_affiche_un_message(self, client, org_a, assessment):
        login(client, org_a, Role.RISK_MANAGER)
        item = item_of(assessment, "21.2.f")  # non évaluée
        response = client.post(url(org_a[0], "create_measure", assessment, item), follow=True)
        assert "non conforme" in response.content.decode()
        assert not SecurityMeasure.objects.exists()

    def test_filtres(self, client, org_a, manager, iso):
        evaluation = services.create_assessment(actor=manager, data={"framework": iso, "name": "I"})
        services.assess_requirement(
            actor=manager, item=item_of(evaluation, "A.8.2"), data={"status": S.COMPLIANT}
        )
        login(client, org_a, Role.READER)
        target = url(org_a[0], "detail", evaluation)
        html = client.get(target, {"status": "COMPLIANT"}).content.decode()
        assert "1 exigence affichée" in html and 'id="A.8.2"' in html
        html = client.get(target, {"theme": "A.6"}).content.decode()
        assert "8 exigences affichées" in html and 'id="A.6.1"' in html
        assert 'id="A.5.1"' not in html
        html = client.get(target, {"theme": "A.6", "status": "COMPLIANT"}).content.decode()
        assert "Aucune exigence ne correspond" in html
        # Les taux décrivent toute l'évaluation, quels que soient les filtres.
        assert "1,1 %" in html  # 1 / 93

    def test_archivage_par_post(self, client, org_a, assessment):
        login(client, org_a, Role.RISK_MANAGER)
        assert client.get(url(org_a[0], "archive", assessment)).status_code == 405
        client.post(url(org_a[0], "archive", assessment))
        assessment.refresh_from_db()
        assert assessment.is_archived
        assert client.get(url(org_a[0], "update", assessment)).status_code == 302
        item = item_of(assessment, "21.2.a")
        assert client.get(url(org_a[0], "item", assessment, item)).status_code == 302
        detail = url(org_a[0], "detail", assessment)
        assert detail not in client.get(url(org_a[0], "list")).content.decode()
        assert detail in client.get(url(org_a[0], "list"), {"archivees": "1"}).content.decode()
        client.post(url(org_a[0], "restore", assessment))
        assessment.refresh_from_db()
        assert not assessment.is_archived

    def test_modification_par_la_page(self, client, org_a, assessment):
        login(client, org_a, Role.RISK_MANAGER)
        html = client.get(url(org_a[0], "update", assessment)).content.decode()
        assert 'name="framework"' not in html  # le référentiel ne change plus
        client.post(url(org_a[0], "update", assessment), {"name": "Renommée", "scope": "x"})
        assessment.refresh_from_db()
        assert assessment.name == "Renommée"

    def test_navigation(self, client, org_a):
        login(client, org_a, Role.READER)
        html = client.get(reverse("organizations:home", kwargs={"org_id": org_a[0].id})).content
        assert url(org_a[0], "list") in html.decode()
        assert "bientôt" not in html.decode()

    def test_aucun_script_en_ligne(self, client, org_a, assessment):
        login(client, org_a, Role.RISK_MANAGER)
        item = item_of(assessment, "21.2.a")
        pages = [url(org_a[0], "list"), url(org_a[0], "frameworks"), url(org_a[0], "create"),
                 url(org_a[0], "detail", assessment), url(org_a[0], "update", assessment),
                 url(org_a[0], "item", assessment, item)]  # fmt: skip
        for page in pages:
            html = client.get(page).content.decode()
            assert all("src=" in tag for tag in re.findall(r"<script\b[^>]*>", html))
            assert "{#" not in html and " style=" not in html

    def test_requetes_en_nombre_fixe(
        self, client, org_a, manager, iso, django_assert_max_num_queries
    ):
        evaluation = services.create_assessment(actor=manager, data={"framework": iso, "name": "I"})
        measure = new_measure(manager, org_a[1][Role.CONTRIBUTOR])
        for ref in ("A.5.1", "A.6.1", "A.8.1"):
            services.assess_requirement(
                actor=manager, item=item_of(evaluation, ref),
                data={"status": S.PARTIAL, "measures": [measure]},
            )  # fmt: skip
        login(client, org_a, Role.RISK_MANAGER)
        with django_assert_max_num_queries(15):
            client.get(url(org_a[0], "detail", evaluation))
        with django_assert_max_num_queries(12):
            client.get(url(org_a[0], "list"))


def test_journal_d_audit_lisible(client, org_a, manager, assessment):
    services.assess_requirement(
        actor=manager, item=item_of(assessment, "21.2.a"), data={"status": S.COMPLIANT}
    )
    login(client, org_a, Role.RSSI)
    html = client.get(reverse("audit_log:organization", kwargs={"org_id": org_a[0].id})).content
    html = html.decode()
    assert "Exigence évaluée" in html
    assert "21.2.a : Non évaluée → Conforme" in html
