"""Position de la Lune, levers et couchers."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import AxeRotor_F4GOP as axe  # noqa: E402
import axerotor_lune as lune  # noqa: E402
from axerotor_satellites import Station  # noqa: E402
from test_satellites import FausseAppli  # noqa: E402

# Calcules avec Skyfield et les ephemerides DE421 : heure, latitude, longitude, azimut, elevation, km
REFERENCE = ((2369223990, 62.96, -159.64, 298.642, 14.923, 367595), (1759410396, 47.79, 84.95, 160.712, 17.99, 382592),
             (2168811281, -23.4, 38.14, 61.626, 4.562, 389945), (2124761213, 13.46, -122.98, 105.218, -4.38, 373519))
NOEL = 1798118400           # 24 decembre 2026, 13:20 UTC


class Lune(unittest.TestCase):
    def test_reference(self):
        for heure, lat, lon, az, el, km in REFERENCE:
            station = Station(lat, lon)
            a, e = station.viser(lune.Lune(), heure)
            self.assertLess(abs(a - az), 0.05)
            self.assertLess(abs(e - el), 0.05)
            self.assertLess(abs(lune.distance(station, heure) - km), 100)

    def test_phase(self):
        part, croit = lune.phase(1798416000)            # 28 decembre 2026, 0 h UTC : 78,9 % selon Skyfield
        self.assertAlmostEqual(part, 0.789, 2)
        self.assertFalse(croit)

    def test_perte(self):
        self.assertEqual(lune.perte(lune.PERIGEE), 0)
        self.assertAlmostEqual(lune.perte(406700), 2.29, 2)     # au plus loin

    def test_passages(self):
        station = Station(48.7, -0.6)
        tous = lune.passages(station, NOEL)
        self.assertEqual(len(tous), 2)
        for p in tous:
            self.assertLess(abs(p.points[0][2]) + abs(p.points[-1][2]), 0.01)
            self.assertTrue(all(q[2] > 0 for q in p.points[1:-1]))
        milieu = lune.passages(station, tous[0].t_maxi)[0]       # deja levee
        self.assertLess(abs(milieu.lever - tous[0].lever), 1)

    def test_pres_du_pole(self):
        station = Station(85, 0)
        tous = lune.passages(station, NOEL)
        self.assertTrue(tous and all(p.coucher - p.lever <= 87000 for p in tous))       # levee sans arret
        self.assertEqual(lune.passages(station, NOEL + 10 * 86400), [])                 # jamais levee

    def test_poursuite(self):
        """Un ordre par degre, et jamais avant le lever."""
        p = axe.Rotor(FausseAppli(), 0)
        p.appliquer(dict(axe.ROTOR_DEFAUT, elevation=True, butee="Sud"))
        ordres = []
        p.pret, p.aller = lambda: True, lambda az, el, suivi: ordres.append((az, el))
        passage = lune.passages(Station(48.7, -0.6), axe.time.time())[-1]       # pas encore levee
        p.suivre(axe.Poursuite(p, passage, "Lune", 2, "Rester"))
        self.assertIn("Attend la Lune", axe.fr(p.suivi.texte()))
        self.assertTrue(p.suivi.avancer(passage.lever - 300))
        self.assertEqual(ordres, [])
        for h, _, _ in passage.points:
            p.suivi.prochain = 0
            self.assertTrue(p.suivi.avancer(h))
        self.assertGreater(len(ordres), 50)
        for (a, b), (c, d) in zip(ordres, ordres[1:]):
            self.assertLess(axe.ecart_angle(a, c) * axe.math.cos(axe.math.radians(b)), 2.5)
            self.assertLessEqual(abs(b - d), 2)
        self.assertFalse(p.suivi.avancer(passage.coucher + 1))


if __name__ == "__main__":
    unittest.main()
