"""Indicatifs, locators, et (AXEROTOR_ANNUAIRE=1) trois questions au vrai HamQTH."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))
import axerotor_annuaire as annuaire  # noqa: E402


class Indicatifs(unittest.TestCase):
    def test_reconnus(self):
        for t in ("W1AW", "f4gop", "EA8/F4GOP", "F4GOP/P", "TM24AB", "3DA0RU", "W1AW/7"):
            self.assertTrue(annuaire.est_indicatif(t), t)
        for t in ("FN20", "IN98QR", "290", "", "W1", "ABC", "F4GOP/", "W1AW&x=1"):
            self.assertFalse(annuaire.est_indicatif(t), t)

    def test_portables(self):
        self.assertEqual(annuaire.decouper("F4GOP/P"), ("F4GOP", True))
        self.assertEqual(annuaire.decouper("EA8/F4GOP/P"), ("EA8/F4GOP", False))
        with self.assertRaises(annuaire.Introuvable):
            annuaire.decouper("F4GOP/MM")

    def test_locator(self):
        self.assertEqual(annuaire.locator(*annuaire.centre("IN98QR")), "IN98QR")
        self.assertEqual(annuaire.locator(*annuaire.centre("RE78")), "RE78MM")

    @unittest.skipUnless(os.environ.get("AXEROTOR_ANNUAIRE"), "Internet non demande")
    def test_vrai_hamqth(self):
        for appel, lat, lon in (("W1AW", (25, 50), (-125, -65)), ("EA8/F4GOP", (27, 30), (-19, -13)),
                                ("ZL1AA", (-48, -34), (165, 180))):
            f = annuaire.chercher(appel, {})
            print("\n%s -> %s %.2f %.2f" % (appel, f["pays"], f["lat"], f["lon"]))
            self.assertTrue(lat[0] < f["lat"] < lat[1] and lon[0] < f["lon"] < lon[1], f)
        with self.assertRaises(annuaire.Introuvable):
            print(annuaire.chercher("QQ0QQ", {}))


if __name__ == "__main__":
    unittest.main()
