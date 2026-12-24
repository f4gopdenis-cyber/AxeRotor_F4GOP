# -*- coding: utf-8 -*-
"""
Meteo prevue autour de la station : rafales (pour prevenir l'OM), vent, temperature, pluie, orage.

Previsions : Open-Meteo.com (licence CC BY 4.0), sans compte ni cle.
Seule une position arrondie a 0,1 degre (10 km environ) est envoyee : ni locator, ni indicatif.

Aucun affichage ici, et aucun ordre au rotor.
"""
import json
import math
import time
import urllib.parse

from axerotor_maj import ouvrir

ADRESSE = ("https://api.open-meteo.com/v1/forecast?latitude=%.1f&longitude=%.1f"
           "&current=wind_gusts_10m,wind_speed_10m,wind_direction_10m,temperature_2m,"
           "relative_humidity_2m,pressure_msl,weather_code,is_day"
           "&hourly=wind_gusts_10m,precipitation,weather_code&forecast_hours=8&timeformat=unixtime&wind_speed_unit=kmh")
VILLES = "https://geocoding-api.open-meteo.com/v1/search?count=10&format=json&%s"
ORAGES = (95, 96, 99)       # codes de l'OMM
# Premier code, texte, dessin
TEMPS = ((0, "Ciel clair", "soleil"), (1, "Peu nuageux", "eclaircies"), (2, "Nuageux", "eclaircies"), (3, "Couvert", "nuage"),
         (45, "Brouillard", "brouillard"), (51, "Bruine", "pluie"), (61, "Pluie", "pluie"), (71, "Neige", "neige"),
         (80, "Averses", "pluie"), (85, "Averses de neige", "neige"), (95, "Orage", "orage"))
NUIT = {"soleil": "lune", "eclaircies": "nuit nuageuse"}
PERIMEE = 3 * 3600      # sans nouvelles depuis ce temps, une prevision ne sert plus


def adresse(lat, lon):
    return ADRESSE % (lat, lon)


class Prevision:
    """Rafales en km/h. ValueError si la reponse est illisible. Le reste vaut None, ou est vide, s'il manque."""

    def __init__(self, reponse, recue=None):
        self.recue = time.time() if recue is None else recue
        try:
            self.actuelle = nombre(reponse["current"]["wind_gusts_10m"])
            h = reponse["hourly"]
            # Chaque valeur est la plus forte rafale de l'heure qui finit a l'instant donne.
            self.heures = [(int(t) - 3600, nombre(v)) for t, v in zip(h["time"], h["wind_gusts_10m"])
                           if v is not None]
            self.temperature, self.vent, self.direction, self.humidite, self.pression, self.code, jour = (
                mesure(reponse["current"].get(k)) for k in (
                    "temperature_2m", "wind_speed_10m", "wind_direction_10m", "relative_humidity_2m", "pressure_msl",
                    "weather_code", "is_day"))
            self.jour = jour != 0
            self.pluies = [(int(t) - 3600, mesure(v)) for t, v in zip(h["time"], h.get("precipitation") or [])]
            self.codes = [(int(t), v) for t, v in zip(h["time"], h.get("weather_code") or []) if v is not None]
        except (KeyError, TypeError, AttributeError):
            raise ValueError("prévision illisible") from None

    def alerte(self, seuil, avance, t=None):
        """-> (rafale, debut de l'heure la plus forte, ou None si c'est maintenant), ou None.
        avance : nombre d'heures regardees ; 0 = le vent actuel seulement."""
        t = time.time() if t is None else t
        if t - self.recue > PERIMEE:
            return None
        fortes = [(v, debut) for debut, v in self.heures
                  if debut + 3600 > t and debut < t + 3600 * avance and v >= seuil]
        if self.actuelle >= seuil:
            fortes.append((self.actuelle, t))
        if not fortes:
            return None
        rafale, debut = max(fortes, key=lambda f: (f[0], -f[1]))
        return round(rafale), debut if debut > t else None

    def pluie_prevue(self, heures, t):
        """Millimetres d'ici tant d'heures, ou None si on ne sait pas."""
        prochaines = [v for debut, v in self.pluies if debut + 3600 > t][:heures]
        return sum(prochaines) if len(prochaines) == heures and None not in prochaines else None

    def orage(self, heures, t):
        """-> heure du premier orage prevu, 0 s'il n'y en a pas, None si on ne sait pas."""
        proches = [(h, code) for h, code in self.codes if t - 3600 < h <= t + 3600 * heures]
        return next((h for h, code in proches if code in ORAGES), 0) if proches else None


def mesure(v):
    """Un nombre, ou None s'il manque."""
    v = None if v is None else float(v)
    return v if v is not None and math.isfinite(v) else None


def nombre(v):
    v = float(v)
    if not math.isfinite(v) or not 0 <= v < 500:
        raise ValueError("prévision illisible")
    return v


def telecharger(lat, lon):
    with ouvrir(adresse(lat, lon), 15) as r:
        return Prevision(json.loads(r.read(100000).decode("utf-8")))


def temps(code):
    """Le temps en un mot."""
    return [nom for premier, nom, _ in TEMPS if premier <= code or premier == 0][-1]


def dessin(code, jour):
    """Le nom de son icone, de jour ou de nuit."""
    genre = [d for premier, _, d in TEMPS if premier <= code or premier == 0][-1]
    return genre if jour else NUIT.get(genre, genre)


def chercher_ville(nom, langue):
    """-> [(ville, region et pays, latitude, longitude)]. Seul le nom tape est envoye."""
    with ouvrir(VILLES % urllib.parse.urlencode({"name": nom, "language": langue}), 15) as r:
        reponse = json.loads(r.read(200000).decode("utf-8"))
    villes = []
    for v in reponse.get("results") or []:
        try:
            region = ", ".join(q for q in (v.get("admin2") or v.get("admin1"), v.get("country")) if q)
            villes.append((str(v["name"]), region, round(float(v["latitude"]), 4), round(float(v["longitude"]), 4)))
        except (KeyError, TypeError, ValueError):
            pass
    return villes
