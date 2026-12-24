# -*- coding: utf-8 -*-
"""
Satellites radioamateurs : ou sont-ils, quand passent-ils, et comment les suivre.

Orbites : telechargees chez CelesTrak (format CSV), gardees dans axerotor_orbites.csv.
  L'ancien format TLE n'est pas utilise : il ne connait plus les nouveaux satellites.
Calcul  : modele SGP4, publie dans "Spacetrack Report #3" et revu par D. Vallado (2006), pour les
  orbites basses (moins de 225 minutes par tour). Les satellites plus lointains sont refuses.

Aucun affichage ici, et aucun ordre au rotor : suivre() dit seulement ou pointer.
"""
import calendar
import csv
import io
import math
import os
import re
import time
import urllib.error

from axerotor_maj import ouvrir

ADRESSE = "https://celestrak.org/NORAD/elements/gp.php?%s&FORMAT=csv"
COLONNES = ("OBJECT_NAME", "EPOCH", "MEAN_MOTION", "ECCENTRICITY", "INCLINATION", "RA_OF_ASC_NODE",
            "ARG_OF_PERICENTER", "MEAN_ANOMALY", "NORAD_CAT_ID", "BSTAR")
# Numero de catalogue, nom, coche au depart. IO-86 ne passe que pres de l'equateur.
CONNUS = ((25544, "ISS", True), (27607, "SO-50", True), (44909, "RS-44", True), (7530, "AO-7", True),
          (24278, "FO-29", True), (43803, "JO-97", True), (61781, "AO-123", True), (39444, "AO-73", True),
          (43017, "AO-91", True), (40931, "IO-86", False))
FRAICHES, PERIMEES = 24 * 3600, 30 * 86400      # age des orbites : a renouveler, inutilisables

# Constantes WGS-72, celles des orbites publiees
MU, RT, J2, J3, J4 = 398600.8, 6378.135, 0.001082616, -0.00000253881, -0.00000165597
KE, J3J2, TOUR = 60 / math.sqrt(RT ** 3 / MU), J3 / J2, 2 * math.pi
# La Terre (WGS-84), pour la station
RAYON, APLATI = 6378.137, 1 / 298.257223563


class Orbite:
    """Un satellite. ValueError si la ligne est illisible ou l'orbite trop haute."""

    def __init__(self, ligne):
        try:
            self.numero, self.nom = int(ligne["NORAD_CAT_ID"]), ligne["OBJECT_NAME"].strip()
            self.epoque = lire_date(ligne["EPOCH"])
            n, self.e = float(ligne["MEAN_MOTION"]) * TOUR / 1440, float(ligne["ECCENTRICITY"])
            self.i, self.noeud, self.perigee, self.m = (math.radians(float(ligne[c])) for c in (
                "INCLINATION", "RA_OF_ASC_NODE", "ARG_OF_PERICENTER", "MEAN_ANOMALY"))
            self.bstar = float(ligne["BSTAR"])
        except (KeyError, TypeError, AttributeError):
            raise ValueError("orbite illisible") from None
        if not all(map(math.isfinite, (n, self.e, self.i, self.noeud, self.perigee, self.m, self.bstar))) \
                or n <= 0 or not 0 <= self.e < 0.9:
            raise ValueError("orbite illisible")
        self.preparer(n)

    def preparer(self, n):
        """Tout ce qui ne depend pas de l'heure."""
        e, i, b = self.e, self.i, self.bstar
        c, s = math.cos(i), math.sin(i)
        c2, e2 = c * c, e * e
        o2 = 1 - e2
        o = math.sqrt(o2)
        a = (KE / n) ** (2 / 3)
        d = 0.75 * J2 * (3 * c2 - 1) / (o * o2)
        x = d / (a * a)
        a *= 1 - x * x - x * (1 / 3 + 134 * x * x / 81)
        n /= 1 + d / (a * a)
        if TOUR / n >= 225:
            raise ValueError("orbite trop haute")
        a = (KE / n) ** (2 / 3)
        self.n, self.a = n, a
        p = a * o2
        c5 = 1 - 5 * c2
        c41 = 3 * c2 - 1
        rp = a * (1 - e)
        if rp < 1:
            raise ValueError("orbite illisible")
        self.simple = rp < 220 / RT + 1
        # Freinage de l'air, selon l'altitude la plus basse
        bas, sf, qz = (rp - 1) * RT, 78 / RT + 1, ((120 - 78) / RT) ** 4
        if bas < 156:
            sf = 20 if bas < 98 else bas - 78
            qz, sf = ((120 - sf) / RT) ** 4, sf / RT + 1
        t = 1 / (a - sf)
        eta = a * e * t
        eta2, ee = eta * eta, e * eta
        psi = abs(1 - eta2)
        k = qz * t ** 4
        k1 = k / psi ** 3.5
        cc2 = k1 * n * (a * (1 + 1.5 * eta2 + ee * (4 + eta2))
                        + 0.375 * J2 * t / psi * c41 * (8 + 3 * eta2 * (8 + eta2)))
        self.c1 = b * cc2
        cc3 = -2 * k * t * J3J2 * n * s / e if e > 1e-4 else 0
        s2 = 1 - c2
        self.c4 = 2 * n * k1 * a * o2 * (eta * (2 + 0.5 * eta2) + e * (0.5 + 2 * eta2)
                                         - J2 * t / (a * psi) * (
                                             -3 * c41 * (1 - 2 * ee + eta2 * (1.5 - 0.5 * ee))
                                             + 0.75 * s2 * (2 * eta2 - ee * (1 + eta2)) * math.cos(2 * self.perigee)))
        self.c5 = 2 * k1 * a * o2 * (1 + 2.75 * (eta2 + ee) + ee * eta2)
        # Derive lente de l'orbite
        c4, q = c2 * c2, 1 / (p * p)
        t1 = 1.5 * J2 * q * n
        t2 = 0.5 * t1 * J2 * q
        t3 = -0.46875 * J4 * q * q * n
        self.dm = n + 0.5 * t1 * o * c41 + 0.0625 * t2 * o * (13 - 78 * c2 + 137 * c4)
        self.dp = -0.5 * t1 * c5 + 0.0625 * t2 * (7 - 114 * c2 + 395 * c4) + t3 * (3 - 36 * c2 + 49 * c4)
        h1 = -t1 * c
        self.dn = h1 + (0.5 * t2 * (4 - 19 * c2) + 2 * t3 * (3 - 7 * c2)) * c
        self.omgcof = b * cc3 * math.cos(self.perigee)
        self.xmcof = -2 / 3 * k * b / ee if e > 1e-4 else 0
        self.nodecf = 3.5 * o2 * h1 * self.c1
        self.t2cof = 1.5 * self.c1
        self.xlcof = -0.25 * J3J2 * s * (3 + 5 * c) / (1 + c if abs(c + 1) > 1.5e-12 else 1.5e-12)
        self.aycof = -0.5 * J3J2 * s
        self.eta, self.delmo = eta, (1 + eta * math.cos(self.m)) ** 3
        self.sinmo, self.c41, self.s2, self.c7 = math.sin(self.m), c41, s2, 7 * c2 - 1
        self.cosi, self.sini = c, s
        c1 = self.c1
        c12 = c1 * c1
        self.d2 = 4 * a * t * c12
        x = self.d2 * t * c1 / 3
        self.d3 = (17 * a + sf) * x
        self.d4 = 0.5 * x * a * t * (221 * a + 31 * sf) * c1
        self.t3cof = self.d2 + 2 * c12
        self.t4cof = 0.25 * (3 * self.d3 + c1 * (12 * self.d2 + 10 * c12))
        self.t5cof = 0.2 * (3 * self.d4 + 12 * c1 * self.d3 + 6 * self.d2 ** 2 + 15 * c12 * (2 * self.d2 + c12))

    def espace(self, heure):
        """Position (km) dans un repere qui ne tourne pas avec la Terre (TEME).
        ValueError si le satellite est retombe."""
        t = (heure - self.epoque) / 60
        t2 = t * t
        m, p = self.m + self.dm * t, self.perigee + self.dp * t
        noeud = self.noeud + self.dn * t + self.nodecf * t2
        ta, te, tl = 1 - self.c1 * t, self.bstar * self.c4 * t, self.t2cof * t2
        if not self.simple:
            d = self.omgcof * t + self.xmcof * ((1 + self.eta * math.cos(m)) ** 3 - self.delmo)
            m, p = m + d, p - d
            t3, t4 = t2 * t, t2 * t2
            ta -= self.d2 * t2 + self.d3 * t3 + self.d4 * t4
            te += self.bstar * self.c5 * (math.sin(m) - self.sinmo)
            tl += self.t3cof * t3 + t4 * (self.t4cof + t * self.t5cof)
        a = (KE / self.n) ** (2 / 3) * ta * ta
        e = self.e - te
        if e >= 1 or e < -0.001 or a < 0.95:
            raise ValueError("satellite retombé")
        e = max(e, 1e-6)
        m += self.n * tl
        # Petites oscillations de longue duree, puis equation de Kepler
        ax = e * math.cos(p)
        x = 1 / (a * (1 - e * e))
        ay = e * math.sin(p) + x * self.aycof
        u = (m + p + x * self.xlcof * ax) % TOUR
        f = u
        for _ in range(10):
            sf, cf = math.sin(f), math.cos(f)
            pas = (u - ay * cf + ax * sf - f) / (1 - cf * ax - sf * ay)
            f += max(-0.95, min(0.95, pas))
            if abs(pas) < 1e-12:
                break
        sf, cf = math.sin(f), math.cos(f)
        ec, es = ax * cf + ay * sf, ax * sf - ay * cf
        el2 = ax * ax + ay * ay
        pl = a * (1 - el2)
        if pl < 0:
            raise ValueError("satellite retombé")
        r = a * (1 - ec)
        b = math.sqrt(1 - el2)
        x = es / (1 + b)
        su, cu = a / r * (sf - ay - ax * x), a / r * (cf - ax + ay * x)
        u = math.atan2(su, cu)
        s2u, c2u = 2 * cu * su, 1 - 2 * su * su
        k1 = 0.5 * J2 / pl
        k2 = k1 / pl
        r = r * (1 - 1.5 * k2 * b * self.c41) + 0.5 * k1 * self.s2 * c2u
        if r < 1:
            raise ValueError("satellite retombé")
        u -= 0.25 * k2 * self.c7 * s2u
        noeud += 1.5 * k2 * self.cosi * s2u
        i = self.i + 1.5 * k2 * self.cosi * self.sini * c2u
        su, cu, sn, cn, si, ci = (g(v) for v in (u, noeud, i) for g in (math.sin, math.cos))
        r *= RT
        return r * (cn * cu - sn * ci * su), r * (sn * cu + cn * ci * su), r * si * su

    def terre(self, heure):
        """La meme position, dans un repere qui tourne avec la Terre."""
        x, y, z = self.espace(heure)
        a = temps_sideral(heure)
        c, s = math.cos(a), math.sin(a)
        return c * x + s * y, c * y - s * x, z

    def dessous(self, heure):
        """Latitude, longitude (degres) et altitude (km) du point survole."""
        x, y, z = self.terre(heure)
        q, e2 = math.hypot(x, y), APLATI * (2 - APLATI)
        lat = math.atan2(z, q)
        for _ in range(4):
            c = RAYON / math.sqrt(1 - e2 * math.sin(lat) ** 2)
            lat = math.atan2(z + c * e2 * math.sin(lat), q)
        return math.degrees(lat), math.degrees(math.atan2(y, x)), math.hypot(q, z) - RAYON


def lire_date(texte):
    """'2026-12-24T03:12:45.123456' (UTC) -> secondes."""
    date, _, reste = texte.strip().rstrip("Z").partition(".")
    return calendar.timegm(time.strptime(date, "%Y-%m-%dT%H:%M:%S")) + float("0." + (reste or "0"))


def temps_sideral(heure):
    """Angle de la Terre, en radians (UT1 et UTC confondus : moins d'une seconde d'ecart)."""
    j = heure / 86400 + 2440587.5 - 2451545.0
    t = j / 36525
    s = 67310.54841 + (876600 * 3600 + 8640184.812866) * t + 0.093104 * t * t - 6.2e-6 * t ** 3
    return math.radians(s / 240) % TOUR


class Station:
    """Un lieu, d'ou l'on regarde les satellites."""

    def __init__(self, lat, lon):
        a, b = math.radians(lat), math.radians(lon)
        e2 = APLATI * (2 - APLATI)
        c = RAYON / math.sqrt(1 - e2 * math.sin(a) ** 2)
        self.ici = c * math.cos(a) * math.cos(b), c * math.cos(a) * math.sin(b), c * (1 - e2) * math.sin(a)
        self.axes = ((-math.sin(b), math.cos(b), 0.0),                                              # est
                     (-math.sin(a) * math.cos(b), -math.sin(a) * math.sin(b), math.cos(a)),         # nord
                     (math.cos(a) * math.cos(b), math.cos(a) * math.sin(b), math.sin(a)))           # haut

    def viser(self, orbite, heure):
        """-> (azimut de 0 a 360, elevation de -90 a 90)."""
        d = [v - w for v, w in zip(orbite.terre(heure), self.ici)]
        est, nord, haut = (sum(v * w for v, w in zip(d, axe)) for axe in self.axes)
        return math.degrees(math.atan2(est, nord)) % 360, math.degrees(math.atan2(haut, math.hypot(est, nord)))


# ------------------------------------------------------------- Passages
class Passage:
    """Du lever au coucher. points : [(heure, azimut, elevation)], toutes les 10 secondes environ."""

    def __init__(self, orbite, station, lever, coucher):
        self.orbite, self.station, self.lever, self.coucher = orbite, station, lever, coucher
        n = max(2, math.ceil((coucher - lever) / 10))
        self.points = [(h,) + station.viser(orbite, h) for h in
                       (lever + (coucher - lever) * k / n for k in range(n + 1))]
        self.t_maxi, _, self.maxi = max(self.points, key=lambda p: p[2])

    @property
    def numero(self):
        return self.orbite.numero


def horizon(orbite, station, a, b):
    """Heure, a 0,1 seconde pres, ou le satellite franchit l'horizon entre a et b."""
    monte = station.viser(orbite, b)[1] > 0
    while b - a > 0.1:
        m = (a + b) / 2
        if (station.viser(orbite, m)[1] > 0) == monte:
            b = m
        else:
            a = m
    return b


def passages(orbite, station, debut, heures=24, mini=0):
    """Les passages qui finissent apres 'debut', dans l'ordre. mini : elevation maximale exigee.
    Celui qui est en cours est rendu en entier."""
    trouves, fin, t = [], debut + heures * 3600, debut
    try:
        while station.viser(orbite, t)[1] > 0:          # deja la : remonter jusqu'a son lever
            t -= 60
            if debut - t > 7200:
                return []
        avant = t
        while t < fin:
            el = station.viser(orbite, t)[1]
            if el > 0:
                lever = horizon(orbite, station, avant, t)
                while station.viser(orbite, t)[1] > 0:
                    avant, t = t, t + 60
                    if t - lever > 7200:
                        return trouves
                coucher = horizon(orbite, station, avant, t)
                if coucher > debut:
                    p = Passage(orbite, station, lever, coucher)
                    if p.maxi >= mini:
                        trouves.append(p)
            avant, t = t, t + (240 if el < -35 else 30)
    except ValueError:                                  # satellite retombe
        pass
    return trouves


# ---------------------------------------------------------------- Suivi
def retourner(az, el):
    """La meme direction, antenne passee par-dessus la tete (elevation de 90 a 180)."""
    return (az + 180) % 360, 180 - el


def franchit(azimuts, butee):
    """Vrai si ces azimuts, pris dans l'ordre, passent par la butee."""
    a = [(v - butee) % 360 for v in azimuts]
    return any(abs(v - w) > 180 for v, w in zip(a, a[1:]))


def choisir_sens(points, butee, el_maxi, permis=lambda az: True):
    """-> (retourne, franchit). retourne : suivre par-dessus la tete, si cela evite de faire un tour
    complet en plein passage, ou des azimuts interdits.
    points : ceux du passage qui restent a suivre. butee : azimut de la butee du rotor.
    permis(azimut) : vrai si le rotor peut y aller."""
    def defauts(azimuts):
        return sum(not permis(a) for a in azimuts), franchit(azimuts, butee)

    droit = defauts([p[1] for p in points])
    if el_maxi >= 180 and any(droit):
        envers = defauts([retourner(*p[1:])[0] for p in points])
        if envers < droit:
            return True, envers[1]
    return False, droit[1]


# -------------------------------------------------------------- Orbites
def lire_csv(texte):
    """{numero: Orbite}, sans les lignes illisibles ni les satellites trop lointains."""
    trouves = {}
    for ligne in csv.DictReader(io.StringIO(texte.lstrip("\ufeff"))):
        try:
            o = Orbite(ligne)
        except ValueError:
            continue
        o.ligne = {c: ligne[c] for c in COLONNES}
        trouves[o.numero] = o
    return trouves


def ecrire(chemin, orbites):
    """Remplace le fichier d'un coup : une coupure ne laisse jamais un fichier a moitie ecrit."""
    with open(chemin + ".neuf", "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, COLONNES)
        w.writeheader()
        w.writerows(o.ligne for o in orbites.values())
    os.replace(chemin + ".neuf", chemin)


def relire(chemin):
    """-> ({numero: Orbite}, heure du telechargement). ({}, 0) sans fichier."""
    try:
        with open(chemin, encoding="utf-8") as f:
            return lire_csv(f.read()), os.path.getmtime(chemin)
    except (OSError, UnicodeDecodeError, csv.Error):
        return {}, 0


def demander(question):
    with ouvrir(ADRESSE % question, 15) as r:
        return lire_csv(r.read(3000000).decode("utf-8", "replace"))


def telecharger(numeros):
    """Les satellites radioamateurs, et ceux de 'numeros' qui n'en font pas partie. OSError sinon."""
    trouves = demander("GROUP=amateur")
    if not trouves:
        raise OSError("réponse illisible")
    for n in numeros:
        if n not in trouves:
            try:
                trouves.update(demander("CATNR=%d" % n))
            except urllib.error.HTTPError as e:         # numero inconnu : garder les autres
                if e.code != 404:
                    raise
    return trouves


def nom_court(nom):
    """'OSCAR 7 (AO-7)' -> 'AO-7'."""
    m = re.search(r"\(([^()]{2,12})\)\s*$", nom)
    return (m.group(1) if m else nom).strip()[:14]
