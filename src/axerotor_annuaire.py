# -*- coding: utf-8 -*-
"""
Position d'un OM a partir de son indicatif.

1. QRZ.com, si l'utilisateur a mis son compte (abonnement XML necessaire)
2. HamQTH.com, si l'utilisateur a mis son compte (gratuit)
3. le pays de l'indicatif, chez HamQTH, sans compte

Les mots de passe ne vont qu'a ces deux sites, en HTTPS, et n'apparaissent dans aucun message.
Sous Windows ils sont chiffres pour la session de l'utilisateur (DPAPI).
"""
import base64
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

from axerotor_maj import NOM, contexte_https

QRZ = "https://xmldata.qrz.com/xml/current/"
HAMQTH = "https://www.hamqth.com/xml.php"
PAYS = "https://www.hamqth.com/dxcc_json.php"

SESSIONS, REFUSES = {}, set()       # cles de session ; comptes refuses, a ne pas reessayer


class Introuvable(Exception):
    pass


class CompteRefuse(Exception):
    pass


# ------------------------------------------------------------ Indicatifs
def est_indicatif(texte):
    """'W1AW', 'EA8/F4GOP', 'F4GOP/P'... Un locator ou un azimut n'en est pas un."""
    texte = texte.strip().upper()
    if not 3 <= len(texte) <= 15 or re.fullmatch(r"[A-R]{2}\d{2}([A-X]{2})?", texte):
        return False
    morceaux = texte.split("/")
    return len(morceaux) <= 3 and all(re.fullmatch(r"[A-Z0-9]+", m) for m in morceaux) \
        and any(re.fullmatch(r"[A-Z0-9]{1,3}\d[A-Z0-9]*[A-Z]", m) for m in morceaux)


def decouper(indicatif):
    """-> (indicatif a chercher dans l'annuaire, vrai s'il est chez lui).
    'F4GOP/P' reste pres de chez lui ; 'EA8/F4GOP' ou 'W1AW/7' sont ailleurs : le pays seulement.
    '/MM' et '/AM' (en mer, en vol) n'ont pas de position."""
    morceaux = [m for m in indicatif.upper().split("/")]
    if morceaux[-1] in ("MM", "AM"):
        raise Introuvable("en mer ou en vol")
    morceaux = [m for k, m in enumerate(morceaux) if k == 0 or m not in ("P", "M", "A", "QRP")]
    return "/".join(morceaux), len(morceaux) == 1


def locator(lat, lon):
    x, y = min(359.9999, max(0, lon + 180)), min(179.9999, max(0, lat + 90))
    return "%s%s%d%d%s%s" % (chr(65 + int(x // 20)), chr(65 + int(y // 10)), x % 20 // 2, y % 10 // 1,
                             chr(65 + int(x % 2 * 12)), chr(65 + int(y % 1 * 24)))


def centre(grille):
    """Centre d'un locator de 4 ou 6 caracteres (ou plus), ou None."""
    g = (grille or "").strip().upper()
    if not re.match(r"[A-R]{2}\d{2}([A-X]{2}|$)", g):
        return None
    lon, lat = (ord(g[0]) - 65) * 20 - 180 + int(g[2]) * 2, (ord(g[1]) - 65) * 10 - 90 + int(g[3])
    if len(g) >= 6:
        return lat + (ord(g[5]) - 65 + 0.5) / 24, lon + (ord(g[4]) - 65 + 0.5) / 12
    return lat + 0.5, lon + 1


def coordonnees(lat, lon):
    try:
        lat, lon = float(lat), float(lon)
    except (TypeError, ValueError):
        return None
    if not (-90 <= lat <= 90 and -180 <= lon <= 180) or abs(lat) < 0.01 and abs(lon) < 0.01:
        return None
    return lat, lon


# ------------------------------------------------------------- Questions
def demander(adresse, champs, poste=False):
    texte = urllib.parse.urlencode(champs)
    demande = urllib.request.Request(adresse if poste else adresse + "?" + texte,
                                     data=texte.encode() if poste else None, headers={"User-Agent": NOM})
    with urllib.request.urlopen(demande, timeout=8, context=contexte_https()) as r:
        return r.read(300000).decode("utf-8", "replace")


def lire_xml(texte):
    """{balise: texte}, sans les espaces de noms. La premiere valeur gagne."""
    try:
        racine = ET.fromstring(texte.strip().encode("utf-8"))
    except ET.ParseError:
        raise OSError("réponse illisible") from None
    d = {}
    for e in racine.iter():
        d.setdefault(e.tag.rsplit("}", 1)[-1].lower(), (e.text or "").strip())
    return d


def avec_session(site, compte, ouvrir, question):
    """Pose la question ; rouvre la session une fois si elle a expire."""
    if (site,) + tuple(compte) in REFUSES:
        raise CompteRefuse(site)
    for _ in range(2):
        neuve = (site, compte[0]) not in SESSIONS
        if neuve:
            cle = ouvrir(*compte)
            if not cle:                 # ne pas insister : QRZ bloque 24 h ceux qui insistent
                REFUSES.add((site,) + tuple(compte))
                raise CompteRefuse(site)
            SESSIONS[site, compte[0]] = cle
        d = question(SESSIONS[site, compte[0]])
        if d is not None:
            return d
        SESSIONS.pop((site, compte[0]), None)
    raise CompteRefuse(site)


def chez_qrz(appel, compte):
    def ouvrir(nom, mot):
        return lire_xml(demander(QRZ, {"username": nom, "password": mot, "agent": NOM}, True)).get("key")

    def question(cle):
        d = lire_xml(demander(QRZ, {"s": cle, "callsign": appel}, True))
        if "not found" in d.get("error", "").lower():
            raise Introuvable(appel)
        return d if d.get("call") else None

    d = avec_session("QRZ.com", compte, ouvrir, question)
    if d.get("geoloc", "").lower() in ("dxcc", "state", "none"):    # centre du pays ou de l'etat
        raise Introuvable(appel)
    p = coordonnees(d.get("lat"), d.get("lon")) or centre(d.get("grid"))
    if not p:
        raise Introuvable(appel)
    return p + (d.get("country") or d.get("land") or "",)


def chez_hamqth(appel, compte):
    def ouvrir(nom, mot):
        return lire_xml(demander(HAMQTH, {"u": nom, "p": mot})).get("session_id")

    def question(cle):
        d = lire_xml(demander(HAMQTH, {"id": cle, "callsign": appel, "prg": NOM}))
        if "not found" in d.get("error", "").lower():
            raise Introuvable(appel)
        return d if d.get("callsign") else None

    d = avec_session("HamQTH", compte, ouvrir, question)
    p = centre(d.get("grid"))           # sans locator, sa position n'est pas sure
    if not p:
        raise Introuvable(appel)
    return p + (d.get("country", ""),)


def chez_pays(appel):
    try:
        d = json.loads(demander(PAYS, {"callsign": appel}))
    except ValueError:
        raise Introuvable(appel) from None
    except urllib.error.HTTPError as e:
        if e.code == 404:
            raise Introuvable(appel) from None
        raise
    p = coordonnees(d.get("lat"), d.get("lng")) if isinstance(d, dict) else None
    if not p:
        raise Introuvable(appel)
    return p + (str(d.get("name") or ""),)


def raison(erreur):
    """Cause d'une panne, sans jamais citer l'adresse demandee (elle peut contenir un mot de passe)."""
    if isinstance(erreur, urllib.error.HTTPError):
        return "HTTP %d" % erreur.code
    if isinstance(erreur, urllib.error.URLError):
        return type(erreur.reason).__name__ if not isinstance(erreur.reason, str) else "URLError"
    return type(erreur).__name__


def chercher(indicatif, comptes, noter=lambda site, cause: None):
    """-> {'lat', 'lon', 'locator', 'pays', 'site', 'precis'}.
    comptes : {'QRZ.com': (nom, mot de passe), 'HamQTH': (...)}, vides si absents.
    noter(site, cause) : 'refuse' ou la panne. Introuvable, ou OSError si rien n'a repondu."""
    appel, chez_lui = decouper(indicatif)
    for site, question in (("QRZ.com", chez_qrz), ("HamQTH", chez_hamqth)) if chez_lui else ():
        compte = comptes.get(site) or ("", "")
        if not all(compte):
            continue
        try:
            lat, lon, pays = question(appel, compte)
            return {"lat": lat, "lon": lon, "locator": locator(lat, lon), "pays": pays, "site": site, "precis": True}
        except Introuvable:
            pass
        except CompteRefuse:
            noter(site, "refuse")
        except (OSError, ValueError) as e:
            noter(site, raison(e))
    try:
        lat, lon, pays = chez_pays(appel)
    except (OSError, ValueError) as e:
        noter("HamQTH", raison(e))
        raise OSError(raison(e)) from None
    return {"lat": lat, "lon": lon, "locator": "", "pays": pays, "site": "HamQTH", "precis": False}


# ---------------------------------------------------- Mots de passe gardes
def dpapi(octets, chiffrer):
    import ctypes

    class Bloc(ctypes.Structure):
        _fields_ = [("n", ctypes.c_uint32), ("p", ctypes.c_void_p)]

    zone = ctypes.create_string_buffer(octets, len(octets))
    entree, sortie = Bloc(len(octets), ctypes.cast(zone, ctypes.c_void_p)), Bloc()
    f = ctypes.windll.crypt32.CryptProtectData if chiffrer else ctypes.windll.crypt32.CryptUnprotectData
    if not f(ctypes.byref(entree), None, None, None, None, 1, ctypes.byref(sortie)):
        raise ValueError("Windows n'a pas pu protéger ou relire le mot de passe")
    try:
        return ctypes.string_at(sortie.p, sortie.n)
    finally:
        ctypes.windll.kernel32.LocalFree(ctypes.c_void_p(sortie.p))


def proteger(mot):
    """Pour le fichier de reglages. Sous Linux, c'est le fichier qui est reserve a l'utilisateur."""
    if not mot:
        return ""
    if os.name == "nt":
        return "windows:" + base64.b64encode(dpapi(mot.encode("utf-8"), True)).decode()
    return "base64:" + base64.b64encode(mot.encode("utf-8")).decode()


def retrouver(garde):
    """Le mot de passe, ou '' (fichier venu d'un autre PC ou d'un autre utilisateur)."""
    genre, _, texte = (garde or "").partition(":")
    try:
        octets = base64.b64decode(texte, validate=True)
        return (dpapi(octets, False) if genre == "windows" and os.name == "nt" else
                octets if genre == "base64" else b"").decode("utf-8")
    except (OSError, ValueError):
        return ""
