"""Alarme, copie de secours des reglages et journal garde plusieurs jours."""
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from unittest import mock

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(ICI, "..", "src"), ICI]
import AxeRotor_F4GOP as axe  # noqa: E402
import axerotor_son as son  # noqa: E402
import axerotor_veille as veille  # noqa: E402
from test_elevation import Boitier  # noqa: E402


class Dossier(unittest.TestCase):
    def setUp(self):
        self.dossier = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dossier, True)
        self.chemin = os.path.join(self.dossier, "axerotor_f4gop.json")
        self.secours = veille.fichier_secours(self.chemin)

    @staticmethod
    def lire(chemin):
        with open(chemin, encoding="utf-8") as f:
            return f.read()


class Fichiers(Dossier):
    def test_ecriture(self):
        for texte in ("un", "deux é"):
            veille.enregistrer(self.chemin, texte, True)
            self.assertEqual((self.lire(self.chemin), self.lire(self.secours)), (texte, texte))
        self.assertEqual(len(os.listdir(self.dossier)), 2)
        if os.name != "nt":
            self.assertEqual([os.stat(f).st_mode & 0o777 for f in (self.chemin, self.secours)], [0o600] * 2)

    def test_disque_plein(self):
        """Une ecriture ratee laisse les reglages d'avant."""
        veille.enregistrer(self.chemin, "avant")
        with mock.patch.object(veille.os, "fsync", side_effect=OSError(28, "disque plein")):
            with self.assertRaises(OSError):
                veille.enregistrer(self.chemin, "apres")
        self.assertEqual((self.lire(self.chemin), self.lire(self.secours)), ("avant", "avant"))
        self.assertEqual(len(os.listdir(self.dossier)), 2)

    def test_remplacement_refuse(self):
        veille.enregistrer(self.chemin, "avant")
        with mock.patch.object(veille.os, "replace", side_effect=PermissionError()):
            veille.enregistrer(self.chemin, "apres")
        self.assertEqual(self.lire(self.chemin), "apres")

    def test_journal(self):
        dossier = os.path.join(self.dossier, "journaux")
        os.mkdir(dossier)
        jour = [time.strftime("%Y-%m-%d", time.localtime(time.time() - k * 86400)) for k in range(12)]
        for j in jour[1:]:
            open(os.path.join(dossier, "journal_%s.txt" % j), "w").close()
        open(os.path.join(dossier, "a_moi.txt"), "w").close()
        j = veille.JournalFichier(dossier)
        j.ecrire(["un"])
        j.ecrire(["deux é"])
        self.assertEqual(sorted(os.listdir(dossier)),
                         sorted(["a_moi.txt"] + ["journal_%s.txt" % d for d in jour[:veille.JOURS]]))
        self.assertEqual(self.lire(os.path.join(dossier, "journal_%s.txt" % jour[0])), "un\ndeux é\n")
        with mock.patch.object(veille, "TAILLE_MAXI", 3):
            j.ecrire(["trois"])
        self.assertEqual(self.lire(os.path.join(dossier, "journal_%s.txt" % jour[0])), "trois\n")
        self.assertTrue(os.path.exists(os.path.join(dossier, "journal_%s_debut.txt" % jour[0])))

    def test_journal_impossible(self):
        open(os.path.join(self.dossier, "fichier"), "w").close()
        veille.JournalFichier(os.path.join(self.dossier, "fichier")).ecrire(["un"])     # sans erreur

    def test_son(self):
        for nom in son.SONS:
            self.assertEqual(son.fabriquer(nom)[:4], b"RIFF")
        son.jouer("vent")            # sans erreur, meme sans carte son


class Moteur:
    prosistel = aveugle = False

    def __init__(self):
        self.connecte, self.az, self.alarme = False, None, ""


class Surveillance(unittest.TestCase):
    def setUp(self):
        self.v, self.m = veille.Veilleur(), Moteur()

    def voir(self, debut, fin):
        return [a for a in (self.v.observer(self.m, t) for t in range(debut, fin)) if a]

    def test_jamais_connecte(self):
        self.assertEqual(self.voir(0, 60), [])          # boitier eteint au demarrage
        self.m.connecte, self.m.az = True, 10
        self.assertEqual(self.voir(60, 70), [])

    def test_perdue_puis_revenue(self):
        self.m.connecte, self.m.az = True, 10
        self.voir(0, 5)
        self.m.connecte, self.m.az = False, None
        self.assertEqual(self.voir(5, 12), [])          # petite coupure
        self.m.connecte, self.m.az = True, 10
        self.assertEqual(self.voir(12, 20), [])
        self.m.az = None                                # boitier eteint, port USB toujours la
        self.assertEqual(self.voir(20, 90), ["perdue"])
        self.m.az = 10
        self.assertEqual(self.voir(90, 99), ["revenue"])
        self.m.az = None
        self.assertEqual(self.voir(99, 130), ["perdue"])

    def test_perdue_en_rotation(self):
        self.m.connecte, self.m.az = True, 10
        self.voir(0, 5)
        self.m.alarme = "LIAISON PERDUE EN ROTATION"
        self.assertEqual(self.voir(5, 6), [self.m.alarme])
        self.m.connecte, self.m.az = False, None
        self.assertEqual(self.voir(6, 60), [])          # une seule alarme par incident
        self.m.connecte, self.m.az = True, 10
        self.assertEqual(self.voir(60, 65), ["revenue"])

    def test_bloquee_puis_perdue(self):
        self.m.connecte, self.m.az, self.m.alarme = True, 10, "NE BOUGE PLUS"
        self.assertEqual(self.voir(0, 100), ["NE BOUGE PLUS"])
        self.m.az = None
        self.assertEqual(self.voir(100, 130), ["perdue"])

    def test_simulation(self):
        self.assertEqual([self.v.observer(m, 0) for m in (None, object())], ["", ""])


class Programme(Dossier):
    """Le programme entier, avec un boitier fictif sur le reseau."""

    def setUp(self):
        super().setUp()
        for nom, v in (("FICHIER_CONFIG", self.chemin), ("ANCIENS", []),
                       ("FICHIER_ORBITES", os.path.join(self.dossier, "orbites.csv"))):
            p = mock.patch.object(axe, nom, v)
            p.start()
            self.addCleanup(p.stop)
        self.sons = []
        for p in (mock.patch.dict(os.environ, AXEROTOR_SANS_MAJ="1"), mock.patch.object(veille, "PERTE", 1),
                  mock.patch.object(son, "jouer", lambda nom: self.sons.append(1) or True)):
            p.start()
            self.addCleanup(p.stop)
        self.boitier = Boitier("A")
        self.addCleanup(self.boitier.fermer)
        self.c = json.loads(json.dumps(axe.CONFIG_DEFAUT))
        self.c.update(accueil=True, langue="fr")
        self.c["rotors"][0].update(ip="127.0.0.1", port=self.boitier.port)

    def lancer(self):
        self.a = axe.Appli()
        self.addCleanup(lambda: self.a and self.a.quitter())
        return self.a

    def attendre(self, condition, duree=12):
        fin = time.monotonic() + duree
        while not condition():
            self.assertLess(time.monotonic(), fin, list(self.a.lignes))
            self.a.update()
            time.sleep(0.01)

    def test_antenne_bloquee(self):
        veille.enregistrer(self.chemin, json.dumps(self.c))
        a = self.lancer()
        p = a.rotors[0]
        self.attendre(lambda: p.az == 100)
        a.iconify()
        p.moteur.BLOCAGE, self.boitier.bloque[0] = 1, True
        p.aller(200)
        self.attendre(lambda: a.fen_alarme and a.fen_alarme.winfo_viewable() and self.sons)
        self.assertIn("NE BOUGE PLUS", a.fen_alarme.texte["text"])
        a.fen_alarme.stopper()
        self.assertIn("STOP", a.fen_alarme.suite["text"])
        a.fen_alarme.fermer()
        a.update()
        self.assertIsNone(a.fen_alarme)
        a.quitter()
        self.a = None
        jour, = os.listdir(os.path.join(self.dossier, "journaux"))
        texte = self.lire(os.path.join(self.dossier, "journaux", jour))
        for attendu in ("connecté à", "envoyé : M200", "NE BOUGE PLUS", "fermé"):
            self.assertIn(attendu, texte)

    def test_liaison_perdue(self):
        self.c["alarme"] = False
        veille.enregistrer(self.chemin, json.dumps(self.c))
        a = self.lancer()
        self.attendre(lambda: a.rotors[0].az == 100)
        self.boitier.fermer()
        self.attendre(lambda: a.fen_alarme)
        self.assertIn("LIAISON PERDUE", a.fen_alarme.texte["text"])
        self.assertEqual(self.sons, [])         # son coupe dans les options, fenetre gardee

    def test_reglages_abimes(self):
        for abime in ("", "\0" * 3000, json.dumps(self.c)[:900], "[]", None):
            with self.subTest(abime and abime[:10]):
                self.c["indicatif"] = "F4GOP"
                veille.enregistrer(self.chemin, json.dumps(self.c))
                if abime is None:
                    os.remove(self.chemin)
                else:
                    with open(self.chemin, "w") as f:
                        f.write(abime)
                a = self.lancer()
                self.assertEqual(a.config_["indicatif"], "F4GOP")
                self.assertEqual(a.config_["rotors"][0]["port"], self.boitier.port)
                self.assertIn("copie de secours", a.barre.texte["text"])
                a.quitter()
                self.a = None
                self.assertEqual(json.loads(self.lire(self.chemin))["indicatif"], "F4GOP")

    def test_tout_abime(self):
        for f in (self.chemin, self.secours):
            open(f, "w").close()
        with mock.patch.object(axe.messagebox, "showwarning") as m:
            a = self.lancer()
        self.assertEqual(m.call_count, 1)
        self.assertEqual(a.config_["indicatif"], "")


if __name__ == "__main__":
    unittest.main()
