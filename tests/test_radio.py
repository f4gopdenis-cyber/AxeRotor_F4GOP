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


class Kenwood(unittest.TestCase):
    def test_essai(self):
        for satellite in (False, True):
            lien = radio.LienFictifTS()
            lien.freq, lien.mode, lien.satellite = [145500000, 433500000], ["4", "2"], satellite
            etapes = radio.essayer(radio.TS2000(lien))
            self.assertTrue(all(e[1] for e in etapes), etapes)
            self.assertEqual((lien.freq, lien.mode, lien.satellite, lien.controle), ([145500000, 433500000], ["4", "2"], satellite, 0))

    def test_modes(self):
        r = radio.TS2000(radio.LienFictifTS())
        r.mettre_satellite(True)
        r.modes(SO50)
        self.assertEqual((r.lien.mode, r.lien.ton, r.lien.ton_mis, r.lien.controle), (["4", "4"], "01", True, 0))
        r.modes(RS44)
        self.assertEqual((r.lien.mode, r.lien.ton_mis, r.lien.controle), (["2", "1"], False, 0))

    def test_etats(self):
        r = radio.TS2000(radio.LienFictifTS())
        self.assertFalse(r.emet())
        r.lien.emet = True
        self.assertTrue(r.emet())
        r.saluer()
        r.lien.repondre = lambda c: "ID021;"        # un autre Kenwood
        self.assertRaises(OSError, r.saluer)
        r.lien.repondre = lambda c: "?;"
        r.ATTENTE = 0.05
        self.assertRaises(radio.Refus, r.regler, 0, 145000000)

    def test_tonalites(self):
        self.assertEqual((len(radio.TONS), radio.TONS[7], radio.TONS[21], radio.TONS[-1]), (38, 885, 1413, 2503))


class Autres(unittest.TestCase):
    """Les radios ajoutees apres l'IC-9700 et le TS-2000, toutes imaginaires."""
    SPLIT = "IC-7110", "IC-7100", "IC-7000", "FT-991A", "FTX-1"

    def etat(self, lien):
        return ([list(v) if isinstance(v, list) else v for v in (lien.freq, lien.mode, lien.satellite)]
                + [getattr(lien, "choisie", 0)])

    def test_essai(self):
        for nom, genre in radio.MODELES.items():
            for satellite in (False, True):
                lien = genre.fictif()
                icom = isinstance(lien, radio.LienFictif)
                lien.freq, lien.mode, lien.satellite = [145500000, 433500000], [5, 1] if icom else ["4", "2"], satellite
                avant, etapes = self.etat(lien), radio.essayer(genre(lien))
                self.assertTrue(len(etapes) >= 3 and all(e[1] for e in etapes), (nom, etapes))
                if nom == "IC-7000":            # son split ne se lit pas : il est coupe
                    avant[2] = False
                self.assertEqual(self.etat(lien), avant, nom)

    def test_essai_ondes_courtes(self):
        for nom in self.SPLIT + ("IC-905",):
            genre = radio.MODELES[nom]
            lien = genre.fictif()
            lien.freq = [14200000, 7100000]
            self.assertTrue(all(e[1] for e in radio.essayer(genre(lien))), nom)
            self.assertEqual(lien.freq, [14200000, 7100000], nom)

    def test_modes(self):
        for nom, genre in radio.MODELES.items():
            if genre.RECEPTION_SEULE:
                continue
            lien = genre.fictif()
            r = genre(lien)
            r.preparer()
            r.mettre_satellite(True)
            r.installer(435640000, 145965000)
            r.modes(RS44)
            self.assertEqual((lien.freq, [int(m) for m in lien.mode]),
                             ([435640000, 145965000], [1, 0] if isinstance(lien, radio.LienFictif) else [2, 1]), nom)

    def test_tonalite_yaesu(self):
        for nom, marche in (("FT-991A", "2"), ("FTX-1", "1")):
            genre = radio.MODELES[nom]
            r = genre(genre.fictif())
            r.installer(436795000, 145850000)
            r.modes(SO50)
            self.assertEqual((r.lien.tons[1], r.lien.tons_mis), ("000", ["0", marche]), nom)
            r.modes(RS44)
            self.assertEqual(r.lien.tons_mis, ["0", "0"])
        self.assertEqual((len(radio.TONS_YAESU), radio.TONS_YAESU[12], radio.TONS_YAESU[49]), (50, 1000, 2541))

    def test_decalage_relais(self):
        """Un IC-7100 regle pour un relais (DUP-) retrouve son decalage."""
        lien = radio.LienFictifSplit()
        lien.decalage = 0x11
        self.assertTrue(all(e[1] for e in radio.essayer(radio.IC7100(lien))))
        self.assertEqual((lien.satellite, lien.decalage & 0x10), (False, 0x10))

    def test_pendant_l_emission(self):
        """En split, quand l'OM parle : seule l'emission est corrigee, et la reception n'est pas touchee."""
        for nom in self.SPLIT:
            genre = radio.MODELES[nom]
            lien = genre.fictif()
            p, t = radio.Pilote("X", 0, Passage(), RS44, (50, 500), horloge=lambda: t[0]), [990]
            r = genre(lien)
            self.assertTrue(p.demarrer(r))
            recu, emis = lien.freq
            lien.emet, t[0] = True, 1010
            self.assertTrue(p.tour(r))
            self.assertEqual(lien.freq[0], recu, nom)
            self.assertGreater(lien.freq[1], emis + 50, nom)
            lien.emet = False
            p.tour(r)
            self.assertLess(lien.freq[0], recu - 100, nom)

    def test_micro_lache(self):
        """Le micro est lache juste avant l'ordre : la reception revient a sa frequence."""
        r = radio.IC7100(radio.LienFictifSplit())
        r.mettre_satellite(True)
        r.installer(435640000, 145965000)
        reponses = [True, False, False]
        r.emet = lambda: reponses.pop(0) if reponses else False
        r.regler(1, 145966000)
        self.assertEqual(r.lien.freq, [435640000, 145966000])

    def test_reception_seule(self):
        lien = radio.LienFictif905()
        p = radio.Pilote("X", 0, Passage(), RS44, (50, 500), horloge=lambda: 1000)
        r = radio.IC905(lien)
        self.assertTrue(p.demarrer(r) and p.tour(r))
        self.assertEqual((lien.freq, lien.satellite, p.emis), ([435640000, 435000000], False, None))

    def test_jamais_d_emission(self):
        interdits = lambda c: c[:2] == b"\x1c\x00" and len(c) > 2 if isinstance(c, bytes) else c in ("TX1", "TX2", "ST1", "MX1")
        for nom, genre in radio.MODELES.items():
            lien = genre.fictif()
            radio.essayer(genre(lien))
            p = radio.Pilote("X", 0, Passage(), SO50, (50, 500), horloge=lambda: 1000)
            r = genre(lien)
            p.demarrer(r)
            p.tour(r)
            self.assertFalse([c for c in lien.recus if interdits(c) or nom == "TS-2000" and c == "TX"], nom)

    def test_mauvaise_radio(self):
        lien = radio.LienFictifFTX1()
        self.assertRaises(OSError, radio.FT991(lien).saluer)

    def test_port_standard(self):
        """Le second port des Yaesu peut faire emettre : il n'est jamais ouvert."""
        vrai, radio.port_standard = radio.port_standard, lambda port: True
        try:
            self.assertRaisesRegex(OSError, "Standard", radio.ouvrir, "COM5", 0, "FT-991A")
        finally:
            radio.port_standard = vrai


class Pilotage(unittest.TestCase):
    GENRE, EMISSION, LECTURE = radio.IC9700, b"\x1c\x00", b"\x16\x5a"

    def setUp(self):
        self.t, self.lien, self.dits = 700.0, self.GENRE.fictif(), []

    def pilote(self, f=RS44, **options):
        p = radio.Pilote("X", 0, Passage(), f, (50, 500), dire=lambda e, d: self.dits.append(e), horloge=lambda: self.t,
                         ouvrir=lambda *a: self.GENRE(self.lien), **options)
        return p, self.GENRE(self.lien)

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
        self.assertFalse([c for c in self.lien.recus if c[:2] in (b"\x1c\x00", "TX") and len(c) > len(self.EMISSION)
                          or c == "TX" and self.EMISSION != "TX"])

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
        self.assertEqual(self.lien.recus, [self.EMISSION])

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
        self.assertEqual(self.lien.recus[-1], self.LECTURE)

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


class PilotageKenwood(Pilotage):
    GENRE, EMISSION, LECTURE = radio.TS2000, "IF", "SA"


class Pilotage9100(Pilotage):
    GENRE = radio.IC9100


class Pilotage910(Pilotage):
    GENRE, LECTURE = radio.IC910, b"\x1a\x07"


class Pilotage7110(Pilotage):
    GENRE, LECTURE = radio.IC7110, b"\x0f"


class Pilotage7100(Pilotage):
    """Sans les commandes 25 et 26 : l'emission n'est reglee que toutes les 5 s pendant l'ecoute."""
    GENRE, LECTURE = radio.IC7100, b"\x0f"

    def pilote(self, *a, **options):
        p, r = super().pilote(*a, **options)
        p.tour = lambda radio_, tour=p.tour: (setattr(p, "regle_a", -10.0), tour(radio_))[1]
        return p, r


class PilotageYaesu(Pilotage):
    GENRE, EMISSION, LECTURE = radio.FT991, "TX", "FT"


class PilotageFTX1(Pilotage):
    GENRE, EMISSION, LECTURE = radio.FTX1, "TX", "FT"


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
