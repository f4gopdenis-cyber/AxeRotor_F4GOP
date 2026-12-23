"""Aucune traduction oubliee, et les memes %s / %d partout."""
import ast
import os
import re
import sys
import unittest

SRC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src")
sys.path.insert(0, SRC)
from axerotor_langues import CARDINAUX, LANGUES, TRADUCTIONS  # noqa: E402

FORMAT = re.compile(r"%[-+0-9]*[sdgr%]")


class Langues(unittest.TestCase):
    def test_formats(self):
        for texte, langues in TRADUCTIONS.items():
            for code, t in langues.items():
                self.assertEqual(FORMAT.findall(texte), FORMAT.findall(t), (code, texte))

    def test_complet(self):
        with open(os.path.join(SRC, "AxeRotor_F4GOP.py"), encoding="utf-8") as f:
            arbre = ast.parse(f.read())
        for n in ast.walk(arbre):
            if isinstance(n, ast.Call) and getattr(n.func, "id", "") == "tr" and n.args \
                    and isinstance(n.args[0], ast.Constant):
                self.assertIn(n.args[0].value, TRADUCTIONS, "ligne %d" % n.lineno)

    def test_cardinaux(self):
        self.assertEqual(set(CARDINAUX), set(LANGUES))


if __name__ == "__main__":
    unittest.main()
