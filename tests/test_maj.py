"""Mise a jour essayee sous un vrai systeme (Windows ou Linux) : remplacement des fichiers, puis retour en
arriere quand un fichier est bloque. 
AXEROTOR_FABRIQUE=dossier : essaie aussi avec le programme fabrique."""
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))
import axerotor_maj as maj  # noqa: E402

FABRIQUE = os.environ.get("AXEROTOR_FABRIQUE", "")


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


class Installation(unittest.TestCase):
    def setUp(self):
        self.base = tempfile.mkdtemp()
        # nom volontairement difficile : espace, accent, &
        self.ici = os.path.join(self.base, "Station & \u00e9t\u00e9", "AxeRotor_F4GOP")
        shutil.rmtree(maj.TRAVAIL, ignore_errors=True)
        self.neuf = os.path.join(maj.TRAVAIL, "AxeRotor_F4GOP")
        os.environ["AXR_SANS_RELANCE"] = "1"
        for d, v in ((self.ici, "ancien"), (self.neuf, "nouveau")):
            ecrire(os.path.join(d, maj.PROGRAMME), v)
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
        self.assertEqual(lire(self.ici, maj.PROGRAMME), "ancien")    # attend la fermeture
        programme.wait()
        script.wait(90)
        for f in ((maj.PROGRAMME,), ("_internal", "a.dll"), ("hamlib", "h.dll")):
            self.assertEqual(lire(self.ici, *f), "nouveau", f)
        self.assertEqual(lire(self.ici, "axerotor_f4gop.json"), "mes reglages")
        self.assertEqual(os.listdir(os.path.join(self.ici, "_internal")), ["a.dll"])
        self.assertEqual(sorted(os.listdir(self.ici)),
                         [maj.PROGRAMME, "_internal", "axerotor_f4gop.json", "hamlib"])
        self.assertEqual(maj.bilan(), "ok")
        self.assertEqual(maj.bilan(), "")

    def retour_arriere(self, bloque):
        with open(os.path.join(self.ici, *bloque)):         # fichier ouvert : Windows refuse
            maj.installer(self.neuf, self.ici, 999999).wait(120)
        self.assertEqual(lire(self.ici, maj.PROGRAMME), "ancien")
        self.assertEqual(lire(self.ici, "_internal", "a.dll"), "ancien")
        self.assertEqual(sorted(os.listdir(self.ici)),
                         [maj.PROGRAMME, "_internal", "axerotor_f4gop.json", "hamlib"])
        self.assertEqual(maj.bilan(), "rate")

    @unittest.skipUnless(maj.WINDOWS, "Windows seulement")
    def test_un_seul_fichier(self):
        """Version Windows 7 / 8 : pas de dossier _internal."""
        for d in (self.ici, self.neuf):
            shutil.rmtree(os.path.join(d, "_internal"))
        maj.installer(self.neuf, self.ici, 999999).wait(90)
        self.assertEqual(lire(self.ici, maj.PROGRAMME), "nouveau")
        self.assertEqual(sorted(os.listdir(self.ici)), [maj.PROGRAMME, "axerotor_f4gop.json", "hamlib"])
        self.assertEqual(maj.bilan(), "ok")

    @unittest.skipIf(maj.WINDOWS, "Linux seulement")
    def test_archive_incomplete(self):
        shutil.rmtree(os.path.join(self.neuf, "_internal"))
        maj.installer(self.neuf, self.ici, 999999).wait(90)
        self.assertEqual(lire(self.ici, maj.PROGRAMME), "ancien")
        self.assertEqual(lire(self.ici, "_internal", "a.dll"), "ancien")
        self.assertEqual(maj.bilan(), "rate")

    @unittest.skipUnless(maj.WINDOWS, "Windows seulement")
    def test_dossier_bloque(self):
        self.retour_arriere(("_internal", "a.dll"))

    @unittest.skipUnless(maj.WINDOWS, "Windows seulement")
    def test_exe_bloque(self):
        self.retour_arriere((maj.PROGRAMME,))

    @unittest.skipUnless(FABRIQUE, "programme non fabrique")
    def test_vrai_programme(self):
        """Le vrai .exe est remplace, puis relance."""
        shutil.rmtree(self.neuf)
        shutil.copytree(FABRIQUE, self.neuf)
        os.environ.pop("AXR_SANS_RELANCE")
        os.environ["AXEROTOR_SANS_MAJ"] = "1"
        os.remove(os.path.join(self.ici, "axerotor_f4gop.json"))    # faux reglages des autres essais
        maj.installer(self.neuf, self.ici, 999999).wait(120)
        time.sleep(12)
        if maj.WINDOWS:
            liste = subprocess.run(["tasklist", "/FI", "IMAGENAME eq AxeRotor_F4GOP.exe", "/NH"],
                                   stdout=subprocess.PIPE).stdout.decode("ascii", "replace")
            subprocess.run(["taskkill", "/F", "/T", "/IM", "AxeRotor_F4GOP.exe"], stdout=subprocess.DEVNULL)
        else:
            liste = subprocess.run(["ps", "-A", "-o", "args"], stdout=subprocess.PIPE).stdout.decode()
            subprocess.run(["pkill", "-x", "AxeRotor_F4GOP"])
        time.sleep(1)
        self.assertIn("AxeRotor_F4GOP", liste)
        # le programme relance a bien vu que la mise a jour est faite
        self.assertFalse(os.path.exists(os.path.join(maj.TRAVAIL, "resultat.txt")))


if __name__ == "__main__":
    unittest.main()
