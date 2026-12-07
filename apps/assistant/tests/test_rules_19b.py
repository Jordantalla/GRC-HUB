"""
Règles de l'étape 19b (EF-101 CA3 à CA5), testées comme des fonctions pures : ateliers
3 à 5 d'EBIOS RM, MEHARI, plan de traitement et déclaration d'applicabilité.
Pour chaque règle : un cas en défaut, un cas conforme, et le cas limite.
"""

import uuid
from datetime import date, timedelta
from fractions import Fraction
from types import SimpleNamespace

from apps.assistant import rules_ebios, rules_mehari, rules_treatment
from apps.assistant.findings import SHORT_TEXT, Level
from apps.ebios.threat import Zone
from apps.risk_core.models import TreatmentStrategy
from apps.treatment.models import MeasureStatus

TODAY = date(2026, 12, 7)


class Related(list):
    def all(self):
        return self


class Item(SimpleNamespace):
    def __str__(self):
        return self.label


def obj(label="élément", **fields):
    fields.setdefault("id", uuid.uuid4())
    return Item(label=label, **fields)


def codes(findings):
    return [finding.code for finding in findings]


# --- Atelier 3 ----------------------------------------------------------------- #


def stakeholder(zone=Zone.DANGER, measures="Bastion", residual=True, level=3, after=Fraction(1)):
    return obj(
        "Éditeur",
        measures=measures,
        has_residual=residual,
        assessment=SimpleNamespace(
            zone=zone, level=Fraction(level), residual_level=after if residual else None
        ),
    )


class TestPartiesPrenantes:
    def test_danger_sans_mesure(self):
        found = rules_ebios.danger_stakeholders_untreated(
            {"stakeholders": [stakeholder(measures="  ")]}
        )
        assert codes(found) == ["EB3-DANGER"] and found[0].kind == "parties-prenantes"

    def test_danger_sans_cotation_residuelle(self):
        content = {"stakeholders": [stakeholder(residual=False)]}
        assert codes(rules_ebios.danger_stakeholders_untreated(content)) == ["EB3-DANGER"]

    def test_danger_traite(self):
        assert not rules_ebios.danger_stakeholders_untreated({"stakeholders": [stakeholder()]})

    def test_hors_zone_de_danger_rien(self):
        content = {"stakeholders": [stakeholder(zone=Zone.CONTROL, measures="")]}
        assert not rules_ebios.danger_stakeholders_untreated(content)

    def test_residuel_plus_defavorable(self):
        content = {"stakeholders": [stakeholder(level=2, after=Fraction(3))]}
        found = rules_ebios.worse_residual_stakeholders(content)
        assert codes(found) == ["EB3-RESIDUAL-WORSE"] and found[0].level == Level.FIX

    def test_residuel_egal_accepte(self):
        content = {"stakeholders": [stakeholder(level=2, after=Fraction(2))]}
        assert not rules_ebios.worse_residual_stakeholders(content)

    def test_sans_residuel_rien(self):
        content = {"stakeholders": [stakeholder(residual=False)]}
        assert not rules_ebios.worse_residual_stakeholders(content)


class TestCheminDAttaque:
    def test_trop_court(self):
        content = {"scenarios": [obj("S", attack_path="x" * (SHORT_TEXT - 1))]}
        assert codes(rules_ebios.short_attack_paths(content)) == ["EB3-ATTACK-PATH"]

    def test_limite_acceptee(self):
        content = {"scenarios": [obj("S", attack_path="x" * SHORT_TEXT)]}
        assert not rules_ebios.short_attack_paths(content)


# --- Atelier 4 ----------------------------------------------------------------- #


def op(likelihood=2, justification="x" * 60, assets=()):
    return obj(
        "Hameçonnage",
        likelihood=likelihood,
        likelihood_justification=justification,
        supporting_assets=Related(assets),
    )


def strategic(*operational):
    return obj("Rançongiciel", operational=list(operational))


class TestScenariosOperationnels:
    def test_strategique_sans_operationnel(self):
        content = {"strategic_scenarios": [strategic(), strategic(op())]}
        found = rules_ebios.strategic_without_operational(content)
        assert codes(found) == ["EB4-NO-OPERATIONAL"] and found[0].item_id is None

    def test_vraisemblance_forte_mal_justifiee(self):
        content = {"strategic_scenarios": [strategic(op(3, "Fréquent"))]}
        assert codes(rules_ebios.high_likelihood_short_justification(content)) == ["EB4-LIKELIHOOD"]

    def test_vraisemblance_moyenne_justification_breve_acceptee(self):
        content = {"strategic_scenarios": [strategic(op(2, "Fréquent"))]}
        assert not rules_ebios.high_likelihood_short_justification(content)

    def test_vraisemblance_forte_bien_justifiee(self):
        content = {"strategic_scenarios": [strategic(op(4, "x" * SHORT_TEXT))]}
        assert not rules_ebios.high_likelihood_short_justification(content)

    def test_bien_support_jamais_vise(self):
        server, laptop = obj("Serveur"), obj("Portable")
        content = {
            "strategic_scenarios": [strategic(op(assets=[server]))],
            "supporting_assets": [server, laptop],
        }
        found = rules_ebios.untargeted_supporting_assets(content)
        assert codes(found) == ["EB4-ASSET-UNTARGETED"] and found[0].item_id == laptop.id

    def test_atelier_non_commence_rien(self):
        """Sans scénario opérationnel, tous les biens seraient signalés : bruit inutile."""
        content = {"strategic_scenarios": [strategic()], "supporting_assets": [obj("Serveur")]}
        assert not rules_ebios.untargeted_supporting_assets(content)


# --- Atelier 5 ----------------------------------------------------------------- #


def risk(level="HIGH", acceptable=False, strategy="", residual="", measures=()):
    return obj(
        "R1 — Rançongiciel",
        level=level,
        acceptable=acceptable,
        treatment_strategy=strategy,
        residual_level=residual,
        measures=Related(measures),
    )


class TestRegistre:
    def test_registre_pas_a_jour(self):
        content = {"plan": SimpleNamespace(has_changes=True)}
        assert codes(rules_ebios.register_out_of_date(content)) == ["EB5-REGISTER"]

    def test_registre_a_jour(self):
        assert not rules_ebios.register_out_of_date({"plan": SimpleNamespace(has_changes=False)})

    def test_au_dessus_du_seuil_sans_strategie(self):
        found = rules_ebios.unacceptable_without_strategy({"risks": [risk()]})
        assert codes(found) == ["EB5-NO-STRATEGY"] and found[0].kind == "risque"

    def test_acceptable_sans_strategie_accepte(self):
        assert not rules_ebios.unacceptable_without_strategy({"risks": [risk(acceptable=True)]})

    def test_non_evalue_rien(self):
        """Sans niveau (vraisemblance absente), le point d'avancement suffit."""
        assert not rules_ebios.unacceptable_without_strategy({"risks": [risk(level="")]})

    def test_reduire_sans_mesure(self):
        content = {"risks": [risk(strategy=TreatmentStrategy.REDUCE)]}
        assert codes(rules_ebios.reduce_without_measures(content)) == ["EB5-REDUCE-NO-MEASURE"]

    def test_reduire_avec_mesure(self):
        content = {"risks": [risk(strategy=TreatmentStrategy.REDUCE, measures=[obj("M1")])]}
        assert not rules_ebios.reduce_without_measures(content)

    def test_transferer_sans_mesure_accepte(self):
        content = {"risks": [risk(strategy=TreatmentStrategy.TRANSFER)]}
        assert not rules_ebios.reduce_without_measures(content)

    def test_residuel_superieur(self):
        found = rules_ebios.worse_residual_risks({"risks": [risk("MODERATE", residual="HIGH")]})
        assert codes(found) == ["EB5-RESIDUAL-WORSE"]

    def test_residuel_egal_accepte(self):
        assert not rules_ebios.worse_residual_risks({"risks": [risk("HIGH", residual="HIGH")]})

    def test_mesures_dedoublonnees(self):
        """Une mesure qui couvre deux risques n'est signalée qu'une fois."""
        late = measure(due=TODAY - timedelta(days=1))
        content = {"risks": [risk(measures=[late]), risk(measures=[late])], "today": TODAY}
        assert codes(rules_ebios.register_measures(content)) == ["TR-LATE"]


# --- MEHARI -------------------------------------------------------------------- #


def scenario(
    impact=3, described="Chiffrement intégral des disques de tous les portables", **efficacy
):
    fields = {
        f: None for f in ("dissuasion", "prevention", "confinement", "palliation", "recovery")
    }
    fields.update(efficacy)
    return obj("Vol d'un portable", intrinsic_impact=impact, existing_measures=described, **fields)


class TestMehari:
    def test_mesure_efficace_non_decrite(self):
        content = {"scenarios": [scenario(described=" ", prevention=3)]}
        found = rules_mehari.effective_measures_undescribed(content)
        assert codes(found) == ["MEH-MEASURES"] and found[0].kind == "scenario-mehari"

    def test_mesure_moyenne_non_decrite_acceptee(self):
        content = {"scenarios": [scenario(described="", prevention=2)]}
        assert not rules_mehari.effective_measures_undescribed(content)

    def test_mesure_efficace_decrite(self):
        content = {"scenarios": [scenario(recovery=4)]}
        assert not rules_mehari.effective_measures_undescribed(content)

    def test_description_limite_acceptee(self):
        content = {"scenarios": [scenario(described="x" * SHORT_TEXT, recovery=4)]}
        assert not rules_mehari.effective_measures_undescribed(content)

    def test_description_trop_breve(self):
        content = {"scenarios": [scenario(described="x" * (SHORT_TEXT - 1), recovery=4)]}
        assert codes(rules_mehari.effective_measures_undescribed(content)) == ["MEH-MEASURES"]

    def test_impact_maximal_sans_mesure_d_impact(self):
        content = {"scenarios": [scenario(impact=4, prevention=4)]}
        assert codes(rules_mehari.maximal_impact_unmitigated(content)) == ["MEH-IMPACT"]

    def test_impact_maximal_avec_recuperation(self):
        content = {"scenarios": [scenario(impact=4, recovery=1)]}
        assert not rules_mehari.maximal_impact_unmitigated(content)

    def test_impact_3_sans_mesure_accepte(self):
        assert not rules_mehari.maximal_impact_unmitigated({"scenarios": [scenario(impact=3)]})


# --- Plan de traitement et SoA -------------------------------------------------- #


def measure(status=MeasureStatus.IN_PROGRESS, due=TODAY, active=True):
    return obj(
        "M1 — Bastion",
        status=status,
        due_date=due,
        owner=SimpleNamespace(is_active=active),
        reference="M1",
    )


class TestMesures:
    def test_en_retard(self):
        found = rules_treatment.measure_findings([measure(due=TODAY - timedelta(days=1))], TODAY)
        assert codes(found) == ["TR-LATE"] and "06/12/2026" in found[0].message

    def test_echeance_du_jour_pas_en_retard(self):
        assert not rules_treatment.measure_findings([measure(due=TODAY)], TODAY)

    def test_terminee_jamais_en_retard(self):
        done = measure(MeasureStatus.DONE, due=TODAY - timedelta(days=30))
        assert not rules_treatment.measure_findings([done], TODAY)

    def test_responsable_parti(self):
        found = rules_treatment.measure_findings([measure(active=False)], TODAY)
        assert codes(found) == ["TR-OWNER"] and found[0].kind == "mesure"

    def test_responsable_parti_mesure_abandonnee_rien(self):
        gone = measure(MeasureStatus.ABANDONED, active=False)
        assert not rules_treatment.measure_findings([gone], TODAY)


def soa_item(*measures):
    return obj(
        "A.8.13",
        requirement=SimpleNamespace(ref="A.8.13"),
        measures=Related(measures),
        assessment_id=uuid.uuid4(),
    )


class TestDeclarationDApplicabilite:
    def test_exclue_mais_au_plan(self):
        item = soa_item(measure(), measure())
        found = rules_treatment.excluded_but_planned([item])
        assert codes(found) == ["SOA-EXCLUDED"] and found[0].level == Level.FIX
        assert found[0].parent_id == item.assessment_id and "M1, M1" in found[0].message

    def test_exclue_sans_mesure_acceptee(self):
        assert not rules_treatment.excluded_but_planned([soa_item()])
