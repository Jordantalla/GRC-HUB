"""
Catalogue de suggestions (EF-102 CA6, CA7) : intégrité des données et moteur de
sélection. Le catalogue est du code : une faute (champ inconnu, choix invalide,
référence d'exigence inexistante) doit casser un test, pas l'interface.
"""

import pytest

from apps.assistant import catalogue
from apps.assistant.catalogue import (
    CATALOGUE,
    COMMON,
    PREFILLABLE,
    REASON_INTERNET,
    REASON_NIS2,
    TARGETS,
    Profile,
    Suggestion,
    from_context,
    suggest,
)
from apps.assistant.models import DataType, Sector, StudyContext, SystemType
from apps.compliance.models import Requirement
from apps.ebios.kinds import KINDS
from apps.ebios.models import ImpactCategory
from apps.organizations.models import Nis2Category
from apps.treatment.models import SecurityMeasure


def model_of(target):
    return SecurityMeasure if target == catalogue.MEASURES else KINDS[target].model


# --- Intégrité ------------------------------------------------------------------- #


class TestIntegrite:
    def test_codes_uniques(self):
        codes = [s.code for s in CATALOGUE]
        assert len(codes) == len(set(codes))

    def test_cibles_connues(self):
        assert {s.target for s in CATALOGUE} == set(TARGETS)

    def test_champs_autorises_et_existants(self):
        for s in CATALOGUE:
            assert set(s.values) <= PREFILLABLE[s.target], s.code
            fields = {f.name for f in model_of(s.target)._meta.get_fields()}
            assert set(s.values) <= fields, s.code

    def test_valeurs_valides(self):
        """Choix connus, longueurs respectées, aucun texte vide."""
        for s in CATALOGUE:
            model = model_of(s.target)
            for name, value in s.values.items():
                model_field = model._meta.get_field(name)
                if name == "impact_categories":
                    assert value and set(value) <= set(ImpactCategory.values), s.code
                elif model_field.choices:
                    assert value in {c for c, _ in model_field.choices}, (s.code, name)
                else:
                    assert str(value).strip(), (s.code, name)
                    if model_field.max_length:
                        assert len(str(value)) <= model_field.max_length, (s.code, name)

    def test_conditions_valides(self):
        for s in CATALOGUE:
            assert s.sectors <= set(Sector.values), s.code
            assert s.systems <= set(SystemType.values), s.code
            assert s.data <= set(DataType.values), s.code

    def test_chaque_secteur_et_type_de_si_couvert(self):
        """CA7 : le catalogue initial couvre chaque secteur et chaque type de SI."""
        assert set().union(*(s.sectors for s in CATALOGUE)) == set(Sector.values)
        assert set().union(*(s.systems for s in CATALOGUE)) == set(SystemType.values)

    def test_socle_commun_dans_chaque_cible(self):
        for target in TARGETS:
            assert any(s.is_common for s in CATALOGUE if s.target == target), target

    def test_references_seulement_sur_les_mesures(self):
        for s in CATALOGUE:
            if s.target != catalogue.MEASURES:
                assert not s.iso and not s.nis2_refs, s.code

    @pytest.mark.django_db
    def test_references_existent_dans_les_referentiels(self):
        iso = set(
            Requirement.objects.filter(framework__code="ISO27001").values_list("ref", flat=True)
        )
        nis2 = set(Requirement.objects.filter(framework__code="NIS2").values_list("ref", flat=True))
        assert iso and nis2
        for s in CATALOGUE:
            assert set(s.iso) <= iso, s.code
            assert set(s.nis2_refs) <= nis2, s.code


# --- Moteur ---------------------------------------------------------------------- #

T = catalogue.SUPPORTING_ASSETS


def item(code, **conditions):
    return Suggestion(code, T, {}, **conditions)


SMALL = (
    item("COMMON"),
    item("HEALTH", sectors=frozenset({Sector.HEALTH})),
    item("HEALTH-CLOUD", sectors=frozenset({Sector.HEALTH}), systems=frozenset({SystemType.CLOUD})),
    item("WEB", internet=True),
    item("NIS2", nis2=True),
    item("PAY", data=frozenset({DataType.PAYMENT})),
    Suggestion("OTHER-TARGET", catalogue.MEASURES, {}),
)


def found(profile):
    return [m.suggestion.code for m in suggest(profile, T, SMALL)]


class TestMoteur:
    def test_profil_vide_socle_seulement(self):
        assert found(Profile()) == ["COMMON"]

    def test_une_condition_suffit(self):
        assert found(Profile(sector=Sector.HEALTH)) == ["HEALTH", "HEALTH-CLOUD", "COMMON"]

    def test_tri_par_nombre_de_raisons_socle_en_dernier(self):
        profile = Profile(sector=Sector.HEALTH, systems=frozenset({SystemType.CLOUD}))
        matches = suggest(profile, T, SMALL)
        assert [m.suggestion.code for m in matches] == ["HEALTH-CLOUD", "HEALTH", "COMMON"]
        assert matches[0].reasons == (Sector.HEALTH.label, SystemType.CLOUD.label)
        assert matches[-1].reasons == (COMMON,)

    def test_internet_nis2_donnees(self):
        profile = Profile(internet=True, nis2=True, data=frozenset({DataType.PAYMENT}))
        matches = {m.suggestion.code: m.reasons for m in suggest(profile, T, SMALL)}
        assert matches["WEB"] == (REASON_INTERNET,)
        assert matches["NIS2"] == (REASON_NIS2,)
        assert matches["PAY"] == (DataType.PAYMENT.label,)

    def test_cible_respectee(self):
        assert "OTHER-TARGET" not in found(Profile())

    def test_catalogue_reel_chaque_cible_non_vide(self):
        for sector in Sector.values:
            for target in TARGETS:
                assert suggest(Profile(sector=sector), target), (sector, target)


class TestProfilDepuisContexte:
    @pytest.mark.parametrize(
        ("category", "expected"),
        [
            (Nis2Category.ESSENTIAL, True),
            (Nis2Category.IMPORTANT, True),
            (Nis2Category.NONE, False),
        ],
    )
    def test_nis2_lu_sur_l_organisation(self, category, expected):
        organization = type("Org", (), {"nis2_category": category})()
        assert from_context(None, organization).nis2 is expected

    def test_champs_repris(self):
        context = StudyContext(
            sector=Sector.FINANCE,
            system_types=[SystemType.CLOUD],
            data_types=[DataType.PAYMENT],
            internet_exposed=True,
        )
        organization = type("Org", (), {"nis2_category": Nis2Category.NONE})()
        profile = from_context(context, organization)
        assert profile == Profile(
            Sector.FINANCE, frozenset({"CLOUD"}), frozenset({"PAYMENT"}), True, False
        )
