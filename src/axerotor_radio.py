# -*- coding: utf-8 -*-
"""
Correction Doppler : regle les frequences de la radio pendant un passage de satellite.

Radio   : Icom (protocole CI-V), Kenwood TS-2000 ou Yaesu, directement (sans Hamlib). Trois familles :
  - avec un mode satellite (IC-9700, IC-9100, IC-910H, TS-2000) : MAIN recoit pendant que SUB emet ;
  - en split (IC-7000, IC-7100, IC-7110, FT-991A, FTX-1) : un VFO recoit, l'autre emet, jamais ensemble ;
  - reception seule (IC-905) : son split reste dans une seule bande.
Calcul  : la vitesse d'approche vient de l'orbite (axerotor_satellites).
Frequences : tables de l'AMSAT (octobre 2026), modifiables par l'OM.

Ce module ne passe JAMAIS la radio en emission, et ne change aucun de ses menus.
Aucun affichage ici.
"""
import math
import threading
import time

try:
    import serial
except ImportError:
    serial = None

LUMIERE = 299792458.0
# Numero de catalogue : emission de, a ; reception de, a (Hz) ; mode ; bande inversee ; tonalite (0,1 Hz)
FREQUENCES = {
    25544: (145990000, 145990000, 437800000, 437800000, "FM", False, 670),      # ISS
    27607: (145850000, 145850000, 436795000, 436795000, "FM", False, 670),      # SO-50
    61781: (145850000, 145850000, 435400000, 435400000, "FM", False, 670),      # AO-123
    43017: (435250000, 435250000, 145960000, 145960000, "FM", False, 670),      # AO-91
    44909: (145935000, 145995000, 435610000, 435670000, "SSB", True, 0),        # RS-44
    24278: (145900000, 146000000, 435800000, 435900000, "SSB", True, 0),        # FO-29
    43803: (435100000, 435120000, 145855000, 145875000, "SSB", True, 0),        # JO-97
    39444: (435130000, 435150000, 145950000, 145970000, "SSB", True, 0),        # AO-73
    7530: (432125000, 432175000, 145925000, 145975000, "SSB", True, 0),         # AO-7, mode B
}
BANDES = ((144000000, 148000000), (430000000, 450000000), (1240000000, 1300000000))
ICI = 0xE0                              # adresse CI-V de ce programme
VITESSES = (115200, 19200, 9600, 38400, 57600, 4800)
MODES = {"LSB": 0, "USB": 1, "FM": 5}
MARGE = 20000                           # Hz autour de la bande du satellite ou l'OM peut tourner le bouton
FICTIVE = "Radio fictive"


class Refus(ValueError):
    """La radio a compris, mais refuse cet ordre."""


# -------------------------------------------------------------- Calculs
def bande(hz):
    """Numero de la bande, ou None."""
    return next((k for k, (a, b) in enumerate(BANDES) if a <= hz <= b), None)


def verifier(f):
    """Controle une ligne de frequences. ValueError sinon. Sans emission : 0, 0."""
    if not isinstance(f, (list, tuple)) or len(f) != 7 or any(type(v) is not int for v in f[:4] + f[6:]) \
            or f[4] not in ("FM", "SSB") or not isinstance(f[5], bool):
        raise ValueError("frequences")
    e1, e2, r1, r2, _, _, ton = f
    if e1 > e2 or r1 > r2 or bande(r1) is None or bande(r1) != bande(r2):
        raise ValueError("reception")
    if (e1 or e2) and (bande(e1) is None or bande(e1) != bande(e2) or bande(e1) == bande(r1)):
        raise ValueError("emission")
    if ton and not 670 <= ton <= 2541:
        raise ValueError("tonalite")


def vitesse(orbite, station, heure):
    """Vitesse d'eloignement du satellite, en m/s. Negative quand il approche."""
    a, b = (math.dist(orbite.terre(heure + s), station.ici) for s in (-0.5, 0.5))
    return (b - a) * 1000


def corriger(recu, emis, v):
    """Frequences au satellite -> (a recevoir, a emettre) ici."""
    k = 1 - v / LUMIERE
    return recu * k, emis / k


def en_face(f, recu):
    """Frequence d'emission qui correspond a la reception 'recu' (toutes deux au satellite)."""
    e1, e2, r1, r2, mode, inverse, _ = f
    if not e1:
        return 0
    if mode == "FM":
        return e1
    x = r2 - recu if inverse else recu - r1
    return e1 + min(e2 - e1, max(0, x))


def rond10(hz):
    return int(round(hz / 10.0)) * 10


# --------------------------------------------------------------- Liaison
class LienSerie:
    """Le port COM de la radio."""

    def __init__(self, port, vitesse, rts=False, stop2=False):
        if serial is None:
            raise OSError("pyserial absent")
        s = serial.Serial(timeout=0.05, write_timeout=1)
        s.port, s.baudrate = port, vitesse
        # Le menu « USB SEND » de l'IC-9700 peut faire emettre sur ces deux fils : les garder au repos.
        # Le TS-2000, lui, ne repond que si RTS est actif.
        s.dtr, s.rts = False, rts
        if stop2:
            s.stopbits = 2
        s.open()
        self.s = s

    def envoyer(self, octets):
        self.s.write(octets)

    def recevoir(self):
        return self.s.read(self.s.in_waiting or 1)

    def fermer(self):
        self.s.close()


class LienFictif:
    """Une IC-9700 imaginaire, pour la simulation et les essais. Elle refuse, comme la vraie, deux
    bandes identiques en mode satellite."""
    ADRESSE, CHOIX, SAT = 0xA2, b"\x07\xd2", b"\x16\x5a"

    def __init__(self, echo=False):
        self.echo, self.sortie = echo, b""
        self.freq, self.mode = [145000000, 435000000], [5, 5]       # MAIN, SUB
        self.satellite, self.choisie, self.emet, self.ton, self.ton_mis = False, 0, False, 885, False
        self.recus = []

    def envoyer(self, octets):
        for t in octets.split(b"\xfd")[:-1]:
            if self.echo:
                self.sortie += t + b"\xfd"
            if t[:4] == bytes((0xFE, 0xFE, self.ADRESSE, ICI)):
                self.recus.append(t[4:])
                r = self.repondre(t[4:])
                self.sortie += bytes((0xFE, 0xFE, ICI, self.ADRESSE)) + r + b"\xfd"

    def repondre(self, c):
        oui, non, k = b"\xfb", b"\xfa", self.choisie
        if c == b"\x03":
            return c + coder(self.freq[k])
        if c == b"\x04":
            return c + bytes((self.mode[k], 1))
        if c[:1] == b"\x05" and len(c) == 6:
            f = decoder(c[1:])
            if bande(f) is None or self.satellite and bande(f) == bande(self.freq[1 - k]):
                return non
            self.freq[k] = f
            return oui
        if c[:1] == b"\x06" and len(c) in (2, 3):
            self.mode[k] = c[1]
            return oui
        if c in (self.CHOIX + b"\x00", self.CHOIX + b"\x01"):
            self.choisie = c[-1]
            return oui
        if c == b"\x07\xb0":
            self.freq.reverse()
            self.mode.reverse()
            return oui
        if c == self.SAT:
            return c + bytes((self.satellite,))
        if c in (self.SAT + b"\x00", self.SAT + b"\x01"):
            self.satellite = bool(c[-1])
            if self.satellite and bande(self.freq[0]) == bande(self.freq[1]):
                self.freq[1] = 435000000 if bande(self.freq[0]) == 0 else 145000000
            return oui
        if c in (b"\x16\x42\x00", b"\x16\x42\x01"):
            self.ton_mis = bool(c[2])
            return oui
        if c[:2] == b"\x1b\x00" and len(c) == 5:
            self.ton = int(c[2:].hex())
            return oui
        if c == b"\x1c\x00":
            return c + bytes((self.emet,))
        return non

    def recevoir(self):
        r, self.sortie = self.sortie, b""
        if not r:
            time.sleep(0.01)
        return r

    def fermer(self):
        pass


def coder(hz):
    """145990000 -> 5 octets, les petits chiffres d'abord."""
    return bytes.fromhex("%010d" % hz)[::-1]


def decoder(octets):
    return int(octets[::-1].hex())


class LienFictifTS:
    """Un TS-2000 imaginaire. SUB reste sur 28 MHz si on l'y met : il ne sait pas emettre la en satellite."""

    def __init__(self):
        self.sortie, self.freq, self.mode = b"", [145000000, 435000000], ["4", "4"]
        self.satellite, self.controle, self.emet, self.ton, self.ton_mis = False, 0, False, "08", False
        self.recus = []

    def envoyer(self, octets):
        for c in octets.decode("ascii").split(";")[:-1]:
            self.recus.append(c)
            self.sortie += self.repondre(c).encode("ascii")

    def repondre(self, c):
        k = {"FA": 0, "FB": 1}.get(c[:2])
        if k is not None:
            if len(c) == 2:
                return "%s%011d;" % (c, self.freq[k])
            f = int(c[2:])
            if self.satellite and bande(f) is not None and bande(f) == bande(self.freq[1 - k]):
                return "?;"
            self.freq[k] = f
            return ""
        if c == "ID":
            return "ID019;"
        if c == "IF":
            return "IF" + "0" * 26 + "%d" % self.emet + "0" * 8 + ";"
        if c == "SA":
            return "SA%d01%d000;" % (self.satellite, self.controle)
        if c[:2] == "SA" and len(c) == 9:
            self.satellite, self.controle = c[2] == "1", int(c[5])
            return ""
        if c == "MD":
            return "MD%s;" % self.mode[self.controle]
        if c[:2] == "MD" and len(c) == 3:
            self.mode[self.controle] = c[2]
            return ""
        if c[:2] == "TN" and len(c) == 4:
            self.ton = c[2:]
            return ""
        if c in ("TO0", "TO1"):
            self.ton_mis = c == "TO1"
            return ""
        return "" if c == "AI0" else "?;"

    recevoir, fermer = LienFictif.recevoir, LienFictif.fermer


class IC9700:
    """Une question, une reponse. OSError : pas de reponse. Refus : ordre refuse."""
    ATTENTE = 0.6
    VITESSES = VITESSES
    NOMS = "MAIN", "SUB"                    # qui recoit, qui emet
    DUPLEX = True                           # recoit pendant qu'elle emet
    RECEPTION_SEULE = False
    REPOS = 0                               # secondes entre deux reglages de l'emission, quand on ecoute
    ADRESSE = 0xA2                          # adresse CI-V d'usine
    CHOIX = b"\x07\xd2\x00", b"\x07\xd2\x01"
    SAT = b"\x16\x5a"
    FILTRE = b"\x01"                        # envoye avec le mode ; vide : la radio garde le sien
    fictif = LienFictif

    def __init__(self, lien):
        self.lien, self.tampon = lien, b""

    @staticmethod
    def brancher(port, vitesse):
        return LienSerie(port, vitesse)

    def preparer(self):
        """Avant le premier reglage."""

    def peut_regler(self, sub):
        """Faux : pas pendant que l'OM parle."""
        return True

    def saluer(self, essais=1):
        """Verifie que c'est bien cette radio. OSError sinon."""
        try:
            self.demander(b"\x1c\x00", essais)
        except Refus:
            pass

    def demander(self, commande, essais=2):
        """Donnees qui suivent la commande dans la reponse (vides pour un simple accord)."""
        for _ in range(essais):
            self.tampon = b""
            self.lien.envoyer(bytes((0xFE, 0xFE, self.ADRESSE, ICI)) + commande + b"\xfd")
            fin = time.monotonic() + self.ATTENTE
            while time.monotonic() < fin:
                self.tampon += self.lien.recevoir()
                while b"\xfd" in self.tampon:
                    trame, self.tampon = self.tampon.split(b"\xfd", 1)
                    debut = trame.rfind(b"\xfe\xfe")
                    # L'echo de nos ordres et les annonces de la radio (adresse 00) ne sont pas pour nous.
                    if debut < 0 or trame[debut + 2:debut + 4] != bytes((ICI, self.ADRESSE)):
                        continue
                    corps = trame[debut + 4:]
                    if corps == b"\xfa":
                        raise Refus(commande.hex(" "))
                    if corps == b"\xfb":
                        return b""
                    if corps.startswith(commande[:1]) and corps.startswith(commande[:len(corps)]):
                        return corps[len(commande):]
        raise OSError("pas de réponse")

    def choisir(self, sub):
        self.demander(self.CHOIX[sub])

    def lire(self, sub):
        """(frequence, mode) d'une bande. Le mode se redonne tel quel a mettre_mode()."""
        self.choisir(sub)
        return self.frequence(), self.mode()

    def mettre_mode(self, sub, mode):
        if mode:
            self.choisir(sub)
            self.demander(b"\x06" + mode)

    def frequence(self):
        """Celle de MAIN, la bande choisie d'habitude."""
        r = self.demander(b"\x03")
        try:
            return decoder(r) if len(r) == 5 else None
        except ValueError:                      # chiffres impossibles
            return None

    def mode(self):
        return self.demander(b"\x04")[:2]

    def emet(self):
        return self.demander(b"\x1c\x00")[:1] == b"\x01"

    def satellite(self):
        return self.demander(self.SAT)[:1] == b"\x01"

    def mettre_satellite(self, oui):
        self.demander(self.SAT + bytes((oui,)))

    def regler(self, sub, hz):
        """Regle MAIN ou SUB, puis revient toujours a MAIN : le bouton de l'OM reste sur la reception.
        -> la frequence reellement mise."""
        if bande(hz) is None:
            raise Refus("%d Hz" % hz)
        try:
            self.choisir(sub)
            self.demander(b"\x05" + coder(hz))
        finally:
            if sub:
                self.choisir(0)
        return hz

    def installer(self, recu, emis):
        """Les deux frequences. Echange MAIN et SUB si l'autre tient deja la bande voulue."""
        try:
            recu = self.regler(0, recu)
        except Refus:
            self.demander(b"\x07\xb0")
            recu = self.regler(0, recu)
        return recu, self.regler(1, emis) if emis else 0

    remettre = installer

    def modes(self, f):
        """Mode de chaque bande, et tonalite d'emission."""
        e1, _, _, _, mode, inverse, ton = f
        self.choisir(0)
        self.demander(b"\x06" + bytes((MODES["FM" if mode == "FM" else "USB"],)) + self.FILTRE)
        if not e1:
            return
        try:
            self.choisir(1)
            self.demander(b"\x06" + bytes((MODES["FM" if mode == "FM" else "LSB" if inverse else "USB"],)) + self.FILTRE)
            self.tonalite(ton)
        finally:
            self.choisir(0)

    def tonalite(self, ton):
        """Celle de la bande choisie. 0 : aucune."""
        if ton:
            self.demander(b"\x1b\x00" + bytes.fromhex("%06d" % ton))
        self.demander(b"\x16\x42" + bytes((bool(ton),)))

    def finir(self):
        """Laisse MAIN au bouton de l'OM."""
        self.choisir(0)

    def fermer(self):
        self.lien.fermer()


class LienFictif9100(LienFictif):
    ADRESSE, CHOIX = 0x7C, b"\x07"

    def repondre(self, c):
        # Ses bandes se choisissent par 07 D0 et 07 D1
        return super().repondre({b"\x07\xd0": b"\x07\x00", b"\x07\xd1": b"\x07\x01"}.get(c, c))


class LienFictif910(LienFictif9100):
    ADRESSE, SAT = 0x60, b"\x1a\x07"


class IC9100(IC9700):
    """MAIN et SUB se choisissent autrement ; le reste est comme l'IC-9700."""
    VITESSES = (19200, 9600, 4800, 115200, 38400, 57600)
    ADRESSE, CHOIX, FILTRE = 0x7C, (b"\x07\xd0", b"\x07\xd1"), b""
    fictif = LienFictif9100


class IC910(IC9100):
    VITESSES = (19200, 9600, 4800)
    ADRESSE, SAT = 0x60, b"\x1a\x07"
    fictif = LienFictif910


class LienFictifSplit(LienFictif):
    """Un Icom imaginaire a deux VFO, en split. En emission, c'est le VFO B qui sort, et le choix du VFO
    est refuse. direct : il connait les commandes 25 et 26 (l'autre VFO, sans y passer)."""
    ADRESSE, direct, split_lu, decalage = 0x88, False, True, 0

    def repondre(self, c):
        oui, non, k = b"\xfb", b"\xfa", self.choisie
        if c[:1] == b"\x07":
            if self.emet:
                return non
            if len(c) == 2 and c[1] < 2:
                self.choisie = c[1]
            return oui if c in (b"\x07", b"\x07\x00", b"\x07\x01") or c == b"\x07\xd0" and self.ADRESSE == 0xBA else non
        if c == b"\x0f":
            return c + bytes((self.satellite or self.decalage,)) if self.split_lu else non
        if c[:1] == b"\x0f" and c[1] in (0, 1, 0x11, 0x12):
            self.satellite, self.decalage = c[1] == 1, c[1] & 0x12
            return oui
        if c[:1] in (b"\x25", b"\x26"):
            if not self.direct or c[1:2] not in (b"\x00", b"\x01"):
                return non
            vfo = k ^ c[1]
            if len(c) == 2:
                return c + (coder(self.freq[vfo]) if c[0] == 0x25 else bytes((self.mode[vfo], 0, 1)))
            if c[0] == 0x25:
                self.freq[vfo] = decoder(c[2:])
            else:
                self.mode[vfo] = c[2]
            return oui
        if c[:1] == b"\x05" and len(c) == 6:
            self.freq[1 if self.emet else k] = decoder(c[1:])
            return oui
        if c == b"\x03":
            return c + coder(self.freq[1 if self.emet else k])
        return super().repondre(c) if c[:1] in (b"\x04", b"\x06", b"\x16", b"\x1b", b"\x1c") and c[:2] != b"\x16\x5a" else non


class LienFictif7000(LienFictifSplit):
    ADRESSE, split_lu = 0x70, False


class LienFictif7110(LienFictifSplit):
    ADRESSE, direct = 0xBA, True


class IC7100(IC9700):
    """Icom sans mode satellite : le VFO A recoit, le VFO B emet, en split. « satellite » veut dire ici split.
    Commandes 25 et 26 si la radio les connait : elles reglent le VFO B sans quitter le VFO A."""
    VITESSES = (19200, 9600, 4800, 115200, 38400, 57600)
    NOMS, DUPLEX = ("VFO A", "VFO B"), False
    ADRESSE, CHOIX, FILTRE, SAT = 0x88, (b"\x07\x00", b"\x07\x01"), b"", b"\x0f"
    PREPARER = b"\x07", b"\x07\x00"         # mode VFO, VFO A
    fictif = LienFictifSplit

    def __init__(self, lien):
        super().__init__(lien)
        self.direct, self.split, self.avant, self.recu = False, False, 0, None    # avant : decalage relais

    @property
    def REPOS(self):
        return 0 if self.direct else 5      # passer sur le VFO B coupe l'ecoute un instant

    def preparer(self):
        for c in self.PREPARER:
            try:
                self.demander(c)
            except Refus:
                pass
        try:
            self.direct = len(self.demander(b"\x25\x00")) >= 5 and len(self.demander(b"\x26\x01")) == 3
        except Refus:
            self.direct = False

    def peut_regler(self, sub):
        return bool(sub) or not self.emet()

    def frequence(self):
        if not self.direct:
            return super().frequence()
        return self.dechiffrer(self.demander(b"\x25\x00"))

    @staticmethod
    def dechiffrer(octets):
        try:
            return decoder(octets) if len(octets) == 5 else None
        except ValueError:
            return None

    def lire(self, sub):
        n = bytes((sub,))
        if self.direct:
            return self.dechiffrer(self.demander(b"\x25" + n)), self.demander(b"\x26" + n)
        try:
            return super().lire(sub)
        finally:
            if sub:
                self.choisir(0)

    def mettre_mode(self, sub, mode):
        if mode and self.direct:
            self.demander(b"\x26" + bytes((sub,)) + mode)
            return
        try:
            super().mettre_mode(sub, mode)
        finally:
            if sub:
                self.choisir(0)

    def satellite(self):
        try:
            lu = self.demander(b"\x0f")[:1]
        except Refus:                           # l'IC-7000 ne sait que le mettre : se fier a notre ordre
            return self.split
        self.split = lu == b"\x01"
        if lu in (b"\x11", b"\x12"):
            self.avant = lu[0]
        return self.split

    def mettre_satellite(self, oui):
        self.demander(b"\x0f" + bytes((1 if oui else self.avant,)))
        self.split = oui

    def regler(self, sub, hz):
        if bande(hz) is None:
            raise Refus("%d Hz" % hz)
        return self.mettre(sub, hz)

    def mettre(self, sub, hz):
        if not sub:
            self.recu = hz
        if self.direct:
            self.demander(b"\x25" + bytes((sub,)) + coder(hz))
        elif self.split and self.emet():
            # Pendant que l'OM parle, 05 regle le VFO qui emet.
            if not sub:
                raise Refus("%d Hz" % hz)
            self.demander(b"\x05" + coder(hz))
            if not self.emet() and self.recu:   # micro lache entre-temps : l'ordre a pu toucher le VFO A
                self.demander(b"\x05" + coder(self.recu))
                self.mettre(1, hz)
        else:
            try:
                self.choisir(sub)
                self.demander(b"\x05" + coder(hz))
            finally:
                if sub:
                    self.choisir(0)
        return hz

    def installer(self, recu, emis):
        return self.regler(0, recu), self.regler(1, emis) if emis else 0

    def remettre(self, recu, emis):
        """Les frequences d'avant l'essai, meme en ondes courtes."""
        self.mettre(0, recu)
        self.mettre(1, emis)

    def modes(self, f):
        if not self.direct:
            super().modes(f)
            return
        e1, _, _, _, mode, inverse, ton = f
        self.mettre_mode(0, bytes((MODES["FM" if mode == "FM" else "USB"], 0, 1)))
        if e1:
            self.mettre_mode(1, bytes((MODES["FM" if mode == "FM" else "LSB" if inverse else "USB"], 0, 1)))
            try:
                self.choisir(1)
                self.tonalite(ton)
            finally:
                self.choisir(0)


class IC7000(IC7100):
    VITESSES = (19200, 9600, 4800)
    ADRESSE = 0x70
    fictif = LienFictif7000


class IC7110(IC7100):
    """Sa double veille ne couvre pas 144 et 430 MHz ensemble : split sur la bande MAIN."""
    VITESSES = (115200, 19200, 9600, 38400, 57600, 4800)
    ADRESSE = 0xBA
    PREPARER = b"\x07\xd0", b"\x07", b"\x07\x00"
    fictif = LienFictif7110


class LienFictif905(LienFictif7110):
    ADRESSE = 0xAC


class IC905(IC7100):
    """Son split reste dans une seule bande (manuel de base) : seule la reception est corrigee."""
    VITESSES = (115200, 19200, 9600, 38400, 57600, 4800)
    ADRESSE, RECEPTION_SEULE = 0xAC, True
    fictif = LienFictif905


# Tonalites du TS-2000, dans l'ordre de sa commande TN (0,1 Hz)
TONS = (670, 719, 744, 770, 797, 825, 854, 885, 915, 948, 974, 1000, 1035, 1072, 1109, 1148, 1188, 1230, 1273,
        1318, 1365, 1413, 1462, 1514, 1567, 1622, 1679, 1738, 1799, 1862, 1928, 2035, 2107, 2181, 2257, 2336, 2418, 2503)


class TS2000:
    """Kenwood TS-2000, par sa prise COM. FA : MAIN, FB : SUB. Memes fonctions que l'IC-9700.
    Ses ordres ne donnent pas de reponse : on relit apres chaque reglage."""
    ATTENTE = 0.6
    VITESSES = (57600, 9600, 19200, 38400, 4800)        # menu 56
    NOMS, DUPLEX, RECEPTION_SEULE, REPOS = ("MAIN", "SUB"), True, False, 0
    MODES = {"LSB": "1", "USB": "2", "FM": "4"}
    ATTENDRE = 28000000             # SUB s'y met le temps que MAIN change de bande
    fictif = LienFictifTS

    def __init__(self, lien):
        self.lien, self.tampon = lien, b""

    @staticmethod
    def brancher(port, vitesse):
        return LienSerie(port, vitesse, True, vitesse == 4800)

    def preparer(self):
        """Avant le premier reglage."""

    def peut_regler(self, sub):
        return True

    def saluer(self, essais=1):
        if self.demander("ID", essais) != "019":
            raise OSError("ce n'est pas un TS-2000")

    def demander(self, question, essais=2, avant=""):
        """avant : ordres envoyes juste avant la question. -> la reponse, sans la question."""
        for _ in range(essais):
            self.tampon = b""
            self.lien.envoyer((avant + question + ";").encode("ascii"))
            fin, refuse = time.monotonic() + self.ATTENTE, False
            while time.monotonic() < fin:
                self.tampon += self.lien.recevoir()
                while b";" in self.tampon:
                    mot, self.tampon = self.tampon.split(b";", 1)
                    mot = mot.decode("ascii", "replace").strip()
                    if mot == "?":
                        refuse = True
                    elif mot.startswith(question):
                        if refuse:
                            raise Refus(avant or question)
                        return mot[len(question):]
            if refuse:
                raise Refus(avant or question)
        raise OSError("pas de réponse")

    def frequence(self, sub=0):
        try:
            return int(self.demander("FB" if sub else "FA"))
        except Refus:
            raise
        except ValueError:                      # chiffres illisibles
            return None

    def lire(self, sub):
        self.controler(sub)
        try:
            return self.frequence(sub), self.demander("MD")
        finally:
            self.controler(0)

    def mettre_mode(self, sub, mode):
        self.controler(sub)
        try:
            self.demander("MD", avant="MD%s;" % mode)
        finally:
            self.controler(0)

    def emet(self):
        return self.demander("IF")[26:27] == "1"

    def satellite(self):
        return self.demander("SA")[:1] == "1"

    def mettre_satellite(self, oui):
        self.demander("SA", avant="SA%d010000;" % oui)

    def controler(self, sub):
        """La bande que commandent les ordres de mode, en satellite."""
        self.demander("SA", avant="SA101%d000;" % sub)

    def regler(self, sub, hz):
        if bande(hz) is None:
            raise Refus("%d Hz" % hz)
        return self.mettre(sub, hz)

    def mettre(self, sub, hz):
        nom = "FB" if sub else "FA"
        lu = self.demander(nom, avant="%s%011d;" % (nom, hz))
        if not lu.isdigit() or abs(int(lu) - hz) > 5000:       # arrondi au pas de la radio : accepte
            raise Refus("%s %d Hz" % (nom, hz))
        return int(lu)

    def installer(self, recu, emis):
        if emis and bande(self.frequence(1)) == bande(recu):
            self.mettre(1, self.ATTENDRE)
        recu = self.regler(0, recu)
        return recu, self.regler(1, emis) if emis else 0

    def remettre(self, recu, emis):
        """Les frequences d'avant l'essai, meme en ondes courtes."""
        self.mettre(1, self.ATTENDRE)
        self.mettre(0, recu)
        self.mettre(1, emis)

    def modes(self, f):
        e1, _, _, _, mode, inverse, ton = f
        if not e1:                              # reception seule : le mode satellite n'est pas mis
            self.demander("MD", avant="MD%s;" % self.MODES["FM" if mode == "FM" else "USB"])
            return
        self.mettre_mode(0, self.MODES["FM" if mode == "FM" else "USB"])
        self.controler(1)
        try:
            self.demander("MD", avant="MD%s;" % self.MODES["FM" if mode == "FM" else "LSB" if inverse else "USB"])
            avant = "TN%02d;TO1;" % (1 + min(range(len(TONS)), key=lambda k: abs(TONS[k] - ton))) if ton else "TO0;"
            try:
                self.demander("SA", avant=avant)
            except Refus:                       # une tonalite refusee ne doit pas empecher d'ecouter
                pass
        finally:
            self.controler(0)

    def finir(self):
        pass

    def fermer(self):
        self.lien.fermer()


# Tonalites des Yaesu, de 000 a 049 pour la commande CN (0,1 Hz)
TONS_YAESU = (670, 693, 719, 744, 770, 797, 825, 854, 885, 915, 948, 974, 1000, 1035, 1072, 1109, 1148, 1188, 1230, 1273,
              1318, 1365, 1413, 1462, 1514, 1567, 1598, 1622, 1655, 1679, 1713, 1738, 1773, 1799, 1835, 1862, 1899, 1928,
              1966, 1995, 2035, 2065, 2107, 2181, 2257, 2291, 2336, 2418, 2503, 2541)


class LienFictifYaesu(LienFictifTS):
    """Un FT-991A imaginaire. MD0 ne regle que le VFO A, SV echange les deux VFO."""
    IDENTITE = "0670"

    def __init__(self):
        super().__init__()
        self.tons, self.tons_mis = ["008", "008"], ["0", "0"]

    def repondre(self, c):
        k = {"FA": 0, "FB": 1}.get(c[:2])
        if k is not None:
            if len(c) == 2:
                return "%s%09d;" % (c, self.freq[k])
            if len(c) != 11:
                return "?;"
            self.freq[k] = int(c[2:])
            return ""
        if c == "ID":
            return "ID%s;" % self.IDENTITE
        if c == "TX":
            return "TX%d;" % (2 * self.emet)
        return self.propre(c)

    def propre(self, c):
        if c == "FT":
            return "FT%d;" % self.satellite
        if c in ("FT2", "FT3"):
            self.satellite = c == "FT3"
            return ""
        if c == "SV":
            for paire in (self.freq, self.mode, self.tons, self.tons_mis):
                paire.reverse()
            return ""
        if c == "OI":
            return "OI001%09d+000000%s%s0000;" % (self.freq[1], self.mode[1], "0")
        if c == "MD0":
            return "MD0%s;" % self.mode[0]
        if c[:3] == "MD0" and len(c) == 4:
            self.mode[0] = c[3]
            return ""
        if c == "CT0":
            return "CT0%s;" % self.tons_mis[0]
        if c in ("CT00", "CT02"):
            self.tons_mis[0] = c[3]
            return ""
        if c[:4] == "CN00" and len(c) == 7:
            self.tons[0] = c[4:]
            return ""
        return "?;"


class LienFictifFTX1(LienFictifYaesu):
    """Un FTX-1 imaginaire : MAIN et SUB ont chacun leur mode et leur tonalite."""
    IDENTITE = "0840"

    def propre(self, c):
        k = int(c[2:3]) if c[2:3] in ("0", "1") else 0
        if c == "FT":
            return "FT%d;" % self.satellite
        if c in ("FT0", "FT1"):
            self.satellite = c == "FT1"
            return ""
        if c == "VS0":
            return ""
        if c[:2] == "MD" and len(c) in (3, 4):
            if len(c) == 3:
                return "%s%s;" % (c, self.mode[k])
            self.mode[k] = c[3]
            return ""
        if c[:2] == "CT" and len(c) in (3, 4):
            if len(c) == 3:
                return "%s%s;" % (c, self.tons_mis[k])
            self.tons_mis[k] = c[3]
            return ""
        if c[:2] == "CN" and len(c) == 7 and c[3] == "0":
            self.tons[k] = c[4:]
            return ""
        return "?;"


class FT991(TS2000):
    """Yaesu FT-991A (et FT-991) : le VFO A recoit, le VFO B emet, en split. « satellite » veut dire ici split.
    « TX; » ne fait que lire. Jamais « TX1; », qui passe en emission."""
    VITESSES = (38400, 9600, 19200, 4800)               # menu 031
    NOMS, DUPLEX = ("VFO A", "VFO B"), False
    IDENTITES = "0670", "0570"
    SPLIT = "FT2;", "FT3;"
    fictif = LienFictifYaesu

    @staticmethod
    def brancher(port, vitesse):
        # RTS actif : la radio l'attend (menu CAT RTS, reglage d'usine). Mais sur son autre port, « Standard »,
        # RTS peut faire emettre : ne jamais l'ouvrir.
        if port_standard(port):
            raise OSError("port Standard")
        return LienSerie(port, vitesse, True, True)

    def saluer(self, essais=1):
        if self.demander("ID", essais) not in self.IDENTITES:
            raise OSError("ce n'est pas la radio choisie")

    def peut_regler(self, sub):
        return bool(sub) or not self.emet()

    def emet(self):
        return self.demander("TX") != "0"

    def satellite(self):
        return self.demander("FT") == "1"

    def mettre_satellite(self, oui):
        if self.demander("FT", avant=self.SPLIT[oui]) != "%d" % oui:
            raise Refus(self.SPLIT[oui])

    def mettre(self, sub, hz):
        nom, lu = "FB" if sub else "FA", ""
        for essai in range(3):                  # le temps que la radio l'applique
            lu = self.demander(nom, avant="" if essai else "%s%09d;" % (nom, hz))
            if lu.isdigit() and abs(int(lu) - hz) <= 100:
                return int(lu)
        raise Refus("%s %d Hz" % (nom, hz))

    def installer(self, recu, emis):
        return self.regler(0, recu), self.regler(1, emis) if emis else 0

    def remettre(self, recu, emis):
        self.mettre(0, recu)
        self.mettre(1, emis)

    def lire(self, sub):
        if not sub:
            return self.frequence(), self.demander("MD0")
        return self.frequence(1), self.demander("OI")[19:20]

    def mettre_mode(self, sub, mode, ton=None):
        """ton : tonalite d'emission, ou None pour ne pas y toucher."""
        if not sub:
            self.demander("MD0", avant="MD0%s;" % mode)
            return
        # MD0 ne regle que le VFO A : echanger les VFO, regler, echanger de nouveau.
        avant = self.frequence(0), self.frequence(1)
        self.demander("FA", avant="SV;")
        try:
            self.demander("MD0", avant="MD0%s;" % mode)
            self.tonalite(0, ton)
        finally:
            self.demander("FA", avant="SV;")
        if (self.frequence(0), self.frequence(1)) != avant:
            raise Refus("SV")

    def tonalite(self, sub, ton, marche=2):
        if ton is None:
            return
        n = min(range(len(TONS_YAESU)), key=lambda k: abs(TONS_YAESU[k] - ton))
        avant = "CN%d0%03d;CT%d%d;" % (sub, n, sub, marche) if ton else "CT%d0;" % sub
        try:
            self.demander("CT%d" % sub, avant=avant)
        except Refus:                           # une tonalite refusee ne doit pas empecher d'ecouter
            pass

    def modes(self, f):
        e1, _, _, _, mode, inverse, ton = f
        self.mettre_mode(0, self.MODES["FM" if mode == "FM" else "USB"])
        if e1:
            self.mettre_mode(1, self.MODES["FM" if mode == "FM" else "LSB" if inverse else "USB"], ton)


class FTX1(FT991):
    """Yaesu FTX-1 : MAIN recoit, SUB emet. Jamais « ST1; » : son split bloque SUB en emission
    (https://github.com/Hamlib/Hamlib/issues/1972). « FT1; » suffit."""
    VITESSES = (38400, 115200, 19200, 9600, 4800)
    NOMS = "MAIN", "SUB"
    IDENTITES = ("0840",)
    SPLIT = "FT0;", "FT1;"
    fictif = LienFictifFTX1

    def preparer(self):
        try:
            self.demander("FA", avant="VS0;")   # MAIN en main
        except Refus:
            pass

    def lire(self, sub):
        return self.frequence(sub), self.demander("MD%d" % sub)

    def mettre_mode(self, sub, mode, ton=None):
        self.demander("MD%d" % sub, avant="MD%d%s;" % (sub, mode))
        self.tonalite(sub, ton, 1)


def port_standard(port):
    """Vrai pour le second port USB des Yaesu, « Standard COM Port »."""
    try:
        from serial.tools import list_ports
        return any(p.device == port and "standard" in ("%s %s" % (p.description, p.interface)).lower()
                   for p in list_ports.comports())
    except (ImportError, OSError):
        return False


MODELES = {"IC-9700": IC9700, "IC-9100": IC9100, "IC-910H": IC910, "IC-7110": IC7110, "IC-7100": IC7100, "IC-7000": IC7000,
           "IC-905": IC905, "TS-2000": TS2000, "FT-991A": FT991, "FTX-1": FTX1}


def ouvrir(port, vitesse=0, modele="IC-9700"):
    """Trouve la radio. vitesse 0 : les essayer toutes. OSError sinon."""
    genre = MODELES[modele]
    if port == FICTIVE:
        return genre(genre.fictif())
    for v in (vitesse,) if vitesse else genre.VITESSES:
        radio = genre(genre.brancher(port, v))
        try:
            radio.saluer(2 if vitesse else 1)
            return radio
        except (OSError, Refus):
            radio.fermer()
        except BaseException:
            radio.fermer()
            raise
    raise OSError("pas de réponse")


# ---------------------------------------------------------- Essai simple
def essayer(radio):
    """Verifie que la reception et l'emission sont bien commandees separement, puis remet tout comme avant.
    N'emet pas. -> liste de (nom, bon, detail)."""
    if radio.emet():
        return [("emission", False, "")]
    radio.preparer()
    if radio.RECEPTION_SEULE:
        return essayer_reception(radio)
    etapes, etait = [("liaison", True, "")], radio.satellite()
    try:
        if not etait:
            radio.mettre_satellite(True)
        etapes.append(("satellite", radio.satellite(), ""))
        avant = [radio.lire(sub) for sub in (0, 1)]
        try:
            for recu, emis in ((435640000, 145965000), (145865000, 435110000)):
                radio.installer(recu, emis)
                lus = [radio.lire(sub)[0] for sub in (0, 1)]
                etapes.append(("sens", lus == [recu, emis], "%s %s, %s %s" % (radio.NOMS[0], ecrire_mhz(lus[0]), radio.NOMS[1], ecrire_mhz(lus[1]))))
        except Refus as e:
            etapes.append(("sens", False, str(e)))
        finally:
            if avant[0][0] and avant[1][0]:
                radio.remettre(avant[0][0], avant[1][0])
            for sub in (0, 1):
                radio.mettre_mode(sub, avant[sub][1])
    finally:
        try:
            radio.finir()
        finally:
            if not etait:
                radio.mettre_satellite(False)
    return etapes


def essayer_reception(radio):
    etapes, avant = [("liaison", True, "")], radio.lire(0)
    try:
        for recu in (435640000, 145865000):
            radio.regler(0, recu)
            lu = radio.frequence()
            etapes.append(("reception", lu == recu, ecrire_mhz(lu)))
    except Refus as e:
        etapes.append(("reception", False, str(e)))
    finally:
        if avant[0]:
            radio.mettre(0, avant[0])
        radio.mettre_mode(0, avant[1])
    return etapes


def ecrire_mhz(hz):
    """435646450 -> '435.646.45'."""
    return "--" if hz is None else "%d.%03d.%02d" % (hz // 1000000, hz // 1000 % 1000, hz // 10 % 100)


# ---------------------------------------------------------------- Pilote
class Pilote(threading.Thread):
    """Tient les frequences pendant un passage, puis s'arrete seul au coucher.

    L'OM tourne le bouton de reception : c'est la frequence au satellite qui change, et l'emission suit.
    Attributs lus par l'ecran : recu, emis (Hz, ou None), ecart_recu, ecart_emis, etat."""
    PAS = 0.25

    def __init__(self, port, vitesse_com, passage, f, seuils, calage=0, dire=lambda etat, detail="": None,
                 horloge=time.time, ouvrir=ouvrir):
        super().__init__(daemon=True)
        verifier(f)
        self.port, self.vitesse_com, self.passage, self.f = port, vitesse_com, passage, f
        self.seuil = seuils[f[4] == "FM"]
        self.calage, self.dire, self.horloge, self.ouvrir = calage, dire, horloge, ouvrir
        self.sol = (f[2] + f[3]) / 2            # frequence de reception, au satellite
        self.recu = self.emis = self.mis_recu = self.mis_emis = None
        self.ecart_recu = self.ecart_emis = 0.0
        self.etat, self.tourne_a, self.regle_a, self.etait_satellite = "liaison", -10.0, -10.0, None
        self.fin = threading.Event()

    def noter(self, etat, detail=""):
        if etat != self.etat:
            self.etat = etat
            self.dire(etat, detail)

    def but(self):
        """(reception, emission) a mettre maintenant sur la radio."""
        p = self.passage
        v = vitesse(p.orbite, p.station, min(p.coucher, max(p.lever, self.horloge())))
        haut = en_face(self.f, self.sol)
        recu, emis = corriger(self.sol, haut, v)
        self.k, self.haut = 1 - v / LUMIERE, haut
        return rond10(recu), rond10(emis + self.calage) if haut else 0

    def montrer(self, recu, emis):
        """Pour l'ecran : ce qui est regle sur la radio, et l'ecart avec les frequences au satellite."""
        self.mis_recu, self.mis_emis = recu, emis
        self.ecart_recu, self.ecart_emis = recu - self.sol, emis - self.calage - self.haut if emis else 0
        self.recu, self.emis = recu, emis or None

    def demarrer(self, radio):
        if radio.emet():                        # ne rien changer pendant que l'OM parle
            self.noter("emission")
            return False
        if radio.RECEPTION_SEULE:
            self.f = (0, 0) + tuple(self.f[2:6]) + (0,)
        radio.preparer()
        if self.f[0]:
            deja = radio.satellite()
            if self.etait_satellite is None:
                self.etait_satellite = deja
            if not deja:
                radio.mettre_satellite(True)
        recu, emis = self.but()
        recu, emis = radio.installer(recu, emis)
        radio.modes(self.f)
        self.montrer(recu, emis)
        self.noter("actif")
        return True

    def tour(self, radio):
        """Une lecture, et les corrections s'il le faut. Faux : c'est fini."""
        if self.horloge() > self.passage.coucher:
            self.noter("fini")
            return False
        if self.f[0] and not radio.satellite():         # l'OM reprend la radio : ne plus y toucher
            self.etait_satellite = True                 # et ne rien remettre
            self.noter("coupe")
            return False
        lu, t = radio.frequence(), time.monotonic()
        # Hors de la bande du satellite : autre bande choisie sur la radio, ou emission en cours.
        if lu is not None and abs(lu - self.mis_recu) >= 10 and self.f[2] - MARGE <= lu <= self.f[3] + MARGE:
            self.but()
            self.sol, self.mis_recu, self.tourne_a = lu / self.k, lu, t
        recu, emis = self.but()
        if abs(recu - self.mis_recu) >= self.seuil and t - self.tourne_a > 0.6 and radio.peut_regler(0):
            self.mis_recu = radio.regler(0, recu)
        if emis and abs(emis - self.mis_emis) >= self.seuil and (t - self.regle_a >= radio.REPOS or radio.emet()):
            self.mis_emis, self.regle_a = radio.regler(1, emis), t
        self.montrer(self.mis_recu, self.mis_emis)
        return True

    def run(self):
        radio = None
        pret, suite = False, True
        while suite and not self.fin.is_set():
            attente = self.PAS
            try:
                if radio is None:
                    radio, pret = self.ouvrir(self.port, self.vitesse_com), False
                if not pret:
                    pret = self.demarrer(radio)
                    attente = self.PAS if pret else 1
                else:
                    suite = self.tour(radio)
                    if suite:
                        self.noter("actif")     # apres un refus passager
            except Refus as e:
                attente = 1
                if not self.parle(radio, pret):     # l'OM parle : normal, on recommence
                    self.noter("refus", str(e))
            except Exception as e:              # cable debranche, radio eteinte : reessayer
                self.noter("panne", str(e))
                if radio:
                    self.lacher(radio)
                radio, attente = None, 3
            if self.horloge() > self.passage.coucher and not pret:
                self.noter("fini")
                break
            self.fin.wait(attente)
        if radio:
            try:
                if self.etait_satellite is False:
                    radio.mettre_satellite(False)
            except (OSError, ValueError):
                pass
            self.lacher(radio)

    @staticmethod
    def parle(radio, pret):
        try:
            return bool(pret and radio and radio.emet())
        except (OSError, ValueError):
            return False

    @staticmethod
    def lacher(radio):
        try:
            radio.fermer()
        except Exception:
            pass

    def arreter(self):
        self.fin.set()
