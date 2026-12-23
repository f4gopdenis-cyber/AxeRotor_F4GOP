"""Rotor azimut + elevation : boitiers GS-232A, GS-232B et rotctl fictifs, par le reseau."""
import os
import queue
import socket
import sys
import threading
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))
import AxeRotor_F4GOP as axe  # noqa: E402


class Boitier(threading.Thread):
    """G-5500 fictif derriere une interface GS-232 (Yaesu ou ERC) ou rotctl."""

    def __init__(self, genre, elevation=True):
        super().__init__(daemon=True)
        self.genre, self.elevation = genre, elevation
        self.pos, self.but, self.recus = [100.0, 10.0], [100.0, 10.0], []
        self.bloque, self.fin = [False, False], False
        self.s = socket.create_server(("127.0.0.1", 0))
        self.port = str(self.s.getsockname()[1])
        self.start()

    def run(self):
        while not self.fin:
            try:
                c, _ = self.s.accept()
            except OSError:
                return
            threading.Thread(target=self.servir, args=(c,), daemon=True).start()

    def servir(self, c):
        c.settimeout(0.02)
        tampon, t = b"", time.monotonic()
        fin = b"\n" if self.genre == "rotctl" else b"\r"
        while not self.fin:
            try:
                recu = c.recv(256)
                if not recu:
                    return
                tampon += recu
            except socket.timeout:
                pass
            except OSError:
                return
            dt, t = time.monotonic() - t, time.monotonic()
            for k in (0, 1):
                if not self.bloque[k]:
                    ecart = self.but[k] - self.pos[k]
                    self.pos[k] += max(-30 * dt, min(30 * dt, ecart))
            while fin in tampon:
                ligne, tampon = tampon.split(fin, 1)
                reponse = self.repondre(ligne.decode("ascii", "replace").strip())
                if reponse:
                    c.sendall(reponse.encode())
        c.close()

    def repondre(self, q):
        az, el = (round(v) for v in self.pos)
        if q not in ("C", "C2", "p") and not q.startswith("\x02"):      # questions de la recherche
            self.recus.append(q)
        if q == "S":
            self.but = list(self.pos)
        if self.genre == "rotctl":
            if q == "p":
                return "%.2f\n%.2f\n" % tuple(self.pos)
            if q.startswith("P "):
                self.but = [float(v) for v in q.split()[1:]]
            return "RPRT 0\n"
        if q.startswith("W"):
            self.but = [int(v) for v in q[1:].split()]
        elif q.startswith("M"):
            self.but[0] = int(q[1:])
        elif q == "C" or q == "C2" and not self.elevation:
            return ("+0%03d\r\n" if self.genre == "A" else "AZ=%03d\r\n") % az
        elif q == "C2":
            return ("+0%03d+0%03d\r\n" if self.genre == "A" else "AZ=%03d  EL=%03d\r\n") % (az, el)
        return ""

    def fermer(self):
        self.fin = True
        self.s.close()


class FausseAppli:
    simulation, centre = False, (48.0, -1.0)

    def __init__(self):
        self.etat_udp = [None]

    def enregistrer(self):
        pass


class Elevation(unittest.TestCase):
    def ouvrir(self, genre, **options):
        self.boitier = Boitier(genre)
        self.addCleanup(self.boitier.fermer)
        self.r = dict(axe.ROTOR_DEFAUT, nom="G-5500", ip="127.0.0.1", port=self.boitier.port, elevation=True,
                      el_max=180, **options)
        self.r["protocole"], _, az = axe.detecter(self.r)
        self.assertEqual(az, 100)
        self.p = axe.Rotor(FausseAppli(), 0)
        self.p.appliquer(self.r)
        classe = axe.LiaisonHamlib if self.r["protocole"] == axe.ROTCTL else axe.LiaisonReelle
        self.m = self.p.moteur = classe(self.r, queue.Queue())
        self.addCleanup(self.m.fermer)
        self.attendre(lambda: self.m.el == 10)

    def attendre(self, condition, duree=6):
        fin = time.monotonic() + duree
        while not condition():
            self.assertLess(time.monotonic(), fin, (self.boitier.recus, self.m.etat(), self.m.el))
            time.sleep(0.02)
            self.p.rafraichir()

    def test_lecture(self):
        for ligne, el in (("+0123+0045", 45), ("AZ=123  EL=045", 45), ("AZ=123 EL=180", 180), ("+0123", None),
                          ("AZ=123", None), ("+0123+0999", None)):
            self.assertEqual(axe.lire_elevation(ligne), el, ligne)
            self.assertEqual(axe.lire_reponse(ligne)[0], 123, ligne)
        for texte, v in (("290/45", (290, 45)), ("290 45", (290, 45)), ("/45", (None, 45)), ("290", None),
                         ("361/2", None), ("10/181", None), ("F4GOP/45", None)):
            self.assertEqual(axe.lire_azel(texte), v, texte)

    def test_gs232(self):
        for genre in "AB":
            with self.subTest(genre):
                self.ouvrir(genre)
                self.assertEqual(self.r["protocole"], "GS-232" + genre)
                self.p.aller(120, 40)
                self.attendre(lambda: not self.m.tourne and self.m.az == 120 and self.m.el == 40)
                self.p.elever(20)               # l'azimut ne change pas
                self.attendre(lambda: not self.m.tourne and self.m.el == 20)
                self.p.aller(110)               # l'elevation ne change pas
                self.attendre(lambda: not self.m.tourne and self.m.az == 110)
                self.assertEqual(self.boitier.recus, ["W120 040", "W120 020", "M110"])

    def test_deux_ordres_de_suite(self):
        self.ouvrir("B")
        self.p.elever(50)
        self.p.aller(150)
        self.attendre(lambda: not self.m.tourne and self.m.el == 50 and self.m.az == 150)

    def test_stop_et_limites(self):
        self.ouvrir("A")
        self.p.aller(200, 100)
        self.attendre(lambda: self.m.el > 15)
        self.p.stop()
        self.attendre(lambda: "S" in self.boitier.recus)
        self.assertFalse(self.m.tourne)
        self.r["el_max"], n = 90, len(self.boitier.recus)
        self.p.aller(10, 91)
        self.p.elever(95)
        time.sleep(0.4)
        self.assertEqual(len(self.boitier.recus), n)

    def test_elevation_bloquee(self):
        self.ouvrir("B")
        self.m.BLOCAGE, self.boitier.bloque[1] = 1.5, True
        fin = time.monotonic() + 5
        k = 0
        self.p.elever(60)
        while not self.m.alarme and time.monotonic() < fin:      # meme avec des ordres repetes
            k += 1
            self.p.aller(100 + k, 60 + k % 5)
            time.sleep(0.2)
        self.assertIn("BLOQUÉE", self.m.alarme)
        self.attendre(lambda: "S" in self.boitier.recus)

    def test_elevation_perdue(self):
        self.ouvrir("B")
        self.p.elever(170)
        self.attendre(lambda: self.m.el > 12)
        self.boitier.elevation = False
        self.attendre(lambda: "S" in self.boitier.recus, 8)
        self.assertIn("PERDUE", self.m.alarme)

    def test_rotctl(self):
        self.ouvrir("rotctl")
        self.assertEqual(self.r["protocole"], axe.ROTCTL)
        self.p.aller(120, 40)
        self.attendre(lambda: not self.m.tourne and self.m.az == 120 and self.m.el == 40)
        self.p.elever(30)
        self.attendre(lambda: not self.m.tourne and self.m.el == 30)
        self.p.aller(110)
        self.attendre(lambda: not self.m.tourne and self.m.az == 110)
        self.assertEqual(self.boitier.recus[0], "P 120 40")
        self.assertEqual(self.m.el, 30)

    def test_boitier_sans_elevation(self):
        b = Boitier("B", elevation=False)
        self.addCleanup(b.fermer)
        r = dict(axe.ROTOR_DEFAUT, ip="127.0.0.1", port=b.port, elevation=True)
        with self.assertRaises(OSError) as e:
            axe.detecter(r)
        self.assertIn("azimut", str(e.exception))
        self.assertEqual(axe.detecter(dict(r, elevation=False))[0], "GS-232B")

    def test_azimut_seul_inchange(self):
        """Sans elevation, le boitier recoit exactement les memes ordres qu'avant."""
        self.boitier = Boitier("A")
        self.addCleanup(self.boitier.fermer)
        r = dict(axe.ROTOR_DEFAUT, nom="G-450", ip="127.0.0.1", port=self.boitier.port)
        self.p = axe.Rotor(FausseAppli(), 0)
        self.p.appliquer(r)
        self.m = self.p.moteur = axe.LiaisonReelle(r, queue.Queue())
        self.addCleanup(self.m.fermer)
        self.assertEqual(self.m.question, b"C\r")
        self.attendre(lambda: self.m.az == 100)
        self.p.aller(130, None)
        self.attendre(lambda: not self.m.tourne and self.m.az == 130)
        self.p.parquer()
        self.p.elever(20)
        self.attendre(lambda: len(self.boitier.recus) == 2)
        self.assertEqual(self.boitier.recus, ["M130", "M000"])

    def test_ordres_udp(self):
        o = axe.lire_ordre_udp("<PST><AZIMUTH>85</AZIMUTH><ELEVATION>23.4</ELEVATION></PST>")
        self.assertEqual(o, {"azimut": 85.0, "elevation": 23.4})
        self.assertEqual(axe.lire_ordre_udp("<PST>EL?</PST>"), {"elevation?": True})
        self.ouvrir("B")
        self.p.ordre_logiciel(o)
        self.attendre(lambda: not self.m.tourne and self.m.el == 23)
        self.p.ordre_logiciel({"elevation": -12.0})     # satellite couche : attendre a la limite basse
        self.attendre(lambda: not self.m.tourne and self.m.el == 0)
        self.assertEqual(self.boitier.recus, ["W085 023", "W085 000"])


if __name__ == "__main__":
    unittest.main()
