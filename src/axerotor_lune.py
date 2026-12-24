# -*- coding: utf-8 -*-
"""
La Lune, pour l'EME : ou est-elle, quand se leve-t-elle, a quelle distance.

Calcul : les plus grands termes de la theorie ELP-2000/82, selon Jean Meeus ("Astronomical
  Algorithms", chapitre 47). Pas besoin d'Internet.
Lune() se presente comme une Orbite d'axerotor_satellites : la meme poursuite sert pour les deux.
"""
import math

import axerotor_satellites as satellites

NUMERO = 0                  # a la place d'un numero de catalogue
PERIGEE = 356500            # km : au plus pres, la reference des pertes EME
AVANCE_TT = 69              # secondes entre l'heure UTC et l'heure des calculs astronomiques
PAS_POINTS = 120            # secondes entre deux points d'un passage

# Multiples de D, M, M', F ; longitude (1e-6 degre) ; distance (m)
LONGITUDE = (
    (0, 0, 1, 0, 6288774, -20905355), (2, 0, -1, 0, 1274027, -3699111), (2, 0, 0, 0, 658314, -2955968),
    (0, 0, 2, 0, 213618, -569925), (0, 1, 0, 0, -185116, 48888), (0, 0, 0, 2, -114332, -3149),
    (2, 0, -2, 0, 58793, 246158), (2, -1, -1, 0, 57066, -152138), (2, 0, 1, 0, 53322, -170733),
    (2, -1, 0, 0, 45758, -204586), (0, 1, -1, 0, -40923, -129620), (1, 0, 0, 0, -34720, 108743),
    (0, 1, 1, 0, -30383, 104755), (2, 0, 0, -2, 15327, 10321), (0, 0, 1, 2, -12528, 0),
    (0, 0, 1, -2, 10980, 79661), (4, 0, -1, 0, 10675, -34782), (0, 0, 3, 0, 10034, -23210),
    (4, 0, -2, 0, 8548, -21636), (2, 1, -1, 0, -7888, 24208), (2, 1, 0, 0, -6766, 30824),
    (1, 0, -1, 0, -5163, -8379), (1, 1, 0, 0, 4987, -16675), (2, -1, 1, 0, 4036, -12831),
    (2, 0, 2, 0, 3994, -10445), (4, 0, 0, 0, 3861, -11650), (2, 0, -3, 0, 3665, 14403))
# Multiples de D, M, M', F ; latitude (1e-6 degre)
LATITUDE = (
    (0, 0, 0, 1, 5128122), (0, 0, 1, 1, 280602), (0, 0, 1, -1, 277693), (2, 0, 0, -1, 173237),
    (2, 0, -1, 1, 55413), (2, 0, -1, -1, 46271), (2, 0, 0, 1, 32573), (0, 0, 2, 1, 17198),
    (2, 0, 1, -1, 9266), (0, 0, 2, -1, 8822), (2, -1, 0, -1, 8216), (2, 0, -2, -1, 4324), (2, 0, 1, 1, 4200))


def siecles(heure):
    return ((heure + AVANCE_TT) / 86400 + 2440587.5 - 2451545.0) / 36525


def ecliptique(heure):
    """-> (longitude, latitude en radians, distance en km), depuis le centre de la Terre."""
    t = siecles(heure)
    l0, d, m, mp, f = (math.radians((a + b * t + c * t * t) % 360) for a, b, c in (
        (218.3164477, 481267.88123421, -0.0015786), (297.8501921, 445267.1114034, -0.0018819),
        (357.5291092, 35999.0502909, -0.0001536), (134.9633964, 477198.8675055, 0.0087414),
        (93.2720950, 483202.0175233, -0.0036539)))
    e = 1 - 0.002516 * t                    # l'orbite de la Terre s'arrondit peu a peu
    lon = lat = 0
    km = 385000.56
    for a, b, c, g, x, y in LONGITUDE:
        angle, k = a * d + b * m + c * mp + g * f, e ** abs(b)
        lon += k * x * math.sin(angle)
        km += k * y * math.cos(angle) / 1000
    for a, b, c, g, x in LATITUDE:
        lat += e ** abs(b) * x * math.sin(a * d + b * m + c * mp + g * f)
    return l0 + math.radians(lon / 1e6), math.radians(lat / 1e6), km


def soleil(heure):
    """Longitude du Soleil, en radians."""
    t = siecles(heure)
    m = math.radians(357.52911 + 35999.05029 * t)
    return math.radians((280.46646 + 36000.76983 * t + 1.914602 * math.sin(m) + 0.019993 * math.sin(2 * m)) % 360)


class Lune:
    numero, nom = NUMERO, "Lune"

    def terre(self, heure):
        """Position (km) dans un repere qui tourne avec la Terre."""
        lon, lat, km = ecliptique(heure)
        o = math.radians(23.4392911 - 0.0130042 * siecles(heure))
        x, y, z = math.cos(lat) * math.cos(lon), math.cos(lat) * math.sin(lon), math.sin(lat)
        y, z = y * math.cos(o) - z * math.sin(o), y * math.sin(o) + z * math.cos(o)
        a = satellites.temps_sideral(heure)
        c, s = math.cos(a), math.sin(a)
        return km * (c * x + s * y), km * (c * y - s * x), km * z

    dessous = satellites.Orbite.dessous


def distance(station, heure):
    """Km entre la station et la Lune."""
    return math.dist(Lune().terre(heure), station.ici)


def perte(km):
    """dB de plus sur l'aller et retour, par rapport a la Lune au plus pres."""
    return max(0.0, 40 * math.log10(km / PERIGEE))


def phase(heure):
    """-> (part eclairee de 0 a 1, vrai si elle grandit)."""
    lon, lat, _ = ecliptique(heure)
    ecart = lon - soleil(heure)
    return (1 - math.cos(lat) * math.cos(ecart)) / 2, math.sin(ecart) > 0


def passages(station, debut, heures=48, mini=0):
    """Les passages qui commencent avant la fin de la recherche et finissent apres 'debut'.
    Pres des poles, la Lune reste levee plusieurs jours : le passage est alors coupe a 24 heures,
    et le suivant commence aussitot."""
    lune, trouves, pas, jour = Lune(), [], 600, 86400

    def levee(t):
        return station.viser(lune, t)[1] > 0

    t = debut
    while levee(t) and debut - t < jour / 2:    # deja la : remonter jusqu'a son lever
        t -= pas
    ici, lever = levee(t), t
    while ici or t < debut + heures * 3600:
        avant, t = t, t + pas
        avant_ici, ici = ici, levee(t)
        if ici and not avant_ici:
            lever = satellites.horizon(lune, station, avant, t)
        elif avant_ici and (not ici or t - lever >= jour):
            coucher = t if ici else satellites.horizon(lune, station, avant, t)
            if coucher > debut:
                p = satellites.Passage(lune, station, lever, coucher, PAS_POINTS)
                if p.maxi >= mini:
                    trouves.append(p)
            lever = t
            if t >= debut + heures * 3600:
                break
    return trouves
