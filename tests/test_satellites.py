"""Orbites, passages et suivi d'un satellite."""
import math
import os
import queue
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import AxeRotor_F4GOP as axe  # noqa: E402
import axerotor_satellites as sat  # noqa: E402
from test_elevation import Boitier  # noqa: E402

LIGNE = {"OBJECT_NAME": "ISS (ZARYA)", "EPOCH": "2026-12-24T03:12:45.250000", "MEAN_MOTION": "15.49", "ECCENTRICITY": ".0006",
         "INCLINATION": "51.63", "RA_OF_ASC_NODE": "120.5", "ARG_OF_PERICENTER": "80.25", "MEAN_ANOMALY": "279.9",
         "NORAD_CAT_ID": "25544", "BSTAR": ".00021"}
# Positions calculees avec le module "sgp4" de Brandon Rhodes, la reference : minutes, x, y, z (km)
REFERENCE = ((0, -3449.107, 5857.8283, -1.5416),
             (37, 610.3219, -5984.5286, 3154.5547),
             (1440, 2961.8802, -6119.7532, -41.3953),
             (14400, 1855.3129, 6524.0264, 467.9149))


def ligne(**autres):
    return dict(LIGNE, **autres)


class Orbites(unittest.TestCase):
    def test_reference(self):
        o = sat.Orbite(LIGNE)
        self.assertTrue(REFERENCE)
        for minutes, *lieu in REFERENCE:
            self.assertLess(math.dist(lieu, o.espace(o.epoque + 60 * minutes)), 0.001)

    def test_station(self):
        """Un satellite juste au-dessus de la station est au zenith."""
        o = sat.Orbite(LIGNE)
        for minutes in range(0, 90, 7):
            t = o.epoque + 60 * minutes
            lat, lon, haut = o.dessous(t)
            self.assertGreater(sat.Station(lat, lon).viser(o, t)[1], 89.9)
            self.assertTrue(350 < haut < 460, haut)
            az = sat.Station(lat - 5, lon).viser(o, t)[0]       # vu du sud : au nord
            self.assertLess(axe.ecart_angle(az, 0), 1)

    def test_passages(self):
        o, st = sat.Orbite(LIGNE), sat.Station(48.7, -0.6)
        tous = sat.passages(o, st, o.epoque)
        self.assertGreater(len(tous), 3)
        # Comparaison avec une recherche lente, toutes les 5 secondes
        vus, avant = [], False
        for k in range(0, 86400, 5):
            ici = st.viser(o, o.epoque + k)[1] > 0
            if ici and not avant:
                vus.append(o.epoque + k)
            avant = ici
        self.assertEqual(len(vus), len(tous))
        for t, p in zip(vus, tous):
            self.assertLess(abs(p.lever - t), 6)
            self.assertLess(abs(p.points[0][2]) + abs(p.points[-1][2]), 0.1)
        milieu = sat.passages(o, st, (tous[0].lever + tous[0].coucher) / 2)[0]      # passage en cours
        self.assertLess(abs(milieu.lever - tous[0].lever), 1)
        haut = sat.passages(o, st, o.epoque, mini=30)
        self.assertEqual(len(haut), sum(p.maxi >= 30 for p in tous))

    def test_csv(self):
        lignes = [LIGNE, ligne(NORAD_CAT_ID="100123", OBJECT_NAME="NEUF"), ligne(NORAD_CAT_ID="3", MEAN_MOTION="1.0027"),
                  ligne(NORAD_CAT_ID="4", MEAN_MOTION="?"), ligne(NORAD_CAT_ID="6", ECCENTRICITY="nan")]
        texte = "\r\n".join([",".join(LIGNE)] + [",".join(l.values()) for l in lignes])
        lus = sat.lire_csv(texte)
        self.assertEqual(sorted(lus), [25544, 100123])      # trop haut, illisibles : ignores
        with tempfile.TemporaryDirectory() as d:
            chemin = os.path.join(d, "o.csv")
            self.assertEqual(sat.relire(chemin), ({}, 0))
            sat.ecrire(chemin, lus)
            relus, t = sat.relire(chemin)
            self.assertEqual(sorted(relus), sorted(lus))
            self.assertLess(abs(t - time.time()), 60)
            self.assertEqual(relus[25544].espace(1.8e9), lus[25544].espace(1.8e9))
        self.assertEqual(sat.lire_csv("<html>panne</html>"), {})
        self.assertEqual([sat.nom_court(n) for n in ("OSCAR 7 (AO-7)", "ISS (ZARYA)", "SAUDISAT 1C (SO-50)", "RS-44")],
                         ["AO-7", "ZARYA", "SO-50", "RS-44"])

    @unittest.skipUnless(os.environ.get("AXEROTOR_ORBITES"), "Internet, a la demande seulement")
    def test_celestrak(self):
        d = sat.telecharger([n for n, _, _ in sat.CONNUS])
        print("%d orbites" % len(d))
        for n, nom, _ in sat.CONNUS:
            print(n, nom, "ABSENT" if n not in d else "%s, orbite de %.1f jours, %d km" % (
                d[n].nom, (time.time() - d[n].epoque) / 86400, d[n].dessous(time.time())[2]))
        self.assertGreater(len(d), 20)
        self.assertLess(abs(time.time() - d[25544].epoque), 5 * 86400)
        self.assertTrue(350 < d[25544].dessous(time.time())[2] < 460)


class FauxPassage:
    """Azimuts et elevations donnes, sans orbite. Dure 'duree' secondes, a partir de maintenant + attente."""
    numero = 1

    def __init__(self, points, duree=5.0, attente=0.0):
        self.lever = time.time() + attente
        self.coucher, self.orbite, self.station, self.lus = self.lever + duree, None, self, points
        self.points = [(self.lever + duree * k / (len(points) - 1),) + p for k, p in enumerate(points)]

    def viser(self, orbite, heure):
        x = (heure - self.lever) / (self.coucher - self.lever) * (len(self.lus) - 1)
        k = min(len(self.lus) - 2, int(x))
        (a, b), (c, d) = self.lus[k:k + 2]
        return (a + ((c - a + 180) % 360 - 180) * (x - k)) % 360, b + (d - b) * (x - k)


class FausseAppli:
    simulation, centre = False, (48.0, -1.0)

    def __init__(self):
        self.etat_udp, self.journal = [None], queue.Queue()

    def enregistrer(self):
        pass


class Suivi(unittest.TestCase):
    def ouvrir(self, **options):
        self.b = Boitier("B", elevation=options.get("elevation", True))
        self.addCleanup(self.b.fermer)
        r = dict(axe.ROTOR_DEFAUT, **dict(dict(nom="G-5500", ip="127.0.0.1", port=self.b.port, protocole="GS-232B",
                                               elevation=True, el_max=180), **options))
        self.p = axe.Rotor(FausseAppli(), 0)
        self.p.appliquer(r)
        self.m = self.p.moteur = axe.LiaisonReelle(r, self.p.appli.journal)
        self.addCleanup(self.m.fermer)
        self.attendre(self.p.pret)

    def attendre(self, condition, duree=8):
        fin = time.monotonic() + duree
        while not condition():
            self.assertLess(time.monotonic(), fin, (self.b.recus, self.m.etat(), self.m.el))
            time.sleep(0.02)
            self.p.rafraichir()

    def suivre(self, passage, avance=0, fin="Rester"):
        self.p.suivre(axe.Poursuite(self.p, passage, "ISS", avance, fin))
        return self.p.suivi

    def test_suit_puis_parking(self):
        self.ouvrir()
        self.suivre(FauxPassage([(110, 0), (130, 40), (150, 0)], 8), fin="Parking")
        self.attendre(lambda: self.m.el and self.m.el > 25)
        self.assertLess(axe.ecart_angle(self.m.az, self.p.suivi.pointer(time.time())[0]), 12)
        self.attendre(lambda: self.p.suivi is None, 12)
        self.attendre(lambda: self.b.recus[-1] == "W000 000")
        self.assertGreater(len(self.b.recus), 8)
        self.assertLess(len(self.b.recus), 45)              # pas un ordre a chaque instant

    def test_attend_le_lever(self):
        self.ouvrir()
        self.suivre(FauxPassage([(120, 0), (130, 20)], 30, attente=62), avance=1)
        time.sleep(0.8)
        self.p.rafraichir()
        self.assertEqual(self.b.recus, [])                  # trop tot
        self.assertIn("Attend", axe.fr(self.p.texte_info))
        self.attendre(lambda: self.b.recus == ["W120 000"])

    def test_stop_et_ordre_a_la_main(self):
        self.ouvrir()
        for action in (self.p.stop, lambda: self.p.aller(100), lambda: self.p.elever(20), lambda: self.p.pas(1),
                       self.p.parquer, lambda: self.p.ordre_logiciel({"azimut": 95.0}),
                       lambda: self.p.ordre_logiciel({"stop": True})):
            suivi = self.suivre(FauxPassage([(120, 0), (200, 80)], 20))
            self.attendre(lambda: suivi.vise)
            action()
            self.assertIsNone(self.p.suivi)
            self.p.stop()
            time.sleep(0.2)
            n = len(self.b.recus)
            fin = time.monotonic() + 1
            while time.monotonic() < fin:
                self.p.rafraichir()
                time.sleep(0.02)
            self.assertEqual(len(self.b.recus), n)          # plus aucun ordre

    def test_alarme(self):
        self.ouvrir()
        self.m.BLOCAGE, self.b.bloque[1] = 5, True
        self.suivre(FauxPassage([(100, 30), (140, 80)], 30))
        self.attendre(lambda: self.m.alarme, 12)
        self.attendre(lambda: self.p.suivi is None)
        n = len(self.b.recus)
        time.sleep(1)
        self.p.rafraichir()
        self.assertLessEqual(len([q for q in self.b.recus[n:] if q != "S"]), 0)
        self.assertIn("BLOQUÉE", self.m.alarme)             # l'alarme reste affichee
        self.suivre(FauxPassage([(100, 30), (140, 80)], 30))        # une nouvelle demande repart
        self.assertEqual(self.m.alarme, "")

    def test_liaison_perdue(self):
        self.ouvrir()
        suivi = self.suivre(FauxPassage([(100, 10), (102, 12)], 60))
        suivi.PERDU = 0.5
        self.attendre(lambda: suivi.vise and not self.m.tourne)
        self.b.fermer()
        self.attendre(lambda: self.p.suivi is None, 10)

    def test_pc_endormi(self):
        self.ouvrir()
        suivi = self.suivre(FauxPassage([(100, 10), (110, 10)], 20), fin="Parking")
        self.attendre(lambda: self.b.recus)
        n = len(self.b.recus)
        self.assertFalse(suivi.avancer(time.time() + 3600))
        time.sleep(0.3)
        self.assertEqual(len(self.b.recus), n)              # pas de parking une heure apres

    def test_butee(self):
        """Un passage par le nord : par-dessus la tete avec 180 degres d'elevation, sinon un tour."""
        self.ouvrir()
        nord = FauxPassage([(300, 0), (0, 30), (60, 0)], 60)
        suivi = self.suivre(nord)
        self.assertTrue(suivi.retourne and not suivi.franchit)
        az, el = suivi.pointer(nord.lever + 30)
        self.assertLess(axe.ecart_angle(az, 180) + abs(el - 150), 0.1)
        self.assertFalse(self.suivre(FauxPassage([(60, 0), (180, 30), (300, 0)])).retourne)
        reste = FauxPassage([(300, 0), (0, 30), (60, 0)], 60, attente=-40)      # le nord est deja passe
        self.assertFalse(self.suivre(reste).retourne)
        self.p.reglages["el_max"] = 90
        suivi = self.suivre(nord)
        self.assertTrue(not suivi.retourne and suivi.franchit)
        self.p.reglages["butee"] = "Sud"
        self.assertFalse(self.suivre(nord).franchit)

    def test_azimut_seul(self):
        self.ouvrir(elevation=False)
        self.suivre(FauxPassage([(110, 0), (125, 40)], 3))
        self.attendre(lambda: self.p.suivi is None)
        self.assertTrue(all(q.startswith("M") for q in self.b.recus), self.b.recus)
        self.assertGreater(len(self.b.recus), 2)


if __name__ == "__main__":
    unittest.main()
