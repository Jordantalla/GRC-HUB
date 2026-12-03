"""Tests des ateliers 2 et 3 (EF-21, EF-22) : règles métier, copie, pages."""

import re
from decimal import Decimal

import pytest
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.urls import reverse

from apps.audit_log.models import AuditAction, AuditEvent
from apps.audit_log.services import verify_chain
from apps.ebios import services, threat
from apps.ebios.kinds import KINDS
from apps.ebios.models import (
    RiskOriginPair,
    Stakeholder,
    StrategicScenario,
    ThreatThresholds,
)
from apps.ebios.workshop2 import workshop2_content
from apps.ebios.workshop3 import evaluate_completeness, workshop3_content
from apps.organizations.models import Role
from apps.risk_core import services as study_services
from apps.risk_core.services import StudyError

from .conftest import add

pytestmark = pytest.mark.django_db

PAIR = {
    "risk_source": "Hacktiviste",
    "source_category": "ACTIVIST",
    "target_objective": "Dénoncer l'établissement",
    "motivation": 2,
    "resources": 2,
    "activity": 2,
    "retained": False,
    "justification": "",
}
STAKEHOLDER = {
    "name": "Prestataire",
    "category": "PROVIDER",
    "description": "",
    "dependency": 2,
    "penetration": 2,
    "cyber_maturity": 2,
    "trust": 2,
    "measures": "",
    "residual_dependency": None,
    "residual_penetration": None,
    "residual_cyber_maturity": None,
    "residual_trust": None,
}


def update(actor, study, slug, item, **changes):
    kind = KINDS[slug]
    data = {field: getattr(item, field) for field in kind.fields if field not in kind.many_to_many}
    for field in kind.many_to_many:
        data[field] = list(getattr(item, field).all())
    data.update(changes)
    return services.update_item(actor=actor, study=study, kind=kind, item=item, data=data)


def url(study, name, **kwargs):
    return reverse(
        f"ebios:{name}", kwargs={"org_id": study.organization_id, "study_id": study.id, **kwargs}
    )


def login(client, org_fixture, role):
    membership = org_fixture[1][role]
    client.force_login(membership.user)
    return membership


# =========================================================================== #
# Atelier 2                                                                   #
# =========================================================================== #


class TestCouplesSourceObjectif:
    def test_un_couple_retenu_doit_etre_justifie(self, manager, study):
        with pytest.raises(StudyError, match="Justifiez"):
            add(manager, study, "sources-de-risque", **{**PAIR, "retained": True})
        with pytest.raises(StudyError, match="Justifiez"):
            add(
                manager,
                study,
                "sources-de-risque",
                **{**PAIR, "retained": True, "justification": "   "},
            )
        assert not RiskOriginPair.objects.exists()

    def test_justification_nettoyee(self, manager, study):
        pair = add(
            manager,
            study,
            "sources-de-risque",
            **{**PAIR, "retained": True, "justification": "  Menace avérée  "},
        )
        assert pair.justification == "Menace avérée"

    def test_contrainte_en_base(self, manager, study):
        """Défense en profondeur : même en écriture directe, un couple retenu est justifié."""
        pair = add(manager, study, "sources-de-risque", **PAIR)
        with pytest.raises(IntegrityError), transaction.atomic():
            RiskOriginPair.objects.filter(pk=pair.pk).update(retained=True)

    @pytest.mark.parametrize("bad", [0, 5, True, None, "3"])
    def test_cotation_hors_echelle(self, manager, study, bad):
        with pytest.raises(StudyError, match="niveau de 1 à 4"):
            add(manager, study, "sources-de-risque", **{**PAIR, "motivation": bad})

    def test_retenu_doit_etre_un_booleen(self, manager, study):
        with pytest.raises(StudyError):
            add(manager, study, "sources-de-risque", **{**PAIR, "retained": "oui"})

    def test_couple_unique_sans_tenir_compte_de_la_casse(self, manager, study):
        add(manager, study, "sources-de-risque", **PAIR)
        with pytest.raises(StudyError, match="existe déjà"):
            add(
                manager,
                study,
                "sources-de-risque",
                **{
                    **PAIR,
                    "risk_source": "HACKTIVISTE",
                    "target_objective": "dénoncer l'ÉTABLISSEMENT",
                },
            )
        # Même source, autre objectif : autorisé.
        add(manager, study, "sources-de-risque", **{**PAIR, "target_objective": "Autre"})

    def test_couple_utilise_reste_retenu(self, manager, study, strategic):
        with pytest.raises(StudyError, match="doit rester retenu"):
            update(manager, study, "sources-de-risque", strategic["pair"], retained=False)
        strategic["pair"].refresh_from_db()
        assert strategic["pair"].retained is True

    def test_couple_utilise_non_supprimable(self, manager, study, strategic):
        with pytest.raises(StudyError, match="encore utilisé"):
            services.delete_item(
                actor=manager, study=study, kind=KINDS["sources-de-risque"], item=strategic["pair"]
            )
        assert services.dependents_of(strategic["pair"]) == ["Rançongiciel via l'éditeur"]

    def test_completude(self, manager, study, strategic):
        content = workshop2_content(study)
        assert content["complete"] and content["done_count"] == 3
        assert [p.retained for p in content["pairs"]] == [True, False]  # retenus en premier
        assert content["pairs"][0].relevance.score == 11

    def test_completude_vide(self, study):
        assert workshop2_content(study)["done_count"] == 0

    def test_une_seule_categorie_de_source_signalee(self, manager, study):
        add(manager, study, "sources-de-risque", **{**PAIR, "retained": True, "justification": "x"})
        add(manager, study, "sources-de-risque", **{**PAIR, "target_objective": "Autre"})
        checks = workshop2_content(study)["checks"]
        assert [c.ok for c in checks] == [True, False, True]


# =========================================================================== #
# Atelier 3                                                                   #
# =========================================================================== #


class TestPartiesPrenantes:
    def test_niveaux_et_zones(self, study, strategic):
        content = workshop3_content(study)
        by_name = {s.name: s for s in content["stakeholders"]}
        editor, lab = by_name["Éditeur du DPI"], by_name["Laboratoire partenaire"]
        assert editor.assessment.level == 3 and editor.assessment.zone == threat.Zone.DANGER
        assert editor.assessment.residual_zone == threat.Zone.WATCH
        assert lab.assessment.residual_level is None and lab.assessment.zone == threat.Zone.WATCH

    @pytest.mark.parametrize("field", ["residual_dependency", "residual_trust"])
    def test_cotation_residuelle_tout_ou_rien(self, manager, study, field):
        with pytest.raises(StudyError, match="incomplète"):
            add(manager, study, "parties-prenantes", **{**STAKEHOLDER, field: 2})

    def test_cotation_residuelle_hors_echelle(self, manager, study):
        residual = dict.fromkeys(
            ["residual_dependency", "residual_penetration", "residual_cyber_maturity"], 2
        )
        with pytest.raises(StudyError, match="niveau de 1 à 4"):
            add(
                manager,
                study,
                "parties-prenantes",
                **{**STAKEHOLDER, **residual, "residual_trust": 9},
            )

    def test_contrainte_tout_ou_rien_en_base(self, manager, study):
        stakeholder = add(manager, study, "parties-prenantes", **STAKEHOLDER)
        with pytest.raises(IntegrityError), transaction.atomic():
            Stakeholder.objects.filter(pk=stakeholder.pk).update(residual_trust=3)

    def test_suppression_retire_le_lien_avec_les_scenarios(self, manager, study, strategic):
        services.delete_item(
            actor=manager, study=study, kind=KINDS["parties-prenantes"], item=strategic["editor"]
        )
        assert list(strategic["scenario"].stakeholders.all()) == []


class TestScenarios:
    def test_gravite_reprise_de_l_evenement_redoute(self, manager, study, workshop, strategic):
        """RM-3 : changer la gravité de l'événement change celle du scénario."""
        assert strategic["scenario"].gravity == 4
        update(manager, study, "evenements-redoutes", workshop["event"], gravity=2)
        strategic["scenario"].refresh_from_db()
        assert strategic["scenario"].gravity == 2

    def test_couple_ecarte_refuse(self, manager, study, workshop, strategic):
        with pytest.raises(StudyError, match="retenu"):
            add(
                manager,
                study,
                "scenarios-strategiques",
                name="S",
                risk_origin_pair=strategic["rejected"],
                feared_event=workshop["event"],
                attack_path="x",
                stakeholders=[],
            )

    def test_elements_d_une_autre_etude_refuses(self, manager, study, workshop, strategic):
        other = study_services.create_study(actor=manager, name="Autre étude")
        other_sh = add(manager, other, "parties-prenantes", **STAKEHOLDER)
        cases = [
            {"risk_origin_pair": strategic["pair"]},  # couple d'une autre étude
            {"stakeholders": [strategic["editor"]]},  # partie prenante d'une autre étude
        ]
        for case in cases:
            data = {
                "name": "S",
                "risk_origin_pair": None,
                "feared_event": None,
                "attack_path": "x",
                "stakeholders": [],
                **case,
            }
            with pytest.raises(PermissionDenied):
                services.create_item(
                    actor=manager, study=other, kind=KINDS["scenarios-strategiques"], data=data
                )
        assert not StrategicScenario.objects.filter(study=other).exists()
        assert other_sh.study == other

    def test_evenement_redoute_utilise_non_supprimable(self, manager, study, workshop, strategic):
        assert services.dependents_of(workshop["event"]) == ["Rançongiciel via l'éditeur"]
        with pytest.raises(StudyError, match="encore utilisé"):
            services.delete_item(
                actor=manager,
                study=study,
                kind=KINDS["evenements-redoutes"],
                item=workshop["event"],
            )


class TestSeuils:
    def test_valeurs_par_defaut(self, study):
        assert services.get_thresholds(study) == (Decimal("2.5"), Decimal("1"))

    def test_modification_tracee(self, manager, study):
        services.update_thresholds(
            actor=manager, study=study, danger=Decimal("4"), control=Decimal("2")
        )
        assert services.get_thresholds(study) == (Decimal("4"), Decimal("2"))
        event = AuditEvent.objects.order_by("-sequence").first()
        assert event.action == AuditAction.THREAT_THRESHOLDS_UPDATED
        assert event.changes["avant"] == "danger ≥ 2,5 ; contrôle ≥ 1"
        assert event.changes["apres"] == "danger ≥ 4 ; contrôle ≥ 2"
        assert verify_chain().ok

    def test_aucune_trace_sans_changement(self, manager, study):
        before = AuditEvent.objects.count()
        services.update_thresholds(
            actor=manager, study=study, danger=Decimal("2.5"), control=Decimal("1")
        )
        assert AuditEvent.objects.count() == before and not ThreatThresholds.objects.exists()

    def test_seuils_appliques_aux_zones(self, manager, study, strategic):
        services.update_thresholds(
            actor=manager, study=study, danger=Decimal("4"), control=Decimal("3")
        )
        editor = next(
            s for s in workshop3_content(study)["stakeholders"] if s.name == "Éditeur du DPI"
        )
        assert editor.assessment.zone == threat.Zone.CONTROL  # 3 = seuil de contrôle

    @pytest.mark.parametrize(
        ("danger", "control"), [("1", "2"), ("2", "2"), ("20", "1"), ("2", "0")]
    )
    def test_seuils_invalides(self, manager, study, danger, control):
        with pytest.raises(StudyError):
            services.update_thresholds(
                actor=manager, study=study, danger=Decimal(danger), control=Decimal(control)
            )
        assert not ThreatThresholds.objects.exists()

    @pytest.mark.parametrize("role", [Role.CONTRIBUTOR, Role.READER])
    def test_roles_sans_droit(self, org_a, study, role):
        with pytest.raises(PermissionDenied):
            services.update_thresholds(
                actor=org_a[1][role], study=study, danger=Decimal("3"), control=Decimal("1")
            )

    def test_etude_figee(self, manager, rssi, study):
        study_services.start_study(actor=manager, study=study)
        study_services.validate_study(actor=rssi, study=study)
        with pytest.raises(StudyError, match="figée"):
            services.update_thresholds(
                actor=manager, study=study, danger=Decimal("3"), control=Decimal("1")
            )


class TestCompletudeAtelier3:
    def test_atelier_vide(self):
        checks = evaluate_completeness(
            stakeholders=0, scenarios=0, retained_pairs_covered=[], danger_residual_unhandled=0
        )
        assert not any(check.ok for check in checks)

    def test_couple_retenu_sans_scenario_signale(self):
        checks = evaluate_completeness(
            stakeholders=1,
            scenarios=1,
            retained_pairs_covered=[True, False],
            danger_residual_unhandled=0,
        )
        assert [c.ok for c in checks] == [True, True, False, True]

    def test_partie_prenante_restee_en_danger_signalee(self):
        checks = evaluate_completeness(
            stakeholders=2, scenarios=1, retained_pairs_covered=[True], danger_residual_unhandled=1
        )
        assert [c.ok for c in checks] == [True, True, True, False]

    def test_contenu_reel(self, study, strategic):
        assert workshop3_content(study)["complete"] is True

    def test_partie_prenante_en_danger_sans_cotation_residuelle(self, manager, study, strategic):
        residual = dict.fromkeys(
            ["residual_dependency", "residual_penetration", "residual_cyber_maturity"], None
        )
        update(
            manager,
            study,
            "parties-prenantes",
            strategic["editor"],
            **residual,
            residual_trust=None,
        )
        checks = workshop3_content(study)["checks"]
        assert [c.ok for c in checks] == [True, True, True, False]


class TestNouvelleVersion:
    def test_copie_des_ateliers_2_et_3(self, manager, rssi, study, workshop, strategic):
        services.update_thresholds(
            actor=manager, study=study, danger=Decimal("3.5"), control=Decimal("1.5")
        )
        study_services.start_study(actor=manager, study=study)
        study_services.validate_study(actor=rssi, study=study)
        v2 = study_services.create_new_version(actor=manager, study=study)

        scenario = StrategicScenario.objects.get(study=v2)
        assert scenario.pk != strategic["scenario"].pk
        # Liens reconstruits vers les COPIES de la version 2
        assert scenario.risk_origin_pair.study == v2 and scenario.risk_origin_pair.retained
        assert scenario.feared_event.study == v2 and scenario.gravity == 4
        assert [s.study for s in scenario.stakeholders.all()] == [v2]
        assert RiskOriginPair.objects.filter(study=v2).count() == 2
        editor = Stakeholder.objects.get(study=v2, name="Éditeur du DPI")
        assert editor.residual_criteria() == (4, 2, 3, 3) and editor.measures == "Accès via bastion"
        assert services.get_thresholds(v2) == (Decimal("3.50"), Decimal("1.50"))
        # La version 1 est inchangée
        assert StrategicScenario.objects.filter(study=study).count() == 1


# =========================================================================== #
# Pages                                                                       #
# =========================================================================== #


class TestPages:
    @pytest.mark.parametrize("role", Role.values)
    @pytest.mark.parametrize("page", ["workshop2", "workshop3"])
    def test_consultation_par_tous_les_membres(self, client, org_a, study, strategic, role, page):
        login(client, org_a, role)
        assert client.get(url(study, page)).status_code == 200

    @pytest.mark.parametrize("page", ["workshop2", "workshop3", "thresholds"])
    def test_autre_organisation_404(self, client, org_b, study, page):
        login(client, org_b, Role.RSSI)
        assert client.get(url(study, page)).status_code == 404
        assert (
            client.post(url(study, "thresholds"), {"danger": "9", "control": "1"}).status_code
            == 404
        )

    @pytest.mark.parametrize("role", [Role.CONTRIBUTOR, Role.READER])
    def test_seuils_interdits_sans_droit(self, client, org_a, study, role):
        login(client, org_a, role)
        assert client.get(url(study, "thresholds")).status_code == 403
        assert (
            client.post(url(study, "thresholds"), {"danger": "9", "control": "1"}).status_code
            == 403
        )
        assert "Modifier les seuils" not in client.get(url(study, "workshop3")).content.decode()

    def test_saisie_des_seuils_a_la_francaise(self, client, org_a, study):
        login(client, org_a, Role.RISK_MANAGER)
        response = client.post(url(study, "thresholds"), {"danger": "3,5", "control": "1,25"})
        assert response.status_code == 302 and response["Location"].endswith("#cartographie")
        assert services.get_thresholds(study) == (Decimal("3.50"), Decimal("1.25"))

    def test_seuils_inverses_refuses_par_le_formulaire(self, client, org_a, study):
        login(client, org_a, Role.RISK_MANAGER)
        response = client.post(url(study, "thresholds"), {"danger": "1", "control": "2"})
        assert response.status_code == 200
        html = response.content.decode()
        # Erreur rattachée au CHAMP (contrôle du formulaire), avant même l'appel au service
        assert 'id="id_control_error"' in html and "inférieur au seuil de danger" in html
        assert not ThreatThresholds.objects.exists()

    def test_justification_demandee_par_le_formulaire(self, client, org_a, study):
        login(client, org_a, Role.RISK_MANAGER)
        data = {**PAIR, "retained": "on"}
        response = client.post(url(study, "item_create", kind="sources-de-risque"), data)
        html = response.content.decode()
        assert response.status_code == 200 and 'id="id_justification_error"' in html
        assert not RiskOriginPair.objects.exists()

    def test_ajout_d_un_couple_puis_retour_a_l_atelier_2(self, client, org_a, study):
        login(client, org_a, Role.RISK_MANAGER)
        response = client.post(url(study, "item_create", kind="sources-de-risque"), PAIR)
        assert response.status_code == 302
        assert response["Location"] == url(study, "workshop2") + "#sources-de-risque"

    def test_formulaire_scenario_ne_propose_que_les_couples_retenus(
        self, client, org_a, study, strategic
    ):
        login(client, org_a, Role.RISK_MANAGER)
        html = client.get(url(study, "item_create", kind="scenarios-strategiques")).content.decode()
        assert "Groupe cybercriminel" in html and "Amateur isolé" not in html
        assert "(G4)" in html  # gravité affichée à côté de chaque événement redouté

    def test_couple_ecarte_force_dans_la_requete_refuse(
        self, client, org_a, study, workshop, strategic
    ):
        login(client, org_a, Role.RISK_MANAGER)
        response = client.post(
            url(study, "item_create", kind="scenarios-strategiques"),
            {
                "name": "Forcé",
                "risk_origin_pair": strategic["rejected"].id,
                "feared_event": workshop["event"].id,
                "attack_path": "x",
            },
        )
        assert response.status_code == 200
        assert not StrategicScenario.objects.filter(name="Forcé").exists()

    def test_formulaire_partie_prenante_en_sections(self, client, org_a, study):
        login(client, org_a, Role.RISK_MANAGER)
        html = client.get(url(study, "item_create", kind="parties-prenantes")).content.decode()
        assert html.count('<fieldset class="fieldset form-section">') == 3
        assert "— Non évalué —" in html

    def test_cotation_residuelle_incomplete_signalee_par_champ(self, client, org_a, study):
        login(client, org_a, Role.RISK_MANAGER)
        data = {k: ("" if v is None else v) for k, v in STAKEHOLDER.items()}
        data["residual_trust"] = 3
        response = client.post(url(study, "item_create", kind="parties-prenantes"), data)
        html = response.content.decode()
        assert 'id="id_residual_dependency_error"' in html
        assert 'id="id_residual_trust_error"' not in html
        assert not Stakeholder.objects.exists()

    def test_cartographie_accessible(self, client, org_a, study, strategic):
        login(client, org_a, Role.READER)
        html = client.get(url(study, "workshop3")).content.decode()
        assert re.search(
            r'<svg class="radar"[^>]*role="img"[^>]*aria-labelledby="radar-title radar-desc"', html
        )
        assert "2 parties prenantes placées" in html
        # La zone est écrite en toutes lettres (pas seulement une couleur)
        assert '<span class="badge zone-DANGER">Danger</span>' in html
        assert "3,00" in html and "0,89" in html  # 12/4 et 8/9
        assert "style=" not in html  # CSP : aucun style en ligne
        # Coordonnées SVG au format numérique standard, jamais « 80,5 » (localisation française)
        svg = html[html.index("<svg") : html.index("</svg>")]
        assert not re.search(r'(?:r|x|y|x1|y1|x2|y2|cx|cy)="[^"]*,', svg)

    def test_scenarios_avec_gravite(self, client, org_a, study, strategic):
        login(client, org_a, Role.READER)
        html = client.get(url(study, "workshop3")).content.decode()
        assert "Rançongiciel via l&#x27;éditeur" in html
        assert '<span class="gravity gravity-4">G4</span> Critique' in html

    def test_sans_couple_retenu_pas_de_bouton_d_ajout_de_scenario(self, client, org_a, study):
        login(client, org_a, Role.RISK_MANAGER)
        html = client.get(url(study, "workshop3")).content.decode()
        assert "Retenez d'abord au moins un couple" in html
        assert url(study, "item_create", kind="scenarios-strategiques") not in html

    def test_navigation_entre_ateliers(self, client, org_a, study):
        login(client, org_a, Role.READER)
        html = client.get(url(study, "workshop2")).content.decode()
        assert f'href="{url(study, "workshop2")}" aria-current="page"' in html
        assert url(study, "workshop1") in html and url(study, "workshop3") in html

    def test_liens_depuis_la_fiche_de_l_etude(self, client, org_a, study):
        login(client, org_a, Role.READER)
        detail = reverse(
            "risk_core:detail", kwargs={"org_id": study.organization_id, "study_id": study.id}
        )
        html = client.get(detail).content.decode()
        assert url(study, "workshop2") in html and url(study, "workshop3") in html

    def test_requetes_en_nombre_fixe(
        self, client, org_a, study, strategic, django_assert_max_num_queries
    ):
        login(client, org_a, Role.READER)
        for page in ("workshop2", "workshop3"):
            client.get(url(study, page))
            with django_assert_max_num_queries(20):
                client.get(url(study, page))


@pytest.mark.parametrize("page", ["workshop1", "workshop2", "workshop3", "thresholds"])
def test_aucun_commentaire_de_gabarit_affiche(client, org_a, study, strategic, page):
    """Un commentaire {# ... #} réparti sur plusieurs lignes s'afficherait tel quel."""
    login(client, org_a, Role.RISK_MANAGER)
    html = client.get(url(study, page)).content.decode()
    assert "{#" not in html and "#}" not in html
