"""Mise a jour essayee sous un vrai Windows : remplacement des fichiers, puis retour en
arriere quand un fichier est bloque.  test_maj.py dossier_du_programme : essaie aussi le .exe."""
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))
import axerotor_maj as maj  # noqa: E402

PROGRAMME = os.environ.get("AXEROTOR_FABRIQUE", "")


def ecrire(chemin, texte):
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    with open(chemin, "w") as f:
        f.write(texte)


def lire(*chemin):
    with open(os.path.join(*chemin)) as f:
        return f.read()


class Numeros(unittest.TestCase):
    def test_ordre(self):
        self.assertTrue(maj.plus_recente("v0.23", "0.22"))
        self.assertTrue(maj.plus_recente("v1.0", "0.99"))
        self.assertFalse(maj.plus_recente("v0.22", "0.22"))
        self.assertFalse(maj.plus_recente("v0.9", "0.22"))
        self.assertFalse(maj.plus_recente("essai", "0.22"))


@unittest.skipUnless(sys.platform == "win32", "Windows seulement")
class Installation(unittest.TestCase):
    def setUp(self):
        self.base = tempfile.mkdtemp()
        # nom volontairement difficile : espace, accent, &
        self.ici = os.path.join(self.base, "Station & \u00e9t\u00e9", "AxeRotor_F4GOP")
        shutil.rmtree(maj.TRAVAIL, ignore_errors=True)
        self.neuf = os.path.join(maj.TRAVAIL, "AxeRotor_F4GOP")
        os.environ["AXR_SANS_RELANCE"] = "1"
        for d, v in ((self.ici, "ancien"), (self.neuf, "nouveau")):
            ecrire(os.path.join(d, "AxeRotor_F4GOP.exe"), v)
            ecrire(os.path.join(d, "_internal", "a.dll"), v)
            ecrire(os.path.join(d, "hamlib", "h.dll"), v)
        ecrire(os.path.join(self.ici, "_internal", "perime.dll"), "ancien")
        ecrire(os.path.join(self.ici, "axerotor_f4gop.json"), "mes reglages")

    def tearDown(self):
        os.environ.pop("AXR_SANS_RELANCE", None)
        shutil.rmtree(self.base, ignore_errors=True)

    def test_remplacement(self):
        programme = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(4)"])
        script = maj.installer(self.neuf, self.ici, programme.pid)
        time.sleep(1.5)
        self.assertEqual(lire(self.ici, "AxeRotor_F4GOP.exe"), "ancien")    # attend la fermeture
        programme.wait()
        script.wait(90)
        for f in (("AxeRotor_F4GOP.exe",), ("_internal", "a.dll"), ("hamlib", "h.dll")):
            self.assertEqual(lire(self.ici, *f), "nouveau", f)
        self.assertEqual(lire(self.ici, "axerotor_f4gop.json"), "mes reglages")
        self.assertEqual(os.listdir(os.path.join(self.ici, "_internal")), ["a.dll"])
        self.assertEqual(sorted(os.listdir(self.ici)),
                         ["AxeRotor_F4GOP.exe", "_internal", "axerotor_f4gop.json", "hamlib"])
        self.assertEqual(maj.bilan(), "ok")
        self.assertEqual(maj.bilan(), "")

    def retour_arriere(self, bloque):
        with open(os.path.join(self.ici, *bloque)):         # fichier ouvert : Windows refuse
            maj.installer(self.neuf, self.ici, 999999).wait(120)
        self.assertEqual(lire(self.ici, "AxeRotor_F4GOP.exe"), "ancien")
        self.assertEqual(lire(self.ici, "_internal", "a.dll"), "ancien")
        self.assertEqual(sorted(os.listdir(self.ici)),
                         ["AxeRotor_F4GOP.exe", "_internal", "axerotor_f4gop.json", "hamlib"])
        self.assertEqual(maj.bilan(), "rate")

    def test_dossier_bloque(self):
        self.retour_arriere(("_internal", "a.dll"))

    def test_exe_bloque(self):
        self.retour_arriere(("AxeRotor_F4GOP.exe",))

    @unittest.skipUnless(PROGRAMME, "programme non fabrique")
    def test_vrai_programme(self):
        """Le vrai .exe est remplace, puis relance."""
        shutil.rmtree(self.neuf)
        shutil.copytree(PROGRAMME, self.neuf)
        os.environ.pop("AXR_SANS_RELANCE")
        os.environ["AXEROTOR_SANS_MAJ"] = "1"
        ecrire(os.path.join(self.ici, "axerotor_f4gop.json"), "{}")
        maj.installer(self.neuf, self.ici, 999999).wait(120)
        time.sleep(8)
        liste = subprocess.run(["tasklist", "/FI", "IMAGENAME eq AxeRotor_F4GOP.exe", "/NH"],
                               capture_output=True, text=True, errors="replace").stdout
        subprocess.run(["taskkill", "/F", "/IM", "AxeRotor_F4GOP.exe"], capture_output=True)
        time.sleep(1)
        self.assertIn("AxeRotor_F4GOP", liste)


if __name__ == "__main__":
    unittest.main()
