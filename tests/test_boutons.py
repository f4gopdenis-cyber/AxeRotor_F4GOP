"""Formes des boutons : images a la bonne taille, coins vides ou pleins selon la forme."""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))
import AxeRotor_F4GOP as axe  # noqa: E402


class Boutons(unittest.TestCase):
    def test_formes(self):
        for forme in axe.FORMES:
            for l, h in ((100, 60), (100, 32), (26, 26), (424, 50)):
                plat = axe.rectangle(l, h, h // 4, (200, 40, 60, 255), (255, 255, 255, 255), forme)
                for im in [plat] + [axe.relief(l, h, h // 4, (200, 40, 60), enfonce, 3, "#ffffff", forme)
                                    for enfonce in (False, True)]:
                    self.assertEqual(im.size, (l, h))
                    opaque = im.getchannel("A")
                    self.assertGreater(opaque.getpixel((l // 2, h // 2)), 250, (forme, l, h))
                    if forme != "Droit":
                        self.assertLess(opaque.getpixel((0, 0)), 130, (forme, l, h))
                    elif h > 30:
                        self.assertGreater(opaque.getpixel((1, 1)), 200, (forme, l, h))

    def test_reglages(self):
        c = json.loads(json.dumps(axe.CONFIG_DEFAUT))
        axe.verifier_config(c)
        for cle in ("forme_boutons", "taille_boutons"):
            with self.assertRaises(ValueError):
                axe.verifier_config(dict(c, **{cle: "Autre"}))


if __name__ == "__main__":
    unittest.main()
