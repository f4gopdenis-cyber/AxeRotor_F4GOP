"""Correction Doppler : calculs, dialogue CI-V avec une IC-9700 fictive, pilote."""
import math
import os
import sys
import threading
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))
import axerotor_radio as radio  # noqa: E402

RS44 = radio.FREQUENCES[44909]
SO50 = radio.FREQUENCES[27607]


class Droite:
    """Un satellite qui passe en ligne droite a 7 km/s, au plus pres (800 km) a t = 1000."""
    numero = 44909

    def terre(self, t):
        return 7.0 * (t - 1000), 800.0, 0.0


class Passage:
    lever, coucher, numero, orbite = 700, 1300, 44909, Droite()

    class station:
        ici = (0, 0, 0)


class Capricieux(radio.LienFictif):
    """Repond avec l'echo, des annonces de la radio, et en petits morceaux."""

    def __init__(self):
        super().__init__(echo=True)

    def envoyer(self, octets):
        self.sortie += b"\xfe\xfe\x00\xa2\x00" + radio.coder(145000000) + b"\xfd"
        super().envoyer(octets)

    def recevoir(self):
        r, self.sortie = self.sortie[:3], self.sortie[3:]
        return r


class Calculs(unittest.TestCase):
    def test_tables(self):
        for f in radio.FREQUENCES.values():
            radio.verifier(f)
        radio.verifier((0, 0, 145800000, 145800000, "FM", False, 0))
        for faux in ((145825000, 145825000, 145825000, 145825000, "FM", False, 0), (1, 1, 145800000, 145800000, "FM", False, 0),
                     (145995000, 145935000, 435610000, 435670000, "SSB", True, 0), (145e6, 145e6, 435e6, 435e6, "FM", False, 0), None):
            self.assertRaises(ValueError, radio.verifier, faux)

    def test_doppler(self):
        v = radio.vitesse(Droite(), Passage.station, 700)
        self.assertAlmostEqual(v, -7000 * 2100 / math.hypot(2100, 800), delta=1)
        self.assertAlmostEqual(radio.vitesse(Droite(), Passage.station, 1000), 0, delta=0.01)
        recu, emis = radio.corriger(435640000, 145965000, v)
        self.assertGreater(recu, 435640000)         # il approche : on recoit plus haut
        self.assertLess(emis, 145965000)            # et on emet plus bas
        self.assertAlmostEqual((recu - 435640000) / (145965000 - emis), 435.64 / 145.965, places=3)

    def test_en_face(self):
        self.assertEqual(radio.en_face(RS44, 435610000), 145995000)
        self.assertEqual(radio.en_face(RS44, 435670000), 145935000)
        self.assertEqual(radio.en_face(RS44, 435600000), 145995000)     # hors bande : au bord
        self.assertEqual(radio.en_face(SO50, 436800000), 145850000)

    def test_octets(self):
        self.assertEqual(radio.coder(145990000).hex(), "0000994501")
        self.assertEqual(radio.decoder(radio.coder(1296123450)), 1296123450)


class Liaison(unittest.TestCase):
    def test_capricieuse(self):
        r = radio.IC9700(Capricieux())
        r.mettre_satellite(True)
        self.assertTrue(r.satellite())
        r.installer(435640000, 145965000)
        r.modes(RS44)
        self.assertEqual(r.lien.freq, [435640000, 145965000])
        self.assertEqual(r.lien.mode, [1, 0])       # USB en reception, LSB en emission
        self.assertEqual(r.lien.choisie, 0)

    def test_tonalite(self):
        r = radio.IC9700(radio.LienFictif())
        r.modes(SO50)
        self.assertEqual((r.lien.ton, r.lien.ton_mis, r.lien.mode), (670, True, [5, 5]))
        r.modes(RS44)
        self.assertFalse(r.lien.ton_mis)

    def test_refus(self):
        r = radio.IC9700(radio.LienFictif())
        self.assertRaises(radio.Refus, r.regler, 1, 29400000)
        r.mettre_satellite(True)
        self.assertRaises(radio.Refus, r.regler, 1, 145900000)      # meme bande que MAIN
        self.assertEqual(r.lien.choisie, 0)

    def test_muette(self):
        r = radio.IC9700(radio.LienFictif())
        r.ATTENTE, r.lien.repondre = 0.05, lambda c: b"\x99"
        self.assertRaises(OSError, r.frequence)

    def test_essai(self):
        for satellite in (False, True):
            lien = radio.LienFictif()
            lien.freq, lien.mode, lien.satellite = [145500000, 433500000], [5, 1], satellite
            etapes = radio.essayer(radio.IC9700(lien))
            self.assertTrue(all(e[1] for e in etapes), etapes)
            self.assertEqual((lien.freq, lien.mode, lien.satellite, lien.choisie), ([145500000, 433500000], [5, 1], satellite, 0))

    def test_essai_inversee(self):
        """Une radio qui ignore le choix de la bande SUB est reperee."""
        lien = radio.LienFictif()
        vrai = lien.repondre
        lien.repondre = lambda c: b"\xfb" if c == b"\x07\xd2\x01" else vrai(c)
        self.assertFalse(all(e[1] for e in radio.essayer(radio.IC9700(lien))))

    def test_essai_en_emission(self):
        lien = radio.LienFictif()
        lien.emet = True
        self.assertEqual(radio.essayer(radio.IC9700(lien)), [("emission", False, "")])
        self.assertEqual(lien.recus, [b"\x1c\x00"])


class Pilotage(unittest.TestCase):
    def setUp(self):
        self.t, self.lien, self.dits = 700.0, radio.LienFictif(), []

    def pilote(self, f=RS44, **options):
        p = radio.Pilote("X", 0, Passage(), f, (50, 500), dire=lambda e, d: self.dits.append(e), horloge=lambda: self.t,
                         ouvrir=lambda *a: radio.IC9700(self.lien), **options)
        return p, radio.IC9700(self.lien)

    def test_passage_entier(self):
        p, r = self.pilote()
        self.assertTrue(p.demarrer(r))
        for self.t in range(700, 1301, 2):
            self.assertTrue(p.tour(r))
            v = radio.vitesse(Droite(), Passage.station, self.t)
            recu, emis = radio.corriger(435640000, 145965000, v)
            self.assertLess(abs(self.lien.freq[0] - recu), 60)
            self.assertLess(abs(self.lien.freq[1] - emis), 60)
        self.t = 1301
        self.assertFalse(p.tour(r))
        self.assertEqual(self.dits, ["actif", "fini"])
        # Jamais d'ordre d'emission
        self.assertFalse([c for c in self.lien.recus if c[:2] == b"\x1c\x00" and len(c) > 2])

    def test_bouton(self):
        """L'OM monte la reception de 5 kHz : l'emission descend d'autant (bande inversee)."""
        p, r = self.pilote()
        self.t = 1000
        p.demarrer(r)
        avant = list(self.lien.freq)
        self.lien.freq[0] += 5000
        p.tour(r)
        self.assertEqual(self.lien.freq[0], avant[0] + 5000)
        self.assertAlmostEqual(self.lien.freq[1], avant[1] - 5000, delta=10)
        self.assertAlmostEqual(p.sol, 435645000, delta=10)

    def test_bouton_fm(self):
        p, r = self.pilote(SO50)
        self.t = 1000
        p.demarrer(r)
        self.lien.freq[0] += 5000
        p.tour(r)
        self.assertEqual(self.lien.freq, [436800000, 145850000])

    def test_lecture_etrange(self):
        """Une frequence lue hors de la bande du satellite ne deplace rien."""
        p, r = self.pilote()
        self.t = 1000
        p.demarrer(r)
        r.frequence = lambda: 145965000
        p.tour(r)
        self.assertEqual(p.sol, 435640000)
        self.assertEqual(self.lien.freq, [435640000, 145965000])

    def test_calage(self):
        p, r = self.pilote(calage=300)
        self.t = 1000
        p.demarrer(r)
        self.assertEqual(self.lien.freq, [435640000, 145965300])
        p.calage = 200
        p.tour(r)
        self.assertEqual(self.lien.freq[1], 145965200)

    def test_pas_pendant_l_emission(self):
        self.lien.emet = True
        p, r = self.pilote()
        self.assertFalse(p.demarrer(r))
        self.assertEqual(self.lien.recus, [b"\x1c\x00"])

    def attendre(self, condition):
        fin = time.monotonic() + 5
        while not condition() and time.monotonic() < fin:
            time.sleep(0.02)
        self.assertTrue(condition())

    def test_fil(self):
        """Le mode d'avant revient a l'arret."""
        p, _ = self.pilote()
        p.start()
        self.attendre(lambda: p.etat == "actif")
        self.assertTrue(self.lien.satellite)
        p.arreter()
        p.join(3)
        self.assertFalse(self.lien.satellite)

    def test_mode_coupe_par_l_om(self):
        """Mode satellite coupe sur la radio : plus aucun ordre."""
        p, _ = self.pilote()
        p.start()
        self.attendre(lambda: p.etat == "actif")
        self.lien.satellite = False
        self.attendre(lambda: not p.is_alive())
        self.assertEqual(self.dits, ["actif", "coupe"])
        self.assertEqual(self.lien.recus[-1], b"\x16\x5a")

    def test_cable_debranche(self):
        p, _ = self.pilote()
        vrai = self.lien.envoyer

        def casse(octets):
            raise OSError("debranche")
        p.fin.wait = lambda s, attendre=threading.Event().wait: attendre(min(s, 0.05))
        p.start()
        self.attendre(lambda: p.etat == "actif")
        self.lien.envoyer = casse
        self.attendre(lambda: p.etat == "panne")
        self.lien.envoyer = vrai
        self.attendre(lambda: p.etat == "actif")
        p.arreter()
        p.join(3)
        self.assertFalse(self.lien.satellite)


@unittest.skipIf(os.name == "nt" or radio.serial is None, "port serie virtuel : Linux")
class PortSerie(unittest.TestCase):
    def test_vrai_port(self):
        import pty
        import tty
        maitre, esclave = pty.openpty()
        tty.setraw(maitre)
        tty.setraw(esclave)
        lien, fin = radio.LienFictif(echo=True), threading.Event()

        def radio_fictive():
            tampon = b""
            while not fin.is_set():
                try:
                    tampon += os.read(maitre, 64)
                except OSError:
                    return
                while b"\xfd" in tampon:
                    trame, tampon = tampon.split(b"\xfd", 1)
                    lien.envoyer(trame + b"\xfd")
                    os.write(maitre, lien.recevoir())
        threading.Thread(target=radio_fictive, daemon=True).start()
        r = radio.ouvrir(os.ttyname(esclave))
        self.assertFalse(r.lien.s.dtr or r.lien.s.rts)
        self.assertTrue(all(e[1] for e in radio.essayer(r)))
        r.fermer()
        fin.set()


if __name__ == "__main__":
    unittest.main()
