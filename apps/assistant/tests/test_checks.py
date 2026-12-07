"""
Règles de l'assistant (EF-101) testées comme des fonctions pures : aucune base de
données. Pour chaque règle : un cas en défaut, un cas conforme, et le cas limite.
"""

import uuid
from types import SimpleNamespace

import pytest

from apps.assistant import checks as engine
from apps.assistant import rules_ebios as checks
from apps.assistant.findings import Level
from apps.ebios.models import ApplicationStatus, RiskSourceCategory, SecurityCriterion


class Related(list):
    """Imite un gestionnaire de relation déjà préchargé : .all() renvoie la liste."""

    def all(self):
        return self


class Item(SimpleNamespace):
    """Élément factice : attributs libres et nom affiché, comme un objet du modèle."""

    def __str__(self):
        return self.label


def obj(label="élément", **fields):
    fields.setdefault("id", uuid.uuid4())
    return Item(label=label, **fields)


def event(gravity=4, impacts="Retard de prise en charge", categories=("HUMAN",), criterion="A"):
    return obj(
        "Disponibilité — Dossier patient",
        gravity=gravity,
        impacts=impacts,
        impact_categories=list(categories),
        criterion=criterion,
        get_criterion_display=lambda: "Disponibilité",
    )


def pair(retained=True, justification="x" * 60, scores=(4, 3, 4), category="ORGANIZED_CRIME"):
    motivation, resources, activity = scores
    return obj(
        "Groupe cybercriminel → Rançon",
        retained=retained,
        justification=justification,
        motivation=motivation,
        resources=resources,
        activity=activity,
        source_category=category,
    )


def codes(findings):
    return [finding.code for finding in findings]


# --- Atelier 1 ------------------------------------------------------------------ #


class TestImpacts:
    @pytest.mark.parametrize("gravity", [3, 4])
    def test_gravite_forte_sans_impacts(self, gravity):
        found = checks.feared_events_without_impacts({"feared_events": [event(gravity, "  ")]})
        assert codes(found) == ["EB1-IMPACTS"] and found[0].level == Level.FIX
        assert found[0].kind == "evenements-redoutes" and found[0].item_id

    def test_gravite_2_sans_impacts_toleree(self):
        assert not checks.feared_events_without_impacts({"feared_events": [event(2, "")]})

    def test_impacts_decrits(self):
        assert not checks.feared_events_without_impacts({"feared_events": [event(4)]})


def test_categories_d_impacts_manquantes():
    content = {"feared_events": [event(categories=()), event()]}
    assert codes(checks.feared_events_without_categories(content)) == ["EB1-CATEGORIES"]


def test_bien_support_orphelin():
    orphan = obj("Serveur oublié", business_values=Related())
    linked = obj("Serveur DPI", business_values=Related([object()]))
    found = checks.orphan_supporting_assets({"supporting_assets": [orphan, linked]})
    assert codes(found) == ["EB1-ASSET-ORPHAN"] and found[0].item_id == orphan.id


class TestUnSeulCritere:
    def value(self, *criteria):
        return obj("Dossier patient", feared_events=Related(event(criterion=c) for c in criteria))

    def test_un_seul_critere(self):
        found = checks.single_criterion_values({"business_values": [self.value("A", "A")]})
        assert codes(found) == ["EB1-ONE-CRITERION"] and found[0].level == Level.TIP

    def test_plusieurs_criteres(self):
        assert not checks.single_criterion_values({"business_values": [self.value("A", "C")]})

    def test_sans_evenement_redoute_rien(self):
        """L'absence d'événement est déjà signalée par l'avancement de l'atelier."""
        assert not checks.single_criterion_values({"business_values": [self.value()]})


def test_mission_sans_valeur_metier():
    used, unused = obj("Soigner", id=1), obj("Former", id=2)
    content = {"missions": [used, unused], "business_values": [SimpleNamespace(mission_id=1)]}
    found = checks.unused_missions(content)
    assert codes(found) == ["EB1-MISSION-UNUSED"] and found[0].item_id == 2


class TestSocle:
    def item(self, status, gaps="", assessment_id=None):
        return obj(
            name="ISO/IEC 27001", application_status=status, gaps=gaps, assessment_id=assessment_id
        )

    @pytest.mark.parametrize("status", [ApplicationStatus.PARTIAL, ApplicationStatus.NOT_APPLIED])
    def test_ecarts_non_decrits(self, status):
        assert codes(checks.baseline_gaps_undescribed({"baseline": [self.item(status)]})) == [
            "EB1-BASELINE-GAPS"
        ]

    def test_ecarts_decrits_ou_evaluation_reliee_ou_applique(self):
        content = {
            "baseline": [
                self.item(ApplicationStatus.PARTIAL, gaps="Accès à revoir"),
                self.item(ApplicationStatus.PARTIAL, assessment_id=uuid.uuid4()),
                self.item(ApplicationStatus.APPLIED),
            ]
        }
        assert not checks.baseline_gaps_undescribed(content)


# --- Atelier 2 ------------------------------------------------------------------ #


class TestJustification:
    def test_trop_breve(self):
        content = {"pairs": [pair(justification="Ciblé")]}
        assert codes(checks.short_retained_justifications(content)) == ["EB2-JUSTIFICATION"]

    def test_limite_exacte_acceptee(self):
        content = {"pairs": [pair(justification="x" * checks.SHORT_JUSTIFICATION)]}
        assert not checks.short_retained_justifications(content)

    def test_couple_ecarte_non_concerne(self):
        assert not checks.short_retained_justifications(
            {"pairs": [pair(retained=False, justification="")]}
        )


class TestEcarte:
    def test_pertinent_ecarte_sans_raison(self):
        found = checks.dismissed_relevant_pairs(
            {"pairs": [pair(retained=False, justification="", scores=(3, 3, 3))]}
        )
        assert codes(found) == ["EB2-DISMISSED"] and "9/12" in found[0].message

    def test_sous_le_seuil(self):
        content = {"pairs": [pair(retained=False, justification="", scores=(3, 3, 2))]}
        assert not checks.dismissed_relevant_pairs(content)

    def test_ecarte_avec_raison(self):
        content = {
            "pairs": [pair(retained=False, justification="Hors périmètre", scores=(4, 4, 4))]
        }
        assert not checks.dismissed_relevant_pairs(content)


def test_couple_retenu_peu_pertinent():
    content = {"pairs": [pair(scores=(1, 1, 2)), pair(scores=(2, 2, 1))]}
    assert codes(checks.weak_retained_pairs(content)) == ["EB2-WEAK"]  # 4/12 ; 5/12 non


class TestMenaceInterne:
    def test_absente(self):
        assert codes(checks.no_insider_threat({"pairs": [pair()]})) == ["EB2-INSIDER"]

    def test_envisagee_meme_ecartee(self):
        content = {"pairs": [pair(), pair(retained=False, category=RiskSourceCategory.INSIDER)]}
        assert not checks.no_insider_threat(content)

    def test_vengeur_compte_comme_interne(self):
        """Régression : « Employé mécontent » classé Vengeur déclenchait un faux constat."""
        content = {"pairs": [pair(category=RiskSourceCategory.AVENGER)]}
        assert not checks.no_insider_threat(content)

    def test_sans_couple_rien(self):
        assert not checks.no_insider_threat({"pairs": []})


class TestToutRetenu:
    def test_a_partir_de_quatre(self):
        found = checks.everything_retained({"pairs": [pair()] * checks.MANY_PAIRS})
        assert codes(found) == ["EB2-ALL-RETAINED"]

    def test_trois_couples_tolere(self):
        assert not checks.everything_retained({"pairs": [pair()] * (checks.MANY_PAIRS - 1)})

    def test_un_couple_ecarte(self):
        pairs = [pair()] * checks.MANY_PAIRS + [pair(retained=False)]
        assert not checks.everything_retained({"pairs": pairs})


# --- Assemblage ----------------------------------------------------------------- #


def test_tri_du_plus_grave_au_moins_grave():
    content = {
        "missions": [],
        "business_values": [
            obj(
                "V",
                mission_id=None,
                feared_events=Related([event(criterion=SecurityCriterion.AVAILABILITY)]),
            )
        ],
        "supporting_assets": [obj("S", business_values=Related())],
        "feared_events": [event(4, "")],
        "baseline": [],
    }
    levels = [finding.level for finding in engine.workshop_findings(1, content)]
    assert levels == sorted(levels) and levels[0] == Level.FIX and Level.TIP in levels


def test_atelier_sans_regle():
    assert engine.workshop_findings(9, {}) == []


def test_chaque_regle_a_un_code_unique():
    """Deux règles ne partagent pas de code (il identifie le constat dans les tests et la doc)."""
    content = {
        "missions": [obj("M")],
        "business_values": [obj("V", mission_id=None, feared_events=Related([event()]))],
        "supporting_assets": [obj("S", business_values=Related())],
        "feared_events": [event(4, "", ())],
        "baseline": [obj(name="R", application_status="PARTIAL", gaps="", assessment_id=None)],
        "pairs": [pair(justification="court", scores=(1, 1, 1))] * 4
        + [pair(retained=False, justification="", scores=(4, 4, 4))],
    }
    found = engine.workshop_findings(1, content) + engine.workshop_findings(2, content)
    assert (
        len(set(codes(found))) == len(checks.RULES[1]) + len(checks.RULES[2]) - 1
    )  # ALL-RETAINED absent


def test_codes_uniques_dans_toutes_les_regles():
    """Chaque code de constat (EB1-..., MEH-..., TR-..., SOA-...) n'est écrit qu'une fois."""
    import re
    from pathlib import Path

    folder = Path(engine.__file__).parent
    found = []
    for name in ("rules_ebios.py", "rules_mehari.py", "rules_treatment.py"):
        source = (folder / name).read_text(encoding="utf-8")
        found += re.findall(r'"((?:EB\d|MEH|TR|SOA)-[A-Z-]+)"', source)
    assert len(found) >= 25
    assert len(found) == len(set(found))
