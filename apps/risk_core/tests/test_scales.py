"""
Tests des fonctions pures de cotation (ENF-Q-1 : 100 % des fonctions de calcul).

Pas d'accès à la base : ces tests sont instantanés.
"""

import copy
import itertools

import pytest

from apps.risk_core import scales
from apps.risk_core.scales import RiskLevel, ScaleError

L, M, H, C = "LOW", "MODERATE", "HIGH", "CRITICAL"


class TestDefaults:
    def test_les_valeurs_par_defaut_sont_valides(self):
        config = scales.default_scales()
        scales.validate_levels(config["gravity_levels"], scale_name="gravité")
        scales.validate_levels(config["likelihood_levels"], scale_name="vraisemblance")
        assert scales.validate_matrix(config["matrix"]) == config["matrix"]
        assert config["acceptance_threshold"] == "MODERATE"

    def test_chaque_etude_recoit_sa_propre_copie(self):
        """Modifier la configuration d'une étude ne doit pas modifier les valeurs par défaut."""
        first = scales.default_scales()
        first["matrix"][0][0] = C
        first["gravity_levels"][0]["label"] = "Modifié"
        second = scales.default_scales()
        assert second["matrix"][0][0] == L
        assert second["gravity_levels"][0]["label"] == "Mineure"


class TestRiskLevel:
    # Matrice par défaut, case par case (valeurs attendues écrites à la main,
    # indépendamment du code testé).
    EXPECTED = {
        (1, 1): L, (1, 2): L, (1, 3): L, (1, 4): M,
        (2, 1): L, (2, 2): M, (2, 3): M, (2, 4): H,
        (3, 1): M, (3, 2): M, (3, 3): H, (3, 4): C,
        (4, 1): M, (4, 2): H, (4, 3): C, (4, 4): C,
    }  # fmt: skip

    @pytest.mark.parametrize(("gravity", "likelihood"), list(EXPECTED))
    def test_matrice_par_defaut(self, gravity, likelihood):
        result = scales.risk_level(scales.DEFAULT_MATRIX, gravity, likelihood)
        assert result == self.EXPECTED[(gravity, likelihood)]
        assert isinstance(result, RiskLevel)

    @pytest.mark.parametrize(
        ("gravity", "likelihood"), [(0, 1), (5, 1), (1, 0), (1, 5), (-1, 2), (True, 1), ("2", 2)]
    )
    def test_valeurs_hors_echelle_refusees(self, gravity, likelihood):
        with pytest.raises(ValueError):
            scales.risk_level(scales.DEFAULT_MATRIX, gravity, likelihood)


class TestIsAcceptable:
    @pytest.mark.parametrize(
        ("level", "threshold", "expected"),
        [
            (L, M, True),
            (M, M, True),  # limite : égal au seuil -> acceptable
            (H, M, False),
            (C, C, True),
            (L, L, True),
            (M, L, False),
        ],
    )
    def test_seuil(self, level, threshold, expected):
        assert scales.is_acceptable(level, threshold) is expected


class TestValidateLevels:
    def _levels(self):
        return copy.deepcopy(scales.DEFAULT_GRAVITY_LEVELS)

    def test_nettoie_les_espaces(self):
        levels = self._levels()
        levels[0] = {"label": "  Faible  ", "description": "  texte "}
        cleaned = scales.validate_levels(levels, scale_name="gravité")
        assert cleaned[0] == {"label": "Faible", "description": "texte"}

    @pytest.mark.parametrize("count", [0, 3, 5])
    def test_nombre_de_niveaux(self, count):
        with pytest.raises(ScaleError, match="4 niveaux"):
            scales.validate_levels(self._levels()[:1] * count, scale_name="gravité")

    def test_libelle_obligatoire(self):
        levels = self._levels()
        levels[2]["label"] = "   "
        with pytest.raises(ScaleError, match="niveau 3"):
            scales.validate_levels(levels, scale_name="gravité")

    def test_libelles_en_double_insensibles_a_la_casse(self):
        levels = self._levels()
        levels[1]["label"] = "MINEURE"
        with pytest.raises(ScaleError, match="même libellé"):
            scales.validate_levels(levels, scale_name="gravité")

    def test_longueurs_maximales(self):
        levels = self._levels()
        levels[0]["label"] = "x" * scales.LABEL_MAX_LENGTH
        levels[0]["description"] = "y" * scales.DESCRIPTION_MAX_LENGTH
        scales.validate_levels(levels, scale_name="gravité")  # limite exacte : accepté
        levels[0]["label"] = "x" * (scales.LABEL_MAX_LENGTH + 1)
        with pytest.raises(ScaleError, match="trop long"):
            scales.validate_levels(levels, scale_name="gravité")

    @pytest.mark.parametrize("bad", [None, "texte", {"label": "x"}, [1, 2, 3, 4]])
    def test_structures_invalides(self, bad):
        with pytest.raises(ScaleError):
            scales.validate_levels(bad, scale_name="gravité")


class TestValidateMatrix:
    def test_matrice_uniforme_acceptee(self):
        """Une matrice entièrement « Modéré » est cohérente (monotonie au sens large)."""
        scales.validate_matrix([[M] * 4 for _ in range(4)])

    @pytest.mark.parametrize(
        "bad",
        [
            None,
            [[L] * 4] * 3,  # 3 lignes
            [[L] * 4, [L] * 4, [L] * 4, [L] * 3],  # une ligne de 3
            [[L] * 4, [L] * 4, [L] * 4, [L, L, L, "INCONNU"]],
        ],
    )
    def test_format_invalide(self, bad):
        with pytest.raises(ScaleError):
            scales.validate_matrix(bad)

    def test_baisse_avec_la_vraisemblance_refusee(self):
        # Seule la ligne G4 est incohérente (V3 = Élevé puis V4 = Modéré) ; les
        # colonnes restent cohérentes, pour ne tester qu'une règle à la fois.
        matrix = [[L] * 4 for _ in range(4)]
        matrix[3] = [L, L, H, M]
        with pytest.raises(ScaleError, match="G4.*V3 à V4"):
            scales.validate_matrix(matrix)

    def test_baisse_avec_la_gravite_refusee(self):
        matrix = [list(row) for row in scales.DEFAULT_MATRIX]
        matrix[3][0] = L  # V1 : G3 = Modéré puis G4 = Faible
        with pytest.raises(ScaleError, match="V1.*G3 à G4"):
            scales.validate_matrix(matrix)

    def test_toute_matrice_validee_est_monotone(self):
        """
        Test de propriété : sur un échantillon de matrices, validate_matrix accepte
        EXACTEMENT les matrices monotones (vérifiées ici par un calcul indépendant).
        """
        values = [L, M, H, C]
        rank = {v: i for i, v in enumerate(values)}
        for diagonal in itertools.product(values, repeat=4):
            matrix = [[diagonal[max(g, v)] for v in range(4)] for g in range(4)]
            monotone = all(rank[a] <= rank[b] for a, b in itertools.pairwise(diagonal))
            if monotone:
                scales.validate_matrix(matrix)
            else:
                with pytest.raises(ScaleError):
                    scales.validate_matrix(matrix)


def test_seuil_inconnu():
    assert scales.validate_threshold("HIGH") == "HIGH"
    with pytest.raises(ScaleError):
        scales.validate_threshold("TRES_HAUT")
