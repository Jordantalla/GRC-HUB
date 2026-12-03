"""Tests des calculs purs des ateliers 2 et 3 (RM-2, zones, pertinence, radar)."""

import itertools
import math
from decimal import Decimal
from fractions import Fraction

import pytest

from apps.ebios import threat
from apps.ebios.threat import Zone


class TestNiveauDeMenace:
    def test_formule_rm2(self):
        # (dépendance × pénétration) / (maturité × confiance)
        assert threat.threat_level(4, 3, 2, 2) == Fraction(3)
        assert threat.threat_level(2, 1, 2, 3) == Fraction(1, 3)

    def test_bornes(self):
        assert threat.threat_level(1, 1, 4, 4) == threat.MIN_THREAT == Fraction(1, 16)
        assert threat.threat_level(4, 4, 1, 1) == threat.MAX_THREAT == 16

    def test_calcul_exact_sans_erreur_d_arrondi(self):
        """3 / 9 vaut exactement 1/3 : aucune approximation de virgule flottante."""
        assert threat.threat_level(3, 1, 3, 3) * 3 == 1

    def test_monotonie_sur_toutes_les_combinaisons(self):
        """Dépendance, pénétration : menace en hausse. Maturité, confiance : en baisse."""
        for d, p, m, c in itertools.product(range(1, 5), repeat=4):
            level = threat.threat_level(d, p, m, c)
            if d < 4:
                assert threat.threat_level(d + 1, p, m, c) > level
            if p < 4:
                assert threat.threat_level(d, p + 1, m, c) > level
            if m < 4:
                assert threat.threat_level(d, p, m + 1, c) < level
            if c < 4:
                assert threat.threat_level(d, p, m, c + 1) < level

    @pytest.mark.parametrize("bad", [0, 5, -1, True, False, 2.0, "2", None])
    def test_cotation_invalide(self, bad):
        with pytest.raises(threat.ThreatError):
            threat.threat_level(bad, 1, 1, 1)
        with pytest.raises(threat.ThreatError):
            threat.threat_level(1, 1, 1, bad)

    def test_format_francais(self):
        assert threat.format_level(Fraction(1, 3)) == "0,33"
        assert threat.format_level(Fraction(12)) == "12,00"


class TestZones:
    D, C = Decimal("2.5"), Decimal("1")

    @pytest.mark.parametrize(
        ("level", "expected"),
        [
            (Fraction(16), Zone.DANGER),
            (Fraction(5, 2), Zone.DANGER),  # égal au seuil : zone supérieure
            (Fraction(249, 100), Zone.CONTROL),
            (Fraction(1), Zone.CONTROL),  # égal au seuil : zone supérieure
            (Fraction(99, 100), Zone.WATCH),
            (Fraction(1, 16), Zone.WATCH),
        ],
    )
    def test_affectation_aux_zones(self, level, expected):
        assert threat.zone(level, self.D, self.C) == expected

    def test_seuil_exact_compare_sans_flottant(self):
        """Avec des flottants, 0.1 × 3 ≠ 0.3 : ici la comparaison est exacte."""
        assert threat.zone(Fraction(3, 10), Decimal("0.6"), Decimal("0.3")) == Zone.CONTROL

    @pytest.mark.parametrize(
        ("danger", "control"),
        [
            (Decimal("1"), Decimal("1")),  # égaux
            (Decimal("1"), Decimal("2")),  # inversés
            (Decimal("17"), Decimal("1")),  # au-delà du maximum
            (Decimal("2"), Decimal("0.0625")),  # contrôle au minimum (exclu)
            (Decimal("2"), Decimal("0")),
            (Decimal("2"), Decimal("-1")),
            (2.5, Decimal("1")),  # flottant refusé
            (True, Decimal("0.5")),
        ],
    )
    def test_seuils_invalides(self, danger, control):
        with pytest.raises(threat.ThreatError):
            threat.check_thresholds(danger, control)

    def test_seuils_valides_aux_limites(self):
        threat.check_thresholds(Decimal("16"), Decimal("0.07"))
        threat.check_thresholds(16, 15)


class TestPertinence:
    @pytest.mark.parametrize(
        ("levels", "score", "label"),
        [
            ((1, 1, 1), 3, "Faible"),
            ((1, 2, 2), 5, "Faible"),
            ((2, 2, 2), 6, "Moyenne"),
            ((2, 3, 3), 8, "Moyenne"),
            ((3, 3, 3), 9, "Élevée"),
            ((4, 3, 3), 10, "Élevée"),
            ((4, 4, 3), 11, "Très élevée"),
            ((4, 4, 4), 12, "Très élevée"),
        ],
    )
    def test_score_et_libelle(self, levels, score, label):
        result = threat.relevance(*levels)
        assert (result.score, result.label) == (score, label)

    def test_rang_croissant(self):
        ranks = [threat.relevance(n, n, n).rank for n in range(1, 5)]
        assert ranks == sorted(ranks) and ranks[0] == 1 and ranks[-1] == 4

    def test_cotation_invalide(self):
        with pytest.raises(threat.ThreatError):
            threat.relevance(1, 5, 1)


class TestRadar:
    def test_plus_menacant_plus_proche_du_centre(self):
        radii = [threat.radar_radius(Fraction(n)) for n in (1, 2, 4, 16)]
        assert radii == sorted(radii, reverse=True)
        assert all(0 < r < threat.RADAR_RADIUS for r in radii)

    def test_point_dans_son_secteur(self):
        """Le point d'un secteur reste entre les deux bords de ce secteur."""
        sectors = 6
        for sector in range(sectors):
            x, y = threat.radar_point(Fraction(1), sector, 0, 1, sectors)
            angle = math.atan2(y - threat.RADAR_CENTER, x - threat.RADAR_CENTER)
            start = -math.pi / 2 + sector * 2 * math.pi / sectors
            # angle ramené dans [start, start + 2π)
            relative = (angle - start) % (2 * math.pi)
            assert 0 < relative < 2 * math.pi / sectors

    def test_points_d_un_meme_secteur_distincts(self):
        points = {threat.radar_point(Fraction(2), 0, slot, 3, 6) for slot in range(3)}
        assert len(points) == 3

    def test_distance_au_centre(self):
        x, y = threat.radar_point(Fraction(3), 2, 0, 1, 6)
        distance = math.dist((x, y), (threat.RADAR_CENTER, threat.RADAR_CENTER))
        assert distance == pytest.approx(threat.RADAR_RADIUS / 4, abs=0.1)
