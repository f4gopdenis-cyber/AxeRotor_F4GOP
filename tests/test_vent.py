"""Alerte de vent fort : ce qui est envoye, et quand prevenir."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))
import axerotor_vent as vent  # noqa: E402

T = 1798113600      # debut d'une heure


def prevision(actuelle, *rafales):
    """rafales : une par heure, la premiere pour l'heure qui commence a T."""
    return vent.Prevision({"current": {"time": T, "wind_gusts_10m": actuelle},
                           "hourly": {"time": [T + 3600 * (i + 1) for i in range(len(rafales))],
                                      "wind_gusts_10m": list(rafales)}}, T)


class Vent(unittest.TestCase):
    def test_position_arrondie(self):
        a = vent.adresse(48.8541, 2.2916)
        self.assertIn("latitude=48.9&longitude=2.3&", a)
        self.assertNotIn("48.85", a)

    def test_calme(self):
        self.assertIsNone(prevision(20, 30, 40, 59).alerte(60, 3, T))

    def test_prevu(self):
        self.assertEqual(prevision(20, 30, 62, 75, 90).alerte(60, 3, T), (75, T + 7200))
        self.assertIsNone(prevision(20, 30, 40, 50, 90).alerte(60, 3, T))      # trop loin

    def test_maintenant(self):
        self.assertEqual(prevision(70, 30).alerte(60, 0, T), (70, None))
        self.assertIsNone(prevision(20, 90, 90).alerte(60, 0, T - 3600))
        self.assertEqual(prevision(65, 80, 30).alerte(60, 3, T + 60), (80, None))

    def test_perimee(self):
        self.assertIsNone(prevision(90, 90, 90, 90, 90, 90).alerte(60, 3, T + vent.PERIMEE + 1))

    def test_illisible(self):
        for r in ({}, {"current": {"wind_gusts_10m": None}, "hourly": {}}, [],
                  {"current": {"wind_gusts_10m": "nan"}, "hourly": {"time": [], "wind_gusts_10m": []}}):
            self.assertRaises(ValueError, vent.Prevision, r)


if __name__ == "__main__":
    unittest.main()
