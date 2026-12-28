#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
AxeRotor F4GOP - pilotage de deux rotors - version 0.43

Lancement :  py AxeRotor_F4GOP.py
Les modules Pillow (dessin) et pyserial (port COM) s'installent au premier lancement.

Utilisation : Reglages, choisir le port, Connecter. Le protocole est trouve tout seul.
  - GS-232 : C (lire), S (stop), Mxxx (aller a xxx degres).
  - D Prosistel : A? (lire), AG999 (stop), AGxxx (aller a xxx degres),
    AS (fin de l'envoi continu, pour reveiller un boitier devenu muet).
  - Rotor azimut + elevation (Yaesu G-5500...) : GS-232 avec C2 (lire les deux) et
    Wxxx yyy (aller a xxx degres d'azimut et yyy degres d'elevation).
  - Autres marques : par Hamlib (dossier "hamlib", programme rotctld).

Autres logiciels (OpsLog, Log4OM, DXLog.net, N1MM+...) : le programme ecoute en UDP
comme PstRotator. Rotor 1 : ports 12000 et 12040. Rotor 2 : ports 12002 et 12041.
La position est renvoyee sur le port + 1.

Contours du monde : Natural Earth (domaine public), via world-atlas.
Photos de la Terre (terre_jour.jpg, terre_villes.jpg) : NASA (domaine public), via three-globe.
"""
import base64
import datetime
import functools
import io
import json
import locale
import math
import os
import queue
import re
import shutil
import socket
import random
import secrets
import struct
import subprocess
import sys
import threading
import time
import tkinter as tk
import traceback
import webbrowser
import zlib
from collections import deque
from tkinter import font as tkfont
from tkinter import colorchooser, filedialog, messagebox, ttk

import axerotor_annuaire as annuaire
import axerotor_lune as lune
import axerotor_maj as maj
import axerotor_radio as radio
import axerotor_satellites as satellites
import axerotor_son as son
import axerotor_telephone as telephone
import axerotor_veille as veille
import axerotor_vent as vent
from axerotor_langues import CARDINAUX, LANGUES, TRADUCTIONS

try:                                # utile seulement pour les ports COM
    import serial
    from serial.tools import list_ports
except ImportError:
    serial = None
try:                                # dessin de la fenetre
    from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageOps, ImageTk
except ImportError:
    Image = None

VERSION = "0.46"
DOSSIER = os.path.dirname(os.path.abspath(sys.executable if getattr(sys, "frozen", False) else sys.argv[0]))
FICHIER_CONFIG = os.path.join(DOSSIER, "axerotor_f4gop.json")
# Reglages des versions 0.1 a 0.16, quand le programme s'appelait Rotors F4GOP
ANCIENS = [os.path.join(d, "rotors_f4gop.json") for d in
           (DOSSIER, os.path.join(os.path.dirname(DOSSIER), "Rotors_F4GOP"))]
FICHIER_LOGO = os.path.join(DOSSIER, "logo_perso.png")
FICHIER_ORBITES = os.path.join(DOSSIER, "axerotor_orbites.csv")

if sys.platform.startswith("linux") and getattr(sys, "frozen", False):
    # Les programmes lances d'ici (rotctld, navigateur) doivent utiliser les bibliotheques du systeme.
    avant = os.environ.pop("LD_LIBRARY_PATH_ORIG", None)
    os.environ.pop("LD_LIBRARY_PATH", None)
    if avant:
        os.environ["LD_LIBRARY_PATH"] = avant

# Polices de Windows ; ailleurs, celles que le systeme designe.
POLICE_TEXTE, POLICE_FIXE = ("Segoe UI", "Consolas") if os.name == "nt" else ("Sans", "Monospace")

AUTO = "Automatique (GS-232, Prosistel)"
# Boitiers pilotes par Hamlib : numero du modele, vitesse, sait donner sa position.
# Aucun n'a ete essaye sur du vrai materiel. Les modeles sans commande STOP dans
# Hamlib (SAEBRTrack, Heathkit HD-1780) sont volontairement absents.
BOITIERS = {
    "HyGain DCU-1": (403, 4800, False),
    "HyGain DCU-2 / DCU-3": (406, 4800, True),
    "Green Heron RT-21": (405, 4800, True),
    "Rotor-EZ Idiom Press": (401, 4800, True),
    "ERC DF9GR": (404, 4800, True),
    "SPID RAK / RAU": (902, 1200, True),
    "SPID RAS / BIG-RAS": (901, 600, True),
    "M2 RC2800": (1001, 9600, True),
    "M2 RC2800 ancien modèle": (1002, 9600, True),
    "Easycom 1": (201, 9600, False),
    "Easycom 2": (202, 9600, True),
    "Radant AZ-1": (2201, 9600, True),
    "SARtek": (501, 1200, False),
}
# Ceux qui savent aussi piloter et lire l'elevation
BOITIERS_ELEVATION = ("SPID RAS / BIG-RAS", "M2 RC2800", "Easycom 2", "Radant AZ-1")
ROTOR_DEFAUT = {
    "boitier": AUTO,
    "nom": "", "liaison": "reseau", "ip": "", "port": "", "com": "", "vitesse": 9600,
    "protocole": "GS-232A", "course": 450, "butee": "Nord",
    "decalage1": 0, "decalage2": None,      # None = pas de deuxieme antenne
    "lim_min": None, "lim_max": None,       # None = toute la course du rotor
    "parking": 0, "ouverture": 60, "lecture": 0.5,
    "antenne": 1,       # antenne choisie : 1 ou 2
    "elevation": False, "el_min": 0, "el_max": 90,      # rotor azimut + elevation
    "el_parking": 0,    # None = le parking ne touche pas a l'elevation
    "descente": None,   # azimut du rotor (0 a 359) pour descendre le mat, enregistre par l'OM
    "derniere": None,   # derniere position recue, reprise au lancement suivant
}
CONFIG_DEFAUT = {
    "accueil": False, "chercher_maj": True, "alarme": True,     # alarme : le son
    "annuaires": {"HamQTH": ["", ""], "QRZ.com": ["", ""]},     # nom, mot de passe protege
    "langue": "", "indicatif": "", "fenetre": "", "locator": "IN98QR", "double_clic": False, "unite": "km", "dessus": False,
    "simulation": False, "reseau_local": False,
    "telephone": False, "tel_code": "",                 # page web pour le telephone, et son code
    "ligne_grise": True, "aiguille": "Lumineuse", "couleur": "Or", "couleur2": "Bleu",
    "style": "Satellite", "boutons": "Relief 3D", "couleurs_boutons": {},
    "forme_boutons": "Arrondi", "taille_boutons": "Grand",
    "police_degres": "Fine", "couleur_degres": "", "degres_cadran": False, "marque": "Viseur",
    "fond": "Carte", "taille_logo": 100, "actif": 0,
    "vue_satellites": False, "sat_choisi": 25544,       # numeros de catalogue ; 0 : la Lune
    "lune": True,
    "satellites": [[numero, nom, coche] for numero, nom, coche in satellites.CONNUS],
    "sat_mini": 10, "sat_avance": 2, "sat_fin": "Parking",
    "vent_alerte": False, "vent_seuil": 60, "vent_avance": 3, "vent_rappel": 1, "vent_bip": True,   # km/h, heures
    "face_vent": False, "face_attente": 60, "face_mini": 20,        # antenne face au vent au repos : minutes, km/h
    "meteo": False, "meteo_lieu": None,                 # None = le locator ; sinon [nom, latitude, longitude]
    "meteo_place": "Automatique", "meteo_coins": {},    # coins : place de la case dans chaque disposition, de 0 a 1
    "meteo_fond": 30, "meteo_couleur": "",              # opacite en %, "" = celle du style
    "meteo_voir": ["icone", "temperature", "vent", "pression", "humidite", "pluie", "orage"],
    # Doppler : port de la radio ("" = pas de radio), vitesse (0 = la trouver), ecart en Hz avant de corriger
    "radio": {"modele": "IC-9700", "com": "", "vitesse": 0, "SSB": 50, "FM": 500},
    "frequences": {}, "calages": {},                    # numero de catalogue (texte) : celles changees par l'OM, Hz
    "rotors": [dict(ROTOR_DEFAUT, nom="G-1000DXC"), dict(ROTOR_DEFAUT, nom="G-450")],
    "memoires": [["USA Est", 290], ["USA Ouest", 312], ["Caraïbes", 259], ["Brésil", 222],
                 ["Afr. du Sud", 154], ["Inde", 78], ["Japon", 31], ["Australie", 65],
                 ["", None], ["", None], ["", None], ["", None]],
}
CALAGE_MAXI = 5000                      # Hz
PAS_RADIO = {"SSB": (20, 50, 100, 200), "FM": (200, 500, 1000, 2000)}
SAT_MINI, SAT_AVANCE, SAT_FIN = (0, 5, 10, 15, 20, 30), (1, 2, 5, 10), ("Parking", "Rester")
METEO_VOIR = {"icone": "Temps (icône)", "temperature": "Température", "vent": "Vent", "pression": "Pression",
              "humidite": "Humidité", "pluie": "Pluie", "orage": "Orage"}
ONGLET_METEO = 7        # sa place dans les options avancees
METEO_PLACES = ("Automatique", "Libre (à la souris)", "Ligne en bas")
VENT_AVANCE, VENT_RAPPEL = (0, 1, 3, 6), (1, 2, 4, 12)
FACE_ATTENTE, FACE_MINI = (15, 30, 60, 120, 240), (0, 10, 20, 30, 40)
DON = "https://www.paypal.com/paypalme/F4GOP"

# Endroits des memoires d'origine : leur azimut est calcule depuis le locator de l'OM.
LIEUX = {"USA Est": (40.5, -75), "USA Ouest": (34, -118), "Caraïbes": (16.2, -61.5), "Brésil": (-23, -46.5),
         "Afr. du Sud": (-26.2, 28), "Inde": (28.6, 77.2), "Japon": (35.7, 139.7), "Australie": (-33.8, 151)}
PORTS_UDP = ((12000, 12040), (12002, 12041))      # rotor 1, rotor 2
AIGUILLES = ("Lumineuse", "Flèche", "Classique", "Boussole", "Laser", "Yagi", "Faisceau")
COULEURS = {"Or": (247, 198, 90), "Rouge": (240, 66, 66), "Vert": (90, 232, 130),
            "Bleu": (95, 205, 255), "Orange": (255, 140, 40), "Blanc": (240, 244, 255)}
BOUTONS = ("Relief 3D", "Plat")
FORMES = ("Arrondi", "Droit", "Pastille", "Pointu", "Rond")
TAILLES = ("Grand", "Moyen", "Petit")          # boutons de directions seulement
MARQUES = ("Viseur", "Point", "Antenne", "Épingle", "Aucune")   # ma station, au centre
# Polices presentes sur tous les Windows. "Digitale" est dessinee par le programme.
POLICES = {"Fine": ("Segoe UI Light", False), "Épaisse": ("Segoe UI", True), "Digitale": (None, True),
           "Machine": ("Consolas", True), "Technique": ("Bahnschrift", False),
           "Classique": ("Georgia", True), "Affiche": ("Impact", False), "Ronde": ("Trebuchet MS", True)}
if os.name != "nt":
    POLICES.update({"Fine": ("Sans", False), "Épaisse": ("Sans", True), "Machine": ("Monospace", True),
                    "Technique": ("DejaVu Sans Condensed", False), "Classique": ("Serif", True),
                    "Affiche": ("DejaVu Sans Condensed", True), "Ronde": ("Sans", True)})
PALETTE = {"Rouge": "#d8344f", "Orange": "#e8862c", "Jaune": "#f7c65a", "Vert": "#2fa860",
           "Turquoise": "#1fa6a6", "Bleu": "#2f6fd0", "Violet": "#7a4fd0", "Rose": "#d0568f",
           "Gris": "#5b6678", "Noir": "#1a1e2a", "Blanc": "#e8ecf5"}
VITESSES = (1200, 2400, 4800, 9600, 19200, 38400, 57600, 115200)

# Couleurs de l'ecran. "terre" : mer au centre, a mi-chemin, au bord ; terre en haut, en
# bas ; cotes ; villes allumees. "seule" sert quand la ligne grise est masquee.
THEMES = {
    "Satellite": {
        "ciel": ("#1c2656", "#0b1029", "#05070f"), "etoiles": True, "lueur": "#4aa3ff",
        "cercle": "#9cc9ff", "grad": "#a9c8ff", "petit_grad": "#54669c", "azimuts": "#a9b8dd",
        "carte": "#121a30", "bord": "#2b3a63", "champ": "#060a18", "champ_bord": "#3a4c7d",
        "texte": "#ffffff", "discret": "#93a3c9", "accent": "#f7c65a", "ok": "#7be3a4",
        "alerte": "#ff7d8d", "attente": "#ffb02e", "metal": False,
        "normal": "#202c50", "or": "#f7c65a", "stop": "#d8344f", "vide": "#0a1026",
        "terre": {"seule": ("#1d4f95", "#102c62", "#081433", "#4d8f60", "#7d7c47", "#0f2a4a", True),
                  "jour": ("#3f86d8", "#2b68b8", "#1b4685", "#79c07a", "#b3aa66", "#1d4a63", False),
                  "nuit": ("#0e2450", "#0a1a3d", "#060f28", "#2c5142", "#474a34", "#0a1a30", True)}},
    "Nuit bleue": {
        "ciel": ("#0f1a29", "#0a111c", "#060a11"), "etoiles": False, "lueur": "#1b8fd0",
        "cercle": "#38c6f4", "grad": "#7fb4d8", "petit_grad": "#35506d", "azimuts": "#7f96ae",
        "carte": "#111c2b", "bord": "#1e3047", "champ": "#0a121d", "champ_bord": "#294363",
        "texte": "#eef5fc", "discret": "#7f96ae", "accent": "#38c6f4", "ok": "#3fd68f",
        "alerte": "#ff7d8d", "attente": "#ffb02e", "metal": False,
        "normal": "#17263a", "or": "#1488b8", "stop": "#e0364a", "vide": "#0b131e",
        "terre": {"seule": ("#17456b", "#112f4d", "#0b1f36", "#2f7f86", "#2f7f86", "#0d2c42", False),
                  "jour": ("#2f7fae", "#236490", "#17486d", "#58b9b5", "#58b9b5", "#15495f", False),
                  "nuit": ("#0f2942", "#0b1f33", "#081626", "#1f5057", "#1f5057", "#0a2030", False)}},
    "Cadran": {
        "ciel": ("#332d28", "#231f1c", "#161311"), "etoiles": False, "lueur": "#6a5636",
        "cercle": "#5b5147", "grad": "#f3e9d8", "petit_grad": "#8d7c64", "azimuts": "#e0d2b8",
        "carte": "#2b2724", "bord": "#4d463f", "champ": "#171412", "champ_bord": "#5b5147",
        "texte": "#f3e9d8", "discret": "#a99c89", "accent": "#ff9a3c", "ok": "#9bd45a",
        "alerte": "#ff8a78", "attente": "#ffb768", "metal": True,
        "normal": "#3f3933", "or": "#c06f22", "stop": "#b3261e", "vide": "#211d1a",
        "terre": {"seule": ("#efe0b6", "#e6d5a8", "#d6c08c", "#a98a4f", "#9b7c44", "#6d5527", False),
                  "jour": ("#f6eac8", "#eddcb0", "#dcc793", "#b7965a", "#a98a4f", "#6d5527", False),
                  "nuit": ("#9c8a62", "#8c7a54", "#7a6946", "#6b552e", "#5f4b28", "#40321a", False)}},
    "Radar vert": {
        "ciel": ("#0c1c12", "#07110b", "#030805"), "etoiles": False, "lueur": "#1fbf5a",
        "cercle": "#4dff8b", "grad": "#4dff8b", "petit_grad": "#1f7a42", "azimuts": "#5fd98a",
        "carte": "#08160d", "bord": "#1a4a2b", "champ": "#030a06", "champ_bord": "#23663b",
        "texte": "#c9ffd9", "discret": "#5fae7c", "accent": "#5cff8d", "ok": "#5cff8d",
        "alerte": "#ff8d7a", "attente": "#ffd15c", "metal": False,
        "normal": "#10321d", "or": "#1f9a4c", "stop": "#c4303a", "vide": "#06100a",
        "terre": {"seule": ("#0a2a17", "#072012", "#04130a", "#1c7a40", "#1c7a40", "#4dff8b", False),
                  "jour": ("#12502b", "#0e4123", "#0a2f19", "#2fae5f", "#2fae5f", "#8dffb4", False),
                  "nuit": ("#062013", "#05180e", "#030e08", "#11502a", "#11502a", "#1f9a4c", False)}},
    "Clair": {
        "ciel": ("#f7fafd", "#e6edf5", "#d3deea"), "etoiles": False, "lueur": "#8fc2f0",
        "cercle": "#2f6fd0", "grad": "#35506d", "petit_grad": "#93a8bf", "azimuts": "#4b6078",
        "carte": "#ffffff", "bord": "#c3d0de", "champ": "#f1f5fa", "champ_bord": "#a9bacd",
        "texte": "#14233a", "discret": "#5a6e86", "accent": "#1a5fc4", "ok": "#168a4c",
        "alerte": "#c8223a", "attente": "#b36200", "metal": False,
        "normal": "#dbe5f0", "or": "#2f6fd0", "stop": "#d8344f", "vide": "#edf2f8",
        "terre": {"seule": ("#7fb9ea", "#6aa8de", "#5594cd", "#8fc98a", "#c4bd7c", "#3c6f8c", False),
                  "jour": ("#9accf4", "#84bcea", "#6ba8db", "#a5dba0", "#d6cf8e", "#4a7f9c", False),
                  "nuit": ("#3f6d9c", "#355f8b", "#2a4e75", "#4f7f5c", "#6c6c4a", "#1f4260", True)}},
    "Rouge nuit": {
        "ciel": ("#1a0608", "#100405", "#080202"), "etoiles": False, "lueur": "#8a1a1a",
        "cercle": "#d23c32", "grad": "#d23c32", "petit_grad": "#6e211c", "azimuts": "#b0453b",
        "carte": "#150506", "bord": "#4a1714", "champ": "#0a0203", "champ_bord": "#5e1e1a",
        "texte": "#ff8a7a", "discret": "#a8483e", "accent": "#ff5a46", "ok": "#ff8a7a",
        "alerte": "#ffc0a0", "attente": "#ffa070", "metal": False,
        "normal": "#32100e", "or": "#a32c22", "stop": "#d21f1f", "vide": "#0e0304",
        "terre": {"seule": ("#2c0b0c", "#200809", "#140506", "#7a2620", "#7a2620", "#d23c32", False),
                  "jour": ("#4a1413", "#3a100f", "#290b0b", "#a33a30", "#a33a30", "#ff7a66", False),
                  "nuit": ("#1a0607", "#130405", "#0b0303", "#4a1714", "#4a1714", "#8a2a22", False)}},
}


def rvb(couleur, opacite=None):
    v = tuple(int(couleur[i:i + 2], 16) for i in (1, 3, 5))
    return v if opacite is None else v + (opacite,)


def nuance(couleur, k):
    """k > 0 : vers le blanc ; k < 0 : vers le noir. De -1 a 1."""
    return tuple(round(v + (255 - v) * k) if k > 0 else round(v * (1 + k)) for v in couleur)


def lisible_sur(couleur):
    r_, v, b = couleur
    return "#10141f" if 0.3 * r_ + 0.59 * v + 0.11 * b > 150 else "#ffffff"


def neon(ciel, vif, second, bouton, action, stop="#ff2244", arc=()):
    """Style neon : fond presque noir, traits vifs. ciel : du centre au bord. vif : cadres, cercle,
    azimut. second : textes, terres. arc : plusieurs couleurs autour du cadran et des memoires."""
    def ton(couleur, k):
        return "#%02x%02x%02x" % nuance(rvb(couleur), k)

    return {
        "ciel": ciel, "etoiles": False, "lueur": vif, "neon": True, "arc": arc,
        "cercle": ton(vif, 0.25), "grad": ton(second, 0.2), "petit_grad": ton(vif, -0.45), "azimuts": ton(second, 0.35),
        "carte": ciel[1], "bord": vif, "champ": ciel[2], "champ_bord": vif,
        "texte": "#ffffff", "discret": ton(second, 0.4), "accent": ton(vif, 0.2), "ok": "#5cffa0",
        "alerte": "#ff8fa0", "attente": "#ffc04a", "metal": False,
        "normal": bouton, "or": action, "stop": stop, "vide": ciel[1],
        "terre": {"seule": (ton(vif, -0.76), ton(vif, -0.83), ton(vif, -0.91), ton(second, -0.45), ton(second, -0.5),
                            ton(second, 0.2), False),
                  "jour": (ton(vif, -0.58), ton(vif, -0.67), ton(vif, -0.78), ton(second, -0.2), ton(second, -0.28),
                           ton(second, 0.55), False),
                  "nuit": (ton(vif, -0.85), ton(vif, -0.89), ton(vif, -0.94), ton(second, -0.66), ton(second, -0.7),
                           ton(second, -0.2), False)}}


THEMES.update({
    "Néon bleu": neon(("#0a1440", "#060b24", "#03050f"), "#2f7bff", "#5aa8ff", "#122559", "#1f5fe0"),
    "Néon violet": neon(("#200b42", "#110624", "#070210"), "#a63dff", "#c07bff", "#321463", "#8527e0"),
    "Néon vert": neon(("#06280f", "#041508", "#020803"), "#2bff5e", "#5dff86", "#0c3d1b", "#12a03c"),
    "Néon rouge": neon(("#330810", "#1a0408", "#0b0103"), "#ff2d4a", "#ff6b7d", "#4a0f1b", "#8f1a30", "#ff1a33"),
    "Néon ambre": neon(("#2e1a04", "#170d02", "#0a0501"), "#ff9d1a", "#ffb84d", "#45280a", "#c26c08"),
    "Néon trio": neon(("#1d0d42", "#0f0822", "#07040f"), "#ff2fd0", "#9b6bff", "#2b1a55", "#c41fa0",
                      arc=("#ff2fd0", "#8a4dff", "#22e0ff")),
    "Néon festival": neon(("#1a0c38", "#0d0a20", "#05040d"), "#ff3dbb", "#2ee6d6", "#241a4a", "#d9267f",
                          arc=("#ff3dbb", "#ff8a1f", "#ffe93d", "#3dff7a", "#22d3ff", "#9a4dff")),
    "Néon cyan": neon(("#04283a", "#03141f", "#01080d"), "#14e0ff", "#5cecff", "#0a3a4d", "#0a8fae"),
})


# Couleurs des autres fenetres (reglages, journal, menus). Appli.habiller les change en style neon.
FOND, PANNEAU, CHAMP = "#0a0f26", "#121a30", "#060a18"
SELECTION = "#2f56a8"
TEXTE, DISCRET, BOUTON = "#ffffff", "#93a3c9", "#26345c"
MER, TERRE, GRILLE = "mer", "terre", "#3a4c7d"
AIGUILLE, CIBLE = "#f7c65a", "#5fd4ff"
VERT, ROUGE, ORANGE = "#7be3a4", "#d8344f", "#ffb02e"
FENETRES = FOND, PANNEAU, CHAMP, DISCRET, BOUTON, GRILLE, SELECTION, AIGUILLE      # couleurs d'origine

CARTE = (
    'c-lOBb$Am?`*xDuWH+`O_qIq~lGNQP?(Xg`2RU$XcMcrf-TeTkg#r~ETA&o#(&+A{ZmGt9$@^W`_s4zB>~r7q%w%@tnc0@aCOxlyp+8%_TfeD#'
    'qW*r>e0{NLrhd3-yBoXpa?>@v-E>+1qw1vIyE<P#qMFcq^du&!IM1v{^9cRE*RWyO>kz}B*Wm{C>w$)Tua_IZyy=EHd6|ZP^Lz{*9Z5)<)VS49'
    ');QJxG|3HUQ?s7ml&fFUcurs1uw5^0SfuY;KTbcPZi>FFcC)^w_Llxt-5b5IzDhr$o@dxxA8W|1A8&BhZ#9HBY&E=XIBD?sBhg9MzxKxhza?N7'
    'z753Yd<(+p-%xDBS1~60nt-XkPQ*Ms2_m%>4aD{r`(eY2gRpN!5m?`%!Pudq8JNdTVv|OfS7C+a<yd$Hfi0}KgLzl{i(M&yfCZKRi(M+ahb5Ke'
    'VNh8e*1OD(y(w$NJbIFplu7i(hY)f+nP|g$5XIOXJP%94?_t^41FRPNh5dnjz^K@BEZbO)JvLJC?pP2$3ya3x72zG&Ox%v`#;sU69*M)mL0m!<'
    ';;r~^ya=Ze7x4gM74Gp*3Z*>AuF*ctuGS(sJ#_gwfUYQqrmM|Cb*$%7UC{F$y13{5y54RKd+w_<KDTM7zVOwpei5uYo13Jw=lbeGUP^TNFFUo`'
    'R~qfB*Dtl{`Pa463i7p#H}|x*HwU%AySrNH`}bPa`%dlEw>ItcH#{BkCP7Co9HQeF{-uj6ysDdA_(|8luuXTl0M(Bvh}6HxAFjV&Fi?N2aH2lo'
    'O@hAs%~<`0x9jyqZ_nv(zkR0<ev9dkzabeu6w(aBLV;mKfwzHIkZJfkf4U(vf4jjqztb=(zrk=nzsSv%8O#NQp;uv!0V^yt%zaZ~Al|ea#=I37'
    '8{T#^*1XL!zI(gCh`&8xob~R4@xr?e#`yP#jd$MPHYR?!Ys~-f%-HW^vGK`A+^GCyHLm~EX3YCkZyf#EYOMTRZJhO`)>!?e%ebVd(Fhjf#)HMx'
    '#%^Ct#wTBKW6HN`<CSkT%<H=lJN=!6@k+SZhLR}kWr+|ol$eb@eta|T`O#=3mwqtrD$O<8OD`FB|GaLb|H?L=|MkS^Uv}O2pzN3tFUvDtDKi>Z'
    'l+m!3Uu-P<S0r}%*H~=RuS?kHUq`VaWe2fuWk<2z<=e44<#VuK<-M@U6)Bj$Vjwo}_f!o3y#VW9IT9<boQU~pZeXi4>#!QlJZz431(vNHh$ZRz'
    'Vo!8QSeQNlTc;n0UD7YXXokMnA;WO2-H?PO80FY2qaPN4C1Crpkr)l1jvc`lVLW0T_6PAdcAt2Fy(NBQ&j}DeLxkXKh!OZWVlAFZoW&E|122=P'
    '$Cnda;v|tk+$5$E$B2Ez9^x_aoX`_y!bwD!dYV?7GEDDGQ%#Mgy(Yh^Yo?i1uT6zjZ%sfoVd__HF`cdktMF>?Dn(6l)q<LSRo7}%Rhw#%DtS$d'
    'sj2$6>1uVIX+*Wbgj9bpy{&p+I$Cwaw6kiVX@6C3(~BxU)0!%_NmfNOVJ4ioVR}Q%Go2#FnN||(O#_HWrceT`5)wnJ+VMZDitvL~H}N}FTkzji'
    'Q*ldGB2KH;VZPNlSZMVTY(Vt_EV()cqgAu9&sFutK2=(ytm?T@V>)H*ZCYu}BW4*hi6O=pc!F^u&M|(%*zVrr82>WTjXw-@W2?bn*k}A|up9q1'
    'Bw~LXJ{gxAyp4Yu4jHB!b{pai+YLN}&CsIf8b9d|8L#PQV#o9ne4YL}K2bl3NYaloh3N-WarNz0ZMyr_-*w!Y%esu34Z7zw7j;u>U+IuKtxj9l'
    'r8`v5*Y9o+>en|y`aVs~x?N3jJ-<0l&uK}}|7;nm|JyuEKdp6zKBaBDzP#<6{%~8qer_A#2E%Zzm1Zb2cjyIfbhRi9H1ljjr1>vHzWIn@LF;V;'
    '-um7!xs5RV*Ty!cw|g7kw}%>89Z|;X9dX8l&Mf28&T&Rn*D~YTu3g4J%XQ->%Lk*@Vlvt+Z0xYb4|`%6jCEQTVN<M|u`kvWSfuSgY_m;=J+dLV'
    '%@&L=xBKFk?G#+*aAMvLUwoKj0G{he$A3B$_+Y09FLnmvgItmLOIH|P;{x$9BtJZt6pJg#S@=2f2ppu$$5&9+;vXpoaT@R#9|oMn{{yb$WN;0h'
    '0FJ_MgLCmR@F1Q-y^ZHnui`b-O?V>hDt?{z5LZC|;ya+ncsq0*p9WvV55b%8Z}4<Hh5iTrFMSQ}&sc*WWvs<5jGg!l<`Mik^FA(Ry~a1PKH{HP'
    'CY-`n5Q*#*;xb!Fd}K3;Zb&P>3$fwFNEt3gU*a3lpZFz|OxRIAF_RNTyyavNiQG}d9_|97lDmZn=A9sR@%9l$-hHAc{}Zv9|AF|y*ArEI(3B|f'
    'G3^&bnpy-IroqDgrmMnUCQy`M8Y%KIO%}BgPemn!S@evUFTPFO5g#I4;+4b{$r9qeWD7x+-X>;9j}dRAdx)O04a9cYYNE!CL^(>t%G>b}`Fs4c'
    '>^{C;wg=xUn~qy$Gw}vlGM*!oxSyM_U$SCsfc!1?QvM5Tmpd`B!WSQ`$i(+4rs7u>+wcm-zqr)vCBD}yA8+(3!bf^*@$KGJ;<9%zQRO{^=;t$!'
    'IP3ElQR;J!V0XJujPCY|$nN%p;CFvTtnB`Yz`DO7LVM_mDLs0cw)KEbk9(96P|r8SoSwPFyPhA2FyB04ukS13qwfd8+pmC_?{}9d^m|UI{ht&2'
    '{67$F?ld+)L(B_s688e6rjWpyriFo{P5%WZm~4S!)7qd4qB5wAhzl+wt_0%*8e%4<hp<i8LPAWUP?c$FXfM<K&~TG6lxqqMGZV+cI*5ue4KZ9<'
    'Kol#piC9%0v0bGn-m6Ha9%|V1m)c6;>SiJ%oMbxVMq79XF*Kr{xE0|fM3HRMUy)o>qZ|FA<fbc8Jx#BoMw$wu)|)8N(@p&7Xj61F(=<7{mUt9h'
    'M)<~PiR&?Xf*fliwz*-9ttMv0;Y4YihET-k5^($pqF?+v;@|iggl|GW;%Y)15t<lC98Q!HV3LUFl@v#uO;QjwNe(<c*@Qn&uEdooU-2m^H}P*N'
    'f8$=Mi}C%blW|hoRD5CDcpOWch)+l#g?~!#gGXej@KYHI+>qhKN;7_87c&0ER%GnNhGxvfx@RO{=h8#48R-yaNHZJ%P5WeAns(I~n6|^{Or2yT'
    'Qsa!jQ<+9hDq#?%y)=ZToivP3TV)WW&ov~aCmVLAg&CSsC5G@+fuS<xxBgSg9sPxro%#hS)AY?LY5Jb2V*Q_~W?gIQH{FJ`hdM#}VVxy?xh^at'
    'T{kE*R5vx#S9dED(!J`{O?M@Wtn<VwBr$0>(OJthJ+D1(x>P&gwA7tnP+LYEsC`DvuAN5oscpxH*WSUG)@I@xYu{kcYNulLwLgs$>jJSpbx$y`'
    'E*>}3F2a$z{rHHw8vL)iaAIlQ7$T$2<CnxBb+2L6FRRhiji||~`&@md?tJyDy8hLN>m=^<P_?a&s5aJlH0}WL5Bbsh3faN>GFf4Lm8_w@QATM{'
    '%8m8=<)!t9<OTH}p2Q`6j^j3m#y2+2h_^RAj7OUr;_1z8@rRqf$1iDm7w^+_B|f2PN_<;m|9ER7JKoV)95<pVKkjJLuDJT9J#n&TPkE9z=~yP%'
    'd^huVQ(Gp`%<Wa)#O-yzsXlXa)2+<drq!8f)0s?N<B&{Eqb1|NMs3Eb#%mee#xWUqgI~t`h7ai<8+N7FH7L@}4a{_LV|x0u#+T`Zjjr^cjeRog'
    'jb}2#o60k0HBmF~H-%(=XiCT=HE+sPHGAqL`I4f0>037RTHUg#*YlRUy)Lx8=ryv1l@--8G%K`ach>Nh7g@bqu4FYfZ_j$%9G~^1**oiab3oR@'
    'W@*;A=GI<4oAY|<n*QkZtZ7ECZ%y&N^i3;zMKllZHLux}`FC?o=9A{|US-W0z5H5Idd+ST_PW_3ao1CwiMO1}OfoOY+-g3Wx!3$DbA(yiE8gsB'
    'i#x3Dn?AO)M|xUkUD|}s%W1nhXQbtJc25Jk_-TG!DQUi4tI{Z4m(ui|`Dulng7h7o9=-dO-OWm{e9iK*yvnNS+MM;ftAAE?S9+GfGAAp>@=sQf'
    '#lyP?!Gr8w7EbS_mTy@TEQMK{EFD=#EyCWXEDy4?EpM`4TK>yEVDV^3RMOw+e_NKOZ?g<ee_$D&{>kEbcApCRq=#6?q*qvy(yJ^1=?055-C+@@'
    '_p^HJq;S#!{=e39{3Ppte75x-Ut>ALe{EUIw^`=6^K1D>EX(=xETj3uEJOH?u0Z~-u1=n_Gn<#*d4%`0V>U0NL%<8}$mNncwsNH%QQYJX33qu1'
    'kNc^ki6iSIIMX{jIk!6fxGy^Wxth+=+@P*0+__zSxF@=zxWBqWxsjG3+y$0N+*_6d+<TU{+yYA-x6~r${j?0_q1Ma1LDtv2jn>D!TUHJ4oK?Wb'
    'tYW^8Esj6XHlE+zwvyjr^|YU)Ckf&%SmWY`S=Yp^ww{U`Wc?85XMGiCv6RMLw%~EgEsnTZ7D+tEg2Y#Lsp3y`osOT`WsHyN@=Kt1NfKH*hb27f'
    'T$9kd^FqSJ&i4uGPD4Ukr#azgM||RmjyZ|TJDw(X@A#hht^G&hiS{pv<J%pH)b`HAyKSb#4Q-zi{o1}H*0*LSUTNK**snD+QPS$2_|fc0IBC`;'
    'WSX-RxaJE9Z(EKeY;HM`Fs)^BLTXD>d}7PtcwWoQ_`2r6_}9&)aShEU;+)Ob<04v?#rd>I<9;<4#G0G;#8O&@#nM}vWBgn0$INUw8}p!LM~ty$'
    'WDL{X7A-alWBQmK(SMsiM-Mcwh)ytHk6vbe7Jb{SiLNx4M*FvJi~eTLioS35iJoHq7PZU#BP!Q?G>X<bEh?mSMN~#>Yvjh(yOCR32Sq+=JsEMc'
    'RT8ni^;-DM);{6$TQ%y~)*b3@tt-^^=E3R$vqhC>&Qbkmp04_6mZ@HuOO-k1Q_Ah;^~ycw{>nvWxpJ`iTi7u30XKZZ{x&y-UNN_XYRx^u>dcX0'
    'lvZ_^e``|Mg4Xb`>#g=sR$F~&R$FuEhPL;iuiD;*R<@lC1>5(Bj%Xhlda1p4=;!w3p%>eShC17~gc{n<hvu}O3vFm$7@E{EBXnZNfY7xaqeCBe'
    'EC~JFu_n~nu{boo^LXf{&U2wrogYH~?39I_?i>*Irt^4MZD(Paxl<oTbgGohu7yfb*E(fr*HLA3*Jou!SBz?C*Fx1_UE5U;yI!mCt~V-{<((?S'
    '!d4%*#H!OR)77IaDe7&O$?7MTJ?it8W9mA~7q!AlsC!w(;iIh5@MYGl@LAU0;Tx>W!}nV+ho7?6hcC4HMuc0ZN2slrA_A=YBPLsOBkoyiBi>sp'
    'A`Dhqq|BBPnPOWR8DaYvnPqz)xyH63@}%wG$m_O_$OE>Js9Cm+Q3GvfqDI>)qGD}==#jRB=mEB2(UWZ(qr+@7qdTps(ZyCp^k-{e^c5>3dbzbK'
    'D$Uv$<!eoeZm{f){$hC<eak|NSz_tw#+aDVmf10}mbWoN3ltk`k;g8wsA5lAl48GF#>aNE4vZaY9TB_8+Bf!^byTd`IyaVP8y6d3TNXRfwk`IE'
    'ZAa__+nv}_+xyrnw&K{?w(8jNw)$9=jT7gvO5zHwp1DV&kw&Ig+m@!ju?45TwSlRCJuS7)=CQfgpa2!g?oc{ye=2*~e=5h?nW}iZQYE*0>?D{}'
    'n&M}_m(s(&EG5i7F(t`9J!Pi-O3Fz4o0L?$hjV)fOii;(Q<e7Olx_B$l-Kr3H%O^V?H)S`C7n?-?7h`(wgffFo~iC(U#y;D|EAt)*Qn3gBg3EA'
    '*M$FPKN0@M{?eVE3_oiR4`1fyM%g{(+^a02{AG_&zOXM<7TR|!Puhjb?e?!>YwV}O{<Oacdt`47du;b;-0L<){mb5_I&Yt(+G;OT9(3ce`)9nj'
    '&sN>C-&8%adw9=|obuAXCgqkrD5ccinryLuNtQV(lYJeG6qaLRiq`Jo-9Kwja(Bn7WQC)Da)hIM@&t!}@<PY-<P3+$?v5}P2ak6sLxwtfg{*Zr'
    'Li#y+gwh@Vg?88@!=BsoLXX;qhvwS5LUQbfLh|jAAwTS|g01$I!JuPcaHsufP&dc6paG7+pb?HmL601!pgWG(;O&lS!5bVNzwX*EMjdf1iW=gW'
    '5p~M3GU}ycPn6zqF)H8TvAZw7@TAd>_eldCXOosYmL)xMOiXe*<|V<-Kay%4hm%Si1xf!n%x=!3BZ)|p6Du9Ti9Z~&#Qz*v!Ue~Jgk6qxZUiM<'
    'bu`E4IlAKYj^PR49lI0C9VZg#&T9!Q=Yxb_j+z9mgPKToCMWtjBNC@L7bi}0Zb=;G+>|JFdVIQv)|2pS&V%9Go&Cd)J7dH1ooB+|IXyOaM|Vbi'
    'a>^q&INwEFcm5Iaz?m3v)7cSz*U65+ox3BdogSWqkiI9TI3FkWbY4iD?A)EW-8mugnzKjZS7${+qq8G{<_b-$bq-Ga;arpW!mT;%e4Du3=_y0X'
    'B+ZW6@7fYo=d6vo?@W%Cx*kN2cF|)-yQaiMx^BjxE<vo_nIHSixi)Tt^HtmcXJ?$mNsHGw?#5qmyoq1nm={0Qu`%AuQ667umnJN;k4RW)ACl0|'
    'ekLK#z9GTSUY%gGX%e)y(+R(9TM}Aqp$T@|yLhI3ZTtXxdi)kUJHFh$CywffiL16-V&B=RaU1N<Vkg))#xAsrW0%@r#^l?_#r(9V#pKxYqMzC8'
    'qhUu#jIV<m^S8qgO*nj_<DFlkGMq6{=bX~0#ZGhNEN5lpZs+gFC(eVBCZ{cu;mU}DT?tV=UDqRfx;8~lcKJsxbJ-&<xwb~;xSmG-c8!jD<nr_b'
    'DU4LFKH#2iA*7*d38`5XLh7&bCz+KJ60ZF0N>;6Ktx#QXDb@KdfAv2utLn0=ST)zRT9xi9RpmJgROg*u>QJXbUF)b)eQ~^2H9MMB8O{SLxpSo|'
    '*11JB$(f)!;Y?RqoKEF$C#0I~WU78SJ}W;sE-FoqTxEvyp7OGDn;Wx~)y@OTAlDh?pRQshO2U-!q<Ga<(oWSZ5>-8xv_?IV^jm%9f9-XLX;~4='
    'NU0Gr5-Y-&<Or{F`A0l*F(R(HjNyc<FnkuNEc^+{5?)RsMO-E&MV$Jdp45{xI_R0BD)5QpNFeOw1&()C2OM{v38;3?4~TSm2fT8<_2-dp`p+e8'
    '^M6VT_HQS3_zfW6_S;I%@M|H*`}tDV`gNlS{MnR6{<q0F{&UDJ{>kK_0pCea1HO_Nf%{0k0^>-B0vV*af!VH$fyZ2L0{?OS3>@sT1d3c4L2TEG'
    'pd#n^pkYo=J4i|rQ~8YamvTIbsvJzh!x*IMum`SPVGCT_!(i8xuqDo+VTYaC&{@uBp_iOXLvJ`!Lf<>zg<Nr73i;uj7E<g)LVi14!P8t{g4esw'
    '27h-Q3=Srp4&Fif8T^6NE#w+$QAjpva|lAd6VjdR8yZ7i5W1awHuMd-FtnB|4eL&s9X6YCGVEVUUf2^#Ti6zgC2R~OQJF|Np!A~bRCbViDO<>+'
    'm9NPx<vDUmSTC}dlK5YnNpjNU@P5GDa0pl&UQ8JnzJd}EUQX#!U#CdICsFKbC1r<tE@i&@A!V0ZPwA&dfnc?XVpY{r9;zNuE~ttr?^M13O`QfL'
    't7idI)p5Wb^$6gFdJ_PIZv`CcufX8&i@=!h#ek<C_mZCDvyd{wXA~vU=L)5VPZTi3=O^%w&v~H0XDra_(@epAc2PVU_x2M}-3sWcs(~+6EkJD*'
    '8?3I10=rkIgE7^~pob%|NQ>1V*k6qSA?hmtOT7aqQhfq2l?kw`C?KRx15?z!L8Tf1*QjTJ9<6&}>aV;4yba3&I>Yt?smk}jIwb<$S1tqdls@1_'
    'Wi{a8-Lf;Pt6-UG2PjeR07dFaV6`d&yrB|+S5=wd9n~t(!@JinTKH?QNBA(XRJ{QFrS1<lt6AV{b-TL<lE8E7bnt+BJ@`Sr3Vg3V4enJ}gLP^X'
    '=qck~JpWY5sgqT2z(`dGNK$1|N2^k)9vi7UX{IUxx}@@kUaR7ukM1;E)lU1Zx=YJbji>EU#nV=+YN-2FC#m_W1Jp*<De40Cbm}y9D0PckKwaam'
    'Ay_S@Qq=>fb*cdB9o2N|Fx5z^k7_>ES9OG%sk%$`Qx#GrsteRAWjVD>Nu~Wz&ZIe%nKVeHrv<1IAy578KA2|mf%=$eke#4Gc?1BxAi|)JL=vPh'
    'B|$?>k&uUX??)X58?DSxOFQolp=KL=pyh^W=!_u=dTfY?It^+l#3+H1j1HPd=RPZ5!wMh=_86k$h0qu`j^MYTyZBw`6}}tl!1qFCd=cbB%!h^&'
    'Sx^Y!1=;Wjs0dfOHIdM1ygT#<E`w&d^Sy9iNP+8V6ug<{z*x|8%nRCwiJ&2vH`EPdLbb+VsMXlt{hSP)#-gED*Z}BnY!!4EI|Gft?m+Xf_mHP8'
    '?m;OF83+{yE1+e;iO`bZzo84kFClhF1=J^`44M@32nr9`0eLj;vwBLwACRhGCL}6Y4oM3RK=gt~5K@o}`4kjEk^%$dT~G)471Tfj3(BC$1;x<f'
    'f_!La!FgzV!AbY?Hpo-n-L-H52R7x?;nI9>_+!35{2@OKF3FFEJMu$eZh->!@b0r?VSaBoFFz69o1X$7$?p$)p53Jv<d1}B<qw7@=MRMw^GCp{'
    '{P}Q5{$e;Q|1WrO{z}-xyW@zwykqc_ynXOLdFSAhdDq~Zc@N;%dG}zCofJ&c>j@Y(yoP5PKEb;U|H2x>Dp+Cc2PYf*!)uH&@G_$mer^=PG^`%7'
    '8cU)7jPIe9#sWxf`~+Pv<h$>DEYNcUA6{#a!D9`vaGGH$3>g-}xAZ&Vefl#nLw_5t(!GM&`ZD;IP6N---Gt+H*WnP|LD-_*1{Z4&z<};9EY*F3'
    'd+Vy;KXq34jSi%1bSOPi57W2kA-boH?xo<Vp)dWMA(Ot{u%14}aFV{#P)<K$D5XC&Y@vHNcb|+_Rly;uqi~0^2Ch>^(fw4%=&Mvl`ejui{jh2$'
    '-NU<Q-6_L#MwnqZ!{4x)G0L!!aoq41!((%ISG{2d<F`S<cy9<|d^AjAoHcBB;}FARcds=kqQ<bVMn$t1Ms=|=qa<uj6q(%-`Ihx>B*uCY$zwM}'
    '4rcpBWw3`tEo6JN?jl>*P3#o*8+LE@BX(c*Ew+)hnf;J;fPISfl>LE~!~W`qj#a`AV1HwKwC>52L2qUMN&m)vNB_m<GK$$K<0U(b@sS<JxWm3d'
    'zrwyrf5KML-?KeBx12+3Lh7j(5F2$fVxkU4PE!9s=1?~vzrlw{4M-r9sg+0})r5F-?ty+1ka9|a@8~;VFnSUgi7o>o(E-39v=8tWRRb<`4q!z+'
    '8j>H07rO<ikBLAWF(l+eOb)wW%wG1X=<RG~G>`p0DxO^!wT&%`TFkx>nZgc<OlBX7Y-J6K?8jn9`mib^db8RiF0h_P<g)fhP}ubm-PqkCr?9t2'
    '9$^<n{$d}EYG;$84eYtmhmqUSGmw;+cgX6PM&wD%T=Ysz8Co18;l#%VbC$-QM;FEpMme!Hh^Ia7m-GTy%{dJOa~1<BoYBA*&H~^%=Qi+#<FS)C'
    'q}aH0?)tb;ZeiSLZbh7l(>v}Hr!jU8XIShVjyyJ%b0;R5b1vorr#Pm8lMvg=856snyE66@w>EYL*HhL#ka|?9c=M}z@ZMGV@{U&7xXY^Axn`3O'
    'uiTW*bD5^{JiL2I{;pE-Z&!u!gQ^DdKbzL^n@rpI%c~af%c|1(9?spEyy8~g!D50}SH$OkE{fr=C>qC~R<x3D{j!Vy<I78a<(E=^R?#c|)}jY|'
    'L(x?}rFbhps(2*-L~$_RQ`Wr`@N2*Dzt*he^J<UtN7ZiON7PQ?@2$<`XV*^TE9#Q@j@mX}W*wD3wC*c!N!?*yR$T&5QWwMfS=*0SUwfMOwe~u1'
    'V(m~~x7v}sIkj7PklS{;<|wbc`ULM|^-~^PQ_j;=xADSj!ucm^zVd(8&;?<&A%Y3D0fN4@EP<zf_b?0ktPt-0>?>UG`H>+1^K`)}Hzt2RB#8g~'
    'Qb7Bx5wv}x3$34mgdUyy$l(=N!rvU%gWnjN$$t?0h{uZ?$V203yn@&a-saeL?vmJkytT2nc#C62{Oz&R_<Lfj_(Nj*3&zHN7d(k23HQgUgxRsl'
    '!XL3#K}YN<L0fE`z~j?BrN%kt3vSp|0+~HUu)u!J9ptlwuj~_qOvi5F6vuwyN5@d%KMtnws-r;Q(YmL6JD4rZ2ImTgf)|7t;74I8SSR$@-0wQE'
    'aHy!PAXs#zAX9X-V7aKd;F!p-@TzET;W^Ra!i^#iPYNada8`-tIoFAbox4Rzu3e%Yu2|7~r$(r9{SyA|8Z9h!^%n9;KLje$UBL~~DZv@ic)>hU'
    'vfytLT@Xtu<v(=&<U_6;ewnj~f6RHFpWwX3Z*y$pzjU174|9?Qx1C}E;tUY9IEDzuI~NOjI<E*~oF>61XQiOrDH0xajuI-IbA+ICi!ji6UkEur'
    '3coo{3qLt*!jlfADA#dJ#B{fDf>S5*wADRNhQFF47QPxIE_pd$eEj8hvE}74ao<<_#U8tR^wJG|B}P48@>H*ooY5ypF6h%G@AQ);&H9NF59jtk'
    '(QlOO*Y%b3(e;;v>t;#T>5fQ1{b7m6?tT$<FKQ)$xxXZHat)IIa^FehFLNaPm-i*_a!*Ot<=&T!%FUNJUc8VHFWyKzT9SbDLVHbGq+Khe=ypq!'
    'bW5Z+b%Ue|eVEiw@02Xo)1*)Jgk+NbjU-Q}k?htnr2e{6$qDU6$x3adq*3!-lBETu!?eSte`xPXJ-*y7M_D_hDb^>_`_^UBFsrYWZP81fb`?n?'
    'yDBA$PP=47XQ1>-$2jSz&V|xpoqMDkJ1$BKI*if@oh{Oi&b!hBUGA@QmUq(o7Kha1%RMG0853m<h8Woo!yK8*a9%dScvp7Q__yqqaklK7ajeY4'
    'lLDy^vYTaBbFRp4KTnrkeom3OKR8H>pGU~FFM7%@<-V1s=AM$CesM^8;)PPW?1fayf1!}Rd!8!Ics@}Y@_d){ZO#el$eg`W@0@$m$ea@Ci|psp'
    'n(Tej2ieo5LwZk>7H36E2W2HouV=whEbEDc+xwKntM@Vq(0jC`Z`MLdc(3k~vP_{QHM3ZJFXOOycg9SyHT|ZzJ#B*cecC4R+_X_*W9kfXerk7d'
    '|J2u_L8&K1uTr;&9;G%5N2S&agHulmN2V?kUQJ09Zb^ABXh?n_C{FG#NKJ0w%aS7mO-Y4<XGxcY)k$HZq~y7x^yK5B%H(^ZgDD~6#MHy$rc|Ri'
    'HEoIHZR#A!o>YNkU&?iHLP~c@T(V1?k~CI)C`m4Um`D<f5<5iRi7DbO34_H@f<jyxrxfpt<%s*n3=(~ankJkbJyLi)S|sd>b_wEQB81msLWHrg'
    'xq^h)xq|u_P=Lkk=Rb{U;B||c$a6-Ed8?u?ahsx4-1|{&oZzTzPF>`GoI8=#9RJAk98u&3PIJUI&YOtooa+&3oLdoH=;{a~IxFHUni}yKb%b9='
    'zlHBYi^3<O1>wWcy6|+gXM_;_GvYjQIASt#B%+SJDB@o>FXAG*AbbsbUicFBr0}ckrQyx&Ug6`A1L5<K{^73>Y4~@9?M|E3&yafcN94P@1bL>$'
    'kP<bD)~e;GK^=zL)HBdF^$Ijcy#d{$K8d<if1yuQgV27e2y~-rDmq`a6U|nAM7OD2Xqf6Z`a*dO-Jl$WDwIRfny?<Iw^EBNRTd#DloyeF<u)Wj'
    '^$FRlx`KRGT|z2Vi;%&pVMsTX9C@j%VeeI5W_KzVvb|Ld_5{^E)_K)5)>)O9HAQ7-u2Q{aK2%+2UQ&%_?ovU_VJasBQvJ<%szey$mB;B{!xHIP'
    'VJ7%T=x_LV=skF4Xfd1=dKP{VvH<QAG7<I-F+&Z(^-xK0G+Y}z0iGHB7aSeD0KOk2f+q$&gL(%ohmHinP;<}@+JNA`v|Yhn)F;8I)EmJE!BN43'
    'Kw}UKJQS1-2!bX8&4FhCR*)XZ3zUM30|UUUzzHBPumH>sXaQ#gG=a+llBqH`cmc&=rGGN`+#d(>{m%eEz)2u9AO%PXsG_V2xJP*uaEW3HSWIyQ'
    '%%a2v22rL566Cpom&lU>SCZ!h4ks@T6q64J+DX}gmr2h8H<OkIt|M^+-;hoR2*?Km`jAHj>>>9J(2#ut_!L#ZM2a+E2c^aTE=BLJrQG%x18e<z'
    '1M~fvz!?8bV7mWiV57eQSmhrI9`#=XuJC^huJi9k9qvDp8sYz$+ReW|t<CQ&?UCOCTDo6P8r?6H_Q|&wt<m>2t=!iO+T;5-bj<e&G|@L768iGt'
    'uAY71)}Cu&ea~C))1Cx8zGpQ&qvtC)v*#{Y+S461_uK<F_BaZ^>v0aw?(rwQvd3E3+I=?c>MnyncGp1(-OoTDyZJ*KyH(NT-LAQ@hF0S<g?7*<'
    'kv7dIhL+(|OC94gmpaKuNR9A$3P$*_K&LkZe)E0~G<lx_{_$Q9EccEF`g?l;bzW<MTrV1U+-m{&hu0}E#mfr%d#$Dlyq;3C6{)mC3No}@vDpnP'
    'G(|BM{vubvJLQ2eRelkUlD~n)@_P7^ES)}9Hi4cfyF_o0HqxV|mGmQ$3OY^lnch!aOV^0VjD;eEkuKWJ;EGN$3Wd8EQ-xz0gy2ucCc#@qHvz`b'
    '@Y9(``0tpL`Olc%{4%D6_mKIL_mugax10Haw}M&A3t)2j-xwME9L5O#amI1}BF0&MFUApm55@&PnUTvU=pXro^m6`f`geXCy@4OZpbMfH0RjOd'
    'NKirN3(nL11#9SWg7x$y!F2i_!E$<~U<q9+Tu7fJd_cb;Y^GNUl?+fc)ZNBD3`pe7unL(BSd>eT7OkN#6pf@m74@OFh@$D<VjCPUu7D?rzqs)X'
    'juWqg1I1HdrzjOJ7ulfOA`*ODR1NJEJ%x^lRzQ11bD)WCc!|;>zK9Fig?8FYH;xN2H=fhx2+z~h!W*;(!A{yM!DiZO!ED+LK>}@>Ktgly8>y4{'
    'uc#n@4YiE7f||qole&>Ngqp@nqSkX`sU_TSYA#nyy~IVSN4Oo}G;SA|&aDIOoMzC-38oU9Y1C5A25KJXJ@pEwg__Ojpx)#7(sDSlw5OaIw40m*'
    'w7r}=w5^;H+E7j>O~x4jInlFFHfn(Op=PK*It)%hkHeYhcbJZ*(|;p#=~t2U^sUHK`flVieUbZ2F%%Iqf{<y9diEnmHoJqd(~aZoFy?9YQ08^^'
    '8s-)D4(2ZQWabJsk2#jDWu&pcFnrhz3^Pl{yv4f7yuiA^{J@G~LhSF1;p`a3YBq^+!hQT{VUMG0*nQ{*HjO?CxeL!hPQW`6_o)=|g*PI(&=n*L'
    '`iO)<WE6%H(SK-T+yUl(6sCzdH>ra-OR3v9G1SW(0rdx`1FYx#0&6(;zz3XTU<GF_XyeQUQEn=j#1(>zxB~DqR|&@P62QNC<G_606wt(54*Kv{'
    'f~ow~;3EDG@Dl$J_>KPv>~zDzKMpqYCxI>eK=3yo1Yhw_00;Sjz%c#|ik&B-T;p9Mt9jn!&)hGhSnfPh1;>lDkaNW~inGL(${FkGLe(xkN^|9)'
    'F6SNeKj%L5kn>M;kaH*+>g<6&bOfSn9COi;js<9fV<_shk3x0!A?SVka&(#fG>X_?qg}SI=qKA}bgr!o<=86GKdg;tru8dov)n|VTIQi^EC@Q>'
    'au(@s2}PcE(U2=$ui2Bjj<b7r9bh{<U$P%}eq*ocEMbrD#Mx6i4QxlpH+FGH4Li4^g8fg&1NPF6$?U-$1WVG9&1!AWXMJd|WaYP)unx56u(I0k'
    'vCM7%u->!{WgTuyW^HTZv4*vEFumJynLk?xGMBW{n31i|8PwL{46WIRQEuija?Pdm&*m%iY;!FAi`fRhHh+WPn&-pk%tH8p`4=?Td=r{&-U#h6'
    'PlooHBcT7xO6Zok8}!E99U`@oq0H9q(5O~#=u)eO=4!o78`*ZtjTy9`Z4z3K_7>`b_TSXc?fFz;$3^P>j&oH1&coD6oeQWtI%BEjod9)MR|9yk'
    '>kQb^brejo>;u<ZPJyMC7oggj4^FTe!6#NLsI^8?yV*uk2ihi6kJ-jii*1S2R$Di!$_`T(*xA%g_E72#cM3Z!-~h)vaIfPlc+Qaz<~pu}uyYi+'
    '+}Q;Da^3}kT}y$#T`Pb`uHC?Q*F`{1dIHQMT>}0fy#a7i2@pxX3#=q>1a^=Y0FTMTfPC_BKtryjWRnXiugK>pH^_r2x5yGo4Y`vXPI*XPL77Ef'
    'PGP(8oHUy<pEQi}#U-K~bG4C^T))UhXB+v6(@b9Cq)}8(Dka;|N?zgkMdmmjksbDb$woKU*)ei=_kHLm+ic1%+jYt!+dYb(?I)$h$^!IOHBe$*'
    '3tYE80XADTz#MBWFxct@GOfX2lr;?$TZe)M%UbZ6Wixoua@LJI;8sf>_?P7uxX{v*`ln?mb%^CG)!ULs?Qi)(U2Boi4qFD(c3Za6u3DbZ9$NU&'
    'HOngKl;t{f#ZnIKvC!esmMD0<WimX)vLD`VxdC6ZRKn*iPB`Dvi*B`Sqsy)T&||Dc^f)WXm}pIBoU_hmXsw?aJX;%MiOt1$Y0G3b+a@!6*&i~4'
    '?Ml`#`!?2Odp7Hw-Oi#og4u%{BiM%=&)N4KU2KaR(ataIf1E$qcIQiWfGd~1)78dqby1NBk`g&W8iXW~CnHAkY(zjAi!7&XL^PC52n}$@dB76n'
    '8E_nN0DBQDFcujCu17|L^ATS#9_a}(k=~%09S@#ncLMX+3^0<N0*154fMoW1(9AM}#ViH2jJ1^dj@3pz&FV?ZV6CSqSqundt%ORL*PsSwDI{mT'
    'gyyg`&<U0w{Ejsr{=sU2U$X@CBdmBg#?iO1UeH&uO6j9m;}~ODIgBKh7t@C|fQhnBFjcHP<^YzAHIg-r)ra*LOUOFHieX_aZ&o;4%9_EBU~OcN'
    'VExG+$2!8^$-2%iao;%Av$EL@tV(t&8$q_SImm7{4Jl>&AWpWG9g1{Ah9MZcFLIDQ6&b+xM;^1}$aL0Fq=PvU(J_OOQ%r9p-ktx<7>@kSc!Kn0'
    'G$3mjiD*1yK6-=k5zSy0p$nNZP6&(5xy%~O5wquWa@h+x3lM*f4RN7MP=xaarE(HE37r0%nVfLW4Ne#Oh4UIM=bT2nI0|$i_ZG68I}*9WJ%i+O'
    'n-C7~84|}EfKKD}MOX0}k=eX+$YkC`B!%Z>$MbHm`Mi7VQm&4j%gsUxxZ%ioZXx>sH;FxxOJ&dF%Gt-ccUe!kuUPN7KI|GUg-znkW=VNdSgAaK'
    '6~WUoZQMi5hukB~6Wr;{E!<wrz1%=1pWDW$;e2IW;xsenacqnX&Io1?PCApp`N#k{=NSY#kZ~UkWoS_)!;H4j+tC+v7ut(Xpu6dJ(9!fWsJ9!n'
    '@K^K~oP##N8&Dtm5Yz(4qv3QWI-TB#%%nd-Ao^FtkA4<0!G{qhJpuUu$0MuZS;%nsUnC9gM5M4EYJw)CI%pkQ1Z_q?L&wph?p=8wRD=Elg>f!H'
    '137;~6FGlDGdWYCZJcQ61m_nmmvfe8;H1-BoJMM2E`>If>z<L^@6<Eg!_?c{71T}K(e6lLEVYn3f%=xaoLbE7LDh1<fjQit;BM|maG^VLi0AgB'
    'Lfm!Ke>t_(nVdM<OwKUcU`{kGfpgHkvzF1iP$g7|#z7BJKWIPNNPB@Er+r2j(e|NFXmik;H22wt7K-+#{X)9YijnTLMkJcn6CFT{Lw#w>Q7Y{!'
    'T1kC~zNBi<4b&!d1XawTQ@uFP!2z5p;69EVe8aH=f!vQk6!%YH6n6m7hsy<|+-eG!yPs0dc~5TR#E?rkA>`v6HF*-}8%fR?Mxt{1l5mtsx`X1b'
    '3GTE9`pwmjym0-CEOlK#f?Okz+s@(00Ov@A<y0dk2NQYX;3J0|(a0Z;#faFk0co_)L~`uQksbCq$Wi+fWS_kinPRsiee6BZA@&*QYWps9gZ%+|'
    '#9oj7Z5MIY+Y>l{+9z^0*e`QN*^4<wyO=xCLFHm@405({E;y~63|9wdl`Dd~+hyT)cTMM&Igj#EoiBLNPLTi9DdSIek@zXD<@~d*KKvb|qx>tR'
    'D!z?m;}0OCf{o;0!7p;IU@E0b@R))N-cl?A8Q>Cx0yToAfJ`_JNE40%)(As^2f`pgBuW6nMWcZsqI<w7(RW~(s0X-T<O7Zuk->No8}t%of`}*t'
    'tQNAtR^c1qwonhO6&it&!aiV<us0|b-T^~}IM_!xirP)MjY<-}r+Nuz(gp~Pv_-<+&_v;2sF&~_lqq}zEfEfZ4+`U9OqdKSMT_A@qR;R_k%FEj'
    'T1f9B+DJbl+Dk7I&8Fvz0_cRuo9-h%Lr)aT82!XM8S&yqMv{0cbA`B*aY>xPI3+$zUnOpWr-`4y$HgPz|HSiQnIr*TDVY!7mlVQ{lAHAL(t7$5'
    'sgZtCI-34LdJDcI?FY}1j)Q}wIZ(O8Lfa~NK<f~9(jJJ%Kx@P{8YDhKYZfh{^%X_YYK70KZNe?ot3rf&LD&eogr~u!q9LGD!~zq=y@7Y4Jjw%6'
    '3<VSMDTBqW<Y>td$|}hi;Df{q443`@Uq}n7>tzdR?`0dH-tzJAa=8;;C_herB_G6iE+;XI<?*cT^8c6%<o>Ks`F_?Ac{rOV&qS=UTy(dL!5J^('
    'a>TMrC?<6x@1<#MfvkfC$xgCgO0ThlqyY$1x)N!TY(ct9dm)3RJCNnl)o7ITGdfVZ3q2-X#_5t4am>;XZn1P0S0LkYhsZLydu0~R2N{=lQ`Voi'
    'O!k>O%Z)IZoX3<s;dPT0@uteo^AE}F0+Xzd&>$lOS7g(Kr(`#TFJv=CuVh`KYT1189a*KgQMN)HD8DZ5CohtO$j3>U@&egO8BJa!yC9>;&&ecm'
    'KUsHqZ`m+8M|NJ0$X?0c%A^WN{)b|?e3xQ^VzFY0B1XYg5b`04H}WNljq<UI4%s_Jw(N{zm8?u&E$y!;mo8U0q<V!|W>fT)4f9$f6MH?B_4aC&'
    'l__kp*NR9v$LqNKfTBj8?iH#C_FAEs=(S35$SXxL&r2)+;q^&=&5N%X?479a@<~(t^nn!Xea0(R_`Fec?^dqhbuU%ab~h?cb{BcEdyMtk*kim`'
    'M$dg-{e4e*E%bfjwcPKeSE1hxuPgo<uZaP_z19TKynh9Rdlv+b_g)ed?_Cwx-TOlj*BcMgd!+_<dCd&z^vVi->vc5rqSyM+MP5kg5HBc1;`Jif'
    's)!4zS9}gBQTT_N6yrj#DYl2cQuu`xD`qQSDK;n%DY~gQEBw_(3ak2s;#7F9A~9l@VqQdFg)+ihaXX?|-Y@dH{AMIa(LV~4w?#SSPos5mSF}xj'
    'Ii^8AA*R1V7qe0^J0VK(Ji#K*OS~f=mHbMsNVzXxlCoVsBPB_$P3b0|nHnV*rp3y?r}dN{N>|ELGD>AR8SS!p8PW2i8PnxIGJDIf^cpBH%u>ib'
    'ca!d0`^yzB*{q66nYP?2+h5)!1IrciiRFp%OXaiWtcw2fz7=uu*%f|rkIwzE(OpVDwD)bfG3%QATh?2T7rFbY*puXDx5;@qZSqSwzvQQKKFA|;'
    '9=hq<|4(uSxLD~gzgYQ77N9}o=QKsKO`5GTgC<SZPrFNYSgVzt&<>RQ>$2oIx)^zy9+daim&ok8v$72RTv@a}R<=ynA~k7^(v4b@Y?`)6O4j}<'
    '#WjPaOEnCsp%RcDt}K`Atvn$SSMHOX`JEt9|NbbZ|6V5se?#KqzdJ;QzfX$HzXypnR8AAcX`)4EG^hyI=!Mg?g~CtTQ^KXXqe6{tukf=jN?51+'
    'Du~ig6@1W>1tLRt!9c?<fyCf1{HC8ETxQrKG#b7NWk#WhXB;akGTar7G+0C*4b#Nu4KKv&4P)Kkc$Y{P8%Ih?jr}Eo*i6ZGEYtl*Hgt&(ZWMpR'
    'E5t?k4sjC>iw6*0q9a7E$k)^^+G?61erq}`=2yjuk5y%h!0L2SWfes<t@@+zdG#UT_?p$i(=}s+`85<Fr?y=XS6eJdtDPd~tce%guMr6tHLd*p'
    ')ff19)geAob(O!ybdAq3o#($G#_*Gg5dK~K8ZRF2&pUum;Hd~Lk8BF(A2%hszezFphfMEy4@?ty-%K3dh$=0&tE!$mv3e43Mzw%<rMj6LSbdK>'
    'plSuT$~1tx#sqLfO$=_JX$tqJ=^;1TbdUR%xWxTMZ00T^hH+_xl6wZ{aA)AfoH6)I&M160XEi>Ga{(XDIfk$1JjSPT?%=&RbMYun93I1I#C$mg'
    'm=9+cCgVh74)i_7;h5a%I82Ai-0;HcP^YmNRbZb`8nzY9HO8P%jYH83#!=`-<6`t5V;p+N=#SnrlF$Rj3S_i#4>HJj09k1Kj>H?gkTBx_RA%gk'
    's*HN1+0cYU7{4Mh#%0I|<9uY2u@ADqh_OSBC)tIDb?mK%boMYq0^8dlWOEE{tV{aGta<vatOR{uR*0U=O4h$%PS($6?$!Ia(Z<NpZ(=;tCo>-F'
    'MT}GWa{6ET&-4NMGJ2vOWC-<ghF-Uf@lcn`xTGT(&vXII)4IvbLApmwe_b9kPx}w^zV;+@qxKy$O{-@XYf6}_H0~%`Q^s^veq{1BcbQzxcBa2('
    'nL9s|*;u)P`Jr+ub5rFEW_0BVruO$<=CR+Gm}7pQW&*#rF>h2PFtaL9CQ_kebe2D2bd)b**vgX`NQM0WqpG}s{<C}?y{Nn$ep6lu|13WMx0g?X'
    '=@lG!K*bwqM#Vm8PsIeNts)Kb`YnQ1{*Hk1ekVh$$|2Bz%Bj%a%3aXq$^z(ir5Juu83mIxgW>s_S#Z8)I_%QShsD}aFkkBjYc;jdTg_dlOmiCg'
    'pjiq%(DZ<gYm%TXnglmOprda5qv1eXH8^dbrj)it^N_YnbAz^CvywJXGl4cnGlrI_iKfla^rS7+gwytD{AmAZy3=lHB4}?lQM9j`P@2wdN3?;o'
    'ByBKlqBfc~SDQ}TrA?%rcjt4ov9uy>8qKDSpfPnSTCmQG)<;L9EzosRx9cjY>vi9$t937^TXe^%3v?@~Q+0!=lXTsw({&JamaYOErTYpF)LjKf'
    '==OrCx@BOdZZtSt*Be}@<A8^CRY0CD7a(*e0Zg|IVCpvl0{u=vtzQC6)2{;d=??<$^_PJ<eIC%m@Eq_qJOV}=?g3j3XMxLxjlc)P48U%f3iLHz'
    '1C|*d0LzWvfNe&9FxNN|v>Qi*AhrM;fz1FfVn@OE*d5S<Re}oqCm4f22YceDz;5^!kib@fG`t^3#f4xw_8V|wdx2p5Fp!2<0Nrs1pm1|1@a5oM'
    '{33V{e+_=e*Mbsa4LFWS2PYBTz^8-{*xeKajyKtX>!xNvXF@@}DG;1kr38Oeslkm^Jn&)_2DDWD29m390fVZ?1DmTS0ynC&fZFPAKwyoI5?phe'
    'GPLF<Wk<~#%H5h#6u;VZin?|LWpnKWN_}k_1*wasjIHyc<kx*5f3LehZmYXOX4fwwXVt$Xt*gIBT3<hp6j3iC4Xf{RQ5tGow1#c2;SFzH#SNES'
    'D;sCIt~Ca`jy1MA8BILbmnMyKdb7dV(R{$Us>Rz`&_Z@f%nnDAS?ic=p6pm+?&0WT{>v^fC)#(mJh1g`NwqnftF1({$@-!Bto3WN!SZi&AIr^V'
    's%1~JwrfrE*e+i4&rWjl;?4(6nVlz_pw3V?4mKJ(`ZfOBQQmO8V@5-t4zvMpCpDaE=QK=jch)=Fs_MVAU93OW=Kde8){44gt;g!-w9c!8TLbEf'
    '&9>S@=DoG!%;~j@%#7OU=6f~!&GT#an8RxF%>M5DwVGJ-i5hdu&zg5F-)fGvEUOW<XsY$ig6dDr*Q!dJUsRoHzFsw?IlD^HyuQlPB(AD!dS>D@'
    'A2M|`oiiP7GMfHql2-lG6jL>|slt@rw8sQAtuvi#oMD>VNOj{G5#4x-sBN$l7aJy;_BF(tA{z<_YyB2tdwl>gsosgJ>b;3~b<>Fbb+N?ZIxT*r'
    '?jF9jZX`asE)%!ZO7V``8<@B*2AfouZ9G<Y%2-<W)X1sdW*lC>+UTgiWSrE%#BMdLFurRjF?MTgH@<D0iCu0yfh}(uh3#vK!O*5oqgRs%yVDeh'
    '&2FBJ-D>WSv0BoxzgiYxn_6yS-OY_yo>_vAZYAUOtv+~48z0YU8;nP_PsQ8YH{owO&f`}*PvCvKw&JB--Z*Lz;c=EB*cr<iBi%a0*vIN`JY|hB'
    'KC>DO3AT*}v#pyU+uo_KvX|+@9eec49hv%5jv4xQj!3<~bGUw?^OF9K^OwHEnWyjJI<0SYPSN|gR_K#lGxWz?+x1snC-k`MrQVnHOh1U!sGm-X'
    'Fzg}u8E%sL8y=E+8!*x&14KS(K*-sKfn=RwGdag_lKjO`LVjjYQa&5{QeGI&QvNY~rz|%#Q6?GufK`SxV4|T9(BCi@kQlZB_4@TdnSKKBK%Wkr'
    '(x(82^g+NYeJkaP-b6X3|3#Uj|4tdLM}U5M2PIGsxYv;opiUP7eA6WZ*W9?Q3jj{&Vt{G7LBJs0bYPrr1u#mt8;I9k1bDh9K$A8fsL|?xB5ey$'
    's{H}vX<q=hw7-BoS_ANxwgXtN6@YuRQQ%^22Dn{23Y@O}1B}$31--Q|!B&kH%+oNbpEYu-#+~9C9<@XhL4Bf0q~6l>q%PI?QU_|3)E=4)YF%Yt'
    'YEk86>gmcQ)Jc`gsH)2CRLk#s)Lp-2w2{9PXu$80v`-a-XzMBhXniZZXq1XL+OzTjv~lHs(vb3<w6kSTX#L6vn!1bxb^W42hkyA&bAOG196$F#'
    'pMHLV9{;pKKYmi-k3W0BhM!4pOom_o+zUVZ`4~R>lYo<d_M?}T9;e?ZEu{}Hb<)#H#f%}PBN>X)g$%=wGmQ5?jEuuSY8hjH_%MTh3}yQLSi)>7'
    '$zgsffmmNk!dTl&MzLm;3}pqEEM&<_GFc%dd{%VHd*+yu^URAS<C%|2GMRZLNz9@WDN|n}XSS78FnIr0!F5MPadmMlv;}vU-Ptnp+Sm|@!Dv)K'
    'Q$%Agi3%oumPEx83z(p>1h8O>5fY4_eiAhn?1mW8Xf(nC3xWvSdtn#Y-N=flNHIqIX8*Wn-rW1U_qBWGoHyrppT3M2qd&o0sb9m}r|-u*$5mdJ'
    '>5Idw^x5HE`ftODVOID=0~?-X5QNJNEn&f&wCIO~U($aOzEqzd9;d$?K0@CfK0rT|_gpuXSESp-JEdFA+o#*bo31P1@pXEhRA=XXs5A0Xb^r2K'
    '>xM=E-G&I4_F%+a?SqIT+Q`V&+C`BcYHvmk*FK7Tq8ZSyR1??lhGs^;OwA|#KGUr2_e#B~U!!_YKco7uejC*+zrXqlf3Uio|5DY&zoLp4oK$@$'
    'Sgk4*WUEBNZ&j;>3spCTyHw(+0#$X?e${NzYE_|VhDs~?ROJ=@tx}4RdZlQLdWR@ltrhiE4-$8(28l<j_K92TuZt7vZQ@?_qbNcBSJV%6$EobP'
    '$5e3LXi4w7)sotWd6JBWMUqb+21|{#^QEV1Z%D`2-j$wya8EkyfmOP=W`eAzIz{$z^%j}({s!5bs*|$ss%m6(Rk19tDoxf^xk{E(IZyUh<p|k5'
    'C6pB@=gVx$KV_3DO|sa^r?M+td!_OlnXzKHj3|4gWfixiDHXZWXXR;9bNK}6d*ys7DsPZnEW0ULUiOzHr0kUBlp<R)OR-pTx^%qcQ0W}Wo6;SU'
    'rHWr9wF;wTYMEQIwTvh2TRvIJl>bMXTAn4{R9+*!Sl(AQy4)+J%Dbe_GOhGPS+HzZnOnNJOf2hG_@#F_DOL=TRVrr4b}Q0ly%mdOMWx@%zAQb<'
    'iA@GeL*x@n$IB0wZkFFJy&?}+T$j&MoRObYXysnT1NpmUkK}Bbl>S>0Lys)`nC?)_roUGt(CZWfXv95#EPb2qDVap;O4idUB^PLSiH0sK?ahc4'
    'y_sNznl>x+^gcxt6RAjGDofWeD@qSD_L3V6Rr)vg?q?<{Xs}Q*9h51yf`MgwfUE3x@Lu_4U@Uim^%b??kBXC^vEp~|z48j!qdW|7We(U~nF~Ix'
    'S`TFRQ$gzePr;-6tH93cX`r=w9Jp9B5KMm1&J;apVS;NZkX`#O5I-COE<KzJX4S0)`E?V3y>0<`Ubi2_*JlHF{UESHwHjooAb6r01}OD(kgNU('
    'L~9rz)OIk(w9U*bt)JPYyUlcJ_cE7tUop4!Sxi4e9<#+Tm+=_(Fxw5kF{K6#lV~(D-x*zu)mY7ZU^>JUnF^TC&Fh(e%vsDq%Qj|*<u+rnJYY6j'
    'FESa{X-u*87}Ljggc)Ib#Z+>K);ZRtV1ZQyR8~2hXA6V3ZFVr;z83gwV?p37%9TT`()|cW>y|=Fza9Rfp9O`69dNDTb9m428nhXr;YC9(3^E>v'
    'sm6m)Z(I(=rrvO*=`OIC4uCxKLXcw~4jN3+fS7~8Ym<$cYVtG3jUgb$7zEZCoXkXh9dl1t#q8B}Fg;o!IHwH;vD##?PWw3s)olQWb!&lCp9NBM'
    'hrxF3LGVnI2kvQ#Ih+kdXf0ro<^{N>`4Dz!R>5AnvoJ7Tj;j`DDuPDiIylyN9WF8|V53n913K<BAJ>=%;~O*JL-#juse21-cddaY*9N%Sbq=m~'
    ')xZ-jHQeQ{gaKU8w4isKhv9Z-3bZ-TLvw=)?slz)n_SUwoO>cHaIb}%8xvr!rf|q_a)9cl7vP=d8=$}EAlTwb1tw1@ARaRl;XTS+_U>fH`UW#5'
    'A7*a*%ygJ9mCp74KtJ`g(dnK>dYR`EUF%7w=XsOpOm8%O&s!n?+54>=d5_8mczp8TJU_~1-ema@?+Cfvvp_zf`6qdGlTz+)a>?g6iD_lyM|4%='
    '5c-^3M$d64(udqR^z6nxG;BIVziPZmqb48yOVd;)r)d+jxalaPY`o9BbU$Je8~Xs2I|*!dPXRIRFG0I&26*4~0nj>AK#${Vu*k6!ggXksR}L*`'
    'vTK3To&bf8e7M<h2X1xhVPJi@3blu3GyKR>0Xr>fD6|&CVoMI3Zv6}<SbM->iwTUfxImjZ1a_L{!ERFqRGL@8`R0o-;K%(OktZC3JL8YR8)FLL'
    'nK74OuXqj2j<>?dgkl)5ar^c^+j{u6Z2-J$jfPp)Y?y7m2CrMKP-^RdUfXkc&TfT5`%W0ZaRl?{>So|qT?c=toIq7ChR^EXg&(T+!Xv6`I7$_a'
    '_NpaFq6tEj_7&Wubwanc7%tZqz%)%Ve6HrhfIr9HbB|3%X=C3;^@(E;mADuUOUy>z#B>zUbK_38O-Bi~f#`zuEfi;+gqB;sM(x&IG~Koa1#E#z'
    '=!D&9Ny1q4WX$_$>X^Z3*XWgqD`7?B#+0Cm@qeO#oh#tkYw1Q>%L8Pz96=W?Gf^MQ1oS`iTvT8_h&oNXQJYDN7MfM)x%nB&w)jy1&rwA08kDHf'
    'a2ky>{*DTbzoMJQOtjTF6Ga=|N3nVlI;0bzJ-T;LihdEw*M5S6waZYhR*4>KT_{*zf^O+^&<ex1$f&oWk%l+unBfHq#0+ABwn|Td52QyyH&qB6'
    'lm^65e!x%z;0`JtW>RTzqND=)C>1nHhM>EWWc0K2JLHkoppmp4Ip|*a6vM|J#*5A{_tALz2;$3EBC|9UO_ZL4=OvTi9m#VL=pzUQ^|fJ~Ve3H&'
    '_8ydHcc9JoTd2i;8Vz-PhpsvHpb5@Q<aQoHzcv)0k6k~ZJFYaOaeagixnj}l1`1_0uxN=h3gtTlsLc+M*Y+N&uw|fIwn8+|rbfH1b|kdELZhvN'
    'aG)<PosMf$aGo{{Cuu#XS>r;nnw#i=`aJ5b{tI1Ihv2Q6DOjwXi~~3>4?eR^#c$ar;dJXvoNQf%v27(zwavo;J!kIF{|ArLzmG5I7UM2m7CxZg'
    'hh>H>IH2d!<YM@jxF#$K(_x?C#bICJ{$cs}Y1nxz58r_UHZDS};Re2@KaF{uMCyOTU+e4eMSV36=(#M)w`SwlmM`&D%MQHLavpEBsPI3QT0GiX'
    'iLYAE;DDW*Rg3u;j<TfVH1jrGV=BNc#*=u4=`XA`>T#{{AN+&qF+ORo#sM7HY2?tO*c`n9=M8Dc?jdjRu$XQ<bZ99K=z}=kbm#!GCd`b}L$BfZ'
    '&{fzKl8mo~^uqBWuhAF5WAWYKC3tY~HoUB_3QPJTGB`MiEDFXPbBYil$DleJGKmCYa5UFv;a`%Qyvd|LPe^*g`Vw=fgj9vTL&k)TBsC#lke<*?'
    '@<UiEc@egY1hCvE<sb28k|AD0Xz?-<A)ZT)ijqjIXaQL++Cuh3eM_c_a*0cnM_!0BNSye4a!`Dnu+&}>@Z*+(H$;u!iB@8c7K<|mg_7t&v&qSU'
    '%gC8Q7s$53_sDzE-;;quVo3nU-EG#}iODu+4}Ruw;Y7!O@jiPVzHKYOvuqW3w#|o6*m@J6wHMi99Y7MTpOEd=Oro^@Ok!<kNRRbT;<J^IRrdWv'
    ';K(4wjxR_cUQkld2cFIBG;cb~`j)XK-xOBo8^$(xd$FyaR&vN=B<s8;vcpqA9L?EeWb-hR+62g;rcl!1{ugg=e2T|5I&p5}uQ;yp0RG9HhEv^B'
    'u-P>fdtD-&@0N199<<+8j&d3tXtA>%RXeOG!qI?w>;int5smjc(r|@i6Rvko$CI50aG~P_?r<pad8ZwhJKx~Z&S(<hTtHw$3R&AQorJp5NOZ$C'
    'QtjACWR4?5X)hrk+ifJ#-b3o`LUy8qVndyS*aGJ?R@(3pyQ?9Ft#4Su&UK}+!S1bWd}9{7uJLO&w<(8R(VWEw<{z{>Xidi{*48zL9oQAi7Is9l'
    '2ihU~S38fz9TIj%XFK6{MX^h}T1k6nF?rr)CZ?BfNS{}a$+%Z#r10f7vi9Y2@>cg;B7QlGob2vPW_MTMIo-*)rdx!Eb@TE5t~Qj^eFuHky#lp%'
    'EkfztAt=AA2lnkY!sf2)@YAldu(tCooYwU@oZdAO?(SR!=X54Pb7u@(*yRU1y9z*k=RUBrvj~KA`an$QS#YBx9o+3)115E?0EwM^FtnqT34U>$'
    'InsWd8Q%U4Q^--T>Yi26`=6E5eV$#SGoBuz(bHraKIPMo+8)X$w`I!H+T!F%Z8jOdZJTW8lZ~<`t(CIq)+$-$<JYoXkC(^|ew+M^AJT{Y-_Sh2'
    'mX7m7#^3TGGuwZIY4%%~$j5y^|HpGck^gP5#ZLhC3qfJa2ymih6HvBX2L1h4L90I>B>C0A*U}Dlw|KyamL71bWg%SNvI9~rmGI|B!x4NmAE8G('
    'P}JXd(EGk}G{RegKJfg3YMPA*HcRjT&nW!ZGZv5ME)-hQl!@0hoyERp9ZvD~C7IqBlIEF7Dm@zs@%>4z`IKaz?-|+ncLaOk5n!z?ke%v(P3Alv'
    '#g1>~vkzNC+2c>Vq^OnK<JKu`L|YEK=4m$D^7Je_<N2>_AQyU#3K}kEh0DYiLB7}^_)UCAuvmOuFhiUw7$;5=NX4-NxwxC3ATHt`6(8f<#jE&h'
    'sQLU*$p*eqvY+2WsrZqSctHuZKwzd$3XV``1y`wV0Z-B(SSEQRpe5sk|56);SE+@<(^Qmj7d2OyMXeS7mpaU~ZwdL7Md%j48+BPcGwOnPeN-5='
    'JSvj<HEJn!FX}c`6!m}-h;CD}M9I`t(Hrqn(LwQOQJk0+^%8rcPKoqU?}^q&9ToATaz(Yme?%$5z+C<h0@lfo'
)
FRONTIERES = (
    'c-lOiWq8}j*Y-!2WXTYd%$QQzCTXZ?sIbK?Gi{lfnVA{4%*^eUxuJ5}v|%z+VkZrQV_SZ${GaRnaQ`IFoEe<~S@M}l7~puXwyyiV5?sG}sazj='
    'l{9SWRoKw4S8+qPUP9NbUNJ5z9|c_kF8c-tobbKod?S-Mhshz_P?7~GHs}85ZNpvdoy{HLoySe^4&joXkzBoJF!!NnDR+tIESKX+<Tkh&fZ}5A'
    'dpFEI>Hf?)?Y_!c=bp$}?e4*u@BSXJ+r2qpvl|5zrw8Dk?g6o$uz+EnH1-S+3Md|9Z}W^`ANPc^uX||h_Z~W+n8xblJ<3|{-N<_2-OVz2SF*a0'
    'IG}iu)q_lB%_1GFvn0%ZMAF#5$ugFmw6nNA1T>MY@G;n<d?waGe+osEeb%>(ecDI07Y64&KbaRipP6SpPnirr@vKM59PVz$9OZ7tXlRr%42@R2'
    'x^W~v&ovSs<%-5>fZ|x!M4S&Oj`yo`<4nA7<6eAe;|u&)V>gD{eV;MV9m1UNj$$5gZ)O_Z`<SR_BQwgc;huk)M?9yP2mM#3uFe9;ua-nzdP|~1'
    '`YxjE=VK!7XCVRoj23c#E)gF3aZb4LN2w6~(LqG}F<Zn36cc`&62<<=6CFsCh+C)a5tn@bEk5v_6!-n!S|a*BPV(qmf@JVFSW@@3r{vMs#gf5a'
    '_e)B@9FmlM`64U((oyjcP`vfEh2rmT)$#}59CGx#P_glQdj*l!T5&sVm}20Md5R-Hx+{u)j8Rnm*sX~Dxlv*K*-|kheYRp*x>E5cJyaq5)lYHY'
    'S5HOIZ@Ge(Q7b>4VUfEtobs)iFXeR^JLPvWm&jjcZIB0KAC#}o9wxVD?~rfGeklKt{aYTNlOx}gV~`i*e35s_Jt}{YdqzGfZ-KlqZ-ab){#yCw'
    '{Fn0l{BQE*1-InO3i`^Q6r7gBg(u{Zg>L!Bf;h#{f+>nI1?h_P0;zI%A+CH`SfuD$G*4kKOi)}d3i9iNytS62xS;(h->lsxH)^}e`|5VfkLq;t'
    'Q@R0)Abl^zYkiEOs{v8`ZOD{+^ylT>4YTDP46*Vh`bwEiXOeBw0r?c&PZ^|JBeQ4+$`)&xGGh@eJ6e=4-B)x<Dk<78Jy)0@jVSykVHB>Dz=fFP'
    'WMQ2+weYmKs&JrqW6>0GoVJ7boR%xLXbqw%x>V73-5Jqh{l6luexE2!A1!j~e+i=vlZ9UmkWg%FCLCbgEtDFAM86H=L`#f&MJD4fk=!H_3rzor'
    'e;V(LM;Kk=Z^kK-i^jK-4aR?@DaJ+8g{BeGY*RmJ8}oGO4s#DFurQ<=i%Ig^QXu(h*(oWv;FA8<2JtcLJ8?@}t$3Sln&gx1sD!Y`Nlw^biIL)N'
    ';vzduJf--X=uPoq(b$qzqO&EVMad;J5zkR8jB}(5yE-Nb>r3K=4@<;CW=S=1p!gDDu^%Ql_UpuI+YN$eyGXpXjwU)=Lx}s98-jRCKfyuEI6=5o'
    'CxC2`#0gtRqTI$L4%<Ep9@)kTe%pA0;dULr!CuNAUpzrDtyn0yR$RevQ~ZG6-@c4*xAo_*w!!>R8<XG0Hi@5O`;Xtj_JIG%dWGKyP~2fH@N1f2'
    'jCGShWL+evvFs7tvUC>gwUqN`T9WylEKm4K%Y8oI@-Kgk`CopL={WzmX)8b2l)zV;qWGkd#lPZLS0j^87~Q-UMmsOm_=Oj2e9yaSIKb;_*uYEE'
    '_vStE>xh0dZ>N4HZ?}Fi?}Gjq?}z>y&!I>8Ir{PZB>fBi7`=@@LtoDyrAGuE{c5cj3YzOf1RQ-cLA9=>z@-Zlm~?T1Jl!zCKHXA5g6^0gPy1T1'
    'R;v><(<TdmHc7Cfs8A4H^iz;oSSDCd=oPdsgbBP*NYoYdC$bCr5m^N-3DmELc`b=?xh;wCoR$Qf-I6HEY)RbBXi4<-EAV$qg8DYWK%{<#be;Z~'
    '6fqo?(hQrV2lRcUz4iU1R5}af8Wt;O8?GxC7``gc8-6Lb8b2z-Ob3;*re(@B<4WZe<7#EKVXl(0!@(s(H|b}?L}`U#yp&<=BQ+Ta>2rfpdd`p_'
    'rSfpFsIZ?ZuCRsbW<iK5te}@_TES9Pb-@8uzrwjHDh~ty6!uYv6!uatDj1+1Q7}ubE}W^JUN~G$r87W>f{*HZ1y|HZ3O1^}`E%6w@;9ru<lj)Q'
    '$xl}|=6_dH`ATp^%T<*ZDOI+@PO6l`WvUm2*Hps`f2p<?6sdRxZdHeZmTII>tzK40s^W@B)xjdIYE{t-m80mgs;zd9>XCMbs=IEz%BVZ4y01T@'
    '8f-YGdTm&!`fcc`I%)`3dG$io27RDvqK>bku7!cUS-aGd?A7Yptg-5jS)J84GbgC)GdHNIbPU|e`l1fbeyV<yby>~yi=FjQy)^5Gno4g5`Z(A^'
    '!tsOnRkDH*I8G8H9b1Vg$0TB(qX+TIF`iI5I}=_<ji84UC5AYE2^Kkz3VJyc1X5>=Aji>HQ0h1<_~p1M81EP&2y~1P%yMiKVE(kTCI1TYi%$u@'
    '6+ai?CHVqvag89dB$7B)@{7nRVF=qfLWJWSt%cO}g`ksuk?gj9piF6KCu?OOr3(#o*>i(cI>GQ!nxxlC_vo3jAbqy<l<u;0g|0~YN1Gw-r9)&x'
    'b;D%Kbq{23bvI-`b!%lb{T>-rS6|T4*h6{7I8V9C6sLsD3?;{`ReUkmC?YIR70s;s6|1e&6}eVSp|R%4S+<k%JGL$I1bZuau3asEY0s14_UW<%'
    'wnMTCYq@NZ)g+s0y)FB0T_hWB>n2-o3zEIFrAW`()=5>ilhWo^yY!*;uvB6jA#H7oluE5*q}?sYq+iUbQm5G<9c3nDsivN?Po~zg>qd!es4-r4'
    ')VNJH$h1SIG#{0@P0wU1vt4%4+(*96yh1*~d{Ulj`Yd-DOXTq;Sdnh*rdVa{t!QJMqo_9YS9CUXQDo>wDoE{8#dz%&1w(sHu|%7pFc)PgQj6l0'
    'Jna$XD(!3K8eNt$LU&xbNjFkisJo%e)2A!98)hq47=n~k|FD3#uvTd+tWsVtDp2x@wkS^(E>N~BY_5D$5Tx8tuu-|O;F0oiL4lI8V*%Q)x2k);'
    '=;}4Ud#j0zzt!h5Myd~H;OcG}R+Z(qK^6S_nQHH^8!F0<1=^-5MSId(isq#~7AB`n6`t{HV%lM0eA;^<JxwdD`OXkEes3$H>{#G?PNVuzZmIf0'
    '-WRna@3fkqzev3>Z>{=k?isZs=YqO_?pt+6PL`Uo<AJ2~YQdp&tHAk_Aku!u5X*j!A*TFXK{Wo@O=SIePZa&gCVKt+Ky3T@h%o-VPSDb~5z*-*'
    'h*Rmo1XY#~cK#BnM8APbnBi8g$j~W`8BdhcGR`O${vM&M`o;0fq;RG`Ry<GFDbjxu%Eq6am4Bu0RGvuxqKr;QRaAK~FlAp>b<FusbuH(<>RHZu'
    ')ta0Es-W!7s^Bbv>S!icwIee^H8N|w>PW^A6`C<sbs!^ERhnT?p;_-$FS53&W@N8Z<zyAAqOyIe)7dquH`%Ews?K&`dd_}jR?ajfkxNrX<-Sqm'
    '=k8S;%p0fJmKUzj=LRV>c|hUKEtL1kb;{4>&=qZRfMR~OPQEBBUH&fflYD1pt(?r@DXwRrir|b9iuoCn6j<hB#qrE}3USs3#mLO#icJ~&6_vja'
    'D&GBm;<qbQurl%$<A2vE9{v7HS^ImI63V=)oRxW4*&%a^Qkb<#c`<9Cl9#<%IWK#X@?Ex9QJx*7yp?@G33ARUDSx>jHE))3RNgIRT3(*AXMT#Z'
    'F8`O3SMWsnB!8Q-U%@}hxB^mfJU>?voo`T-=h2mQxx<wWxyzJPIXW1hlc+T1q$<O5A1HHj<|`9&9xJJ|0I)N^L6wpJO_h^>LUk*DfC|p<t~!-B'
    'Om!x2zp5^GyQ(}lLp3fhT~(D=soI$DR8jUKu&H3ZCbi(KCb;m5hAeocu@}DA%qrTg;cAy@o@gg)XgalKt&UVzY7Odm?Z4_>MF-U{3(u$r7N)2N'
    '724J33uzjA0i;=7&|DK=FhoPu*A2uMk(!@Hyucn>VIZb!8F)t5H&Cqa8Msy7Ch(_zV&E{t!a&rxCNS2tA#lEFY2X3#w!j&d4S`*(s{;Gl76k^{'
    'rv~QQdk1FPLj(0TD6q_0ra5ZO(ag8yYBpQXXtb7%nkY-CX1ZCSX=%nZwMLJ6lc_?TVA81%nC`2?OncSGj0@G%jlI=*hPG;(L7+Zj6#LUi)ow$w'
    'YMWlGnxOls`l2mRv9x*>S;SSp&<3e@Y8R?gv@6s<b^X+T>-MUzY0s-`wW;bGx*~P5&Zq963(~N3V>C+rNX<NbKMiJBs0q@q)qK$|*GRM{G^s`J'
    'HG_)^HB|c<;DYHN`2<r(d6_Xro@JaR_ZctB$C>WSZ<~(D@0e!FseBfgS<p&xwZJEzQBWk;<u}R?<d@5le5GQ1en-WX{Fw@NK|e(w|9diJhl4cR'
    'I{(|(c4Dc09+7A7Mikn^iM#f8L|gj+g34n6pKY?BxjkGk*WO(4+1^s{uiedGVz1>_*))QDTQ>ofKfCF@E7!V(zrZ?_Pq&8g&sli<S(a?xXv=%v'
    'NXs7HD$7XTCCf103Ck+p6U$`YJxfpCY)dpR&eDPR$J~;aV%G3>o8`O?W-s@Pna8vFk7LYwuG}w`*~ukM>0G7xJC|<W#(igs;XXGF;a)P0<Zd!8'
    '<Q_N0aqpXgxDQN#d(c$C8D-kb8E87lnQzMA#G4v8?M(f-a#J8T++^UC87nwZreB;G(-O{b(_GF3Q*X{ZlQ|&NbUGl_xGrFuv0K1UV?u!1C<@>i'
    'YuHx|PuOz|+t>+)KI{+!#O`c(%bIAI$=YYo_*KJvZP?6wVd%_!Vh}UW81fnG4QY)2hCD_`1Hu#;6ikDD3G+YwJLVO=mH9&7nsrt`ku^~Nm=&Z?'
    'VkPO0vmWYBvo`5Iv%2aGtaNQAYo%7t3fAVaAng|xp}o)IYj?1Mv`hTw(^-Ftma)DTO=fK_n#Sr-bc&@b+{Zdmc!f2(@GJ{1+|IgHkihCyz-4g?'
    '^vwGF$IQC?1x$B-XC|jW!Bhf@_IxSxQhpe7SpGm}O#XUiV16>wn&)OF=f$uN=dES+%e%sA$i2jRl{=I*Gj|ayD)#_OmYd3I$Z24`%W28po70m$'
    'BWD)-Wj3WQ?Ad-@$?D90m${wYI`b(zBJ&ITzl?Y6zcQY&0|CYGj1u;r-^~L){0<9v`n!L?`rktW{`oyG!2N4Qfa%wcfSg}%1D5{^<TU$rm(%K3'
    'GRKu}=G;w><z7hN!=0V}fx9tXz+0C-n>Q}~8E<Pk!9SS3kbfrq3x9X|Ai?bPYl8mi8G_O2HbHTEszCK?rXc3mW<k)e3<347%LfBe^00|1>Da=Q'
    'WNcT;MQlgPY5(W#SeKOLSa`~GOq{Y5lcgNQ7%7i2PRct>lkyYu|8T<8DNd|aN(n}lX8?YR630_`xGkB1XD6%iZ^=RU*W`A1W^xC-E;$sZ@==hQ'
    '{5PJI+!5cG+yy_D+z+QdGeEE8_4uIV75Kd55%`ScLHNYvA$Z5+;dprRTs$OsAx`CEATj9yo|JR~f0nc#Kb~{}Kb>>~zn%05r_wRtdVfOF=feTX'
    'un)5&q7S1bneXRHPQKqEq0$+kRqA!|?9>b5qp6$39aD#h^HPGv*HU_j|4mscu1Gl{rt()c#Rk5o9TY7~dmtK}hKh5(j}l+{{#4xc`y27)Z|}sR'
    '-wMPNzIK<8Uq(s>e_1U_{k&M>`*cCF=hIh-?9&rT*r$b(`j4|D+ddALgnW#YyiHX~9;A+v6sEqC^!k`93I13ix$8flnYvPvlM*h`q>|#Klo#TW'
    'DF?)r$qU7K$=$`Bk~v~kvR-s6>6vI+(pwQd>5}MD;zrTH#0jFyAG(T;ei$n9eb_9Tl6X<{JuyerC&?&Ulf)Dw$$yLG$z#RSlQ)Q0B!3m(N=76d'
    'l5JvPa=loWlp#K!gi5w18O0Nl2uVYtQ~buSCyA{k9~1jawkIx<&=SW>9(>p*ne*YQUxgCo2fDP!hpy7&A67|Uez+@TBtDi7OuQn!keDI0C4Q5('
    'Pb!fHCW&RmiEU(2NrPpziGyVO660j^6PwFa{^Q{f?PTQpUb4*h3uGhT-;^2O|CS|vpvj3unjB61CCf|9lI=?5%h`!>@{b?p%4d8yE-!ljR4)8b'
    '?EmbP_ehi}#wGSsBqgp<v`E^aFeLq_=#+d%k&|ptEJ*pTc%E`WVM_T=u`l(mVn^z6h5F+*#rBT}6r(>aP)I&cS4{srT2b<OmSW47z6vT@!v@Z`'
    '4r!ZrxzbthjMA6yK1&tvUrUMi52c^qosq74_fR_WU9!~s_N~<V_M?=tWrM)x2}D-2dcl@ve+28B?Gf~BHeRqXaDyNw@Eacve9G^v+0Q?z(eZ|9'
    'Qh8%F`*>_XQKdP<bEx0*MybE>9;v?b_Nx+kUZsPVs?6p+Q=Z}Rl<#=yiU+)xifudsP~4<g%yY|wdFgU9_m14eJt!COxN;HCEt|#r=2wO+jW<>%'
    ';y;uI@Z+T<uRt<}zgx1AUnc&<FA%5m^F_z`T2Tug9Z<X@QuC&X=JNtYyLk_U%XwRc!*~Kfaf5Ik?_c3@f65CUN0`qu67BhShynbY!~#ApoW^Gh'
    '@AIb!-|=4xAMn2kxq_F%fr1gjJ^~*xMX;afAP6G@1yO*aTM!|j6VnBs1UCfh1lI(u1$Mz?L3^Typbv3O@Qi2_tS9J1Dv?b@3YQ3@g#$(9M5^c$'
    '5hku6(!^E70Lcepj--gFljIRxDJEPX86f;2*&uu^IVF@!9}6=ibwVJOiB`%wif+nAh%U?5h}`lkq6dltqMwRZqF7}Y(F>(g^gwA9a#c<tL)}+o'
    'Q3Z>ptBZs^G<sr<h7iJm`NYw{YT{d<k!TFON&MC9I5D@`9KzXb6+w+G-qiOwiZ#5gia1`HLck-GA-p}xdM;D>ko!*YlFJ4Zk1L*YcPcWtXBB`a'
    'Qj~CO<+r(?<V(0q<tw@W$op}x$fLL~<i(s#@@*U#P;4(h#qr2aad?0tDa+=pl>sha7Rmi3oy?smz0M7lvUx12hIc_C=dG56^A<=p^6cU#ykp`u'
    'yw2j$yn*7DJZdZhfiTuXCda-Y*T!umKg9JX>*J&(Jznd*AAiaFF@BzRPW)u=rg)V%KfcH#OIYF=p0L6*IH9lSTtb{@V?rxWae~{eP0+c|Cgi%e'
    'CRDmZ6FlzE@hs2U`2L=5@moCs@%f&;ai}*YuGr&>{p>;GHhNyfj`M7ao$ryvF808HqB!=sm-2)IE_FOge(JcC%;?yKeA2N6d8y+>a!<z{<hYJE'
    '$mSh?kp&5V$hri&FSMhB9Mmz3T;1_4NtF=;dB>MtbHXL>qlDewb$+!?xbCfpPx3az8@$63GQ4{d^1Y`L803uvHu)$a*ISaH^P(LgvUA6lWK_pV'
    '<id_q$gLfRlAAlq$cY_`yulr_yi}bmu)LGQd$d!gH>J~YZ&jzIUQ4G@-Y=a7c+dOKmvnmU9p8!c&gq1clwHfF_Pmct_Kb<i@pO%O?MdqJ!c*D-'
    '_lCr@^zvhlc#R#bUQLI1@<()cGA8;0DT`i6R<)l&7Pa3)7Pfyz9%^qR-R+sa?$Nj}A-aX{X8RVt&Fv@pg4!?fd7`fPwzYrld)~g#H!AwEZ)WrX'
    '-_~d+>4<(vcJ3haJ?b#Z$A}r_n-tUDcRPmbqxuvEzaw^e3L}<zv=Jjc7@&AAg6a7?qQ;#N0X#h-ntK*TO!81x7+4TJ*gGxyjCV!!d+*+8gZFZD'
    'vR}u%RJt6n!!AIX?RrA0Fe_k%y#VXO#sV~K5U{jkg5q|Me7oDt^X+Jd`zEzpL=I_pl+=aJAYX)DAs2_<BD;isAwP#)Bd>&HkyAp_Nlr*1=?k9X'
    '`w_gscRo17cPKa*oDJRya)Q4CP803^PoW_L!TgY^;9kgBU<)|_#Gxm^iqN&-Q|KY!3Y9~F?K(p}+C7Ax`9*oh0DGc}$@-}8q@w*s@^jQpa(UDv'
    'vSZY3vM%yI84zV5seC#(6uE=!7kQG5jZ7xbMSdoqMcyE(v;g3W%m*OqD(Dn-2K0(r0{)8fw>zpO@J8BwK~ax=%%~eaQ>4|G8aV^xMLuh?ZwJtb'
    'f57U9@t`o`8Yqo82+l=>fFTi5P!S#i`h^F9sxW`xH!RK9IeeLKS@<PiSVXcfDB`%UG5o48J$$xrRd_dFc6bt*5`K|XMTC;d2#41m{==IXUg50>'
    '?@k^JSCA{hW67=I6Uc<{Q)IVr7fFT{l34gmk`<ooO$+<#y&Puqz6<M4J_x%?Zue_OSTT7ptgY`{*cxAY7#Ens;z4})Hn1yvMw7o7@P?7@HDNtH'
    'Ibr{JSmE)WuyBQ^bvW=)=?pM4{Ep{#_+t+(BG*$Be$g`_e48gP?2uni{8nE)R6Y|#g}wDG4omgy2|Mi(h3)YCYPZ^RrrjFP+jfsV)$N{mIAOUS'
    '%0>dF1aI^%3?AzZ3mM|=8M4;v4e9G`9?I~(46XCDZ}-NN6#B1cSm--XL&$5-;gDoc`;aWphu}ufieSV$Ah_Q1Z`(lc_O|`KZQ2g^E@=DMYioPY'
    '8ymdCOV!%~d~9>vm(ymD&(%ik>)tlNx2)|?a%|h7<fyhUy!JNFyvN$$q@c}Mvbgn0@?7g;a&GJPK6UF4zE42{a64!=*dFv81P9fEx>o(6yREiC'
    '-CI>c@vU0Y*0u_y34;P?3xe)KuY+bml|h}MA+0mO^VYurv(0|cvrQa0+=dBew|V8e+~$Oj@&gBv*2T`z*6z+d)_Moa_QrA2cEvH*w%C6@&yi<6'
    '=s*C)bJin{$R;gz(!s`(sG8{|rs{qr>#O^hNUJ-P(5l;&Bvl20CYBtix=|8ab*iMQGN<Ho<?oUcl}k#*mD*xMg|PU0#SMFQ#asKCiktSq6|d~d'
    'iVb#Gxy0@)e_`WQ9JbY!U$7l5H`$h#%k0O?W9*a53vAuW_uAm{b+!wCrrBoyLH&AR?eOP})lufLUM?GN+g}!MYhRXPZ7kht-BH@wI-!)bgqNzV'
    'pPf^z2b{6iqs~x3vA}Z0S!{mj{9rC|CYhs4H<`mq$C-zf4mZCoy=X2j{a|iW_QX84tl0dhEWi@|hh|yyC(N?-PYcV<KegsJf5aB+pJFqs{I_{i'
    'xyyX4yx1I20W8ZZ6qdA#(U!`JILolgILm{|?UwS&EtVctuPxWB-dLdO%NC+~nI*CMktL|+hGkdHH;bu;ZS7h++`6&0gY|lCKkKL3zpeA@o><S<'
    '<yg`BuU2(E1}Lg*Yw9oACf66(r1g+}PW>|bjQVZ%!S!rFv19SQx&y`M>#&mHbqh;E>o$~tI(f<L+D#<`YRgMH*Z$=gSbN%WruMd@sul+n3ms@('
    'fHSR@<y>F;!qKaCxkFhCJKoe#Bg$_Y=@-_Sjw#mOjtFZ%N3CU;<DO-)qlaaa<D>b7W3su_kz*R~Y-8^2d}c<R@fM?FfraBdU>WW#v8;DevjYde'
    'EzMmttFD1-J<-t9I=`W%mDMoTdbWOxmEY8|woPN9vmA3iu&i~Cu#9r{u(%vDOP%AES>lW_PjJ36op7EpWjmjnc%|D-!%A0~yrox66UtcTJ7vpE'
    'pUW~$fq!aEpZ-iYU;T5+ytI6zd4G9~nOk0OQk9F%_sZkUGb?7A?^N_Pvn#uq*H_LnZ?3#;ZdUcjoKz*XjH-q#rPUfsmm0$Ix@M3ix^}Xqwsy1S'
    'W8Fo|_4-qmJ`LL}*$ptD_}o(7K($BOw1Qm7`r;YEdf|y@-Swzg^F8fZe|eg-zPd%M8SV(yaQ8}9sQW0Zi~9^Kqj3-`v#}+M>Gm-@xSue4xX&?H'
    'xhFA4ySdDn?mvuU?gxx>?oEs{?zN0p?$L}lZWW*y%t&&V;*Z^l_%rt{{GR(h-ompV@8j8y@9-SMlRTU7V$TM=wHL;NyllLmHy`Wg&BEfmC$MPm'
    '2CUJu5HosWuyT*sf6S!kd+yUY-V^jN?;84C?-cq|Zvy(<D@N~l8<D%-U&sY74Ny!*-g!|#u?YF%)g#s3awLEx(B`BFPz*z*<PfwAxeM(~9zdIs'
    'k5MjJh7KZI(>Idc=oiS&^h$CLeVFeAeTOfP{@iDw=lE>&MqfQ$1*+(y07-uU1Xvje$C^VOu!#@>D0acFK{K#i=qy$bm0{UXJNyx}62Ac@;>REz'
    'o(`4bxsaUk1KPvzLH{uv&~HW=WMH5)l*yqDVZyW{Oo;X$lSRV;#Xrnfkb-p|iebHnrn6o^=U8db6V_#j#hwH)0Y#MU0PWaCAb|bKzovfyB(dg#'
    'yR1&&2FvL?#QNwv$Xe?|0mUV(iN1xb7QV?Wg>N*=;(s%txR~{Vq;?A+;4j`kKA3mMN8^d1vAo?79Z+1sy9qtx-G(^)3g|Gu2D&Q<gfT#|Qm`CW'
    '6aV>T^{XGECYB)@Vg(`w6#pVtAq$9|$Q9x+@|$>!)cfTkP9hb=1f-H^gA@`7@_{%7A0pboLy227k3dYjA-DlW2-Hv-{|AWW&jAHI6`0Sv<{Qad'
    '<fFX9oAzOJ4q$<?0nuPzz)J8a-~-qe5DBdgm<II;xDCO8;?4jo^evz@jRPo>0b;*&P$1_WG}A8&XEuazXF&??Tqu$|5n9e21s&mThRV2iAd$bt'
    'RIBl(-e}-P_zYaS?={y)-s8R`_j3=EYq$fOc7NdDG$R%s$e0EPGd9637#HDa#uvCfqY`e!!;x})EW!m8EAXYrcl<E&4gZEb!z+=axDz>t^U&vb'
    'JbDM8hJMGl_|H$HzwsQD!~^Lg88Z41#tjSs6o)c?VW~|zg(HCCDAp;wfPD&|#X04Vi%{IfiNTj}TH>2H@33o}Uf4HII}GCD7zQZ*<fPMgaNg5r'
    'a4yluaVF3sIN#8YoGT~;Pz>P=Kw*vp`4sRHIU6t^ITFwVnHta<=^5}I{ySg>+#FEs8Sog633v*}1=!%w00!b>M<8YF)&65L@{Ro!No7AqcCqgx'
    'm)M7qTkH|Y61EEYi=7R#+27%pEEGA)s(^Q~GT{-dM0hCc9$dz}2kV)M@JVJWyo~t-{)hPnZpo~J2__%;&VZ3ejBNM>V?Df#F$W&Wm<Urn{lDIP'
    'i1$U-<IRw0{3)D+?SNNc``|IyR(KjV2@c0P!6+tzchSpf3+Z%t0v&_<(f`mIP@8`yP{ipFT#Wt=7odybhv*h~Ir;|PgF4_Br~%GI?J$dOgR{_X'
    'NFKT!$v{6LcThUY0TiF29nj@ytY53qe&~601sX`NMK{qKQ3z{BPs3v9^;iI1hO_ALxD6eS|3Lrv$BSYVy%i$~n}JiKNe5o@6O3-zfRW}=n9ck*'
    '<}<g!yk<7W0~FtwRoH&B7#nO>V}WKC<}d|g)uw*_&z-Te<__2gbARlJc_nt#d=49KzK6{*f5C2;Q!uJlQB&OvODZ<nuVa=w*nP`=?1N<wR%h9V'
    'Raq8b8tYtah_x3MVpU;oOBD9g66UvQkDawN!<Jj**bM)9PfJToX)(}gmI^xM5er;tc~i5t)jLh6pnaMat%Ehp*1yydL8)s0f~k60OH32ga**ai'
    'i>VsQ4g;ZW8q{sueo(X9o>b=rEmj|FU9C2@_Nl3K|BQ=yuj&!|N_9VOyJ})wg6dC9XH}n=R;sNXW~yFvxT~V_F<^^dq%tOqP%TVor}`NmqY}nX'
    'P=&^CR8i?TxDs<)3B~?aZj3EZvg4j8rE#Z~TVhWupT=BMQh8jkgTGGGM{q!65FFIh2$pHWh<%#<#5ql%aHpn`SfyD;%+<(<sTvkBOmkAuO%p5_'
    'qnRdHt)a@nz=+3-+TyXI2Urgg3@CoY7KsMqheRl#_yXT3vfv9v`S>sqWh)1EVY)I$)LQjMG(vS&yhmk~d{srsid0$|q`oBQsI79F>Wcics;lgT'
    'iX)w=$`fO%9^&iD8=_vy*P<%L8u2AX7x76&gYcR{EBvi!BXla{!sg1&!dT^c;X-8(QHqkfh8SeUHVW%v&j@Q`<AkcXOkzu1bK*~I58_emV}T%U'
    'fPfoE7o@~?7i@{G<u8iuD_9$QN3bwfOzeoALhOyT6N6*>3IB=B5I&0qq64wvqF1q<MO2+MAa1{rhqph>YX&G{?UQ*4?LYGRw(rOfZ-0cpz5P=@'
    '+5QT@TQnk=7QIBUH~NI&eRPFD7M&qTX@6G`;uozwgV-N6gwRDUCSFBm5GNwJ!o`sZ!uF9Dg@qBR!d?+3VPd#m*facxuqy1Vux<EuVQ}~W|9PnJ'
    'R9G@`I_w0&4jWAzZ?}O^1B$A4D~RII6U4pH%Y;01EO8>FACV9eNxTj2MobFsO0)=GMkKYpN=#_`AE9e=mDt?o2vODg4WVyM7tU!NDCD#b5nc!y'
    'DU1y&BPInsCdgI`hy|^763kY6h|euw5|diKBCwWu#G)3riAT+c6TO>vCuo2o6+gn7B4H3=<zEtH@jD3?@J|Xj`~!mTyhg!De=LsT2SGdDeF4GS'
    'B9QYs3r6#r3C8l6fTD@NgqOlU!<)%}$ZN~L$dmFP^A7V&JP)^ucZ&=2&vG05mK2rT0sK3hrTh_`d;D{pcl>e=Pw;{hC+N?eBIv_iDfq*gDUbk)'
    'Rh(mjR@{ezo!sYw6Wm<ECN77##qB}d<W43C?iM1Svza){c|Z)}TqJ%4Boi3{*~EhYNH{ToE*urmO1LN>UKk#*MEHe0TX>tjKzNuvN;r=_R>%hw'
    'hq2EH6WDKrgV-O17uZR{kL+B(Rh4iC8y3xDi$vYoZA1urj!4GdF5<DDh#s)Mi`K9{h~}~KL^M{V2musL%usPYbG-OAbD0<g6tkGe#Lt-(VlOjT'
    '@`u?;0t1SZS<58#%qtQ$p!kE;TpG+CFCD@@Bz?=ulv-Fq*<RKp*-zFp*%(%k{5fl>T*Z1S4`I3GFrc`eg(!m9p$a<S1=R9`12}>u0S){k{__g~'
    'M*jT(9X|k2d=QY$*9W}g_u{1RBRLoOsR0N1odQPi(SSL8MZih^efBf{2lf}fCZL2*)kFtD##PLb#!bwV#`VlI#;MG9#$ik<4Fl(mhnc0uY0N^S'
    'lKI8hmif&%fqCAzgGr_1V1+TCam<*_cy8S4S0Ba&V-Lm-;|9hg<7oz!#{|;i56;8IZl|@_<ZM>LEL~Efbq+6i?My2^=e+38>sNf#N!bX11J!7F'
    '^zNFg^j?}~SaZ!>JWss{d!&xVW~mMI5$Z>DNF7V}swSfe>Nn^_bt`nOdMc8x79lE4E3}(tJgU}EbugRyY9y<hBAYo|k-+S&U@*P%+l=4xE{qcS'
    'TihZah|3f_+$R?RikX;Oo{GJaW7t=D8U2X-fM5OT{p5DEP&NP^EL)6*$_ApS%z<FC+sJL{L!_m&9I2H2MAl2zA+eId2q_i=ifp8#<Zt-1IEnU1'
    '978jU3ECh@HPk^mn6^?n8vZI(A(65y<gF|f-5{S&|03Ur{jC^_FIABEe8ow|2gN|<8wFscE8^KZ6farxn#P(9o-zN{G-L8KB#vnEFp=gH7NLp3'
    'qBLLWlQkr^UULYauBpMdYAP9XG?Xn4ZZYPlzvA80GW;L)1bm6Q8Gb}vf!|O|8JpEq-gfY|tal)*d|Tk$ij9GeimQSBtL_KRt-TajSU)tdMSXDK'
    'wc4P-z17OVx7Ex*b*(6{e_gePQ_l~aQeUR2u6v@Xs?XEpx_lbgU8?EmPSRX+t<}tPP1A%l4AT&<ftm{qh-Oejih5|n2=&(nfjYE-quyO#uIkqC'
    'TJ=xE3{_eEc-5i?y6Q+hsYDubl$QF(%F*>#mEY^GD*M(?QueElQf{vsuN+#}O_^8MMmetDsn}9~M)9+5mtsrZ0|mX#u4q$tRq?cTk>X9=Tt%<?'
    '8H)Hij-qYt2RT}EPJW{LoIJdGrTkhITmGZ+lWccovJ9@gEn8M`RHmvJAyZaxWF_Tk(!a~sOBa@hNxPL7N;u_fC0qV1m;5RFC<!Y2B>7nCm254Y'
    'D9v^jO0PJTvg6K`GNv;_7UopSosPfcgPc$07H7VkT?#9jl@3)raJEydc4`!ACr@$B5ve%uSfNOD+)*@h-cyu0k0`o1e<|#aYQ=VkRT1eR6_*_2'
    'l+zrWl|siy<=K*Om9k`%N>#F1#V>xX>TFL|McUr0x>%p9zFKlrN{dL{+#0PewI-;$T1KcRn%Ar6o3E<vmQ3|X8=_fnYol3c9iaJWU9QpCUuhoM'
    'Q#HHnm73+ntiYQkiogPgGO&-+s~K7v9oV&u6PQ+p1)lq3(>y5ikFkF)Fu)%<tt?DoDm|dcE<LPBDP6Akx3oZhs5DQWT56Y<l~VbPrl_tq;)17r'
    '<TKCe$d{f|ksm$p{m0Xh=RJ{;OPZp+3^0wJQ*)G#*S@Bg)_kWY*EG;y*TiBsYvyAQYd&EnzlPU|07WC#vrdUyYYF^TZCiXt?GpS@?N$73Z3bRY'
    '>%^IL3P!WKUJOy)3WlrpGoz*!W3uY_%#ga~%&~Q2m{aRkF?ZLUVt%WuVv6cFu_o1{fZ{FI#QHqe!1_kknEG(`V1FvbN$ljhHSBeDv)Jsq#q8o*'
    '2B6rP-B=sQuCA4^b80=TM}8fwjbo3lUB;eTyNi9OmIf$hvJcj_0u*1fd(}Q*SJfP6f2<k8K3db6y}d@j9$Hh!QrEm=<x~$~Evlxo+E>43qSeEg'
    'x+)Dbze>P-SC!33tGdQ`RTazlQRT)HtA693s^;Psszms~s$6V#)opBM)h29j)kJK6RTTEJDh#_*6^MPTYKDPo2<uVZ3>#Uk#;#Or>Avc_^bs|8'
    '{G$4q4TiBE)daE9YwDSAYLb}8YxXlo)Z{Yp8aI<)6TphB>BZ_+Gm15}W;yF<4Q1Q>|8@kVFmm$OF@EOP;ve%<@tpjFcy0a!oKe8T`xkt~rWNeR'
    '_7;r8Y6`kyszNcgqA&_eD(sB0iw0x;izZ|HigsgHi&C(=MH2jNQ8W&;gYdc98F;dGD(=(H#U;9tIH7BW>$DE+llDHAr#*{()h@;!X`5pwwVkl7'
    '+64bE1B#2Z@mPPY$G-rCW9_sE7N)JGa{<NQMRoM$O?pS~?brOGbMzxcJLu<%7SZn&&7t2Z>P>I!m#eTA#fnU*r|>)KDtv&B0~B``%IPBt6X<Z^'
    '2>SPef%J6+t?7LVRCHQF9Q{RpfBKmGHFQq?F8cYrXY{^#R(eDpz#4Mt*wNfp*zDZlm^WuX_C4o2_9VxRW#ypwx18p<F{hJX6Y<2HefW!<C-}cP'
    'R=jggUq)W`Nye@0Y{sx`lF>C=!W^7Ef~m}&&opM8V}8jpF^^_BnEzyHSZ%Y0uv%p;VwGpUW_{1Z*grDcv3F#SWKYW+!Vb=y&z5KQV25N9><*b<'
    'Sfev9vMy(iWj)U9!Ai>P#QK>jV;M3PteVUMrXVYc*(U2eb7t0D=B}&&=JhNiBPr_%<5Si~Mt#;gh9-L;qepfiqgytYA<1^&s9%n(){NU(lNnR8'
    'jxfTq?l2;=su|6*+A^y$`!FA5u3%ouoXy;oxs};3^9+-dnZ*=m7BT<I%wbN?^e|^<wq+?Y7qbi*`&n-?zOhbZu-UUS#y9QvU^K;$-<Nc*Y2m1-'
    '?&GMge&~2o?RBiHj&;UXvz&N!YiD{D4k)@EhpYBE##D84EU02SrdB=h$Cu}p?5(0=&D^G_<~v7d-FL?<zb@3>bUdot;<!{d-f^vNh~s-*Z%0sl'
    'w4-NzWyz%aFC_!&C;E>wO6>K$OVkY-Kyg+{`-TZ6^BdNboNCxxVsBVl(#qATq?;?UWVWko$rab;;v259#frvN#mdH&#l0J+7SCv$SbU+eW%1ia'
    'tNl&m8+%^kYI|wp5If&(ur+rtx2<!px4m~Swprb4Z4sV&tHzUJb-CwRf4fIopSYV@AGvcauiPR)@uKCHdx_<Vd$py%C&<F{{4f)qTjoBV8RkKr'
    'b>=mm9_HsBnVIK}HaGWcfOoNZj(4W{qIa`7*}KbJ;dPliko_%v$bT%O$tRX!Bo9zDSf=|-mczab%U9nGOPOCWKyT>{sx6&Bon;z$YgqtZTke4k'
    '*4yBMH4VJB-UC0aOMt<;0f?F?vGoBnY=glX+d`0H+W|^#|AGcvBKXT*1QP6(z-ns*xwd$y(6%0WU^@XN*)BpX`%!3|eGRnQegsOiUxLDmKS3jk'
    'OQGJyI86X3t}ABKjuzKKJBq(SH;Z3G?~C_CSBmFA$BKo}y<#JHQv3u|7H<d5OE&q}5{`m_B`3k!l3U<RNeaj)c?}#T?*ZP#K*w{?*6|I<96Hd#'
    ';RgL3RbZ{d1D-nUfYC&~BNLF0KS1a#0nMF1z%XYPSnX^CC!IZ^4Cf^%9#E`tUV{Qk7eKvA--C6f55R`fIUuT342G6A_-JJ%K6=@9->|YzzVxyy'
    'z7>CF_-_0O_MP}sO)|>`z8~dUa%zQ<tgARkuB=p(DU}c@t@3(1Rq4DFt0sCERW<kau3GOAR(163s(j?`Q~8&htSD}@R@fT9R-AAARbg~Jt?2E#'
    'U4gpxR_Gd5SNzi;sK}{@Di+p1D(_K$x*V$y_3O|dV_n}rPwVo_PS#B;>s`k!v($pJGqt?3skLOOx5i%jqvmqyiJGWVYjuJ1MD+>htm--c{~n^|'
    '_}?X+8%l~7H|#H7+Mu<MY<OVz*59>%ZdyxVHbv}t)`Kpq#pLo>kVc24Z6n`0u92`lYLr^*8rxZ=O*58giixW&T$k7q=NfE2=Q?L%G!8cPZVWP='
    'X^b(wXfzrV+?$M5?m*)!PrbqJ$umTH_ZpUZdl=4mrx`wb+Z%$&VTSqS6~jIM8al=MhOOig!(8&Xp%?kiFp#tvdXQWrkL+WNC&w8#kf)4UB+uj~'
    'H=3sV&Y7<J4w))_96<55snJ(z`tD<!&-oI}TYW3cGT#R?+gE39?NeC9zR?!7@2aJOoMzceZn5lYx;yZulG9BL(B2db#3ngNHns-0jl;nS<4_P~'
    '-0NS_rP#`N8}u{&2mUsi!2}})9WrvDSH=O5-na#NZ9EPAFlIt8jA67iV;|aE<9XU~V+M^5C|)+gaFWqO%QDL0cg7L$SK~C82Pk@sli@z58}Jg-'
    'BY3IlH@w{xguFA2Ks=^V2x6Xx3^z|hE}Q>FzL@VJE^`s0wB#T$mN!TX%NZmPP&AwOAYaX+k*nqeWQSRVtTF$DCzy}HN6h=-3+74iQ*&SVtvL{W'
    'WOmb@m~FH)vyNslzoE^re575pyrfwzQ)vO#1+<aYS+s-JWwgiEskBShP}*KAleX2G44trUhWu&JbL#+Tn^g|ov?5Tl)!6iXAZu#fQe!!7g0U66'
    '(%2OqZ|n{CGtP#k#_e#aVFR3J7zaNxbc4?ry1<7GZQ&1wYT7k}jdsG2OPgiLpp7zc;JyYgt&IVOg@zE=sgHtx>pR0Y{JN@d4WH7-z&N0IUf&PC'
    'uAc;7)-Qn{={LY<_51vK3Mc8``TLThReu^b>$kxy!zO=SyWj}JB6x~nCA{Bo2>xQY3Ofx+aC74uSZ#a^k1{@hw;9jFSB;yRMuTX&#uWWPc%XhN'
    'JVw6^9;x30$LlY{0{t_%T$c=&==AVUT_v2Y%Yu`1Z{a(-TzId}2(Q=G!5ef!WUnq7S*Yud?9h!wa6s|6ZYq+a>y4D@Mj!$D0f<T;i*(dSBE$55'
    'BM6{4U(Z91>g`Q!U^JDPs#}h<*PTbyy7x%6R)-{MS!kM8j%xi!i&lV207Y0QL3z3`RO6RYHwlf_O-1|arl1pb>(TYP+2~H)a`d!rGx}C{4t=M4'
    'gnrgNM6-0CQJwA^TCRJ8!usc^OrL^A`887i3!SFdp*!?Ns6YDW=LUTSx=Q~R-Ksx{&eN|zC+i2I6ZFl{sd@~Zp)WxEC6EF7>&S5ZKIAX`5~PQI'
    'R8yPaCf_o(QRp*mf<Hn|@vU|$`art?J*{1iF3`?F=W17?1GGEQ80{HUroDpF0mXLOw`ePEy8mcK$7_A)UTrJ75Kug>ZAQPNjiP_jM$><3L+N^L'
    'B%PycL+_*urjOTkpwHHIqwm&rq+j%(zt+Xlf9kr@-MT0`OCL@T)~o2f^>q3?eSK5wuqKc0Xj`C*wJrT#grUu~-BD*zAM|I@M878#Gm7S;HAOp6'
    'OnU@{wC9?9M4H|q+i7pmTWLGcd-#O_iqo_$==1&lP=2CKrOy^ELMIe0LBstuP;ZXxruWjV+7Rqtzm98p*fy<&zF(V7->UtOzFT{XzCpW!K1Vx_'
    'K3Y4vspe))_jI6TD`GXTMCg{j2x<`_`Q`$cH1C6hEl1(5mIAn$#S1I_d8aH(k$slS$OB6vl3`hkNUf`pG1hL#1ZyDj+^RvE+1eswZ65fhtpe8D'
    'xQM~l1{rS;L$d4<$R@i0xokJXmG(lobMYN`VDVUZOYwO4R&g)?T%<Urm<bOlw$YXrC(_0iKcFd#FVNJ*i)e812paX=#+s}g#er~}5<M-r<SuPU'
    '$!*%slGU{PB_nAJK=FKu8=72Vgl3j}gNB!!fHs#5gf97YzeEI4Pi(Zws+FS~Ey6LJw#6}yR_f^LubJXYhXYD<T!-wAxloSdFX)GZ4^hu>v?-V4'
    '>_Gd+siGx2zcxL&Q814-j5tG!BZA=|qMl|HIB91DIG~tL+atI_J1V$NTO$}x>n0dWBLsVCEd=*y^?VFayhSVIf1*9(U!|SozoYf#SJOK4i)nm5'
    '3Md|+<@3HkHM|%olNSP=^v5qLz5si9e}k92=HLo%t}mU}-B-us0E#PpQT#nV7r&WrsvwX2SMV44M$myoi07o7nCJsU7vECiystO06Z}hD19rj<'
    '-2R9uMJAL-#6da4Ea(AoAKFA1pj|{9Z43beii2oF2&$DBm<QkF-GzVf-omSRXW?MpLbwZW6ugy3r3W-ULvsyvWRjt|@2sJkoMh1WmKi$vrWsE7'
    'b{MYvP8lq|_lB0>g<&B0W0>0XbYlRetrIrb)*hQ;(_p=Abj)L=V@XyRduwfneY1ALsC*W9VvNV?jS*OgNs4tcdFgdVH$BhjpkFjL(q|eq*ivH$'
    '?3}R^M%e`et)9zhZ@?K_4H&~<u;REe5uaiFj_)x(#kIzjxYE=Y?`-OauQvHt;Y>38jY)*l&81kQDI0rf`hu-6rC<@J@7N_{GG;cqus22mUu%@('
    '{}^NOuExbUW}J`TG3>(k8_wZO!(H62|9}S=^6)!)Ej~?u8;{rD#6$FlaF=d7o~}EH!}|NUO#d7ITW`nL=o|5mdW1pw$ZYz({}*e2eHHU;eKxbu'
    'FS7m)lhF{zT-6|B{?~vqlN)plfr|+!4q{@iMNCh_5hmI2h546D!#d*X!8+|4%zEqE%`&?(S(Pp>pjg04bG2jtbd6`faxGzBa$RPhc4f2I_|@2u'
    '#D3QBjy<>G2YWz6GMnG<gw1F;#ZGLBH87jv8lSLL^=<HV^&z;vVI^*A;4x5F45O%FB?ERH_bZJdchLYv$}3J&#6(JOUR#OIt1U#+YLih>-DUJ)'
    '-32tL{wO-3ejd8BJ{HZdhtZ)8Wyqn1b4X>wzepE<t0;a#hPohhs;fIX$+Z!Uaveb9UCpu1uGv_CYb@?-;4|9z|C*oTbVe7~HAcMu`puhspo2B8'
    'A?RS&c~tF6Li@S0(6uf({itgYodGC5buFaZTr=q6#&z^TjqB+f8z<5e8++2djg9DE?&tn*Uy425tI*NzF6ah#b99H>jcjojAsC>z)SZiTa_f<3'
    'cP65C|3-2e9mtJFCxQZsWv+50!(~DKbJ>ygu3Ur$D9(4a@ITQges(oO^{#NV(iMS<8+)VO8l%wpjS=W6|M|AYY3S6(;b;%Pl#TOIk83V!bqzzQ'
    '_HdfKn(Y39E^)*3BW{$Q>n=gL9xoc>sY82t0_Ztj4!zVnf?nv~NpaW9!`FEe8A39Nfdh&&e0Kaf2*7^=9ma-|v5wGxSSM&Hb{ATY;eg^@=wJGB'
    'Xc&DyB%%`#O5Y1S=uD8027zpp2PoQnS!kNC82#6mkH+~Pp{;yJ&|Gpl`jza5ULs@AMPv_j1Q~+%B5g>W_ZZUPU4m%6y%DoF0AT`(ue~IE)msH0'
    '_bQQ9UOqCzOCZC&buisq4?8?`MC<XwLO}7oM~0+&Vv!e~9>^6>JaWS`7J2Pih8*#nM|OH%A&Wfe$T-h$q=zR3Y2kT};GRo})_n^}awj8?+#it>'
    '?w80;zo-$THT}l}su%t@1NOMK(XYFn(f@N1*bUc8?2PLscFmQK?R7E!?|&ZzKuc+Fz)b(%4T@L5UD{1>1U?FGzz0DtJRdZ|1Azn?3kLW{o#J{h'
    '8aV>CA<1Ark_+zm->E3Nz-L4SeL?0x2mS4*I0IUMtcN0z*$@L+2K|A%LyzDV&{3EN4TlMcfT`=kP3zPLP=M}54TuO(T#f3GXmkLoM2Db15h=O_'
    '>45e}I-+4nJG2^(KwrWrx)X*`HXMU$X=?NiO@r>B^+E$_^U!C|B=juQ7d-&+(8Z9w$s4T6zXDK>%mgSp4aA@!U=^wc*P2EfX_^mlv|HF1cme(h'
    '31J|B;vf_-cA{UK*2INPemzECAve(*$Q5)4G7ybJ+M^9{D>N16q7Ps<G8_Jc`~|;2*zhI9LOY4PrVT?*(d0-ntp-k{y@Yqr&cfSi^Wm1XVX)S}'
    '3x=YD_6ka+y@xK)Zb5@+cOWUP1geK3Y5zgXXfyo1L-i25X%E0BbPMePx`=iIZAN>9)<d_@d?**a4jIrb{@FVailVoJV(9?tMmPJP(-afv_kj~l'
    '1!qt_P@+^SMJ`$lvXDY>5-9<*5fh*_@gr>U@9U(P3Acyt!z-Xo@J?tR`~(^bCqtB{w5GW+7YwB_0mTtuIV~PMp+y2KtvC1!4g=HSR^W+WZrJS$'
    '_s_yXeo_42yrIhc@QG<Bd^J!fUoK=KYy3NPDB4K{?G3qvmP49oz!w8s$yEPN9g2A*7bzh7AiI47k*B`Dku2Y+rh2iayNgHG!_CPYcrcj+FC`1$'
    '%cQQUEZ$V>GqMU=MAB*DBuabbt%jC)b0MDhG350;_4hqR)QizLUV_H*cBC0SGiXVkd9-VuU9?x8C$xti3+<@~f|-C~s$btcp>VRNE1c#T2v>T>'
    '!g-!MaFQnz{_3fPsXLg_WO>R1!`nQCv{`-)_f-DBmd-jbYV-f&>BZendUd_4TzhwQfzs0A?heBl?l2fIhQold4z~`6;X2%1iVpcAE!X0;YiWDh'
    'Uy}X)_`H%!p5(FQ$&)AV=X0vwZarvqcL%lZHlUBY6-WazOI^9(2iFKt(!PVQTwB3wuG`=qR~gt-vK-edFw*q`RJ*Q#xN8^q#5qICk<8uB6X0Cu'
    '8*sSu3)tT21#_J-P?9qn(m6XqI3P3EITsq_oCE#r{2ls3vTe@I(0b<uXovH*(q^MdsA9(q=#*nF^p|6^Wc#6cj>}5hjVPt^Ub2~Pn@_0Qth(zO'
    'rdsUUt%3oW1+JT_ovsqq6X|27oC`$RI>vQS73um{Rpq3>BBw=3FRUoaz9U0?jv!NfrXtzORr#Ot=poKZR<2SLXH<=em8u>@7u8=xtfC!*6n$Gc'
    'l;?d2C3<&5m{$eJ>;_Hr@_@{3&|dG)&{yvk2yQ5b_=Yb~<Az|EZkPt+4Qr%UdOJL`VI6$CVT5#7{|QeAX2QP#7I+?@hEFM1Kc<|e0(|a00LC<o'
    '2Uj&r0*^K<0UtN~1^NRgz@Y%7@Hse2x-Uj5_XenJ*#=Hl?hjn?Y2%{O+#1^Eg6LbW3Tm1Qq$6B5O69sv?Q}Y+Wlj)~d527M$~_T6d2&C*hB=mF'
    '|2S4*wa!8KcV{nL=Nf@Gc6G-`y9P=6Ls@ai{l6cbB+0AJQRjC0nDZu`@2sNRI34sI#{>F=;}AXGF_u2)7*5wXex}2nQ>A?!=poKTx{nfbu;Q=h'
    'A$!+#j~(H9!E&zG>||#-o9leYx*U7ila3$R=?;eN?AXkNI!w&TdW6|ge~Io_zm{%Zzk>GGU7(NEJ))=AJ)wKomCys~ifK>nBl<z@XZn2YEBepc'
    '!}R#t{&f4=Qp&gXwDjHO3U&MYYwC*fg#}c;wali@ewV+@s1y~WT!U(*m-8Dm%dr7^<~RpgoL8Ve&iBv>rxSYXOoT&RUE#K_{_q-CFSyW^30J#9'
    'V6z*8N4aVE7q<!CBP}tH18U>B2`y8!l8~YT%qL%akCK`O*(;C=sG)CC@9EtX3dp=bpP=^9lc+27aB45zo7zb?p`Oz1C=ihOFKwW9&<jZrkhy^_'
    'AP3V4(vdRf&|RpX=w4Jly@=XPKcP<2->B1c83h3{UrA=8y_6*Sry)Qlz&xky^esw`|GzM==_WM8ETB1N2@L}>8#D9hc1&Md$E48mF;<|r80wlL'
    ');d>+$DLcmM$Ugk+IdiX<Jcr#a?B82j^Wb!3^Cs^QT)--UF_uOAbRSf#KrY>g17FpkW-g0oU9!tG_6$&F}3G;pmrXwuTA0`*ZT4kYX$ypZ3X97'
    'SIP~ltK;_7Me^tB4E&qA?tFCp0DeS$3w~XF692s3#3wpB@S`04_<fEQ{6WVJ{;K0E|IDEi{&jQ|Sm$=3o%50~$9YWH=X@h<ajHd|Qzr(y(!{nd'
    'IsKqg((mb!O3A8}KA+rwliE%2Ik^;EO0@-#QEkAxltYEkRjST(Jh+r@4!)*Sz)Yq!IF4ZfnWw<Dj0arCIKiGw2WS@49U93*K<P|4L^91GJDo16'
    '{OZ6TX#z^5vmh(o1M;C~L3RoQWKM&2QZ1mxR1`FVvVl#ha?qD51<Oe}4V>Z)YO_0!%<`-tw|O>`HJ*P+Kgqk)O0PiWd;3!Ny+bIccL_DCVFR_Y'
    ';W9O);a{ptLpI&6VHRy{I8Rf6%tZ|~baeyFNHfite4riE$frN^UeaZ%RXv%BsyWOX)h`SJ{;1@MQF8wjoK3z0JCe6RFYyq3L|g?o5O={o#17C('
    'yaPYuHt+(DLJRR^XdONu8i~t&4p6y<2QynKBTLXKKxRkwcZvXHHe%;elbH_G3+5|%ig`uuV*Vj}Gk=p!nMI_I8A0x*r;}2PDN(+raloLSj;E<-'
    ';f>UT@TKaB_-pkzT(238_tPB4_h>5dkD7Qw1;})2NNG(bradq9p=CbPoWt*FX5w!(WAG!IUXoeyd<}}P(!7)A%*vdlxr237yRjJcKwORs1zw7O'
    '<B!D}yiANHaCH)4RI7<-^($OdZ<X>Uvrb%x%b_6Pf^d?2EG!{!3zNt%f{}y(ncIa(a;eajv<m&DdsF5N;Q}d#MU>KjxruZP_mvLil9--cJ7yWT'
    'jDZ1}C%KJG48MYD$4_Qv@e3Flka>ZZsza!xQQ?H7smZ4=@XcsY_(07T4pB#h!Bl}DP4<-Ricm^Agd<Y<$&}-RmDs28!^nP|nYzVJq2xLURLUk<'
    'I~^ab?TVk&w!o{j$#{^?g{A9WVf}RXB|C+s>1JY4x&fG1+XQ>5b)kQ20c@@I6S_!y63y36LYHcXqkSa{)aIa~mPg$hH*!I;wHljbXOZEWt%yal'
    '2Pso8LN2Q3A|N1hi~1(gQ9WAL*h>6a^ANqLS%>{sA95{1+KvRTZ9$;gAf-lOpmWY$$EuuFj`2D39qn@tJLKOeV9Y6Y=yN;{T}~@!i=0?zkDOPI'
    'MmZlH@^%;yqOL+NV<wy#wGuuTwGH-*&X=C1GDk;`hBrhXf$h=1Nn?64@tD@IC;BneEqVboH@YR{8=V7Pj?znS1Tx1)8KGuTeIWUata9Gd#wuvA'
    'u>zWCYz+HJCKwB$*M`Q>SwjhU#jptkjq5>^F$>HxepF309#kDQZc}|Qj+I99WnMQnQ_VM~t9~|)QN<Y7sr1H$(rA~=D#HO)k>RcCZ-Wk;VQ3DH'
    'G>~8qLoPVTFc+L-C<X;U=3zri=%ZmLbjbj~mknn4q+vKb$#4?xWB3HmHn`wzhR(<g!=Ffo;SE9<lF=kX3v{627`n%B3Vm;|p#esxq<EFt!uUV5'
    't#K>*yKw_L-DpK;7@s3Hqlo%M`Jj!WAhctY5#1COf_{oBM9QN^BTb?;NJjJ}r7S_^3|3<>w$S*4RC6*{8e3x5jLonU#(%KS#v2$7$PAB~j&+O*'
    '#O_4}VD_l%=+UTs=$fcSC>`Af9T@!-DTw|V`5K*yKrxj{orp><ry5MqYQuDBlHnLM(+~o8Hgts(4ENv=Lu;faax-!?aukvi8IItQCgg5J9#S50'
    '33(Y2h%Sv-g|3M>f%c8Kf@&f}Ne3*Gi5P-eBf4UV5t}d;kU2EsIMzGjEjA$nz^6ovz^_Jh!Yd-S<24aa@z}^HB06#)u`hBLQ5E?o@j3D_K^aO2'
    '*g!}vvCJk0fgEUfPW)!LNUStWB$gRM2$SI+9%|^0FEtFqw;2e$*ieUEGwi?^<7_O$I2xO0T%wc}p_EE+)H`f!)LZOf)E6u=IvDR3?Zgg8f5iTZ'
    'K8QVxUVtUXjFP<g$vhOT#rj5{LYqfVMDwFDv@&`j(k7-QvN)z5J`vLd-V?JD>K4-udLK<ezek@2)zN*y%BW2s6<q|%*YAJ&QrQ?~tukRgcRgVc'
    'w>u%5+m}$!PD^;t4o!H-Hc2?fdaT>oN7lvc18ZOQs<jjQ)tbYGCump{kf}-VFkh^-%yz4t`Pq7%>1e&hw6<Q9nkJcg>tlwNmX(%M%s0y&=CS1o'
    'bIM|qmMr_l;?EXa;#ikuFk54p#GbLtW|vylvjiaXwdEz-+RAb(t=+i`))Y>YkjTLa!?}WlKe$^7cNA?bt)$?mgssdU3H_P;gs=3NgyXc3@E3j6'
    'I-UN}I*#sV-ARwPR?>OaUd#&Xk4nno6)o%FII9>C_drOA+bN8TJ0d)a+a?6X-xS8h?-p*y4-_uMH<s303UA{wg>`YkLi@Nk{7KVEzO!jA|21|s'
    'e=K$jKPR?7zcn_MKNPFwe~kUkg~ndw_Q!1Ev@z?rDbZ6oAUd0S8a06HBiT*kMsBEaA6I19#PNn>-1f*L+=$3;TxMiT-V@P<pC9oD?+Gv97lj|;'
    '2Zz7rmxOl`^1}ZTPK4bQ28Fo=Sp}<Au2OG!CT<JQz@LP>uub9d_}TE`_{Z=uxHjSn{yO{#J}3MU9uocz*M&zAAH!mZbz$9zDPcTuKI}C<C+rkH'
    'BJ2-*SJ*Usbyz0;Pgo^(Gi(bM3&=bj_7gTGYzF2G9fmc8`eAoM-=P_yo6tKU26RryN5ns5mt@nC&%pzbmBE?Fz~B@~6Zr-15j+C!7p#F3f=@yT'
    '!4%{TLZL@NXTge~4d9<av%rZ#>0s-iK=5ne4Dfs)0<8@k1x*gz0A&R_Aw%FaSRHs0J{`~m`8~h~oft4zGABA9peJ_UKLA_gABDmGe_=`f*D;;{'
    'H*A|<4z2-YmiW!bFZs{M_xr!ZC;L;xkN&*~qyIu;jei9}1bieW26QBk1e_#=KtGBP97qid+(>Bx?^E^wjxG!sK?8yL^t!;AG#a#o9uf40#sQg6'
    'f=1A{gLHINkc}!2I!x^fx<FkC>PSTdbJU^WJ0t_h93Q-yY!%#u+!yReVj-W2r6Gq2F?0vfE_4F1A#^w)hIJ%{g>@n(g#APe2|G=U4l5x*K<3^s'
    '2XQ29pQKNfc|2?l!Gw<|+J*l@YzzO1s1E;`aD|^H9*4h_{Cmm_i}*myim;GX5#z~bkv+)YBIlB4Bc*ZSNIfaHI+W6u)rYshs>5esMdACfli{UU'
    '@9<C9;P8uBZunwMA1;k!hcCs-!&WPGjVLkKgw+r+;S4z;yq4G%UZccFD0zDk{GN;sxk|1G`IWp8GMW4ol1C<oTF8Z=5Lp*mrsM@xYM`fIA3W1<'
    '8(yX_$CLH1@qFJ`IO2Ox8l97A^35jB`A#N|`EDcT`5q<a`VwTQZwl$qO(bvXc9VgC%yGVxC4KQclGRTo!}Y(BKkDa^U-bvba=nT&_+?PzC7bEj'
    'ox0^Wm@4z@O{x8-QjGsmD&4<=n(mL$o%~zVhy7d7_xwlEH~m-94*#=sxqlh`ufLAr19F+419~zQ0YjLuz^P2%z_|<r$lMj!g}EAtFmjEHiVuM;'
    'ep8tberp)ie;yO%e}oz0e~6jnf1a7`|AE=-kF)Rm?aWjECyd>{kooLCli>n-Gl>D?m>&XuVzvbAVr&6hnAU+?7!@E>j)PG07v`&?{Ct~I4|H9q'
    '8@fNJUAp(wL!F-9sf(g7>BiHab!F1*DVZI7Z_*olpVEhXRgBk{XHxZMrnP<!vsM2Gb4Y)Zd8^;3csW27FA3}YH?SuEeQcQj1a_tWbjgQ8Pxe;8'
    'a25e%76*{5Dp12_1$vpxz~@TJNX1)5+u+IE!JsT|S&)t+gGjD4@Gd(u@CBO^c%A(>U^QD3Fk3m#e`zYx<uGe>&6sfAX6C7O4>MHzKPE_9!q_#B'
    'nM0bV%m~d!hSMyTT6>vZbs<A(QrQdYUhE6?7Iuw#JG)<9&k~w<>>y18tJh?5ZplN&esv%2FEy`t%7B%=Y;*n@)0?khGWp@`9DW`P0Ww$e{n;zL'
    'nMH&!Rt3n6mGt%~AhSRi$KDX8vNoX?ds#5D4MH{JE7nV;BQs4r$gCCDGq1(r%t&>22GxvL(#a`TW-Hwn{I%AH7_DW99PJXRXSsp6rddq<py^4J'
    's(&JWQQsg!)HdRcm_z1^H_86uDKbcWq4c6b<((H{p3%XKSE@Og8H}3g#>6nanL*4<rakkS8Oa2(J(%%qPo{*O#pt=2N^c%f^6-}LE7>UasAPZg'
    '3zhuBN`8Ct1uVm#W_A1*7U5}5%Cp2(d?1GdGI#MHcaN`P|KVS-W&BC@5x<6Y^E25fVWd(ru%a1XgFWy|z?b?Z<CXgE_-(xi$lQnR*SErk>w96*'
    '`ZMTDUk5VJ_b^hct3wX!dZ5#FE(F!(BbC}QNK0)J@<nqNuF?Do@6<4Gfu<a4&}@XpYh@idtISQ%P+irvWR|*;q|~=at$HlUtGkd<>UdJ8#>hzZ'
    '8R`9~HPJ*}inma&#hXcQQ88+(^d=>F`jlwKJF7W-uDUJ0THOvmFYU3ZO*pGT0GZ1rbK*%Fo*1JUOf1**B2G*5eq^p8?kF=G5M}no7N)<@m&p>m'
    'bh@yI76o~B0jkVCP|<)ejM57Os3rnPB?xax7ymnXgogl`gUKs=5_yzI$?LotkQquo<P%6c-<}kN=46D>hcpR8$snPC^cT*OVZt6VPB=tn3cr!v'
    'gjwVqp%=MQ_<=kkB$D?8f_x}kl0;gwiBe%0@vk6x36R)GvT)*}@De{EoWgeri}4FWOZ=ih;CF;~*l_^_WWK-(g#zr0^h@S(OcWntanhGqnIABt'
    'cn|9;8u8s?PyCoT7%vp%vcr_U6R<8~G}cUXq8-EwXomP3+D{yeb`<-e-9-YBX+{@`rO0yeHL_n^i<}Y{BU{AI$WgH;@<5cnF^O;CIw>ZZC*V}|'
    'dAOH)2fR`}2R^Fa2;W!FhXD-=$h-vyYK9<fH1Clyn&xO<O?x!&|7T*!bFI{Pyhg4w7}$o~6E+|_gh9x5VG6QB=!&!xU_fRL(n$CMX9%a@aA7DM'
    'D<FW(f1zf=MQFIt59%&-f^r2l)JY02vl#3u90!L9SHU^LCGdBF0%X1c*9aUmLkNOa3sa%rg$vL&p&Z&O(C{)r2X7KE_>EwKzX%;+UnyTQH^BA6'
    'V>m>tg`>n=1Q#bFtXP1!<<ge84yh32G{Z_wY{Rw+ldwKQ3g#<(Kw&A2%snVB^g%16FZME1&?4T3RP*bQAmJw@MhYWyDAHERE3K5kGvt`yMD_^n'
    '(c?mQ^p-Fiy(=6<|0kSAp9-JQVgbPFg%HW@!ZNH#sd-Gf{=O5{JU|8t9-@_Sl~^EbCk_eoiF?ZR1S{8UKDmw`ME=U>k<0ifQsi+!W*HI4?;x7;'
    'W+I07;5<JP*Ybh5fv?4a_*Ym<o&aRt#Cq}Xu#x-?Y%0GS`+*;g&Ekh(yLcmZfe*mm@^Vg9%1pX+%qG>k%>9^38Ut`?PU5ik8eXY!;9r#c@V~u{'
    'v3TuRY>f6Ewo)5_H`9*BTWIIt`O^F%na}W@T7X!u?M_TqW*y<m)@Aqu?J)d`)`*vCgYaP8COlK;N3_x{BGQ#vNThNt9)Z7!YvFovHe4#Ez>h>8'
    '{ztq8Z5Llc3&awrkEnxlMY(Pv<(lXU9ul&_^@=J3RJ0o7RkOvus@2l0F_|M&FGK{8*+Z41&X;VzYPkBk>Wcc9szhpwWZqCY)P7)t+5~=9j|crU'
    'y})cuH*mUieakEWM`?<{85#_b`5x@5X#q9TG>7z>{g6ph0=3X|gF`g(eF7;pQbT;^9unKQO5#Tj1Y~X?rgBL{4@uu4Gm(hoUf}-RDm;tJ!Na*a'
    '%pir6S&5C{E?|o}43Jrft>La=+qh@g70!tjb9XR`zl>RxS|x#I#2q?~*iY}lchGzB6SNt>MK{H(>7VdN^iBLZ%@c(*OI)DkaF7!35TX&+jPSDY'
    'gq`&RWLDwd*>iXUn}?UOOYr?{cYG5YB-t12A^RLV!<J#Q*<ic_>%h`kD^9Y5@N#Adeu6>qhfE~CnfZYI!H{?ca~n%%reQ;v&e(A#8>?gVSS0%a'
    '?a#hLXG+f_nGE(fD`NN9B<vNNg4IYp6q(a754!~uxu+P<m0)2?NdziSQzva=LYPjBjc&=Tq<>)A&<5rh<<AVFIx@9nS4Q$h$ZQ~knRIFW9?_Xu'
    'MVw$-5@pPEB9l!gMzVW|J8V<(0Xv%X<6<eA+fKFTbo5B>JUyBl#YA#0rhy&DGTe0*<}$eqsr+T`;<7mTX^Shh<|3MMUC1ylha|W=1jKD6O4+u='
    'A=X5^Rmu=ka`ph7%icrRva8Y4>~H92_D?j9+lIE~R-t{RevQm!=+E3q^Z<7b-M~FZw{z0>WQpI<#T<mq=18o!v_+;DP2(tx=H!xrl-6bvdW+9T'
    '_w!@Wg**euY=Um$oybOh2l6*R1=-90fc(iflGcsLuY6CW3qKY~;x{5Je+6-HACW>X8{I4QAY>+^>!f#Ona`2)+-9Vh%Rw5ra=0b0LOSx2u7ZCI'
    'Z{q)e|K=ybzwq7RZG2Do8s7)LA+<9y|AMdb$Kj{^Gim98FY|8r4Ihkr<f9QzX$c9X-KL-@p$OCoYrqI$F6ibvf%SYghzS_@fq$-g&&!&q|1?KU'
    'RjdC0E|v93ZG2cY49HyVgQ}~1{MA-frE>57w{?zBjQY9HdG!yfkIH>30zbL?a+}>#xf|~J+&gy{&d<|@i}n1#4fXWp=6YhdE*_Ta?77V5c#g4+'
    'J@Z(>GgJB>h$d{X$HU}!ikL*tHHPtQWptj|(kQ*ma`zDCjC&%p&^?@4?LNW$=B{Q2xZO+(cNp8jJ(!*5Ud+yRA7=C2-`G`dEjP=Z!O5w>m9)%u'
    'Z|AzX3%U1h9pBdj^ES!ad26@=uTxQQsTFOP#it+l2=M1R0WjARD3N;D``MC)KGHIbebn%sIoEKU8Q)OAL^pI{{`Pie+IYJ%l-I(1@Q}<2kI4M)'
    'NoFQ{#ww}Cfj>Q@W~b+>x|e69dXL+z_H$>cN4a-N4z4K8MRy+!=~*H@m1PEdx=O!-G_5?r8u=(1xRQOXPMx!`u4PWoy0Dz=y06)N>b7Sut{a?v'
    'zAiKytQWH*>$9>W>ZfL_>bGSV)yd%zplg#)uJKK-yJDK$a7l6icXpGnE_oXYL^a8F>zl;83$y0C&tzS4zm^PWGTtq3$AD*9k?w<8VeSc8aqhlZ'
    'jogE>hPZcRb#-6QYT}mn;XvQ4x9-VV7u?gc_PL|8p1G?VJKXmh`*~hBj_?p!lt<o=0)rYi^(<{1>Y3U&z|*>Mf+w_bACIB&Xpg)-0?;?>Rau=E'
    'UU@n1UB%?QQx${r9#y306;({iOQ`Ie_haRU+*OsIb5B%S^IlXo&5Nwc${SXt$=h4yn|HSAQ*KGshTKN>ak=yCt8<sx@8))~>+{m>$$3Rpv-74^'
    '{UU`qkXKN3F0X49)hwy1V>46Ll4hN&&NXXZwWC>i<$`9%D$|>ts0?bhw$j*abfuh@AfQE4cloBK){2)+hgQJ3hbm%oZ&zgG0+qkynk(1jLX`({'
    '|5s6y3s&-ZFDv-GLlxh0=T_{?O|6)g%T{d4eOKNg_f5H@=|AOfn@%m?)s!#q(X^y2vgxg|+c|g27Uz5|3&^pTkvY2ZoScE>7jmwZH{|?VF2~6O'
    'N7C8KvUI$%CjF0!$LZrLZl(uU>`2e37?565-a6e`PN#dy3)8w(TuED9u{iBp#nLpt%6n;ir769<VsN^<LO#9-Xki^${l=17z0eX;J<0OT-rjQ6'
    '?l51rpE3VqA7s8`_cLF#KZ`$O-w?mRJ}Z8yy><K;yMKIp`=hu{_7##v#I3Sdn0DB!OmFRBabN9;ajI%doT0i=+^A}6-0o`WZ&PZ%nVQv9nr7GB'
    'GF_~>VR~J&-UNMLZtC*At7+T!=B9h!Cz}5H-qGa!{;R3@`&QGL?^{e|-$$Do)ebiGt!-nPQQO^gtag;?UhQ;~w|1;4y>6}Pm%1&cq`KRtpX&VL'
    'HrBO?yI!|8?n~XZID1`DTxp#-o~$1oudSaMZ>nD%pIm=0KA}Fv+_8SN`RDot<|Fl&%q8{L&6MM&xv7J;taYSXavXy!-5gn#`HudU6ON^pt&TO8'
    'ua5hc0B5Ns&#AL^bLy=VoXxC5oz1PYofECgo!hM&oZqaYoe>FE=b!|Ob6bMZxjdo2^L)ZV=a+<A&Q}SNtTEBg)ig27H6<~@btkcz>sI1)*X+dg'
    'uH%WjUA2iTT(L<*U2~G!x;7<scfCqVb*YoPx-yd6xH={Gcg;zTa}7zZb2dpXbOt2fb4Dfaa1zNAogb63o#jap&aC7z$Fk)6jtj~A97xJIN4R7?'
    'Qo1{arKCD;q-Y#yYO2FOb&SKDy57+!^`WD8YKXIKYDZ_6)G^MMsk@xrQti$Wsfeprs?jwewXbV_YQAe>>S5RZ)Mu_+sXJVSsl!~KQhU3;rJ7w_'
    'n#bvzcFn0yD{!Wzb#hKmo95h**3Nl5Ez)^0&Ea^Kw%t*ZHqqfp8|v^)=NwG>>w0tgy84ajL+anBC)G!0;Pt*4Rdt;*j@C`jXkJ&4(YNkahNZ4J'
    'BfHL?@o#N<=DOP9nG<VIW`@>2&V2O!Y391`_cMEc_hiD~>oO12e8`+#b2l@x=6>e4>eHD!s+VWBs?N>ytq#h(WA|jNx4+BCwV%%5?FAV(s`4}D'
    'R;|kzSk*tHNmWI9X4N0*Le-G;ua!~hmnxs7l~t}w^H%OoOQ@QV7F?xIdtP}p)n2(YRaMm~6|bsHF;pE&8B(=5<#5%)l=oF#Q%HMFvd*qaX<_#y'
    'ud?4uZfl>EoMGRcJi#vc&9J{oer<o2Y^a`}{K(!c`H($0d4T;<(qjA5r1SRGNl5j;q}b|7NlmM(6X#SPNc^?BUE<N|^$B~ceG?W`@3Ic5mhU|R'
    's1B}Fl>{$Voe3VT8XVkBl^DE36&9QXb_o6#{4;nfcr~~uD2E|{YcT=ngqTcpT+Ax8Am#!}$G$>a#J)iL#U4eiu?tbZ*tVz~CRrI<Z!rJNo-ns#'
    'TbUEsIp!bOk>*A0Y4aU+zPW*oGyji07r%y`9p8-&i0{aLjtgUh;@>jk;~y}S;{Rf<#Ls6E%y*e(<{ivE^ET$Sc?{Fu+=&S>`!g5fKhw+Nx6^g;'
    'qv;?sLH98qq_&y|Qk%^>YJk~IPBq^kkC=Cp+sxg`#b%W3WcCuMc@=Roo*{b2uf-q6W#Y}^K44Ex|HIar4q{VGg;*ogX6$h6D6B<nUo0Zlj+VuI'
    'L!ZPXV_#zWU_)YND&IsTHK2JB-rf8Wi#4ytYU4j+U*nVTNb?$es`)*>-Fyv~_k+rNXK&caPlOA36Cg7Te#<|C&hY<2OZYp`X#Ojd&bNY5ekOdJ'
    '`vMQ)(vTrsC!{@>jAU>t5iR!usb}NSYit^NgpEX(v*pM+b}e#`9fSPFo<N4Pdl9Kb5fj@QdCr6&g-j??&Lkt@Y#StvjX)-{FtU?<4Ig1Iz;D>u'
    'a0S~1)=Bc)K<+Hmh8qC=#`#0nIX4)^-vN{OpTKT>8?Xh>gL*|bP6F594-AJ?FyG(;#s$x1KEUmn_3&h7I6RyAA9RHI43#qd;n$2DjsS*(PIf)0'
    '=bnL&*_&W{X}v2u0Ze4ufbG~8;0@LSHn4ISPI=QYfrmBGpjMj!TD9H54%&lYH|=9^f;J3Vt__BIYki<}Ee!=~b0J0>3w_eiP_^bd__y+QgaFT='
    'ubS`BY0YV9gr*}@plJ%-(a75%r3W&=vs`n>(^2VtSb)3U*J{~bdbOH0-maR}-fo%z?{E#|{Z$j?J)}XscQlVY8#Q-5F3oyRy!O0jjh6I&)b{bd'
    '(>|4!KYC|s3%yIUjT#nf!x~bxx4dsO=7#5*)P{SSRSn%W&l;L*MBu5~3>;8PGy2q<fZpmKfyU}p0Ip62o{2{q{uR-NGvW*H196RatC->4C)Rl8'
    'ix)iW#7<rx_1|8ddY@#B*Ql=YbWr#9j#Y<ycc@dmACz>ffo{%PeU|ft{*ZHmKF%4TryWJUC+i>hCf2|94XAVb&aR8n@2Ksi?^ZWj->Gh?eopOQ'
    '`m43?^?mB9^tE*d^egI1^wKj%f5_p{%jY5#-z8=-gc~HjWLJsL*hAtOwx4*EZ6gk0GsGNLE5@+@jc&^0fcyA3u7>A0sprk530e*n+A5w-5ams#'
    'H8+H_a(lRX_C9xseaXo_O%Nc_Tnho_T)4Zr3H+1UAMS6y4$0dnz-ImcN|HDTwPZtCmgZ2r1%#$s218>l5Y*aY17j^aK+3WZd|<u{%3=M1{?=CD'
    '2rCMXwHB({S|_QD)|aY!%WjpgwV%puiB~POj8KiV98oQ{6scNSSTM%&LFF`mQ5`WKRTY>ERX5EMAY#b|8(W5gKUmVh{gy7^Im<5~Xq^XoEDyo<'
    '*1y0W*0G=*4-T}B-vQo;YX;WEEd!gx-vVdGGti;<3DD*EU}#SKCs5uW3fwUVp{LE?k^h+wAeYU(k%i`TWSaRiyxhDVzG7Yhmzy`hqb!5qfff_|'
    't3?e@w|szNEIJsrw1K~xjqrZ+Ah?scD;#Vd2}hXo;au|pIMRF#_B9v4ALC!bFXCb3Y5Wkx6Q7Hq<|4#s&P0cpGtg~PyqC;rs2o2I>^Dz^Hko%q'
    'FU$)eU&}&BYv~7lGABTL%xY+-ITw=mGXP?}1cg~ULC-9spy!s>P^E=}E?K@yWzY!PV#$G4SY|=DEmNUemW|Ld%O~iolveo|wW1a97>BCTqM}uU'
    'qDp;6L~Zlw7d6FacvNSfu~9moKcd{g>8S0%si?WY_^6oxA9WqrXjJ>GG`8^RW?bsi()h+F!YHcD#=eTi08{+RhQ#gy#>Acm=EgEU`(s0WB1|bh'
    'qf85YHk+<XN>-V7Osjm}nU49eaff}>aTPxLxKK&GD|1-fFxC3F<EqPXCsZ|Yzp5N@Jye<TnW`1>fvQFEwLW?ARX*M0FDbrgLFHW6Okb4aRm!`i'
    '+zK;_&zYvg2HhX{R9yu&P<H}btLuvWqZ^6&`DS2Kd`Du3e6L~UzI*ZB`fvC+{d;`9GPX@9V|fP=L41X9q6hI48;}T5M59DK+C;RVxnefjO&Jx%'
    '72j)_?4L*v$tlxv7L!`@y>L5jJUpLEfwyyN_$gN_%{P;Il6wm+<333DhRh#16wc;yV38XLJK6cL^i2cq&mMrAvsYk}{TnW1UciT#<%$otNMLko'
    'dzMT6%m}H!GT%}X7*7ho+)g<|w@O(?Z%AH1lgR>oD=D46mNcK%CXJ;F60_*o#K!dRiPcoQ#8woY7)-rRXij}kD4<RzoTrv2sOWDAA#_OM0D3`U'
    'KK&r^IlVgRyYxC=Opi$ZgZVpoFq4&XlbM!M&YVaY!R|<T!4{_Ya_Olt-1yY3tdbsJR+@>wme!qrmG*&ao_3cjPaV#6O5M--r#9jCr!?laq!e(4'
    'DP>$nYBkp*brwG*^)CM<bugcrmcz@(N}gU41-dM;Jsp|Ul<tr;nqHUGgWj2xOpi{gr*e~gX)ei!u1&l_9Z$4Ta@YVx*E3B$3>mD>KnALP5sz37'
    '_Y*I|kT@NFAxwhL2tUDdgbr}F&<Os<r@~KoD}0{UNuv)eoX^)n1NnL=M|vW=xk~6g7Xz0{<^PPE4PWMN!8^Dr_%v4wALJsCGh8Zik{c}fWsv!v'
    'n}@vM4j^{!E#l8#LsIzr$UeRhImcf|0)?|ku5bzID{MuU35Su#f*!Sq%~4r%L@F9BUVKC}70(b|#I?j)aSX9p%p>x}Frq;8A<m1X_#N?@qVZBG'
    'iZ59i=BLEEms^f3<Mt!-xF<+Qt`70z+Mr%`votPLjQ+;j(bjAyEQ?)><+6`4oXx@i$Be*tGPCe`%t?F+a}OWG07OSdM?^CNiEs2#;xt`LERt+3'
    '9Y=1YJ1Y7&4dDGYuh?2PulPpU`r>}&^NL@T_bdi0{EOL&$|AAie9`psEk)1D78L2r#uT;u)~l$`*8xQ@zRWH9{AFL!#jn?kG~YfJb@?U~&;6EK'
    'eEwVSV)=YD;QwJ)k^95;qNg9%7X^K~Qq<*BY0=qF=ZZFeT2l1Or@lppK8`FZ{4k`b^M?hJEh&=2>w!>PbjeU#a>+}ZwWQWIq{MAoQsT6|EJ-ZE'
    'N>`TnmR>8VF8N={gA%0luM%VF)RNrNmL(lZ{Yx5`*4V;I3vK&LF54QF9JHOb9kzY3J-1D^-L}EDv$oUkU)qknSCz=;rvdcES6lNJZrk-2<+koG'
    'KiaOnl;V3;Y8(A(zb)w1aodiUhi%a>kK4ArIB0A1;<8N+j{|-WGi>IEeQmoRwzfq*%CHqYYHJ(*DB6ZUVr{b@>TL3U6lnRNz3ul0gKaer+S-;E'
    'M%p?TM%x}eNU+J<Nr1l8wz$=$iN(<6LB+!_=N2Eo99&#@*<Qq6E-m`)5?0*lQfzU%OV(mJoa957IzvB{>>c%lHqwviU+D@ui@r`br;pMEATyIb'
    'K}XRCX+3?I7U})8K%b-u`W#(Hou^+@CusQ$h!V0Ty^nrR&83e}E9ec9LRa1sqWpK~07+%Nz_AD0<#>&4b$GEWjy&Ayn2-BA|HM<A5AZZ6MD%s$'
    '5L=wXh_}vrM3M78A-HOYaguk~3$9$U($$~La~~mN-0@T=_k60q`!u!1?WR<o7`mOO3;nz2EPcpRPdg+__TH!e^ggBC-V2IW6jgj(Uc)is8a|rb'
    'g`XoY;ZE`}9!WjJyHN}vvlr2WIzu#~0?A;i4arjLNHcYrY(x1`U8#Xo3+iV|L*-K`l#L3athAnz70IHaQeI5=CnwPY*^_=tWYhPFV7iQu+#`|u'
    'sJ&zXRY2aRQb?43OmwDGh-oxHtdqvMtLR?%8@dHvOe1(V=78dVQ=_P6?NA{V0KcHd!#AlKcq0{#G^J)C@f3kV)D-jyxeF~LpP~NL1#~#|23<!*'
    'VmGOg*i)(syF{t+d@5bCUih!nIee;;J6!Qvx{}UU4Wy+Rsq_<7APs`=C<64M^CUl<%@xm_nDVq3!JUDcbIYLi+<2%X*9lt0b%3^VJ)~z!GijEB'
    '%mOY{>g9g{zi?+jj$Z@zkUY1_-dkbi+4GHi4t?ehLWj9E&?|0+q|}lrA4e){E^Y+G@>x(LUIUHc)zCdY9!e83pjARI=!!4^`XEeHe7=IpzsK$('
    '$1DD35ydlYGBv|zGBw2KIyKXWq-QGrSrKJyd6i_-(cb(XG>Ko2!u+o&Abl;BIS#GkI-o_$XfmvfRr_MSxBzSn*8`iyjm73l<L5Ge#}+EzFKFf0'
    'NNH^<_9r(N+s{ps><8=u*FpNbnx@zj&Vs$<La~n=i@oPm*d^`@dRpqA%Cw_bxO?bx?r*f1+l*Fl|D{46NB<ce!u^2GS4Of`N?3Uu9RognOoBo`'
    '<v=N)8bb-6s=;?3KY{l@R)JqW(vZCG{{V0rsfh'
)


# ---------------------------------------------------------------- Langues
class Texte(str):
    """Texte affiche dans la langue de l'OM, qui garde son original francais (.fr)."""
    fr = ""

    @staticmethod
    def de(traduit, original):
        t = Texte(traduit)
        t.fr = original
        return t

    def __mod__(self, valeurs):
        def cote(v, quel):
            if isinstance(v, BaseException):
                v = v.args[0] if len(v.args) == 1 and isinstance(v.args[0], Texte) else str(v)
            return v.fr if quel == "fr" and isinstance(v, Texte) else v

        tous = valeurs if isinstance(valeurs, tuple) else (valeurs,)
        return Texte.de(str(self) .__mod__(tuple(cote(v, "") for v in tous)),
                        self.fr % tuple(cote(v, "fr") for v in tous))

    def __add__(self, autre):
        return Texte.de(str(self) + str(autre), self.fr + fr(autre))


def fr(texte):
    """L'original francais d'un texte."""
    return texte.fr if isinstance(texte, Texte) else texte


def langue_du_pc():
    """Langue de Windows (ou du systeme), l'anglais si le programme ne la parle pas."""
    code = ""
    try:
        import ctypes
        code = locale.windows_locale.get(ctypes.windll.kernel32.GetUserDefaultUILanguage(), "")
    except (ImportError, AttributeError, OSError):
        code = os.environ.get("LC_ALL") or os.environ.get("LC_MESSAGES") or os.environ.get("LANG") or ""
    return code[:2].lower() if code[:2].lower() in LANGUES else "en"


LANGUE = "fr"


def choisir_langue(code):
    global LANGUE
    LANGUE = code if code in LANGUES else langue_du_pc()


def tr(texte):
    """Traduit un texte francais. Sans traduction : l'anglais, sinon le francais."""
    if isinstance(texte, Texte) or LANGUE == "fr" and texte in TRADUCTIONS:
        return texte if isinstance(texte, Texte) else Texte.de(texte, texte)
    colonne = TRADUCTIONS.get(texte)
    if colonne is None:
        INCONNUS.add(texte)
        return Texte.de(texte, texte)
    return Texte.de(colonne.get(LANGUE) or colonne.get("en") or texte, texte)


INCONNUS = set()        # pour les essais : textes sans traduction


# ---------------------------------------------------------------- Calculs
def ports_com():
    """Ports serie de ce PC. Sous Linux, l'USB d'abord : le reste est souvent fictif."""
    try:
        noms = [x.device for x in list_ports.comports()] if serial else []
    except OSError:
        return []
    return noms if os.name == "nt" else sorted(noms, key=lambda n: ("USB" not in n and "ACM" not in n, len(n), n))


def nom_du_port(texte):
    """'com4 ' -> 'COM4'. Sous Linux, /dev/ttyUSB0 garde ses minuscules."""
    texte = texte.strip()
    return texte if texte.startswith("/") else texte.upper()


def locator_vers_latlon(loc):
    """Centre du carre locator (4 ou 6 caracteres). ValueError si invalide."""
    loc = loc.strip().upper()
    if not re.fullmatch(r"[A-R]{2}[0-9]{2}([A-X]{2})?", loc):
        raise ValueError(loc)
    lon = (ord(loc[0]) - 65) * 20 - 180 + int(loc[2]) * 2
    lat = (ord(loc[1]) - 65) * 10 - 90 + int(loc[3])
    if len(loc) == 6:
        lon += (ord(loc[4]) - 65) / 12 + 1 / 24
        lat += (ord(loc[5]) - 65) / 24 + 1 / 48
    else:
        lon += 1
        lat += 0.5
    return lat, lon


def cap_distance(lat1, lon1, lat2, lon2):
    """Cap (degres) et distance (km) par le chemin court."""
    a, b, d = math.radians(lat1), math.radians(lat2), math.radians(lon2 - lon1)
    y = math.sin(d) * math.cos(b)
    x = math.cos(a) * math.sin(b) - math.sin(a) * math.cos(b) * math.cos(d)
    c = math.sin(a) * math.sin(b) + math.cos(a) * math.cos(b) * math.cos(d)
    return math.degrees(math.atan2(y, x)) % 360, 6371 * math.atan2(math.hypot(x, y), c)


def memoires_du_lieu(memoires, avant, apres):
    """Recalcule les memoires d'origine quand le locator change. Celles que l'OM a
    modifiees (nom ou azimut) ne sont pas touchees."""
    def azimut(nom, loc):
        return round(cap_distance(*locator_vers_latlon(loc), *LIEUX[nom])[0]) % 360

    if avant == apres:
        return memoires
    return [[nom, azimut(nom, apres)] if nom in LIEUX and ecart_angle(az, azimut(nom, avant)) <= 1
            else [nom, az] for nom, az in memoires]


def point_solaire(t=None):
    """Latitude et longitude du lieu ou le soleil est au zenith (precision : 0,02 degre)."""
    t = t or datetime.datetime.now(datetime.timezone.utc)
    n = (t - datetime.datetime(2000, 1, 1, 12, tzinfo=datetime.timezone.utc)).total_seconds() / 86400
    g = math.radians(357.528 + 0.9856003 * n)
    lam = math.radians(280.46 + 0.9856474 * n + 1.915 * math.sin(g) + 0.02 * math.sin(2 * g))
    eps = math.radians(23.439 - 4e-7 * n)
    ascension = math.degrees(math.atan2(math.cos(eps) * math.sin(lam), math.cos(lam)))
    gmst = (18.697374558 + 24.06570982441908 * n) * 15
    return (math.degrees(math.asin(math.sin(eps) * math.sin(lam))),
            (ascension - gmst + 180) % 360 - 180)


def lire_carte():
    brut, i, anneaux = zlib.decompress(base64.b85decode("".join(CARTE))), 0, []
    while i < len(brut):
        trou, n = struct.unpack_from("<BH", brut, i)
        v = struct.unpack_from("<%dh" % (2 * n), brut, i + 3)
        i += 3 + 4 * n
        anneaux.append((bool(trou), [(v[k] / 100, v[k + 1] / 100) for k in range(0, 2 * n, 2)]))
    return anneaux


def projeter_frontieres(lat0, lon0):
    """Frontieres et cotes : listes de points, rayon du disque = 1."""
    brut, i, traits = zlib.decompress(base64.b85decode("".join(FRONTIERES))), 0, []
    while i < len(brut):
        n, = struct.unpack_from("<H", brut, i)
        v = struct.unpack_from("<%dh" % (2 * n), brut, i + 2)
        i += 2 + 4 * n
        trait = []
        for k in range(0, 2 * n, 2):
            cap, km = cap_distance(lat0, lon0, v[k + 1] / 100, v[k] / 100)
            if km > 18500:              # trop deforme pres des antipodes
                trait = []
                break
            q, a = km / (6371 * math.pi), math.radians(cap)
            trait.append((q * math.sin(a), -q * math.cos(a)))
        if trait:
            traits.append(trait)
    return traits


def dans_polygone(lon, lat, pts):
    dedans = False
    for (x1, y1), (x2, y2) in zip(pts, pts[1:] + pts[:1]):
        if (y1 > lat) != (y2 > lat) and lon < (x2 - x1) * (lat - y1) / (y2 - y1) + x1:
            dedans = not dedans
    return dedans


def projeter_carte(lat0, lon0):
    """Carte azimutale equidistante : liste (couleur, points), rayon du disque = 1."""
    anti_lat, anti_lon = -lat0, (lon0 + 360) % 360 - 180
    resultat = []
    for trou, pts in lire_carte():
        dense = []
        for (x1, y1), (x2, y2) in zip(pts, pts[1:] + pts[:1]):
            if abs(x2 - x1) > 300:          # passage de 180 a -180 : meme endroit
                dense.append((x1, y1))
                continue
            # Pas de 3 degres, beaucoup plus fin pres des antipodes (forte deformation).
            loin = cap_distance(lat0, lon0, (y1 + y2) / 2, (x1 + x2) / 2)[1] > 17500
            n = max(1, int(max(abs(x2 - x1), abs(y2 - y1)) / (0.05 if loin else 3)))
            dense += [(x1 + (x2 - x1) * k / n, y1 + (y2 - y1) * k / n) for k in range(n)]
        proj = []
        for lon, lat in dense:
            cap, km = cap_distance(lat0, lon0, lat, lon)
            r, a = km / (6371 * math.pi), math.radians(cap)
            proj.append((r * math.sin(a), -r * math.cos(a)))
        # Une terre situee aux antipodes entoure tout le disque : on inverse.
        inverse = dans_polygone(anti_lon, anti_lat, pts)
        element = (MER if trou != inverse else TERRE, proj, inverse)
        if inverse:
            resultat.insert(0, element)
        else:
            resultat.append(element)
    return resultat


PROSISTEL = "D Prosistel"
ROTCTL = "Hamlib NET rotctl"             # par le reseau seulement, port 4533 d'habitude
PROTOCOLES = ("GS-232A", "GS-232B", PROSISTEL, ROTCTL)


def lire_reponse(ligne):
    """'+0123' (GS-232A), 'AZ=123' (GS-232B) ou 'A,?,123,R' (D Prosistel)
    -> (123, protocole).  (None, None) si la ligne n'est pas comprise."""
    for motif, protocole in ((r"\+0(\d{3})(?!\d)", "GS-232A"), (r"AZ=(\d{3})(?!\d)", "GS-232B"),
                             (r"A,\?,(\d{1,3}),", PROSISTEL)):
        m = re.search(motif, ligne)
        if m and int(m.group(1)) < 720:
            return int(m.group(1)), protocole
    return None, None


def lire_elevation(ligne):
    """'+0123+0045' (GS-232A) ou 'AZ=123  EL=045' (GS-232B) -> 45. None sinon."""
    m = re.search(r"\+0\d{3}\s*\+0(\d{3})(?!\d)|EL=(\d{3})(?!\d)", ligne)
    el = int(m.group(1) or m.group(2)) if m else None
    return el if el is not None and el <= 180 else None


def lire_azel(texte):
    """'290/45' ou '290 45' -> (290, 45) ; '/45' -> (None, 45) : elevation seule. None sinon."""
    m = re.fullmatch(r"(\d{1,3})?\s*[/ ]\s*(\d{1,3})", texte.strip())
    if not m or int(m.group(1) or 0) > 360 or int(m.group(2)) > 180:
        return None
    return int(m.group(1)) if m.group(1) else None, int(m.group(2))


def ecart_angle(a, b):
    """Ecart entre deux azimuts, de 0 a 180."""
    return abs((a - b + 180) % 360 - 180)


def normaliser(angle):
    """Ramene un decalage entre -179 et +180."""
    return -((180 - angle) % 360 - 180)


def lire_decalage(texte, quoi):
    """'' -> None, '90', '+90', '-45' ou '90°' -> nombre."""
    texte = texte.replace("°", "").strip()
    if not texte:
        return None
    if not re.fullmatch(r"[+-]?\d{1,3}", texte) or abs(int(texte)) > 180:
        raise ValueError(tr("%s : décalage de -180 à +180, ou vide.") % quoi)
    return int(texte)


def course_rotor(r):
    """Course mecanique (debut, fin). Butee nord : 0 a 450. Butee sud : 180 a 630."""
    debut = 180 if r["butee"] == "Sud" else 0
    return debut, debut + r["course"]


def limites_rotor(r):
    """Partie de la course autorisee, en degres du rotor (avant decalage)."""
    debut, fin = course_rotor(r)
    return (debut if r["lim_min"] is None else r["lim_min"],
            fin if r["lim_max"] is None else r["lim_max"])


def cible_rotor(r, cap, decalage, position):
    """Position du rotor qui met l'antenne sur 'cap' par le trajet le plus court,
    sans jamais sortir des limites. None si le cap est inaccessible."""
    bas, haut = limites_rotor(r)
    base = (cap - decalage) % 360
    choix = [base + t for t in (0, 360) if bas <= base + t <= haut]
    return min(choix, key=lambda c: abs(c - position)) if choix else None


ELEVATIONS = ("Non", "0 à 90°", "0 à 180°")


def choix_elevation(r):
    return ELEVATIONS[0 if not r["elevation"] else 1 if r["el_max"] <= 90 else 2]


def regler_elevation(r, choix):
    """Choix de la fenetre Reglages. Des limites plus fines (Options avancees) sont gardees."""
    if choix != choix_elevation(r):
        r["elevation"] = choix != ELEVATIONS[0]
        if r["elevation"]:
            r["el_min"], r["el_max"] = 0, 90 if choix == ELEVATIONS[1] else 180
            if r["el_parking"] is not None:
                r["el_parking"] = min(r["el_parking"], r["el_max"])


def verifier_config(c):
    """Controle tous les reglages. ValueError avec un message clair sinon."""
    def entier(v, bas, haut, quoi):
        if isinstance(v, bool) or not isinstance(v, int) or not bas <= v <= haut:
            raise ValueError(tr("%s : nombre entier attendu, de %d à %d.") % (quoi, bas, haut))
    if c["langue"] and c["langue"] not in LANGUES:
        raise ValueError("Langue inconnue.")
    try:
        locator_vers_latlon(c["locator"])
    except ValueError:
        raise ValueError(tr("Locator non valable (exemple : IN98QR).")) from None
    if not re.fullmatch(r"([A-Z0-9/]{3,12})?", c["indicatif"]):
        raise ValueError(tr("Indicatif non valable (exemple : F4GOP)."))
    for n, r in enumerate(c["rotors"], 1):
        q = tr("Rotor %d, ") % n
        if r["boitier"] != AUTO and r["boitier"] not in BOITIERS:
            raise ValueError(q + tr("boîtier inconnu."))
        if r["liaison"] not in ("reseau", "com"):
            raise ValueError(q + tr("type de liaison inconnu."))
        if bool(r["ip"]) != bool(r["port"]):
            raise ValueError(q + tr("réseau : il faut l'adresse IP et le port."))
        if r["port"] and not (r["port"].isdigit() and 0 < int(r["port"]) < 65536):
            raise ValueError(q + tr("port réseau : de 1 à 65535."))
        entier(r["vitesse"], 300, 921600, q + "vitesse")
        if r["protocole"] not in PROTOCOLES or r["butee"] not in ("Nord", "Sud") \
                or r["course"] not in (360, 450) or r["protocole"] == ROTCTL and r["liaison"] == "com":
            raise ValueError(q + tr("protocole, course ou butée inconnus."))
        entier(r["decalage1"], -180, 180, q + tr("décalage antenne 1"))
        if r["decalage2"] is not None:
            entier(r["decalage2"], -180, 180, q + tr("décalage antenne 2"))
        debut, fin = course_rotor(r)
        for cle, nom in (("lim_min", tr("limite mini")), ("lim_max", tr("limite maxi"))):
            if r[cle] is not None:
                entier(r[cle], debut, fin, q + nom)
        bas, haut = limites_rotor(r)
        if bas >= haut:
            raise ValueError(q + tr("la limite mini doit être plus petite que la limite maxi."))
        entier(r["parking"], 0, 360, q + "parking")
        if not isinstance(r["elevation"], bool):
            raise ValueError(q + tr("élévation"))
        entier(r["el_min"], 0, 180, q + tr("élévation mini"))
        entier(r["el_max"], 0, 180, q + tr("élévation maxi"))
        if r["el_min"] >= r["el_max"]:
            raise ValueError(q + tr("la limite mini doit être plus petite que la limite maxi."))
        if r["el_parking"] is not None:
            entier(r["el_parking"], r["el_min"], r["el_max"], q + tr("parking en élévation"))
        if r["elevation"] and (r["boitier"] not in (AUTO,) + BOITIERS_ELEVATION
                               or r["boitier"] == AUTO and r["protocole"] == PROSISTEL):
            raise ValueError(q + tr("pas d'élévation possible avec ce boîtier. Pour un G-5500 avec GS-232 ou ERC : "
                                    "choisis « Automatique »."))
        if r["descente"] is not None:
            entier(r["descente"], 0, 359, q + tr("Descente du mât"))
        if r["derniere"] is not None:
            entier(r["derniere"], 0, 719, q + tr("dernière position"))
        entier(r["ouverture"], 0, 180, q + "ouverture")
        if not isinstance(r["lecture"], (int, float)) or not 0.5 <= r["lecture"] <= 5:
            raise ValueError(q + tr("lecture : de 0,5 à 5 secondes."))
    a, b = c["rotors"]
    if a["liaison"] == b["liaison"] == "com" and a["com"] and a["com"] == b["com"]:
        raise ValueError(tr("Les deux rotors ne peuvent pas utiliser le même port COM."))
    entier(c["vent_seuil"], 20, 200, tr("Vent fort, rafales"))
    if c["vent_avance"] not in VENT_AVANCE or c["vent_rappel"] not in VENT_RAPPEL \
            or not isinstance(c["vent_alerte"], bool) or not isinstance(c["vent_bip"], bool) \
            or not isinstance(c["face_vent"], bool) or c["face_attente"] not in FACE_ATTENTE or c["face_mini"] not in FACE_MINI \
            or not isinstance(c["meteo"], bool):
        raise ValueError(tr("Vent fort : réglage inconnu."))
    lieu, nombres = c["meteo_lieu"], (int, float)
    if lieu is not None and not (isinstance(lieu, list) and len(lieu) == 3 and isinstance(lieu[0], str)
                                 and all(isinstance(v, nombres) for v in lieu[1:])
                                 and abs(lieu[1]) <= 90 and abs(lieu[2]) <= 180):
        raise ValueError(tr("Météo : position non valable."))
    entier(c["meteo_fond"], 0, 100, tr("Opacité du fond (%)"))
    if c["meteo_place"] not in METEO_PLACES or not re.fullmatch(r"(#[0-9a-fA-F]{6})?", c["meteo_couleur"]) \
            or not isinstance(c["meteo_voir"], list) or not isinstance(c["meteo_coins"], dict) \
            or any(k not in METEO_VOIR for k in c["meteo_voir"]) \
            or not all(isinstance(v, list) and len(v) == 2 and all(isinstance(q, nombres) and 0 <= q <= 1 for q in v)
                       for v in c["meteo_coins"].values()):
        raise ValueError(tr("Météo : réglage inconnu."))
    if len(c["memoires"]) != 12:
        raise ValueError(tr("Il faut 12 mémoires."))
    for n, (nom, az) in enumerate(c["memoires"], 1):
        if bool(nom) != (az is not None):
            raise ValueError(tr("Mémoire %d : il faut le nom et l'azimut.") % n)
        if az is not None:
            entier(az, 0, 360, tr("Mémoire %d") % n)
    if c["aiguille"] not in AIGUILLES or c["couleur"] not in COULEURS \
            or c["couleur2"] not in COULEURS:
        raise ValueError(tr("Aiguille ou couleur inconnue."))
    if c["fond"] not in ("Carte", "Photo", "Logo") or c["actif"] not in (0, 1) \
            or any(r["antenne"] not in (1, 2) for r in c["rotors"]):
        raise ValueError(tr("Fond, rotor ou antenne inconnus."))
    if c["style"] not in THEMES or c["boutons"] not in BOUTONS or c["marque"] not in MARQUES:
        raise ValueError(tr("Style d'écran ou de boutons inconnu."))
    if c["forme_boutons"] not in FORMES or c["taille_boutons"] not in TAILLES:
        raise ValueError(tr("Style d'écran ou de boutons inconnu."))
    if not all(re.fullmatch(r"#[0-9a-f]{6}", v) for v in
               list(c["couleurs_boutons"].values()) + [c["couleur_degres"] or "#000000"]):
        raise ValueError(tr("Couleur non valable."))
    if not isinstance(c["police_degres"], str) or not c["police_degres"]:
        raise ValueError(tr("Police non valable."))
    entier(c["taille_logo"], 30, 300, tr("Taille du logo"))
    if set(c["annuaires"]) != {"HamQTH", "QRZ.com"} or not all(
            isinstance(v, list) and len(v) == 2 and all(isinstance(t, str) for t in v)
            for v in c["annuaires"].values()):
        raise ValueError("Annuaires.")
    if not isinstance(c["satellites"], list) or not all(
            isinstance(v, list) and len(v) == 3 and type(v[0]) is int and 0 < v[0] < 10 ** 9
            and isinstance(v[1], str) and v[1] and isinstance(v[2], bool) for v in c["satellites"]) \
            or type(c["sat_choisi"]) is not int or not isinstance(c["vue_satellites"], bool) \
            or not isinstance(c["lune"], bool) \
            or c["sat_mini"] not in SAT_MINI or c["sat_avance"] not in SAT_AVANCE or c["sat_fin"] not in SAT_FIN:
        raise ValueError("Satellites.")
    q = c["radio"]
    if not isinstance(q, dict) or set(q) != {"modele", "com", "vitesse", "SSB", "FM"} or q["modele"] not in radio.MODELES or not isinstance(q["com"], str) \
            or q["vitesse"] not in (0,) + radio.VITESSES or any(q[k] not in v for k, v in PAS_RADIO.items()) \
            or not isinstance(c["frequences"], dict) or not isinstance(c["calages"], dict) \
            or not all(k.isdigit() and type(v) is int and abs(v) <= CALAGE_MAXI for k, v in c["calages"].items()):
        raise ValueError("Radio.")
    for k, f in c["frequences"].items():
        int(k)
        radio.verifier(f)
    if not isinstance(c["alarme"], bool):
        raise ValueError(tr("Alarme sonore"))
    if not isinstance(c["telephone"], bool) or not isinstance(c["tel_code"], str) \
            or not re.fullmatch(r"([0-9]{6})?", c["tel_code"]) or c["telephone"] and not c["tel_code"]:
        raise ValueError(tr("Téléphone"))
    if c["unite"] not in ("km", "miles"):
        raise ValueError(tr("Unité inconnue."))


# ------------------------------------------------- Rotor fictif (simulation)
class RotorSimule:
    VITESSE = 12.0      # degres par seconde (plus rapide qu'un vrai rotor)
    VITESSE_EL = 6.0

    def __init__(self, depart, reglages):
        self.bas, self.haut = limites_rotor(reglages)
        self.az = min(self.haut, max(self.bas, float(depart)))
        self.cible, self.sens = None, 0
        self.el, self.cible_el = float(reglages["el_min"]) if reglages["elevation"] else None, None
        self.t = time.monotonic()

    @property
    def tourne(self):
        return self.cible is not None or self.cible_el is not None

    def etat(self):
        t = time.monotonic()
        pas, pas_el, self.t = self.VITESSE * (t - self.t), self.VITESSE_EL * (t - self.t), t
        if self.cible_el is not None:
            ecart = self.cible_el - self.el
            if abs(ecart) <= pas_el:
                self.el, self.cible_el = float(self.cible_el), None
            else:
                self.el += math.copysign(pas_el, ecart)
        if self.cible is not None:
            ecart = self.cible - self.az
            if abs(ecart) <= pas:
                self.az, self.cible = float(self.cible), None
            else:
                self.az += math.copysign(pas, ecart)
        elif self.sens:
            self.az = min(self.haut, max(self.bas, self.az + self.sens * pas))
            if self.az == (self.haut if self.sens > 0 else self.bas):
                return self.az, tr("Limite atteinte"), ORANGE
        bouge = self.tourne or self.sens != 0
        return self.az, (tr("En rotation") if bouge else tr("Arrêté")), VERT if bouge else DISCRET

    def aller(self, position, elevation=None):
        self.etat()
        if position is not None:
            self.sens, self.cible = 0, position
        if elevation is not None:
            self.cible_el = elevation

    def stop(self):
        self.etat()
        self.cible, self.cible_el, self.sens = None, None, 0
        return ""

    def fermer(self):
        pass


# ---------------------------------------------------- Reseau ou port COM
class LienReseau:
    def __init__(self, r):
        self.nom = "%s:%s" % (r["ip"], r["port"])
        self.s = socket.create_connection((r["ip"], int(r["port"])), timeout=3)
        self.s.settimeout(0.1)
        self.s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)

    def envoyer(self, octets):
        self.s.sendall(octets)

    def recevoir(self):
        """Octets recus, ou b'' si rien pendant 0,1 s."""
        try:
            recu = self.s.recv(256)
        except socket.timeout:
            return b""
        if not recu:
            raise OSError(tr("le boîtier a fermé la connexion"))
        return recu

    def fermer(self):
        self.s.close()


class LienCom:
    def __init__(self, r):
        if serial is None:
            raise OSError(tr("module pyserial absent, taper :  py -m pip install pyserial"))
        self.nom = tr("%s à %d bauds") % (r["com"], r["vitesse"])
        self.s = serial.Serial(r["com"], r["vitesse"], timeout=0.1, write_timeout=1)

    def envoyer(self, octets):
        self.s.write(octets)

    def recevoir(self):
        return self.s.read(self.s.in_waiting or 1)

    def fermer(self):
        self.s.close()


def chercher_rotctld():
    """Le programme rotctld de Hamlib, livre dans le dossier 'hamlib'."""
    chemin = os.path.join(DOSSIER, "hamlib", "rotctld.exe")
    if os.path.exists(chemin):
        return chemin
    return shutil.which("rotctld")


class LienHamlib:
    """Lance rotctld pour un boitier et lui parle. Une question, une reponse."""

    def __init__(self, r):
        programme = chercher_rotctld()
        if not programme:
            raise OSError(tr("il manque le dossier 'hamlib' à côté du programme") if os.name == "nt" else
                          tr("il faut installer Hamlib : sudo apt install libhamlib-utils"))
        modele, _, self.lecture = BOITIERS[r["boitier"]]
        com = r["liaison"] == "com"
        cible = r["com"] if com else "%s:%s" % (r["ip"], r["port"])
        self.nom = tr("%s sur %s par Hamlib") % (r["boitier"], cible)
        with socket.socket() as s:              # un port libre sur ce PC
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        self.processus = subprocess.Popen(
            [programme, "-m", str(modele), "-r", cible] + (["-s", str(r["vitesse"])] if com else [])
            + ["-T", "127.0.0.1", "-t", str(port)], stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        self.s, fin = None, time.monotonic() + 8
        while self.s is None:
            if self.processus.poll() is not None or time.monotonic() > fin:
                self.fermer()
                raise OSError(tr("%s ne s'ouvre pas : port déjà pris, absent, ou boîtier éteint") % cible)
            try:
                self.s = socket.create_connection(("127.0.0.1", port), timeout=1)
            except OSError:
                time.sleep(0.1)
        self.s.settimeout(12)
        self.tampon, self.azimut, self.elevation = b"", "0", "0"

    def ligne(self):
        while b"\n" not in self.tampon:
            recu = self.s.recv(256)
            if not recu:
                raise OSError(tr("Hamlib s'est arrêté"))
            self.tampon += recu
        ligne, self.tampon = self.tampon.split(b"\n", 1)
        return ligne.decode("ascii", "replace").strip()

    def ordre(self, texte):
        """'S' ou 'P azimut 0'. Leve ValueError si Hamlib refuse."""
        self.s.sendall((texte + "\n").encode())
        reponse = self.ligne()
        if reponse != "RPRT 0":
            raise ValueError(reponse)

    def position(self):
        """Azimut, ou None si le boitier ne repond pas."""
        self.s.sendall(b"p\n")
        reponse = self.ligne()
        if reponse.startswith("RPRT"):
            return None
        elevation = self.ligne()                # renvoyee telle quelle avec chaque ordre d'azimut
        if re.fullmatch(r"-?\d+(\.\d+)?", elevation):
            self.elevation = elevation
        self.azimut = reponse                   # de meme avec un ordre d'elevation seule
        az = round(float(reponse.replace(",", ".")))
        return az % 360 if az < 0 else az % 720

    def fermer(self):
        if getattr(self, "s", None):
            self.s.close()
        if self.processus.poll() is None:
            self.processus.kill()
        self.processus.wait()


class LienRotctl(LienHamlib):
    """Boitier (ou autre PC) qui parle deja le protocole reseau de Hamlib : rien a lancer ici."""
    lecture = True

    def __init__(self, r, attente=3):
        self.nom = "%s:%s" % (r["ip"], r["port"])
        self.s = socket.create_connection((r["ip"], int(r["port"])), timeout=3)
        self.s.settimeout(attente)
        self.tampon, self.azimut, self.elevation = b"", "0", "0"

    def fermer(self):
        self.s.close()


def essayer_rotctl(r):
    """Azimut si le boitier parle rotctl, sinon None. Ne demande que la position."""
    try:
        lien = LienRotctl(r, 1.5)
    except OSError:
        return None                             # l'erreur sera expliquee par detecter()
    try:
        return lien.position()
    except (OSError, ValueError):
        return None
    finally:
        lien.fermer()


def expliquer(erreur, r):
    """Message clair pour une liaison qui ne s'ouvre pas."""
    texte = str(erreur)
    if r["liaison"] == "com":
        if os.name != "nt" and "Permission denied" in texte:
            return tr("%s refusé : tape  sudo usermod -aG dialout $USER  puis redémarre.") % r["com"]
        if "PermissionError" in texte or "Access" in texte:
            return tr("%s est occupé : ferme PstRotator, puis réessaie.") % r["com"]
        if "FileNotFoundError" in texte or "No such file" in texte:
            return tr("%s n'existe pas : vérifie le câble USB et le numéro.") % r["com"]
        return texte
    return tr("Rien à l'adresse %s, port %s : vérifie les deux.") % (r["ip"], r["port"])


def detecter(r):
    """Cherche le protocole en demandant seulement la position.
    -> (protocole, vitesse, azimut). OSError avec un message clair sinon."""
    protocole, vitesse, az = chercher_boitier(r)
    if r["elevation"] and r["boitier"] == AUTO:
        if protocole == PROSISTEL:
            raise OSError(tr("Boîtier Prosistel trouvé : AxeRotor ne sait piloter que son azimut. "
                             "Mets Élévation sur « Non »."))
        if protocole != ROTCTL:
            essayer_elevation(dict(r, vitesse=vitesse))
    return protocole, vitesse, az


def essayer_elevation(r):
    """OSError si le boitier GS-232 ne donne que l'azimut."""
    lien = None
    for tentative in range(4):              # le port vient d'etre ferme
        try:
            lien = LienCom(r) if r["liaison"] == "com" else LienReseau(r)
            break
        except OSError as e:
            if tentative == 3:
                raise OSError(expliquer(e, r)) from None
            time.sleep(0.5)
    try:
        for _ in range(8):                  # certaines interfaces redemarrent a l'ouverture du port
            lien.envoyer(b"C2\r")
            recu, fin = "", time.monotonic() + 0.8
            while time.monotonic() < fin:
                recu += lien.recevoir().decode("ascii", "replace")
                if lire_elevation(recu) is not None:
                    return
    except OSError as e:
        raise OSError(tr("La liaison s'est coupée : %s") % e) from None
    finally:
        lien.fermer()
    raise OSError(tr("Le boîtier répond, mais ne donne que l'azimut. Vérifie qu'il est réglé en azimut + élévation, "
                     "ou mets Élévation sur « Non »."))


def chercher_boitier(r):
    if r["boitier"] != AUTO:
        lien = LienHamlib(r)
        try:
            az = None
            for _ in range(3 if lien.lecture else 0):
                az = lien.position()
                if az is not None:
                    break
            else:
                if lien.lecture:
                    raise OSError(tr("%s s'ouvre, mais le boîtier ne répond pas. Est-il allumé, et "
                                  "est-ce le bon modèle ?") % (r["com"] if r["liaison"] == "com"
                                                              else tr("La liaison")))
            return r["protocole"], r["vitesse"], az
        finally:
            lien.fermer()
    if r["liaison"] == "reseau" and r["port"] == "4533":
        az = essayer_rotctl(r)
        if az is not None:
            return ROTCTL, r["vitesse"], az
    vitesses = [r["vitesse"]]
    if r["liaison"] == "com":
        vitesses += [v for v in (9600, 4800, 1200) if v != r["vitesse"]]
    for n, vitesse in enumerate(vitesses):
        essai = dict(r, vitesse=vitesse)
        for tentative in range(4):          # le port peut mettre un instant a se liberer
            try:
                lien = LienCom(essai) if r["liaison"] == "com" else LienReseau(essai)
                break
            except OSError as e:
                if tentative == 3 or serial is None and r["liaison"] == "com":
                    raise OSError(expliquer(e, r)) from None
                time.sleep(0.5)
        try:
            tampon = ""
            for question in (b"\x02A?\r", b"C\r", b"\x02AS\r") * (3 if n == 0 else 2):
                lien.envoyer(question)
                fin = time.monotonic() + 0.7
                while time.monotonic() < fin:
                    tampon = (tampon + lien.recevoir().decode("ascii", "replace"))[-512:]
                    # La derniere ligne peut etre incomplete tant qu'il n'y a pas de silence.
                    for ligne in re.split(r"[\r\n]+", tampon)[:-1]:
                        az, protocole = lire_reponse(ligne)
                        if az is not None:
                            return protocole, vitesse, az
                az, protocole = lire_reponse(tampon)
                if az is not None:
                    return protocole, vitesse, az
        except OSError as e:
            raise OSError(tr("La liaison s'est coupée : %s") % e) from None
        finally:
            lien.fermer()
    if r["liaison"] == "reseau" and r["port"] != "4533":
        az = essayer_rotctl(r)
        if az is not None:
            return ROTCTL, r["vitesse"], az
    raise OSError(tr("%s s'ouvre, mais le boîtier ne répond pas. Est-il allumé ?")
                  % (r["com"] if r["liaison"] == "com" else tr("La liaison")))


def est_configure(r):
    return bool(r["com"]) if r["liaison"] == "com" else bool(r["ip"] and r["port"])


# --------------------------------------- Liaison reelle : lecture et STOP
class LiaisonReelle(threading.Thread):
    BLOCAGE = 8         # secondes sans mouvement avant l'arret automatique

    def __init__(self, reglages, journal):
        super().__init__(daemon=True)
        self.reglages, self.nom, self.journal = reglages, reglages["nom"], journal
        self.periode, self.protocole_note = reglages["lecture"], False
        self.prosistel = reglages["protocole"] == PROSISTEL
        self.aveugle = False                # vrai si le boitier ne donne pas sa position
        self.lien = None
        self.elevation = reglages["elevation"]
        self.question = b"\x02A?\r" if self.prosistel else b"C2\r" if self.elevation else b"C\r"
        self.az, self.message, self.couleur = None, tr("Connexion..."), ORANGE
        self.connecte = False
        self.derniere = reglages["derniere"]
        self.ordre = self.cible = None      # (azimut, elevation) a envoyer ; azimut du rotor vise
        self.repere = (0, None)             # dernier mouvement vu : (heure, position)
        self.el = self.cible_el = None      # de meme en elevation
        self.repere_el, self.vue_el = (0, None), 0
        self.t_stop = self.pos_stop = None  # surveillance apres un STOP
        self.alarme = ""
        self.fin, self.demande_stop = threading.Event(), threading.Event()
        self.start()

    @property
    def tourne(self):
        return self.cible is not None or self.cible_el is not None

    def message_rotation(self):
        if self.cible_el is None:
            return tr("En rotation vers %d°") % self.cible
        if self.cible is None:
            return tr("Élévation vers %d°") % self.cible_el
        return tr("Vers azimut %d°, élévation %d°") % (self.cible, self.cible_el)

    def note(self, texte):
        self.journal.put(Texte.de("%s  %-10s %s", "%s  %-10s %s") % (time.strftime("%H:%M:%S"), self.nom, texte))

    def etat(self):
        if self.alarme:
            return self.az, self.alarme, ROUGE
        return self.az, self.message, self.couleur

    def stop(self):
        """Texte vide si le STOP part (dans le dixieme de seconde), sinon la raison."""
        if not self.connecte:
            self.note(tr("STOP demandé mais PAS de liaison : rien n'a été envoyé"))
            return tr("pas de liaison")
        self.envoyer_stop()
        return ""

    def envoyer_stop(self):
        self.ordre = self.cible = self.cible_el = None
        self.alarme = ""
        self.demande_stop.set()

    def aller(self, azimut, elevation=None):
        """Azimut du rotor, de 0 a 359. None : ne changer que l'elevation."""
        actuel = self.az                    # l'autre fil peut l'effacer pendant ce temps
        if not self.connecte or actuel is None and not (self.prosistel or self.aveugle):
            return
        if elevation is not None and self.el is None or azimut is None and elevation is None:
            return
        self.alarme, attente = "", self.ordre
        # Un axe deja en route garde sa surveillance : des ordres repetes (poursuite d'un
        # satellite) ne doivent pas cacher une antenne bloquee.
        if azimut is not None:
            if self.cible is None:
                self.repere = (time.monotonic(), None)
            self.cible = int(azimut) % 360
        if elevation is not None:
            if self.cible_el is None:
                self.repere_el = (time.monotonic(), None)
            self.cible_el = int(elevation)
        elif attente:                       # ordre d'elevation pas encore parti : ne pas le perdre
            elevation = attente[1]
        cible = self.cible
        if elevation is None:
            self.ordre = (int(azimut) % 360, None)
        else:                               # W donne toujours les deux axes
            self.ordre = (actuel if cible is None else cible, int(elevation))

    def avancer(self, t, repere, position, cible, ecart):
        """-> (repere, "bouge", "arrive" ou "bloque") pour un axe en rotation."""
        reste = ecart(position, cible)
        if repere[1] is None or ecart(position, repere[1]) >= 1:
            return (t, position), "bouge"
        if reste <= 3 and t - repere[0] > (1.5 if reste < 1 else 3.5):      # ne bouge plus
            return repere, "arrive"
        return repere, "bloque" if t - repere[0] > self.BLOCAGE else "bouge"

    def arret_automatique(self, texte):
        self.note(texte + tr(" : STOP automatique"))
        self.envoyer_stop()
        self.alarme = texte

    def surveiller(self, t):
        """Antenne bloquee pendant une rotation, ou qui tourne encore apres un STOP."""
        if self.az is None:                 # rotation lancee sans position connue
            if self.cible is not None and self.ordre is None and t - self.repere[0] > self.BLOCAGE:
                texte = tr("PAS DE RÉPONSE : le boîtier est-il allumé ?")
                self.note(texte + tr(" STOP automatique"))
                self.envoyer_stop()
                self.alarme = texte
            return
        if self.cible is not None and self.ordre is None:
            self.repere, suite = self.avancer(t, self.repere, self.az, self.cible, ecart_angle)
            if suite == "arrive":
                self.note(tr("arrivé à %d° (demandé %d°)") % (self.az, self.cible))
                self.cible = None
            elif suite == "bloque":
                self.arret_automatique(tr("NE BOUGE PLUS à %d° (demandé %d°)") % (self.az, self.cible))
        if self.elevation and self.el is not None and t - self.vue_el > max(4, 3 * self.periode):
            self.el = None
            self.note(tr("le boîtier ne donne plus l'élévation"))
        if self.cible_el is not None and self.ordre is None:
            if self.el is None:
                self.arret_automatique(tr("ÉLÉVATION PERDUE EN ROTATION"))
            else:
                self.repere_el, suite = self.avancer(t, self.repere_el, self.el, self.cible_el,
                                                     lambda a, b: abs(a - b))
                if suite == "arrive":
                    self.note(tr("élévation arrivée à %d° (demandé %d°)") % (self.el, self.cible_el))
                    self.cible_el = None
                elif suite == "bloque":
                    self.arret_automatique(tr("ÉLÉVATION BLOQUÉE à %d° (demandé %d°)") % (self.el, self.cible_el))
        if self.t_stop is not None and t - self.t_stop > 3:
            if self.pos_stop is None:
                self.pos_stop = self.az, self.el
            elif ecart_angle(self.az, self.pos_stop[0]) > 3 or (
                    None not in (self.el, self.pos_stop[1]) and abs(self.el - self.pos_stop[1]) > 3):
                self.alarme = tr("TOURNE ENCORE APRÈS LE STOP : coupe au boîtier !")
                self.note(self.alarme)
                self.t_stop = None
            elif t - self.t_stop > 10:
                self.t_stop = None

    def fermer(self):
        self.fin.set()
        self.join(0.6)      # laisse partir le STOP et liberer le port COM
        if self.is_alive() and hasattr(self.lien, "processus"):
            self.lien.processus.kill()          # ne jamais laisser rotctld derriere nous

    def run(self):
        while not self.fin.is_set():
            try:
                r = self.reglages
                lien = self.lien = self.ouvrir(r)
                try:
                    self.note(tr("connecté à %s") % lien.nom)
                    self.dialoguer(lien)
                finally:
                    lien.fermer()
            except (OSError, ValueError) as e:
                if not self.fin.is_set():
                    self.note(tr("liaison perdue ou impossible : %s") % e)
            if (self.tourne or self.demande_stop.is_set()) and not self.fin.is_set():
                self.alarme = tr("LIAISON PERDUE EN ROTATION : surveille l'antenne !")
                self.note(self.alarme)
            self.ordre = self.cible = self.cible_el = self.t_stop = None
            self.connecte, self.az, self.el = False, None, None
            self.demande_stop.clear()
            self.message, self.couleur = tr("PAS DE LIAISON"), ROUGE
            self.fin.wait(3)

    def ouvrir(self, r):
        return LienCom(r) if r["liaison"] == "com" else LienReseau(r)

    def dialoguer(self, lien):
        silence = max(3, 3 * self.periode)
        self.connecte = True
        self.message, self.couleur = tr("Connecté, attente de la position"), ORANGE
        tampon, dernier_envoi, dernier_octet = "", 0.0, 0.0
        derniere_position, muet, reveil = time.monotonic(), False, False
        self.az = self.derniere if self.prosistel else None
        while not self.fin.is_set():
            if self.demande_stop.is_set():
                lien.envoyer(b"\x02AG999\r" if self.prosistel else b"S\r")
                self.demande_stop.clear()
                self.note(tr("envoyé : %s (STOP)") % ("AG999" if self.prosistel else "S"))
                self.t_stop, self.pos_stop = time.monotonic(), None
            ordre = self.ordre
            if ordre is not None:
                if ordre[1] is None:
                    commande = "%s%03d" % ("AG" if self.prosistel else "M", ordre[0])
                    self.note(tr("envoyé : %s (aller à %d°)") % (commande, ordre[0]))
                else:
                    commande = "W%03d %03d" % ordre
                    self.note(tr("envoyé : %s (azimut %d°, élévation %d°)") % ((commande,) + ordre))
                lien.envoyer((("\x02" if self.prosistel else "") + commande + "\r").encode())
                self.t_stop = None
                if self.ordre == ordre:
                    self.ordre = None
            t = time.monotonic()
            if t - dernier_envoi >= self.periode:
                lien.envoyer(self.question)
                dernier_envoi = t
            recu = lien.recevoir()
            if recu:
                tampon = (tampon + recu.decode("ascii", "replace"))[-512:]
                dernier_octet = time.monotonic()
            t = time.monotonic()
            # Certains boitiers n'envoient pas de fin de ligne : on la suppose
            # apres 0,3 s de silence.
            if tampon and t - dernier_octet > 0.3:
                tampon += "\r"
            *lignes, tampon = re.split(r"[\r\n]+", tampon)
            for ligne in filter(None, lignes):
                az, vu = lire_reponse(ligne)
                if az is None and self.prosistel and re.search(r"A,[GS]", ligne):
                    self.note(tr("accusé de réception : %r") % ligne)
                    continue
                if az is None:
                    self.note(tr("réponse non comprise : %r") % ligne)
                    continue
                if vu != self.reglages["protocole"] and not self.protocole_note:
                    self.protocole_note = True
                    self.note(tr("le boîtier répond en %s, à corriger dans Réglages") % vu)
                el = lire_elevation(ligne) if self.elevation else None
                if az != self.az or el is not None and el != self.el:
                    self.note(tr("position : %d°   (reçu %r)") % (az, ligne))
                if el is not None:
                    self.el, self.vue_el = el, t
                if muet:
                    self.note(tr("le boîtier répond de nouveau"))
                self.az, derniere_position, muet = az, t, False
                self.derniere = az
                if self.tourne:
                    self.message, self.couleur = self.message_rotation(), VERT
                elif self.elevation and self.el is None:
                    self.message, self.couleur = tr("Azimut reçu, mais pas d'élévation"), ORANGE
                else:
                    self.message, self.couleur = tr("Liaison OK"), VERT
            self.surveiller(t)
            if t - derniere_position > silence and self.prosistel:
                # Le boitier Visual Rotor se tait apres une rotation : on garde la
                # derniere position, et on lui demande une fois de repondre a nouveau.
                if not muet:
                    muet = True
                    self.note(tr("le boîtier se tait, dernière position : %s")
                              % ("inconnue" if self.az is None else "%d°" % self.az))
                    reveil = True
                if reveil and self.cible is None:
                    reveil = False
                    lien.envoyer(b"\x02AS\r")
                    self.note(tr("envoyé : AS (réveil)"))
                if self.cible is not None:
                    self.message, self.couleur = tr("En rotation vers %d°") % self.cible, VERT
                elif self.az is None:
                    self.message, self.couleur = tr("Prêt. L'azimut s'affichera dès que l'antenne tournera"), ORANGE
                else:
                    self.message, self.couleur = tr("Arrêtée (dernière position reçue)"), DISCRET
            elif t - derniere_position > silence:
                if self.couleur != ROUGE:
                    self.note(tr("connecté, mais aucune position reçue depuis %g s") % silence)
                self.az = self.el = None
                self.message, self.couleur = tr("CONNECTÉ MAIS PAS DE POSITION"), ROUGE
                if self.tourne:
                    self.envoyer_stop()
                    self.alarme = tr("POSITION PERDUE EN ROTATION : STOP envoyé")
                    self.note(self.alarme)
        if self.tourne:                         # fermeture pendant une rotation
            lien.envoyer(b"\x02AG999\r" if self.prosistel else b"S\r")


class LiaisonHamlib(LiaisonReelle):
    """Memes services et memes securites, mais par Hamlib."""

    def __init__(self, reglages, journal):
        self.reseau = reglages["boitier"] == AUTO
        self.sans_lecture = not self.reseau and not BOITIERS[reglages["boitier"]][2]
        super().__init__(dict(reglages, protocole="Hamlib"), journal)

    def ouvrir(self, r):
        return LienRotctl(r) if self.reseau else LienHamlib(r)

    def dialoguer(self, lien):
        self.aveugle = self.sans_lecture
        self.connecte = True
        self.message, self.couleur = tr("Connecté, attente de la position"), ORANGE
        if self.aveugle:
            self.message, self.couleur = tr("Prêt. Ce boîtier ne donne pas sa position"), ORANGE
        prochaine, vue = 0.0, time.monotonic()
        while not self.fin.is_set():
            if self.demande_stop.is_set():
                try:
                    lien.ordre("S")
                    self.demande_stop.clear()
                    self.note(tr("envoyé : STOP"))
                except ValueError as e:
                    self.demande_stop.clear()
                    self.alarme = tr("STOP REFUSÉ : coupe au boîtier !")
                    self.note("%s (%s)" % (self.alarme, e))
                self.t_stop, self.pos_stop = time.monotonic(), None
                if self.aveugle:
                    self.az, self.message = None, tr("STOP envoyé, position inconnue")
                    self.t_stop = None
            ordre = self.ordre
            if ordre is not None:
                self.t_stop = None
                # L'axe qui ne change pas garde sa cible, ou sa position exacte.
                cible, cible_el = self.cible, self.cible_el
                az = lien.azimut if cible is None else "%d" % cible
                el = lien.elevation if cible_el is None else "%d" % cible_el
                try:
                    lien.ordre("P %s %s" % (az, el))
                    self.note(tr("envoyé : aller à %d°") % ordre[0] if ordre[1] is None else
                              tr("envoyé : %s (azimut %d°, élévation %d°)") % (("P",) + ordre))
                except ValueError as e:
                    self.note(tr("ordre refusé par Hamlib : %s") % e)
                    self.cible = self.cible_el = None
                    self.alarme = tr("Ordre refusé par le boîtier")
                if self.ordre == ordre:
                    self.ordre = None
                if self.aveugle and not self.alarme:
                    self.az, self.cible = ordre[0], None
                    self.message = tr("Envoyée à %d° (position non lue)") % ordre[0]
            t = time.monotonic()
            if not self.aveugle and t >= prochaine:
                az = lien.position()
                t = time.monotonic()
                prochaine = t + self.periode
                if az is not None:
                    if az != self.az:
                        self.note(tr("position : %d°") % az)
                    self.az, vue = az, t
                    if self.elevation:
                        self.el, self.vue_el = round(float(lien.elevation)), t
                elif t - vue > max(4, 3 * self.periode):
                    if self.couleur != ROUGE:
                        self.note(tr("connecté, mais le boîtier ne donne plus sa position"))
                    self.az, self.message, self.couleur = None, tr("CONNECTÉ MAIS PAS DE POSITION"), ROUGE
                    self.el = None
                    if self.tourne:
                        self.envoyer_stop()
                        self.alarme = tr("POSITION PERDUE EN ROTATION : STOP envoyé")
                        self.note(self.alarme)
                        continue
                self.surveiller(t)
                if self.az is not None:
                    self.message, self.couleur = ((self.message_rotation(), VERT)
                                                  if self.tourne else (tr("Liaison OK"), VERT))
            self.fin.wait(0.05)
        if self.tourne or self.demande_stop.is_set():
            lien.ordre("S")                     # fermeture pendant une rotation


# ------------------------------------------ Ordres des autres logiciels (UDP)
def lire_ordre_udp(texte):
    """Message PstRotator ou N1MM+ -> dictionnaire. Vide si rien pour le rotor."""
    ordre = {}
    if not re.search(r"<(PST|N1MMRotor)\b", texte, re.I):
        return ordre
    if re.search(r"AZ\?", texte, re.I):
        ordre["position?"] = True
    if re.search(r"EL\?", texte, re.I):
        ordre["elevation?"] = True
    if re.search(r"TGA\?", texte, re.I):
        ordre["cible?"] = True
    if re.search(r"<STOP>\s*(1|<)", texte, re.I):
        ordre["stop"] = True
    if re.search(r"<PARK>\s*1", texte, re.I):
        ordre["park"] = True
    m = re.search(r"<(?:AZIMUTH|goazi)>\s*(\d{1,3}(?:[.,]\d+)?)\s*<", texte, re.I)
    if m and float(m.group(1).replace(",", ".")) <= 360:
        ordre["azimut"] = float(m.group(1).replace(",", "."))
    m = re.search(r"<ELEVATION>\s*(-?\d{1,3}(?:[.,]\d+)?)\s*<", texte, re.I)
    if m and float(m.group(1).replace(",", ".")) <= 180:
        ordre["elevation"] = float(m.group(1).replace(",", "."))
    m = re.search(r"<QRA>\s*([A-R]{2}\d{2}(?:[A-X]{2})?)", texte, re.I)
    if m:
        ordre["locator"] = m.group(1)
    return ordre


class EcouteUDP(threading.Thread):
    """Un port UDP d'un rotor. Repond aux demandes de position, transmet les ordres."""

    def __init__(self, appli, numero, port, adresse):
        super().__init__(daemon=True)
        self.appli, self.numero, self.port = appli, numero, port
        self.fin, self.vus = threading.Event(), set()
        self.s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):  # Windows : jamais a deux sur un port
                self.s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            self.s.bind((adresse, port))
        except OSError:
            self.s.close()
            raise
        self.s.settimeout(0.3)
        self.start()

    def note(self, texte):
        self.appli.journal.put(Texte.de("%s  %-10s %s", "%s  %-10s %s")
                               % (time.strftime("%H:%M:%S"), "UDP %d" % self.port, texte))

    def note_une_fois(self, cle, texte):
        if cle not in self.vus and len(self.vus) < 30:
            self.vus.add(cle)
            self.note(texte)

    def repondre(self, texte, ip):
        try:
            self.s.sendto(texte.encode(), (ip, self.port + 1))
        except OSError:
            pass

    def run(self):
        while not self.fin.is_set():
            try:
                octets, (ip, _) = self.s.recvfrom(4096)
            except OSError:             # delai ecoule, ou destinataire absent (Windows)
                continue
            texte = octets.decode("utf-8", "replace")
            ordre = lire_ordre_udp(texte)
            az, cible, el = self.appli.etat_udp[self.numero]
            if ordre.pop("position?", False):
                self.note_une_fois("position", tr("un logiciel lit la position (%s)") % ip)
                if az is not None:
                    self.repondre("AZ:%03d\r" % az, ip)
            if ordre.pop("elevation?", False) and el is not None:
                self.repondre("EL:%04.1f\r" % el, ip)
            if ordre.pop("cible?", False) and az is not None:
                self.repondre("TGA:%03d\r" % (az if cible is None else cible), ip)
            if ordre:
                self.note(tr("ordre reçu : %s") % " ".join(texte.split())[:160])
                self.appli.ordres.put((self.numero, ordre))
            elif not re.search(r"AZ\?|EL\?|TGA\?|<FREQUENCY>|<TRACK>", texte, re.I):
                self.note_une_fois(texte[:25], tr("message ignoré : %s") % " ".join(texte.split())[:160])
        self.s.close()

    def fermer(self):
        self.fin.set()
        self.join(0.6)


class Choix(ttk.Combobox):
    """Liste deroulante : affiche dans la langue de l'OM, rend toujours la valeur interne."""

    def __init__(self, parent, values=(), **options):
        self.noms = {self.montrer(v): str(v) for v in values}
        super().__init__(parent, values=list(self.noms), **options)

    @staticmethod
    def montrer(v):
        v = str(v)
        if v.endswith(" (non testé)"):
            return "%s (%s)" % (tr(v[:-12]), tr("non testé"))
        return str(tr(v)) if v in TRADUCTIONS or re.search(r"[A-Za-z]{2}", v) else v

    def get(self):
        v = super().get()
        return self.noms.get(v, v)

    def set(self, v):
        super().set(self.montrer(v) if self.montrer(v) in self.noms else v)


# ------------------------------------------------------------------ Un rotor
class Rotor:
    """Etat et ordres d'un rotor, sans affichage."""

    def __init__(self, appli, numero):
        self.appli, self.numero = appli, numero
        self.moteur, self.cap_vise, self.alerte = None, None, ("", 0)
        self.reglages, self.antenne = None, 1
        self.sauvee, self.t_sauvee = None, 0
        self.az_autre = None                # azimut de l'autre antenne du meme mat
        self.az, self.texte_az, self.texte_info, self.couleur = None, "---°", "", DISCRET
        self.el = self.el_vise = None       # elevation, et celle demandee
        self.suivi = None                   # Poursuite d'un satellite
        self.repos = (None, 0)              # derniere position, et depuis quand elle ne change plus
        self.t_usage, self.tenu = time.monotonic(), False   # dernier usage ; tenu : a laisser la jusqu'au prochain ordre
        self.face, self.t_face, self.va_face = None, 0, False   # azimut pris face au vent, depuis quand, en route

    def appliquer(self, reglages):
        self.reglages = reglages
        self.antenne = 1 if reglages["decalage2"] is None else reglages["antenne"]

    def decalage(self):
        return self.reglages["decalage%d" % self.antenne]

    def changer_antenne(self):
        self.antenne = self.reglages["antenne"] = 3 - self.antenne
        self.cap_vise = None
        self.utiliser()

    def ecart_antennes(self):
        """Decalage de l'antenne 2 par rapport a l'antenne 1, ou None."""
        if self.reglages["decalage2"] is None:
            return None
        return normaliser(self.reglages["decalage2"] - self.reglages["decalage1"])

    def regler_antenne2(self, ecart):
        """ecart : degres par rapport a l'antenne 1, ou None pour une seule antenne."""
        self.reglages["decalage2"] = (None if ecart is None else
                                      normaliser(self.reglages["decalage1"] + ecart))
        if ecart is None:
            self.antenne = self.reglages["antenne"] = 1

    def rafraichir(self):
        if self.suivi and not self.suivi.avancer(time.time()):
            self.suivi = None
        if self.moteur is None:
            az, texte, couleur = None, tr("Clique sur Réglages pour le connecter"), DISCRET
        else:
            az, texte, couleur = self.moteur.etat()
        self.az = None if az is None else (az + self.decalage()) % 360
        if az is None or self.repos[0] is None or ecart_angle(az, self.repos[0]) >= 1:
            self.repos = (az, time.monotonic())
        autre = self.reglages["decalage%d" % (3 - self.antenne)]
        self.az_autre = None if az is None or autre is None else (az + autre) % 360
        self.texte_az = "---°" if az is None else "%03d°" % (round(self.az) % 360)
        if az is not None and az >= course_rotor(self.reglages)[0] + 360:
            texte += tr(" - recouvrement (%d°)") % round(az)
        if self.moteur and self.moteur.cible is None:
            self.cap_vise = None
        a_el = self.moteur is not None and self.reglages["elevation"]
        self.el, self.el_vise = (self.moteur.el, self.moteur.cible_el) if a_el else (None, None)
        if self.suivi and couleur != ROUGE:
            texte, couleur = self.suivi.texte(), VERT
        if time.monotonic() < self.alerte[1]:
            texte, couleur = self.alerte[0], self.alerte[2]
        self.texte_info, self.couleur = texte, couleur
        self.appli.etat_udp[self.numero] = (
            None if az is None else round(self.az) % 360, self.cap_vise, self.el)
        if az is not None and isinstance(self.moteur, LiaisonReelle):
            self.reglages["derniere"] = az
            if az != self.sauvee and self.moteur.cible is None \
                    and time.monotonic() - self.t_sauvee > 5:   # aussi en cas de coupure du PC
                self.sauvee, self.t_sauvee = az, time.monotonic()
                self.appli.enregistrer()

    def dire(self, texte, couleur=ORANGE, duree=3):
        self.alerte = (texte, time.monotonic() + duree, couleur)

    def connecte(self):
        return bool(self.moteur) and not self.appli.simulation and self.moteur.etat()[0] is not None

    def pret(self):
        """Vrai si un ordre de rotation peut partir."""
        m = self.moteur
        if m is None or isinstance(m, LiaisonReelle) and not m.connecte or \
                self.reglages["elevation"] and m.el is None:
            return False
        return m.etat()[0] is not None or m.prosistel or m.aveugle

    def suivre(self, suivi):
        """Commence une poursuite. L'alarme d'avant a ete vue : elle ne doit pas l'arreter."""
        self.suivi = suivi
        if getattr(self.moteur, "alarme", ""):
            self.moteur.alarme = ""

    def utiliser(self, tenu=False):
        """Le rotor vient de servir. tenu : l'antenne ne se mettra pas face au vent avant le prochain ordre."""
        self.t_usage, self.tenu, self.face, self.va_face = time.monotonic(), tenu, None, False

    def lacher(self):
        """Un ordre donne a la main, ou par un autre logiciel, met fin a la poursuite."""
        self.utiliser()
        if self.suivi:
            self.suivi.note(tr("suivi arrêté par un autre ordre"))
            self.suivi = None

    def aller(self, cap, elevation=None, suivi=False):
        """elevation : None pour ne tourner qu'en azimut. suivi : ordre de la poursuite."""
        if not suivi:
            self.lacher()
        if elevation is not None and not self.elevation_possible(elevation):
            return
        actuel = self.moteur.etat()[0] if self.moteur else None
        if actuel is None:
            if not (isinstance(self.moteur, LiaisonReelle) and self.moteur.connecte
                    and (self.moteur.prosistel or self.moteur.aveugle)):
                self.dire(tr("Rotation refusée : position inconnue"), ROUGE)
                return
            actuel = course_rotor(self.reglages)[0]     # sans effet : le boitier choisit
        cap = round(cap) % 360
        position = cible_rotor(self.reglages, cap, self.decalage(), actuel)
        if position is None:
            self.dire(tr("Azimut %d° refusé : hors limites") % cap, ROUGE)
            return
        # En reel, le boitier recoit un azimut de 0 a 359 et choisit son trajet.
        self.moteur.aller(position, elevation)
        self.cap_vise = cap

    def elevation_possible(self, elevation):
        """Faux, avec la raison a l'ecran, si l'elevation est inconnue ou hors limites."""
        if self.moteur is None or not self.reglages["elevation"] or self.moteur.el is None:
            self.dire(tr("Rotation refusée : élévation inconnue"), ROUGE)
        elif not self.reglages["el_min"] <= elevation <= self.reglages["el_max"]:
            self.dire(tr("Élévation %d° refusée : hors limites") % elevation, ROUGE)
        else:
            return True
        return False

    def elever(self, elevation):
        """Elevation seule : l'azimut ne change pas."""
        self.lacher()
        elevation = round(elevation)
        if self.elevation_possible(elevation):
            self.moteur.aller(None, elevation)

    def pas_elevation(self, sens):
        """5 degres plus haut ou plus bas, sans depasser les limites."""
        el = self.moteur.el if self.moteur and self.reglages["elevation"] else None
        if el is None:
            self.dire(tr("Rotation refusée : élévation inconnue"), ROUGE)
            return
        if self.moteur.cible_el is not None:    # plusieurs clics s'ajoutent
            el = self.moteur.cible_el
        self.elever(min(self.reglages["el_max"], max(self.reglages["el_min"], round(el) + 5 * sens)))

    def pas(self, sens):
        """Mode reel : 10 degres a droite ou a gauche, sans jamais franchir la butee
        (sinon le boitier ferait presque un tour complet dans l'autre sens)."""
        actuel = self.moteur.etat()[0] if self.moteur else None
        if actuel is None:
            self.dire(tr("Position inconnue : clique plutôt sur la carte"))
            return
        debut = course_rotor(self.reglages)[0]
        nouveau = (actuel - debut) % 360 + 10 * sens
        if not 0 <= nouveau < 360:
            self.dire(tr("Refusé : la butée est à moins de 10°"))
            return
        self.aller(debut + nouveau + self.decalage())

    def ordre_logiciel(self, ordre):
        """Ordre d'OpsLog, Log4OM, etc."""
        if self.moteur is None:
            return
        if "pas" in ordre:              # bouton du telephone
            self.pas(ordre["pas"])
            return
        if "descente" in ordre:         # bouton du telephone : y aller, ou garder la position actuelle
            self.descendre() if ordre["descente"] is None else self.garder_descente(ordre["descente"])
            return
        if "stop" in ordre:
            self.stop()
        if "park" in ordre:
            self.parquer()
            return
        cap = ordre.get("azimut")
        if cap is None and "locator" in ordre:
            cap = cap_distance(*self.appli.centre, *locator_vers_latlon(ordre["locator"]))[0]
        if self.moteur.cible is not None and cap is not None and self.cap_vise == round(cap) % 360:
            cap = None                  # deja en route vers ce cap
        el = ordre.get("elevation") if self.reglages["elevation"] else None
        if el is not None:              # un satellite sous l'horizon : attendre en bas
            el = max(self.reglages["el_min"], round(el))
            if el == (self.moteur.el if self.moteur.cible_el is None else self.moteur.cible_el):
                el = None               # deja a cette elevation, ou en route
        if cap is not None:
            self.aller(cap, el)
        elif el is not None:
            self.elever(el)

    def memoire(self, n):
        """Toujours l'azimut ecrit sur le bouton, meme si 'long' est choisi."""
        self.aller(self.appli.config_["memoires"][n][1])

    def arretee(self):
        """Vrai si l'antenne est a l'arret, meme quand on la tourne avec les boutons du boitier."""
        return self.moteur is not None and self.az is not None and not self.moteur.tourne and not self.suivi \
            and time.monotonic() - self.repos[1] > max(2, 2.5 * self.reglages["lecture"])

    def cap_descente(self):
        """Azimut de l'antenne choisie quand le mat est tourne pour la descente, ou None."""
        d = self.reglages["descente"]
        return None if d is None else (d + self.decalage()) % 360

    def garder_descente(self, cap):
        """L'OM valide la position actuelle. cap : l'azimut qu'il a vu et confirme."""
        if not self.arretee() or ecart_angle(self.az, cap) > 2:
            self.dire(tr("Position non enregistrée : l'antenne doit être arrêtée"), ROUGE)
            return
        self.reglages["descente"] = round(self.az - self.decalage()) % 360
        self.utiliser(tenu=True)
        self.appli.enregistrer()
        self.dire(tr("Descente du mât : %d° enregistré") % self.cap_descente(), VERT)

    def descendre(self):
        if self.reglages["descente"] is not None:
            self.aller(self.cap_descente())
            self.utiliser(tenu=True)        # quelqu'un va peut-etre toucher au mat

    def parquer(self, suivi=False):
        el = self.reglages["el_parking"] if self.reglages["elevation"] else None
        if el is not None and (self.moteur is None or self.moteur.el is None):
            el = None                   # elevation inconnue : au moins l'azimut
        self.aller(self.reglages["parking"], el, suivi)

    def au_parking(self):
        """Vrai si l'antenne est deja au parking, a 10 degres pres."""
        r = self.reglages
        return self.az is not None and ecart_angle(self.az, r["parking"]) <= 10 and (
            not r["elevation"] or r["el_parking"] is None or self.el is not None and abs(self.el - r["el_parking"]) <= 10)

    def stop(self):
        self.cap_vise = self.suivi = None
        self.utiliser(tenu=True)
        if self.moteur is None:
            return
        raison = self.moteur.stop()
        if raison:
            self.dire(tr("STOP NON ENVOYÉ : ") + raison, ROUGE, 5)
        else:
            self.dire("STOP", ROUGE, 1.5)


class Poursuite:
    """Suit un passage de satellite avec un rotor : se place avant le lever, suit, puis va au
    parking. STOP, un ordre a la main ou une alarme l'arretent pour de bon."""
    PAS = 2             # degres d'ecart avant un nouvel ordre : menage les relais du boitier
    PERDU = 10          # secondes sans position du rotor avant d'abandonner

    def __init__(self, rotor, passage, nom, avance, fin):
        self.rotor, self.passage, self.nom, self.fin = rotor, passage, nom, fin
        self.lune = passage.numero == lune.NUMERO
        if self.lune:
            self.PAS = 1                # elle avance lentement, et les antennes EME sont pointues
        self.debut = passage.lever - 60 * avance
        self.vise, self.t_pret, self.prochain, self.actif = None, None, 0, False
        r, dec = rotor.reglages, rotor.decalage()
        self.retourne, self.franchit = satellites.choisir_sens(
            [q for q in passage.points if q[0] > time.time() - 10], (course_rotor(r)[0] + dec) % 360, r["el_max"] if r["elevation"] else 0,
            lambda az: cible_rotor(r, round(az) % 360, dec, 0) is not None)
        self.note(tr("suivi demandé, lever à %s UTC") % heure_utc(passage.lever))
        if self.retourne:
            self.note(tr("suivi par-dessus la tête, pour éviter la butée"))
        elif self.franchit:
            self.note(tr("ce passage franchit la butée : l'antenne fera un tour"))

    def note(self, texte):
        self.rotor.appli.journal.put(Texte.de("%s  %-10s %s", "%s  %-10s %s")
                                     % (time.strftime("%H:%M:%S"), self.nom, texte))

    def texte(self):
        en_vue = self.actif and time.time() >= self.passage.lever
        if self.lune:
            return tr("Suit la Lune automatiquement") if en_vue else \
                tr("Attend la Lune, lever à %s UTC") % heure_utc(self.passage.lever)
        if en_vue:
            return tr("Suit %s automatiquement") % self.nom
        return tr("Attend %s, lever à %s UTC") % (self.nom, heure_utc(self.passage.lever))

    def pointer(self, heure):
        """Ou mettre l'antenne : (azimut, elevation ou None), dans les limites d'elevation."""
        p, r = self.passage, self.rotor.reglages
        az, el = p.station.viser(p.orbite, min(p.coucher, max(p.lever, heure)))
        if self.retourne:
            az, el = satellites.retourner(az, max(0, el))
        return az, min(r["el_max"], max(r["el_min"], el)) if r["elevation"] else None

    def avancer(self, heure):
        """Appele plusieurs fois par seconde. Faux quand la poursuite est finie."""
        p = self.rotor
        if heure > self.passage.coucher:
            # Un PC reveille longtemps apres ne doit pas faire bouger l'antenne.
            if self.actif and heure < self.passage.coucher + 30 and self.fin == "Parking" and p.pret():
                p.parquer(suivi=True)
            self.note(tr("passage terminé"))
            return False
        if getattr(p.moteur, "alarme", ""):
            self.note(tr("suivi arrêté par une alarme"))
            return False
        if heure < self.debut or time.monotonic() < self.prochain:
            return True
        self.prochain = time.monotonic() + 0.5
        if not p.pret():
            self.t_pret = self.t_pret or time.monotonic()
            if time.monotonic() - self.t_pret < self.PERDU:
                return True
            p.dire(tr("Suivi arrêté : le rotor ne répond pas"), ROUGE, 10)
            self.note(tr("Suivi arrêté : le rotor ne répond pas"))
            return False
        self.t_pret, self.actif = None, True
        try:
            az, el = self.pointer(heure)
        except ValueError:                      # orbite devenue impossible
            return False
        if cible_rotor(p.reglages, round(az) % 360, p.decalage(), 0) is None:
            p.dire(tr("Lune hors des limites du rotor") if self.lune else tr("Satellite hors des limites du rotor"), ORANGE, 1)
            return True
        # Pres du zenith, l'azimut change vite pour un tout petit ecart dans le ciel.
        if self.vise is None or ecart_angle(az, self.vise[0]) * abs(math.cos(math.radians(el or 0))) >= self.PAS \
                or el is not None and abs(el - self.vise[1]) >= self.PAS:
            self.vise = az, el
            p.aller(az, None if el is None else round(el), suivi=True)
        return True


def duree(secondes):
    """'6 min 24', '2 h 43' : pareil dans toutes les langues."""
    s = max(0, int(secondes))
    return "%d min %02d" % divmod(s, 60) if s < 3600 else "%d h %02d" % divmod(s // 60, 60)


def en_dB(valeur):
    return ("+%.1f dB" % valeur).replace(".", "." if LANGUE == "en" else ",")


def dessiner_lune(d, x, y, r, heure, nord=True):
    """La Lune et sa phase, vue de l'hemisphere nord ou sud."""
    part, croit = lune.phase(heure)
    clair, sombre = (246, 240, 214, 255), (74, 78, 100, 255)
    boite = (x - r, y - r, x + r, y + r)
    d.ellipse(boite, fill=sombre)
    d.pieslice(boite, *((-90, 90) if croit == nord else (90, 270)), fill=clair)     # la moitie eclairee
    k = abs(1 - 2 * part) * r
    d.ellipse((x - k, y - r, x + k, y + r), fill=clair if part > 0.5 else sombre)
    for a, b, c in ((-0.35, -0.3, 0.2), (0.3, 0.1, 0.26), (-0.15, 0.45, 0.16)):      # les mers
        if part > 0.35:
            d.ellipse((x + (a - c) * r, y + (b - c) * r, x + (a + c) * r, y + (b + c) * r), fill=(206, 199, 172, 255))
    d.ellipse(boite, outline=(255, 255, 255, 255), width=max(1, round(r / 9)))


def heure_utc(t):
    return time.strftime("%H:%M", time.gmtime(t))


# --------------------------------------------------- Dessin du look Satellite
DL = 356                                # largeur d'une colonne de commandes


def direction_vent(degres):
    """D'ou vient le vent, en huit directions : N, NE, E..."""
    k, n, e, s, o = (round(degres / 45) % 8,) + tuple(CARDINAUX[LANGUE])
    return tr(VENTS[2 * k]) if LANGUE == "zh" else (n, n + e, e, s + e, s, s + o, o, n + o)[k]


class SourceMeteo:
    """Demande la meteo d'un lieu, et la garde. Aucun lieu n'est envoye si la fonction est eteinte."""
    TOUTES = 15 * 60        # secondes entre deux demandes

    def __init__(self, appli):
        self.appli, self.t_tour = appli, 0
        self.cherche = False
        self.oublier()

    def oublier(self):
        self.prevision = self.t_essai = self.lieu = None
        self.panne = False

    def suivre(self, lieu):
        """Redemande la meteo quand il le faut. Vrai si le lieu a change."""
        lieu, change = tuple(round(v, 1) for v in lieu), False
        if lieu != self.lieu:
            self.oublier()
            self.lieu, change = lieu, True
        if not self.cherche and (self.t_essai is None or time.monotonic() - self.t_essai > self.TOUTES) \
                and not os.environ.get("AXEROTOR_SANS_MAJ"):
            self.demander(lieu)
        return change

    def demander(self, lieu):
        self.cherche, self.t_essai = True, time.monotonic()

        def travail():
            try:
                trouvee = vent.telecharger(*lieu)
            except Exception as e:      # pas d'Internet : la derniere prevision sert encore 3 heures
                trouvee = None
                self.appli.journal.put(tr("%s  vent : pas de réponse (%s)") % (time.strftime("%H:%M:%S"), annuaire.raison(e)))
            return lambda: self.recevoir(lieu, trouvee)
        self.appli.en_arriere_plan(travail)

    def recevoir(self, lieu, trouvee):
        self.cherche, self.panne = False, trouvee is None
        if lieu != self.lieu:                       # locator change entre-temps
            self.t_essai = None
        elif trouvee:
            self.prevision = trouvee

    def valable(self):
        return self.prevision is not None and time.time() - self.prevision.recue < vent.PERIMEE


class AlerteVent(SourceMeteo):
    """Previent quand de fortes rafales sont prevues a la station, et propose le parking.
    Elle ne fait jamais partir l'antenne toute seule : il faut cliquer."""

    def __init__(self, appli):
        super().__init__(appli)
        self.silence, self.sonnee, self.va_au_parking, self.trouvee = 0, False, False, None

    def veiller(self):
        """Appele par boucle(), agit une fois par seconde."""
        t = time.monotonic()
        if t - self.t_tour < 1:
            return
        self.t_tour, c = t, self.appli.config_
        if not c["vent_alerte"]:
            self.trouvee, self.silence, self.sonnee, self.va_au_parking = None, 0, False, False
            self.cacher()
            if c["face_vent"]:
                self.suivre(self.appli.centre)
            else:
                self.oublier()              # rien n'est demande, aucune position envoyee
            return
        if self.suivre(self.appli.centre):
            self.silence = 0
        self.trouvee = self.prevision and self.prevision.alerte(c["vent_seuil"], c["vent_avance"])
        exposes = [p for p in self.appli.rotors if p.numero in self.appli.visibles and p.moteur and not p.au_parking()]
        if self.va_au_parking and not self.appli.antenne_tourne():
            self.va_au_parking = False              # arrivee, ou arretee en route : on regarde a nouveau
        if not self.trouvee:
            self.sonnee = False
        if not self.trouvee or not exposes or self.va_au_parking or t < self.silence:
            self.cacher()
        else:
            self.montrer(exposes)

    def texte(self):
        """Les rafales au locator de la station -> (texte, vrai pour attirer l'oeil)."""
        if not self.appli.config_["vent_alerte"]:
            return "", False
        if not self.valable():
            return (tr("Vent : météo injoignable"), True) if self.panne else ("", False)
        if self.trouvee and self.trouvee[1]:
            return tr("%s : rafales %d km/h  ·  %d à %s") % (self.appli.config_["locator"], round(self.prevision.actuelle),
                                                            self.trouvee[0], heure_utc(self.trouvee[1])), True
        return tr("%s : rafales %d km/h") % (self.appli.config_["locator"], round(
            self.trouvee[0] if self.trouvee else self.prevision.actuelle)), bool(self.trouvee)

    def montrer(self, exposes):
        a, (rafale, debut) = self.appli, self.trouvee
        if a.maj in ("telecharge", "installe"):     # ne pas cacher l'avance de la mise a jour
            return
        large = a.winfo_width()
        if large < 420:
            texte = "⚠  %d km/h" % rafale
        elif debut is None:
            texte = "⚠  " + tr("Vent fort : rafales de %d km/h maintenant") % rafale
        else:
            texte = "⚠  " + tr("Vent fort : rafales de %d km/h prévues vers %s UTC") % (rafale, heure_utc(debut))
        parking = tr("Park") if large < 700 else tr("Mettre au parking") + (
            " (%d°)" % exposes[0].reglages["parking"] if len(exposes) == 1 else "")
        cle = texte, parking
        if getattr(a.barre, "vent", None) != cle:
            a.montrer_barre(texte, ((parking, self.parquer, "#2fa860"), (tr("Plus tard"), self.plus_tard, "#5a2a10")))
            a.barre.vent = cle
            a.barre["bg"] = a.barre.texte["bg"] = "#b8500f"
        if not self.sonnee and getattr(a, "fen_alarme", None) is None:      # l'alarme d'antenne passe d'abord
            self.sonnee = True
            a.journal.put("%s  %s" % (time.strftime("%H:%M:%S"), texte))
            if a.config_["vent_bip"]:
                son.biper("vent")

    def cacher(self):
        if getattr(self.appli.barre, "vent", None):
            self.appli.fermer_barre()

    def parquer(self):
        for p in self.appli.rotors:
            if p.numero in self.appli.visibles and p.moteur and not p.au_parking():
                aveugle = p.az is None
                p.parquer()
                p.tenu = True                       # y rester, meme si l'option « face au vent » est en marche
                if p.moteur.cible is not None:
                    self.va_au_parking = True
                    if aveugle:                     # sans position, impossible de verifier l'arrivee
                        self.silence = time.monotonic() + 3600 * self.appli.config_["vent_rappel"]
        if self.va_au_parking:
            self.cacher()

    def plus_tard(self):
        self.silence, self.sonnee = time.monotonic() + 3600 * self.appli.config_["vent_rappel"], False
        self.cacher()


class FaceAuVent:
    """Quand le rotor n'a pas servi depuis un moment, met l'antenne face au vent, toute seule.
    Eteinte au depart. Ne bouge jamais apres un STOP, une descente du mat ou une alarme : il faut
    d'abord un nouvel ordre. Prevoit le vent au locator de la station, comme l'alerte."""
    PREAVIS = 60            # secondes affichees avant de partir
    ECART = 30              # le vent doit tourner de tant de degres pour bouger a nouveau...
    PAUSE = 30 * 60         # ... et pas avant ce temps
    FRAICHE = 3600          # prevision plus vieille : l'antenne reste ou elle est

    def __init__(self, appli):
        self.appli, self.t_tour, self.heure, self.depart, self.prets = appli, 0, time.time(), None, []

    def veiller(self):
        """Appele par boucle(), agit une fois par seconde."""
        t, a, heure = time.monotonic(), self.appli, time.time()
        if t - self.t_tour < 1:
            return
        saut = abs(heure - self.heure) > 30             # le PC sort de veille : tout reprendre a zero
        self.t_tour, self.heure = t, heure
        if not a.config_["face_vent"] or saut:
            for p in a.rotors:
                p.t_usage, p.face, p.va_face = t, None, False
            self.annuler()
            return
        for p in a.rotors:
            self.observer(p, t)
        self.prets = [(p, cap) for p in a.rotors if p.numero in a.visibles for cap in (self.voulu(p, t),) if cap is not None]
        if not self.prets:
            self.annuler()
        elif self.depart is None:
            self.depart = t + self.PREAVIS
            self.prevenir(self.PREAVIS)
        elif t < self.depart:
            self.prevenir(math.ceil(self.depart - t))
        else:
            for p, cap in self.prets:
                self.tourner(p, cap)
            self.annuler()

    def observer(self, p, t):
        """Repere si le rotor sert, y compris avec les boutons de son boitier."""
        if p.moteur is None or p.az is None:
            p.t_usage, p.face, p.va_face, p.ancre = t, None, False, None
            return
        position = p.az - p.decalage()
        if getattr(p.moteur, "alarme", ""):
            p.utiliser(tenu=True)
            p.ancre = position
        elif p.va_face:
            if p.arretee():                             # arrivee, ou arretee en chemin
                p.va_face, p.t_face, p.ancre = False, t, position
                if ecart_angle(p.az, p.face) > 10:
                    p.utiliser(tenu=True)
        elif p.suivi or p.moteur.tourne:
            p.t_usage, p.face, p.ancre = t, None, position
        elif getattr(p, "ancre", None) is None or ecart_angle(position, p.ancre) > 3:
            p.t_usage, p.face, p.ancre = t, None, position

    def tenue(self, p):
        """Vrai si l'antenne doit rester ou elle est jusqu'au prochain ordre."""
        return p.tenu or p.cap_descente() is not None and p.az is not None and ecart_angle(p.az, p.cap_descente()) <= 3

    def voulu(self, p, t):
        """L'azimut a prendre maintenant, ou None pour ne pas bouger."""
        c, prevision = self.appli.config_, self.appli.vent.prevision
        if self.tenue(p) or p.va_face or not p.pret() or not p.arretee():
            return None
        if prevision is None or time.time() - prevision.recue > self.FRAICHE or prevision.direction is None \
                or prevision.actuelle < c["face_mini"]:
            return None
        if t - p.t_face < self.PAUSE if p.face is not None else t - p.t_usage < 60 * c["face_attente"]:
            return None
        cap = next((q for q in (round(prevision.direction) % 360, round(prevision.direction + 180) % 360)      # sinon, dos au vent
                    if cible_rotor(p.reglages, q, p.decalage(), 0) is not None), None)
        if cap is None or p.face is not None and ecart_angle(p.face, cap) < self.ECART:
            return None
        if p.face is None and ecart_angle(p.az, cap) <= 10:         # elle y est deja
            p.face, p.t_face = cap, t
            return None
        return cap

    def tourner(self, p, cap):
        self.appli.journal.put(Texte.de("%s  %-10s %s", "%s  %-10s %s") % (
            time.strftime("%H:%M:%S"), p.reglages["nom"], tr("face au vent : %d°") % cap))
        p.aller(cap, suivi=True)
        p.face, p.va_face = cap, True

    def prevenir(self, reste):
        a = self.appli
        texte = tr("Face au vent dans %d s") % reste
        for p, _ in self.prets:
            p.dire(texte, duree=2)
        if a.barre is None and a.maj not in ("telecharge", "installe"):
            a.montrer_barre(texte, ((tr("Pas maintenant"), self.plus_tard, "#2fa860"), (tr("Désactiver"), self.eteindre, "#5a2a10")))
            a.barre.face = True
        elif getattr(a.barre, "face", False):
            a.barre.texte["text"] = texte

    def annuler(self):
        self.depart, self.prets = None, []
        if getattr(self.appli.barre, "face", False):
            self.appli.fermer_barre()

    def plus_tard(self):
        """Attend a nouveau tout le temps choisi."""
        for p, _ in self.prets:
            p.utiliser()
        self.annuler()

    def eteindre(self):
        self.appli.config_["face_vent"] = False
        self.appli.enregistrer()
        self.annuler()

    def texte(self, p):
        """Pour la ligne d'etat, antenne arretee : ou elle en est, ou None."""
        if not self.appli.config_["face_vent"]:
            return None
        return tr("%s  ·  face au vent en pause") if self.tenue(p) else tr("%s  ·  face au vent") if p.face is not None else None


class Meteo(SourceMeteo):
    """La meteo a l'ecran : une case a deplacer a la souris, ou une ligne sous la fenetre."""

    def __init__(self, appli):
        super().__init__(appli)
        self.dessinee, self.images, self.boite, self.prise = None, {}, None, None

    def veiller(self):
        """Appele par boucle(), agit une fois par seconde."""
        t, a = time.monotonic(), self.appli
        if t - self.t_tour < 1:
            return
        self.t_tour, lieu = t, a.config_["meteo_lieu"]
        lieu = lieu[1:] if lieu else a.centre
        if not a.config_["meteo"]:
            self.oublier()
        elif a.vent.lieu == tuple(round(v, 1) for v in lieu):       # deja demandee pour l'alerte de vent
            self.lieu, self.prevision, self.panne, self.t_essai = a.vent.lieu, a.vent.prevision, a.vent.panne, a.vent.t_essai
        else:
            self.suivre(lieu)
        self.afficher()

    def lieu_ecrit(self):
        return (self.appli.config_["meteo_lieu"] or [self.appli.config_["locator"]])[0]

    def morceaux(self):
        """-> {ce que l'OM a coche: texte}, vrai si un orage est possible."""
        p, t, voir, m = self.prevision, time.time(), self.appli.config_["meteo_voir"], {}
        if p.code is not None:
            m["icone"] = tr(vent.temps(p.code))
        if p.temperature is not None:
            m["temperature"] = "%d °C" % round(p.temperature)
        if p.vent is not None and p.direction is not None:
            m["vent"] = tr("Vent %s %d, rafales %d km/h") % (direction_vent(p.direction), round(p.vent), round(p.actuelle))
        if p.pression is not None:
            m["pression"] = "%d hPa" % round(p.pression)
        if p.humidite is not None:
            m["humidite"] = tr("Humidité %d %%") % round(p.humidite)
        pluie, orage = p.pluie_prevue(3, t), p.orage(6, t)
        if pluie is not None:
            mm = "%.1f" % pluie
            m["pluie"] = tr("Pas de pluie d'ici 3 h") if mm == "0.0" else tr("Pluie : %s mm d'ici 3 h") % (
                mm if LANGUE in ("en", "zh") else mm.replace(".", ","))
        if orage is not None:
            m["orage"] = tr("Pas d'orage prévu d'ici 6 h") if not orage else tr("⚡ Orage possible maintenant") \
                if orage <= t else tr("⚡ Orage possible vers %s UTC") % heure_utc(orage)
        return {k: str(v) for k, v in m.items() if k in voir}, bool(orage) and "orage" in voir

    def en_ligne(self):
        """Vrai pour la ligne en bas : au choix de l'OM, sinon dans les petites fenetres sans place libre."""
        place = self.appli.config_["meteo_place"]
        return place == "Ligne en bas" or place == "Automatique" and not self.appli.plan_sans_ligne().a \
            and not self.sous_boutons()

    def sous_boutons(self):
        """La place libre sous les directions du bandeau ou de la colonne -> (x, y, hauteur), ou None."""
        a = self.appli
        p, (l, h) = a.plan_sans_ligne(), a.taille_sans_ligne()
        if not p.compact:
            return None
        e, (x, y) = p.echelle(l, h), p.compact[3]
        haut = y + 60 + 3 * a.hauteur_direction(60) + 2 * 8 + 4
        reste = (h / e + p.h) / 2 - 2 - haut
        return (x, haut, reste) if reste * e >= 17 else None

    def afficher(self):
        """Redessine seulement si quelque chose a change."""
        a, c = self.appli, self.appli.config_
        if not hasattr(a, "e"):
            return
        ligne = c["meteo"] and self.en_ligne()
        morceaux, souci = self.resume() if ligne else ([], False)
        p = a.plan_sans_ligne()
        if not p.a and not p.compact and not getattr(a.barre, "vent", None):    # sinon, l'alerte les donne deja
            rafales, fort = a.vent.texte()
            if rafales:
                morceaux, souci = morceaux + [(0 if fort else 1, rafales)], souci or fort
        a.ligne_meteo(morceaux, souci)
        m = self.morceaux() if c["meteo"] and self.valable() else None
        cle = c["meteo"] and not ligne and (m, self.panne, self.lieu_ecrit(), LANGUE, self.prevision and self.prevision.jour)
        if cle != self.dessinee and not self.prise:
            self.dessiner(cle)

    def resume(self):
        """Les morceaux de la ligne -> [(rang, texte)], souci. Le plus grand rang part d'abord si la place manque."""
        if not self.valable():
            return [(1, self.lieu_ecrit()), (0, str(tr("Météo injoignable")) if self.panne else "...")], self.panne
        m, orage = self.morceaux()
        rangs = {"temperature": 1, "icone": 3, "vent": 2, "pluie": 4, "orage": 0 if orage else 6, "humidite": 7, "pression": 8}
        return [(5, self.lieu_ecrit())] + [(rangs[k], m[k]) for k in ("temperature", "icone", "vent", "pression", "humidite",
                                                                     "pluie", "orage") if k in m], orage

    def empiler(self, dit, L_fen):
        """La case des grandes fenetres -> cote de l'icone, marge, [(texte, police, couleur)]."""
        a, c = self.appli, self.appli.config_
        m, orage = dit or ({}, False)
        k = a.e if a.plan.a else 0.7
        clair = c["meteo_couleur"] or a.T["texte"]
        doux = c["meteo_couleur"] or a.T["discret"]
        petit, gros, gras = ((POLICE_TEXTE, -max(9, round(n * k)), style) for n, style in (
            (12, "normal"), (27, "bold"), (13, "bold")))
        icone = round(50 * k) if "icone" in m else 0
        marge = round(10 * k)
        maxi = max(40, min(round(225 * k), L_fen - 2 * marge - 8))
        lignes = [(self.lieu_ecrit(), gras, clair)]
        if dit is None:
            lignes.append((str(tr("Météo injoignable")) if self.panne else "...", petit, a.T["attente"] if self.panne else doux))
        if "temperature" in m:
            lignes.append((m["temperature"], gros, clair))
        mesure = tkfont.Font(a, font=petit).measure
        for groupe in (("icone", "vent", "pression", "humidite"), ("pluie",) if orage else ("pluie", "orage")):
            ligne = ""
            for texte in (m[q] for q in groupe if q in m):
                if ligne and mesure(ligne + "  ·  " + texte) > maxi:
                    lignes.append((ligne, petit, doux))
                    ligne = ""
                ligne += ("  ·  " if ligne else "") + texte
            if ligne:
                lignes.append((ligne, petit, doux))
        if orage:
            lignes.append((m["orage"], petit, a.T["attente"]))
        return icone, marge, lignes

    def ranger(self, haut):
        """La meme chose sous les boutons de direction : ce qui compte le plus, dans la hauteur libre."""
        a, c = self.appli, self.appli.config_
        police = POLICE_TEXTE, -max(10, round(13 * a.e)), "normal"
        mesure, marge = tkfont.Font(a, font=police), round(4 * a.e)
        rangees = max(1, min(3, int((haut - 2 * marge) // mesure.metrics("linespace"))))
        if rangees == 1:
            marge = max(0, min(marge, int(haut - mesure.metrics("linespace")) // 2))
        morceaux, souci = self.resume()
        icone = "icone" in c["meteo_voir"] and self.valable() and self.prevision.code is not None
        icone = min(rangees, 2) * mesure.metrics("linespace") if icone else 0
        large = 424 * a.e - 2 * marge - (icone + marge if icone else 0)
        while True:
            lignes = [""]
            for _, texte in morceaux:
                suite = lignes[-1] + ("  ·  " if lignes[-1] else "") + texte
                if lignes[-1] and mesure.measure(suite) > large:
                    lignes.append(texte)
                else:
                    lignes[-1] = suite
            if len(lignes) <= rangees or len(morceaux) == 1:
                break
            morceaux.remove(max(morceaux))
        alerte = min(morceaux)[1] if souci else None
        return icone, marge, [(ligne, police, a.T["attente"] if alerte and alerte in ligne else
                               c["meteo_couleur"] or a.T["texte"]) for ligne in lignes]

    def dessiner(self, cle=None):
        """La case : le lieu, le temps, la temperature en grand, puis le reste. Appelee aussi par Appli.dessiner()."""
        a, t, c = self.appli, self.appli.toile, self.appli.config_
        t.delete("meteo")
        self.dessinee, self.boite = cle, None
        if not cle:
            return
        L_fen, H_fen = t.winfo_width(), t.winfo_height()
        libre = self.sous_boutons()
        icone, marge, lignes = self.ranger(libre[2] * a.e) if libre else self.empiler(cle[0], L_fen)
        gauche = marge + (icone + marge if icone else 0)
        polices = [tkfont.Font(a, font=q) for _, q, _ in lignes]
        hauts = [q.metrics("linespace") for q in polices]
        # A cote de l'icone : tout dans les petites fenetres, le lieu et la temperature dans les grandes.
        cote = len(lignes) if libre else 2
        bords = [gauche if n < cote else marge for n in range(len(lignes))]
        L = min(L_fen, marge + max(x + q.measure(texte) for x, q, (texte, _, _) in zip(bords, polices, lignes)))
        H = min(H_fen, 2 * marge + max(icone, sum(hauts[:cote])) + sum(hauts[cote:]))
        fond = L, H, a.T["carte"], c["meteo_fond"]
        genre = vent.dessin(self.prevision.code, self.prevision.jour) if icone else None
        if self.images.get("cle") != (fond, icone, genre):
            self.images = {"cle": (fond, icone, genre), "fond": ImageTk.PhotoImage(
                rectangle(L, H, round(8 * a.e), rvb(fond[2], round(2.55 * fond[3]))))}
            if icone:
                self.images["icone"] = ImageTk.PhotoImage(icone_temps(genre, icone))
        t.create_image(0, 0, image=self.images["fond"], anchor="nw", tags="meteo")
        if icone:
            t.create_image(marge, marge + max(0, sum(hauts[:cote]) - icone) // 2, image=self.images["icone"], anchor="nw", tags="meteo")
        y = marge
        for n, (texte, q, couleur) in enumerate(lignes):
            if n == cote:
                y = max(y, marge + icone)
            t.create_text(bords[n], y, text=texte, font=q, fill=couleur, anchor="nw", tags="meteo")
            y += hauts[n]
        self.boite = [0, 0, L, H]
        coin = c["meteo_coins"].get(a.plan.nom)
        if libre and not coin:
            self.poser(a.ox + libre[0] * a.e, a.oy + libre[1] * a.e)
        else:
            fx, fy = coin or (0.012, 0.985)
            haut = not coin and a.plan.nom == "haut"            # au-dessus des commandes
            self.poser(fx * (L_fen - L), a.oy + 772 * a.e - H if haut else fy * (H_fen - H))
        t.tag_bind("meteo", "<Button-1>", self.prendre)
        t.tag_bind("meteo", "<B1-Motion>", self.glisser)
        t.tag_bind("meteo", "<ButtonRelease-1>", self.lacher)
        t.tag_bind("meteo", "<Button-3>", self.menu)
        t.tag_bind("meteo", "<Enter>", lambda ev: t.config(cursor="fleur"))
        t.tag_bind("meteo", "<Leave>", lambda ev: t.config(cursor=""))

    def poser(self, x, y):
        """Place la case dans la fenetre, sans jamais couvrir STOP."""
        t = self.appli.toile
        L, H = self.boite[2:]
        droite, bas = t.winfo_width() - L, t.winfo_height() - H
        x, y = max(0, min(droite, round(x))), max(0, min(bas, round(y)))
        stop = t.bbox("stop")
        if stop:
            g, h, d, b = stop[0] - 4, stop[1] - 4, stop[2] + 4, stop[3] + 4
            if x < d and x + L > g and y < b and y + H > h:
                places = [(q, v) for q, v in ((g - L, y), (d, y), (x, h - H), (x, b)) if 0 <= q <= droite and 0 <= v <= bas]
                if places:
                    x, y = min(places, key=lambda p: abs(p[0] - x) + abs(p[1] - y))
                else:                           # pas la place a cote : STOP reste devant
                    t.tag_lower("meteo", "stop")
        t.move("meteo", x - self.boite[0], y - self.boite[1])
        self.boite[:2] = x, y

    def prendre(self, ev):
        self.prise = ev.x - self.boite[0], ev.y - self.boite[1]

    def glisser(self, ev):
        if self.prise and self.boite:
            self.poser(ev.x - self.prise[0], ev.y - self.prise[1])

    def lacher(self, ev):
        a, prise, self.prise = self.appli, self.prise, None
        if not prise or not self.boite:
            return
        x, y, L, H = self.boite
        coin = [round(x / max(1, a.toile.winfo_width() - L), 4), round(y / max(1, a.toile.winfo_height() - H), 4)]
        if coin != a.config_["meteo_coins"].get(a.plan.nom):
            a.config_["meteo_coins"] = dict(a.config_["meteo_coins"], **{a.plan.nom: coin})
            a.enregistrer()

    def regler(self, **valeurs):
        self.appli.config_.update(valeurs)
        self.appli.enregistrer()
        self.t_tour = 0

    def replacer(self):
        a = self.appli
        self.regler(meteo_coins={k: v for k, v in a.config_["meteo_coins"].items() if k != a.plan.nom})
        self.dessinee = None

    def menu(self, ev):
        """Clic droit sur la meteo."""
        a = self.appli
        m = a.menu_ = a.nouveau_menu()
        if self.en_ligne():
            m.add_command(label=tr("Case à déplacer à la souris"), command=lambda: self.regler(meteo_place="Libre (à la souris)"))
        else:
            m.add_command(label=tr("Ligne en bas"), command=lambda: self.regler(meteo_place="Ligne en bas"))
            if a.plan.nom in a.config_["meteo_coins"]:
                m.add_command(label=tr("Remettre à sa place"), command=self.replacer)
        m.add_command(label=tr("Réglages de la météo..."), command=lambda: a.ouvrir_avance(ONGLET_METEO))
        m.add_command(label=tr("Cacher la météo"), command=lambda: self.regler(meteo=False))
        m.tk_popup(ev.x_root, ev.y_root)


def icone_temps(genre, cote):
    """Le temps qu'il fait, dessine : soleil, lune, eclaircies, nuit nuageuse, nuage, brouillard, pluie, neige, orage."""
    n = 4 * cote
    im = Image.new("RGBA", (n, n), (255, 255, 255, 0))
    d = ImageDraw.Draw(im)
    jaune, blanc, gris, bleu = (255, 200, 60, 255), (236, 241, 250, 255), (176, 188, 208, 255), (90, 170, 255, 255)

    def disque(x, y, q, couleur):
        d.ellipse([n * v for v in (x - q, y - q, x + q, y + q)], fill=couleur)

    def trait(x1, y1, x2, y2, large, couleur):
        d.line([n * v for v in (x1, y1, x2, y2)], fill=couleur, width=round(n * large))
        for x, y in ((x1, y1), (x2, y2)):
            disque(x, y, large / 2, couleur)

    def soleil(x, y, q):
        disque(x, y, q, jaune)
        for k in range(8):
            c, s_ = math.cos(k * math.pi / 4), math.sin(k * math.pi / 4)
            trait(x + c * q * 1.35, y + s_ * q * 1.35, x + c * q * 1.75, y + s_ * q * 1.75, q * 0.2, jaune)

    def lune_(x, y, q):
        disque(x, y, q, (250, 226, 150, 255))
        disque(x + q * 0.5, y - q * 0.3, q * 0.85, (255, 255, 255, 0))

    def nuage(y, couleur):
        disque(0.28, y + 0.06, 0.16, couleur)
        disque(0.48, y - 0.06, 0.22, couleur)
        disque(0.72, y + 0.04, 0.18, couleur)
        d.rounded_rectangle([n * v for v in (0.13, y + 0.02, 0.89, y + 0.22)], radius=n * 0.1, fill=couleur)

    if genre == "soleil":
        soleil(0.5, 0.5, 0.25)
    elif genre == "lune":
        lune_(0.5, 0.5, 0.34)
    elif genre in ("eclaircies", "nuit nuageuse"):
        if genre == "eclaircies":
            soleil(0.66, 0.34, 0.17)
        else:
            lune_(0.68, 0.3, 0.2)
        nuage(0.6, blanc)
    elif genre == "brouillard":
        for y, (g, r_) in zip((0.28, 0.43, 0.58, 0.73), ((0.2, 0.75), (0.1, 0.88), (0.18, 0.92), (0.25, 0.7))):
            trait(g, y, r_, y, 0.07, gris)
    else:
        nuage(0.52 if genre == "nuage" else 0.38, blanc if genre == "nuage" else gris)
        for x in (0.3, 0.5, 0.7):
            if genre == "pluie":
                trait(x + 0.03, 0.7, x - 0.04, 0.88, 0.05, bleu)
            elif genre == "neige":
                disque(x, 0.72, 0.045, blanc)
                disque(x - 0.08, 0.88, 0.045, blanc)
        if genre == "orage":
            d.polygon([n * v for v in (0.54, 0.5, 0.36, 0.78, 0.49, 0.78, 0.42, 0.98, 0.66, 0.69, 0.52, 0.69, 0.62, 0.5)], fill=jaune)
    return im.resize((cote, cote), Image.LANCZOS)


class Plan:
    """Une disposition de la fenetre, en unites de dessin mises a l'echelle ensuite.
    a : coin du bloc azimut, correspondant, commandes (358 de haut).
    b : coin du bloc STOP et memoires (292 de haut). Absents dans les petites vues.
    el : coin de l'ecran d'elevation, s'il y en a un."""

    def __init__(self, nom, l, h, cx, cy, a=None, b=None, rayon=300, compact=None, el=None):
        self.nom, self.l, self.h, self.cx, self.cy, self.a, self.b = nom, l, h, cx, cy, a, b
        self.rayon = rayon                  # disque de la carte
        self.el = el
        self.compact = compact              # coins : azimut, saisie, liens, STOP et memoires

    def echelle(self, l, h):
        return min(l / self.l, h / self.h)


LARGE = Plan("large", 1180, 780, 396, 424, (796, 76), (796, 446))
LARGE_EL = Plan("large", 1578, 780, 396, 424, (1194, 76), (1194, 446), el=(784, 76))
HAUT = Plan("haut", 760, 1160, 380, 424, (16, 786), (388, 786))
MINI_LARGE = Plan("mini large", 984, 700, 350, 350)
MINI_HAUT = Plan("mini haut", 700, 830, 350, 350)


COLONNE = Plan("colonne", 440, 848, 220, 212, rayon=180,
               compact=((12, 432), (228, 438), (12, 554), (8, 576)))


# La meme avec l'ecran d'elevation (284 x 272) sous la carte
COLONNE_EL = Plan("colonne", 440, 1136, 220, 212, rayon=180, el=(78, 430),
                  compact=((12, 720), (228, 726), (12, 842), (8, 864)))


def plan_bandeau(l, h, elevation=False):
    """Fenetre large et basse : la carte grandit si la hauteur le permet."""
    plus = 300 if elevation else 0          # place de l'ecran d'elevation, apres la carte
    H = min(430, max(300, (656 + plus) / max(0.1, l / h - 1)))
    rayon, y, x = (H - 56) / 2, (H - 300) / 2, H + 4 + plus
    return Plan("bandeau", H + 656 + plus, H, H / 2, H / 2, rayon=rayon,
                compact=((x, y + 20), (x, y + 150), (x, y + 274), (x + 220, y + 19)),
                el=(H + 6, y + 14) if elevation else None)


def choisir_plan(l, h, elevation=False):
    """La disposition la plus lisible pour cette taille de fenetre."""
    p = max((LARGE_EL,) if elevation else (LARGE, HAUT), key=lambda q: q.echelle(l, h))
    if p.echelle(l, h) < 0.62:              # trop petit : textes et boutons ramasses
        p = max((plan_bandeau(l, h, elevation), COLONNE_EL if elevation else COLONNE), key=lambda q: q.echelle(l, h))
    if p.echelle(l, h) < 0.55:              # minuscule : carte, azimut et STOP seulement
        p = max((MINI_LARGE, MINI_HAUT), key=lambda q: q.echelle(l, h))
    return p


MARGE = 14                              # autour du disque, pour la lueur de l'aiguille
VILLES = [
    (40.7, -74), (34, -118.2), (41.9, -87.6), (29.8, -95.4), (19.4, -99.1), (-23.5, -46.6),
    (-34.6, -58.4), (4.7, -74), (-12, -77), (51.5, 0), (48.9, 2.4), (40.4, -3.7), (52.5, 13.4),
    (41.9, 12.5), (55.8, 37.6), (41, 29), (30, 31.2), (6.5, 3.4), (-26.2, 28), (-1.3, 36.8),
    (25.2, 55.3), (19.1, 72.9), (28.6, 77.2), (22.6, 88.4), (13.7, 100.5), (1.3, 103.8),
    (-6.2, 106.8), (31.2, 121.5), (39.9, 116.4), (22.3, 114.2), (37.6, 127), (35.7, 139.7),
    (34.7, 135.5), (14.6, 121), (43.7, -79.4), (25.8, -80.2), (47.6, -122.3), (45.5, -73.6),
    (33.6, -7.6), (59.3, 18), (50.1, 14.4), (47.5, 19), (35.7, 51.4), (24.7, 46.7), (55, 82.9),
    (56.8, 60.6), (-33.9, 18.4), (-31.9, 115.9), (-33.9, 151.2), (-37.8, 145), (-21, 55.5),
]
VENTS = ("Nord", "Nord-nord-est", "Nord-est", "Est-nord-est", "Est", "Est-sud-est", "Sud-est",
         "Sud-sud-est", "Sud", "Sud-sud-ouest", "Sud-ouest", "Ouest-sud-ouest", "Ouest",
         "Ouest-nord-ouest", "Nord-ouest", "Nord-nord-ouest")


def polaire(c, cap, rayon):
    a = math.radians(cap)
    return c + rayon * math.sin(a), c - rayon * math.cos(a)


def rond(c, rayon):
    return c - rayon, c - rayon, c + rayon, c + rayon


def contour(d, boite, rayon, forme, **traits):
    """Trace un bouton de cette forme dans la boite. rayon : celui des coins arrondis."""
    x0, y0, x1, y1 = boite
    h = y1 - y0
    if forme == "Pointu":
        c, p = (y0 + y1) / 2, h * 0.3
        d.polygon([(x0, c), (x0 + p, y0), (x1 - p, y0), (x1, c), (x1 - p, y1), (x0 + p, y1)], **traits)
    else:
        d.rounded_rectangle(boite, h / 2 if forme in ("Pastille", "Rond") else h * 0.03 if forme == "Droit"
                            else rayon, **traits)


def rectangle(l, h, rayon, fond, bord=None, forme="Arrondi"):
    """Rectangle arrondi (ou autre forme) aux bords lisses. Couleurs (r, v, b, opacite)."""
    n = 3
    im = Image.new("RGBA", (l * n, h * n), fond[:3] + (0,))
    contour(ImageDraw.Draw(im), (0, 0, l * n - 1, h * n - 1), rayon * n, forme, fill=fond,
            outline=bord, width=n if bord else 0)
    return im.resize((l, h), Image.LANCZOS)


SEGMENTS = {"0": "abcdef", "1": "bc", "2": "abged", "3": "abgcd", "4": "fgbc", "5": "afgcd",
            "6": "afgedc", "7": "abc", "8": "abcdefg", "9": "abcdfg", "-": "g"}


def chiffres_digitaux(texte, h, couleur, eteint):
    """'287°' en segments, comme un afficheur de station. h : hauteur en pixels."""
    n = 4
    H, ep = h * n, h * n * 0.115
    w, pas = H * 0.52, H * 0.52 + H * 0.24
    chiffres = texte.rstrip("°")
    penche = H * 0.09
    im = Image.new("RGBA", (round(len(chiffres) * pas + H * 0.36 + penche), round(H)), couleur + (0,))
    d = ImageDraw.Draw(im)
    haut, bas, milieu, g = ep / 2 + 1, H - ep / 2 - 1, H / 2, ep * 0.62

    def segment(x1, y1, x2, y2, teinte):
        """Un baton pointu aux deux bouts, legerement penche."""
        if y1 == y2:
            pts = [(x1, y1), (x1 + ep / 2, y1 - ep / 2), (x2 - ep / 2, y1 - ep / 2), (x2, y1),
                   (x2 - ep / 2, y1 + ep / 2), (x1 + ep / 2, y1 + ep / 2)]
        else:
            pts = [(x1, y1), (x1 + ep / 2, y1 + ep / 2), (x1 + ep / 2, y2 - ep / 2), (x1, y2),
                   (x1 - ep / 2, y2 - ep / 2), (x1 - ep / 2, y1 + ep / 2)]
        d.polygon([v for x, y in pts for v in (x + penche * (1 - y / H), y)], fill=teinte)

    for i, c in enumerate(chiffres):
        x, X = i * pas + ep / 2 + 1, i * pas + ep / 2 + 1 + w
        places = {"a": (x, haut, X, haut), "g": (x, milieu, X, milieu), "d": (x, bas, X, bas),
                  "f": (x, haut, x, milieu), "b": (X, haut, X, milieu), "e": (x, milieu, x, bas),
                  "c": (X, milieu, X, bas)}
        for nom, (x1, y1, x2, y2) in places.items():
            j = g * 0.35                    # petit jour entre les segments
            zone = (x1 + j, y1, x2 - j, y2) if y1 == y2 else (x1, y1 + j, x2, y2 - j)
            segment(*zone, teinte=couleur + (255 if nom in SEGMENTS.get(c, "") else eteint,))
    q = H * 0.12
    x = len(chiffres) * pas + penche + q
    d.ellipse((x - q, 1, x + q, 1 + 2 * q), outline=couleur + (255,), width=round(ep * 0.62))
    return im.resize((max(1, im.width // n), h), Image.LANCZOS)


def relief(l, h, rayon, couleur, enfonce, epaisseur, bord=None, forme="Arrondi"):
    """Bouton en relief : tranche sombre, face bombee, reflet en haut. bord : contour vif."""
    n = 3
    L, H, E, q = l * n, h * n, epaisseur * n, rayon * n
    im = Image.new("RGBA", (L, H), nuance(couleur, -0.6) + (0,))
    d = ImageDraw.Draw(im)
    contour(d, (0, 0, L - 1, H - 1), q, forme, fill=nuance(couleur, -0.62) + (255,))
    haut, bas = (E, H - n) if enfonce else (0, H - 1 - E)
    masque = Image.new("L", (L, H), 0)
    contour(ImageDraw.Draw(masque), (n // 2, haut, L - 1 - n // 2, bas), q, forme, fill=255)
    k = (-0.22, 0.10) if enfonce else (0.34, -0.20)
    face = ImageOps.colorize(Image.linear_gradient("L").resize((L, max(1, bas - haut + 1))),
                             nuance(couleur, k[0]), nuance(couleur, k[1]), couleur, midpoint=118)
    plein = Image.new("RGB", (L, H), couleur)
    plein.paste(face, (0, haut))
    im.paste(plein, (0, 0), masque)
    reflet = Image.new("RGBA", (L, H), (255, 255, 255, 0))
    dr = ImageDraw.Draw(reflet)
    contour(dr, (2 * n, haut + n, L - 2 * n, bas - n), max(1, q - n), forme,
            outline=(255, 255, 255, 45 if enfonce else 120), width=n)
    fondu = Image.new("L", (L, H), 0)       # le reflet s'efface vers le bas
    fondu.paste(ImageOps.invert(Image.linear_gradient("L")).resize((L, max(1, (bas - haut) // 2))), (0, haut))
    reflet.putalpha(ImageChops.multiply(reflet.getchannel("A"), fondu))
    im.alpha_composite(reflet)
    if bord:
        contour(d, (n // 2, haut, L - 1 - n // 2, bas), q, forme, outline=rvb(bord, 255), width=n)
    return im.resize((l, h), Image.LANCZOS)


def lire_image(nom, mode):
    """Image livree avec le programme. None si elle manque : rien de grave."""
    dossier = getattr(sys, "_MEIPASS", None) or os.path.dirname(os.path.abspath(__file__))
    try:
        with Image.open(os.path.join(dossier, nom)) as im:
            return im.convert(mode)
    except (OSError, ValueError):
        return None


def maillage(n, lat0, lon0, large, haut):
    """Carrelage d'un carre de n pixels pour Image.transform : pour chaque carreau, les coins
    correspondants dans une photo longitude / latitude de large x haut, repetee d'un demi-tour
    de chaque cote. Les carreaux sont plus petits la ou la carte se deforme (poles, antipodes)."""
    a, c, coins, resultat = math.radians(lat0), n / 2, {}, []
    sin0, cos0 = math.sin(a), math.cos(a)

    def source(x, y):
        """(x, y) du dessin -> pixel de la photo."""
        if (x, y) not in coins:
            dx, dy = (x - c) / c, (c - y) / c
            q = math.hypot(dx, dy)
            d = q * math.pi
            u, v = (math.sin(d) * dy / q, math.sin(d) * dx / q) if q else (0.0, 0.0)
            k = math.cos(d)
            lat = math.asin(max(-1.0, min(1.0, k * sin0 + u * cos0)))
            lon = (lon0 + math.degrees(math.atan2(v, k * cos0 - u * sin0)) + 180) % 360 - 180
            coins[x, y] = ((lon / 360 + 1) * large,
                           max(1.0, min(haut - 2.0, (0.5 - lat / math.pi) * haut)))
        return coins[x, y]

    def pres(p, x):
        """Le meme point, a moins d'un demi-tour de x."""
        return p[0] + large * round((x - p[0]) / large), p[1]

    def carreau(x, y, t):
        if math.hypot(max(x - c, c - x - t, 0), max(y - c, c - y - t, 0)) > c:
            return                          # hors du disque
        no = source(x, y)
        so, se, ne = (pres(source(*p), no[0]) for p in ((x, y + t), (x + t, y + t), (x + t, y)))
        if t > 2:
            vrai = pres(source(x + t / 2, y + t / 2), no[0])
            if max(abs(vrai[i] - (no[i] + so[i] + se[i] + ne[i]) / 4) for i in (0, 1)) > 0.7:
                for i, j in ((0, 0), (1, 0), (0, 1), (1, 1)):
                    carreau(x + i * t // 2, y + j * t // 2, t // 2)
                return
        resultat.append(((x, y, x + t, y + t), no + so + se + ne))

    for y in range(0, n, 32):
        for x in range(0, n, 32):
            carreau(x, y, 32)
    return resultat


@functools.lru_cache(maxsize=1)
def projeter_photo(n, lat0, lon0):
    """La Terre vue de l'espace et les lumieres des villes, sur la carte. None sans les photos."""
    photos = lire_image("terre_jour.jpg", "RGB"), lire_image("terre_villes.jpg", "L")
    if None in photos:
        return None
    large = max(512, min(photos[0].width, n * 5 // 4 // 4 * 4))
    haut, cote = large // 2, (n + 31) // 32 * 32
    # Le carrelage deborde a droite et en bas : le centre du disque reste a n / 2.
    mailles, resultat = maillage(n, lat0, lon0, large, haut), []
    for photo in photos:
        photo = photo.resize((large, haut), Image.LANCZOS)
        tour = Image.new(photo.mode, (2 * large, haut))
        for x in (-large // 2, large // 2, large * 3 // 2):
            tour.paste(photo, (x, 0))
        resultat.append(tour.transform((cote, cote), Image.MESH, mailles, Image.BILINEAR).crop((0, 0, n, n)))
    return resultat


def photo_terre(n, lat0, lon0, teinte, theme):
    """La photo satellite dans un carre de n pixels, de jour ou de nuit. None sans les photos."""
    photos = projeter_photo(n, lat0, lon0)
    if photos is None:
        return None
    im, villes = photos
    # Un peu plus clair que la photo : les oceans y sont presque noirs.
    clair = [round(255 * (v / 255) ** 0.72) for v in range(256)]
    if teinte == "nuit":
        im = im.point([round(v * k) for k in (0.25, 0.30, 0.44) for v in clair])
        halo = villes.filter(ImageFilter.GaussianBlur(n / 400)).point([min(255, round(v * 2.2)) for v in range(256)])
        villes = villes.point([min(255, round(v * 1.6)) for v in range(256)])
        im.paste(Image.new("RGB", (n, n), "#ff9d3c"), (0, 0), halo)
        im.paste(Image.new("RGB", (n, n), "#ffe9b8"), (0, 0), villes)
    else:
        im = im.point(clair * 3)
    if theme is THEMES["Rouge nuit"]:       # ce style garde les yeux habitues au noir
        im = ImageOps.colorize(im.convert("L"), "#0b0303", "#ff7a66", "#7a2620")
    return im


def dessiner_terre(rayon, lat0, lon0, terres, frontieres, teinte, theme, photo=False):
    """Le disque de la carte, sans aiguille. photo : vue satellite au lieu du dessin."""
    mer1, mer2, mer3, terre1, terre2, cotes, villes = theme["terre"][teinte]
    n = 2 * rayon * 2
    c, m = n / 2, n / 600               # m : un pixel du dessin d'origine
    degrade = Image.radial_gradient("L")
    bord = max(1, degrade.getpixel((1, 128)))       # 0 au centre, 255 au bord du disque
    degrade = degrade.point([min(255, v * 255 // bord) for v in range(256)]).resize((n, n), Image.BILINEAR)
    im = photo_terre(n, lat0, lon0, teinte, theme) if photo else None
    photo = im is not None
    if photo:
        cotes, villes = "#ffffff", False
    else:
        im = ImageOps.colorize(degrade, mer1, mer3, mer2, midpoint=150)
        masque = Image.new("L", (n, n), 0)
        d = ImageDraw.Draw(masque)
        for couleur, pts, inverse in terres:
            if inverse:
                d.rectangle((0, 0, n, n), fill=255)
            d.polygon([(c + c * x, c + c * y) for x, y in pts], fill=255 if couleur == TERRE else 0)
        sol = ImageOps.colorize(Image.linear_gradient("L").resize((n, n)), terre1, terre2)
        im.paste(sol, (0, 0), masque)

    def calque(couleur, dessin, flou=0):
        q = Image.new("L", (n, n), 0)
        dessin(ImageDraw.Draw(q))
        im.paste(Image.new("RGB", (n, n), couleur), (0, 0),
                 q.filter(ImageFilter.GaussianBlur(flou)) if flou else q)

    def traits(q):
        for t in frontieres:
            q.line([(c + c * x, c + c * y) for x, y in t], fill=(45 if teinte == "nuit" else 75) if photo else 135,
                   width=max(1, round(m * 0.8)))

    points = []
    for lat, lon in VILLES:
        cap, km = cap_distance(lat0, lon0, lat, lon)
        points.append(tuple(v + c - c for v in polaire(c, cap, c * km / (6371 * math.pi))))

    def disques(rayon_, force):
        def f(q):
            for x, y in points:
                q.ellipse((x - rayon_, y - rayon_, x + rayon_, y + rayon_), fill=force)
        return f

    def grille(q):
        for km in (5000, 10000, 15000):
            q.ellipse(rond(c, c * km / (6371 * math.pi)), outline=36, width=max(1, round(m)))
        for a in range(0, 360, 30):
            q.line((c, c) + polaire(c, a, c), fill=36, width=max(1, round(m)))

    calque(cotes, traits)
    if villes:
        calque("#ffc760", disques(6 * m, 105), 2.6 * m)
        calque("#ffe7ae", disques(1.6 * m, 255))
    calque("#ffffff" if photo else theme["grad"] if not theme["metal"] else "#5b4625", grille)
    im.paste(Image.new("RGB", (n, n), "#000000"), (0, 0),
             degrade.point([int(max(0, v - 184) * (0.4 if photo or theme["metal"] or theme is THEMES["Clair"] else
                                                      1 if teinte == "jour" else 2)) for v in range(256)]))
    return im.resize((2 * rayon, 2 * rayon), Image.LANCZOS)


def disque_lisse(rayon):
    q = Image.new("L", (4 * rayon, 4 * rayon), 0)
    ImageDraw.Draw(q).ellipse((0, 0, 4 * rayon - 1, 4 * rayon - 1), fill=255)
    return q.resize((2 * rayon, 2 * rayon), Image.LANCZOS)


def preparer_logo(chemin):
    """Garde une copie de l'image de l'OM a cote du programme."""
    with Image.open(chemin) as im:
        im = ImageOps.exif_transpose(im).convert("RGBA")
    im.thumbnail((1600, 1600), Image.LANCZOS)
    im.save(FICHIER_LOGO)


def dessiner_logo(rayon, taille):
    """Le logo de l'OM dans le disque. A 100 %, il remplit juste le cercle."""
    n = 2 * rayon
    degrade = Image.radial_gradient("L")
    bord = max(1, degrade.getpixel((1, 128)))
    degrade = degrade.point([min(255, v * 255 // bord) for v in range(256)]).resize((n, n), Image.BILINEAR)
    fond = ImageOps.colorize(degrade, "#16366e", "#050a1c")
    with Image.open(FICHIER_LOGO) as im:
        im = im.convert("RGBA")
    k = n * taille / 100 / min(im.size)
    im = im.resize((max(1, round(im.width * k)), max(1, round(im.height * k))), Image.LANCZOS)
    fond.paste(im, ((n - im.width) // 2, (n - im.height) // 2), im)
    return fond


def vecteur(lat, lon):
    a, b = math.radians(lat), math.radians(lon)
    return math.cos(a) * math.cos(b), math.cos(a) * math.sin(b), math.sin(a)


class LigneGrise:
    """Jour et nuit sur la carte. Les images sont faites une fois, puis melangees."""
    MAILLE = 160

    def __init__(self, rayon, lat0, lon0, terres, frontieres, theme, photo=False):
        self.rayon, self.lat0, self.lon0 = rayon, lat0, lon0
        self.jour = dessiner_terre(rayon, lat0, lon0, terres, frontieres, "jour", theme, photo)
        self.nuit = dessiner_terre(rayon, lat0, lon0, terres, frontieres, "nuit", theme, photo)
        self.disque = disque_lisse(rayon)
        # Direction de chaque maille de la carte dans l'espace
        a, b = math.radians(lat0), math.radians(lon0)
        haut = vecteur(lat0, lon0)
        nord = -math.sin(a) * math.cos(b), -math.sin(a) * math.sin(b), math.cos(a)
        est = -math.sin(b), math.cos(b), 0.0
        self.axes, m, self.mailles = (haut, nord, est), self.MAILLE, []
        for j in range(m):
            y = 1 - 2 * (j + 0.5) / m
            for i in range(m):
                x = 2 * (i + 0.5) / m - 1
                q = math.hypot(x, y)
                d = min(1.0, q) * math.pi
                k, u, v = math.cos(d), math.sin(d) * y / (q or 1), math.sin(d) * x / (q or 1)
                self.mailles.append((k * haut[0] + u * nord[0] + v * est[0],
                                     k * haut[1] + u * nord[1] + v * est[1],
                                     k * haut[2] + u * nord[2] + v * est[2]))

    def dessiner(self, base, e, soleil=None):
        """Pose le jour, la nuit, la ligne et le soleil sur une copie de 'base'."""
        lat, lon = soleil or point_solaire()
        sx, sy, sz = vecteur(lat, lon)
        # Nuit complete quand le soleil est a 12 degres sous l'horizon
        profil = [max(0, min(255, round(255 * (0.02 - (k / 500 - 1)) / 0.23))) for k in range(1001)]
        masque = Image.new("L", (self.MAILLE, self.MAILLE))
        masque.putdata([profil[int((x * sx + y * sy + z * sz + 1) * 500)] for x, y, z in self.mailles])
        n, im = 2 * self.rayon, base.copy()
        melange = Image.composite(self.nuit, self.jour, masque.resize((n, n), Image.BICUBIC))
        im.paste(melange, (MARGE, MARGE), self.disque)
        # La ligne : tous les points ou le soleil se leve ou se couche
        N = 4 * self.rayon
        calque = Image.new("RGBA", (N, N), (255, 176, 74, 0))
        d, c, u = ImageDraw.Draw(calque), N / 2, 2 * e
        p = vecteur(lat - 90 if lat > 0 else lat + 90, lon)
        w = (sy * p[2] - sz * p[1], sz * p[0] - sx * p[2], sx * p[1] - sy * p[0])
        avant = None
        for k in range(721):
            a = math.radians(k / 2)
            v = [math.cos(a) * p[i] + math.sin(a) * w[i] for i in range(3)]
            h, no, es = (sum(v[i] * axe[i] for i in range(3)) for axe in self.axes)
            q = math.acos(max(-1, min(1, h))) / math.pi * c
            t = math.hypot(no, es) or 1
            point = (c + q * es / t, c - q * no / t)
            if avant and math.dist(avant, point) < c / 4:
                d.line(avant + point, fill=(255, 176, 74, 235), width=max(2, round(1.8 * u)))
            avant = point
        cap, km = cap_distance(self.lat0, self.lon0, lat, lon)
        x, y = polaire(c, cap, c * km / (6371 * math.pi))
        for a in range(0, 360, 45):
            dx, dy = math.cos(math.radians(a)), math.sin(math.radians(a))
            d.line((x + 9 * u * dx, y + 9 * u * dy, x + 13 * u * dx, y + 13 * u * dy),
                   fill=(255, 214, 92, 255), width=max(2, round(2 * u)))
        d.ellipse((x - 6.5 * u, y - 6.5 * u, x + 6.5 * u, y + 6.5 * u), fill=(255, 214, 92, 255))
        calque = calque.resize((n, n), Image.LANCZOS)
        im.paste(calque, (MARGE, MARGE), calque)
        return im


def roue(cote, couleurs):
    """Carre ou les couleurs se suivent en tournant autour du centre."""
    n, k = 256, len(couleurs)
    im = Image.new("RGB", (n, n))
    d = ImageDraw.Draw(im)
    for a in range(0, 360, 2):
        i, part = divmod(a / 360 * k, 1)
        c1, c2 = rvb(couleurs[int(i)]), rvb(couleurs[(int(i) + 1) % k])
        d.pieslice((-n, -n, 2 * n, 2 * n), a - 90, a - 87,
                   fill=tuple(round(u + (v - u) * part) for u, v in zip(c1, c2)))
    return im.resize((cote, cote), Image.BICUBIC)


def dessiner_fond(plan, l, h, e, ox, oy, lat0, lon0, terres, frontieres, theme, photo=False, satellite=False):
    """Tout ce qui ne bouge pas : ciel, Terre, graduations, cadres de droite."""
    g = Image.radial_gradient("L").resize((int(l * 2.2), int(h * 2.2)), Image.BILINEAR)
    x, y = int(l * (1.1 - 0.33)), int(h * (1.1 - 0.55))
    im = ImageOps.colorize(g.crop((x, y, x + l, y + h)), theme["ciel"][0], theme["ciel"][2],
                           theme["ciel"][1], midpoint=120)
    d, hasard = ImageDraw.Draw(im), random.Random(4)
    for _ in range(int(l * h / 3600) if theme["etoiles"] else 0):
        x, y, v = hasard.randrange(l), hasard.randrange(h), hasard.randrange(50, 190)
        t = 1 if hasard.random() < 0.15 else 0
        d.rectangle((x, y, x + t, y + t), fill=(v, v, min(255, v + 25)))
    petit = 0.5 if plan.compact else 1
    rayon, cx, cy = round(plan.rayon * e), round(ox + plan.cx * e), round(oy + plan.cy * e)
    # Lueur, puis le disque
    b = round((plan.rayon + 60) * e)
    q = Image.new("L", (2 * b, 2 * b), 0)
    ImageDraw.Draw(q).ellipse(rond(b, rayon + 3 * e), fill=165)
    arc = theme.get("arc")
    im.paste(roue(2 * b, arc) if arc else Image.new("RGB", q.size, theme["lueur"]), (cx - b, cy - b),
             q.filter(ImageFilter.GaussianBlur(15 * e)))
    im.paste(dessiner_terre(rayon, lat0, lon0, terres, frontieres, "seule", theme, photo), (cx - rayon, cy - rayon),
             disque_lisse(rayon))
    if theme["metal"]:                      # couronne de metal brosse, comme un vrai cadran
        b = round((plan.rayon + 19 * (0.6 if plan.compact else 1)) * e)
        reflet = Image.linear_gradient("L").resize((2 * b, 2 * b)).rotate(35, Image.BILINEAR)
        metal = ImageOps.colorize(reflet, "#efeae0", "#4e4943", "#9a938a")
        q, dq = Image.new("L", (4 * b, 4 * b), 0), None
        dq = ImageDraw.Draw(q)
        dq.ellipse((0, 0, 4 * b - 1, 4 * b - 1), fill=255)
        dq.ellipse(rond(2 * b, 2 * rayon), fill=0)
        im.paste(metal, (cx - b, cy - b), q.resize((2 * b, 2 * b), Image.LANCZOS))
    # Cercle et graduations
    b = round((plan.rayon + 24) * e)
    q = Image.new("RGBA", (4 * b, 4 * b), rvb(theme["cercle"], 0))
    dq, c, u = ImageDraw.Draw(q), 2 * b, 2 * e
    dq.ellipse(rond(c, 2 * rayon + u), outline=rvb(theme["cercle"], 255), width=max(2, round(1.6 * u)))
    for a in range(0, 360, 5):
        long_ = petit * (14 if a % 30 == 0 else 8 if a % 10 == 0 else 5)
        dq.line(polaire(c, a, 2 * rayon + 4 * u) + polaire(c, a, 2 * rayon + (4 + long_) * u),
                fill=rvb("#1d1813" if theme["metal"] else theme["grad"] if a % 30 == 0
                         else theme["petit_grad"], 255),
                width=max(2, round((2 if a % 30 == 0 else 1) * u)))
    q = q.resize((2 * b, 2 * b), Image.LANCZOS)
    im.paste(roue(2 * b, arc) if arc else q, (cx - b, cy - b), q)
    cadres, champs = [], []                 # x, y, largeur, hauteur
    if plan.a:
        ax, ay = plan.a
        cadres += [(ax, ay, DL, 176), (ax, ay + 188, DL, 112)]
        champs.append((ax + 20, ay + 224, 150, 38))
    if plan.el:
        ax, ay = plan.el
        cadres += [(ax, ay, 384, 446), (ax, ay + 458, 384, 76)] if plan.a else [(ax, ay, 284, 272)]
        if not satellite:
            champs.append((ax + 64, ay + 476, 176, 40) if plan.a else (ax + 66, ay + 224, 80, 36))
        elif plan.a:                        # choix du satellite, prochains passages
            cadres.append((ax, ay + 548, 384, 114))
            champs.append((ax + 16, ay + 476, 168, 42))
    if theme.get("neon") and cadres:        # halo autour des cadres
        q = Image.new("L", (l, h), 0)
        for x, y, large, haut in cadres:
            ImageDraw.Draw(q).rounded_rectangle((ox + x * e, oy + y * e, ox + (x + large) * e, oy + (y + haut) * e),
                                                16 * e, outline=200, width=max(2, round(3 * e)))
        im.paste(Image.new("RGB", (l, h), theme["lueur"]), (0, 0), q.filter(ImageFilter.GaussianBlur(5 * e)))
    for liste, r_, fond, bord in ((cadres, 16, rvb(theme["carte"], 200), "bord"),
                                  (champs, 10, rvb(theme["champ"], 255), "champ_bord")):
        for x, y, large, haut in liste:
            q = rectangle(round(large * e), round(haut * e), round(r_ * e), fond, rvb(theme[bord], 255))
            im.paste(q, (round(ox + x * e), round(oy + y * e)), q)
    return im


def trace_aiguille(style, couleur, d, c, az, rayon, u):
    """Dessine l'aiguille et rend les traits a faire briller : [(x1, y1, x2, y2, largeur)]."""
    a = math.radians(az)
    s, k = math.sin(a), -math.cos(a)

    def p(long_, cote=0.0):                 # le long de l'aiguille, puis vers sa droite
        return c + long_ * s - cote * k, c + long_ * k + cote * s

    def poly(points, teinte):
        d.polygon([v for q in points for v in p(*q)], fill=teinte)

    def pastille(long_, r_, teinte):
        x, y = p(long_)
        d.ellipse((x - r_, y - r_, x + r_, y + r_), fill=teinte)

    vif = couleur + (255,)
    clair = tuple((v + 2 * 255) // 3 for v in couleur) + (255,)
    sombre = tuple(v * 55 // 100 for v in couleur) + (255,)
    noir, blanc = (12, 16, 30, 255), (255, 255, 255, 255)
    bout = rayon - 10 * u
    if style == "Lumineuse":
        poly([(0, -1.9 * u), (bout - 14 * u, -1.2 * u), (bout + 8 * u, 0), (bout - 14 * u, 1.2 * u),
              (0, 1.9 * u)], clair)
        return [(p(0) + p(bout + 4 * u), 4), (p(0.55 * bout) + p(bout + 4 * u), 3)]
    if style == "Flèche":
        poly([(0, -3.4 * u), (bout - 24 * u, -3.4 * u), (bout - 24 * u, 3.4 * u), (0, 3.4 * u)], vif)
        poly([(bout + 5 * u, 0), (bout - 28 * u, -13 * u), (bout - 21 * u, 0), (bout - 28 * u, 13 * u)], vif)
        pastille(0, 4.5 * u, vif)
        return [(p(0) + p(bout), 5)]
    if style == "Classique":
        ombre = (0, 0, 0, 110)
        poly([(bout + 3 * u, 4 * u), (0, 12 * u), (0, -4 * u)], ombre)
        poly([(bout + 5 * u, 0), (0, 7.5 * u), (-46 * u, 3 * u), (-46 * u, -3 * u), (0, -7.5 * u)], (222, 228, 240, 255))
        poly([(bout + 5 * u, 0), (0, 0), (0, -6.5 * u)], vif)
        poly([(bout + 5 * u, 0), (0, 0), (0, 6.5 * u)], sombre)
        pastille(0, 8.5 * u, (58, 66, 86, 255))
        pastille(0, 7 * u, (196, 204, 220, 255))
        pastille(0, 2 * u, (58, 66, 86, 255))
        return []
    if style == "Boussole":
        q = rayon * 0.80
        for sens, t1, t2 in ((1, vif, sombre), (-1, (236, 240, 250, 255), (165, 174, 196, 255))):
            poly([(sens * q, 0), (0, 0), (0, -15 * u * sens)], t1)
            poly([(sens * q, 0), (0, 0), (0, 15 * u * sens)], t2)
        pastille(0, 4 * u, noir)
        pastille(0, 2.2 * u, blanc)
        poly([(rayon - 3 * u, 0), (rayon - 15 * u, -5 * u), (rayon - 15 * u, 5 * u)], vif)
        return []
    if style == "Laser":
        d.line(p(0) + p(rayon - 2 * u), fill=clair, width=max(2, round(1.6 * u)))
        return [(p(0) + p(rayon - 2 * u), 7), (p(0) + p(rayon - 2 * u), 3)]
    if style == "Yagi":
        d.line(p(0) + p(bout), fill=(255, 255, 255, 150), width=max(2, round(1.4 * u)))
        longueur = min(0.62 * rayon, 190 * u)
        poly([(-10 * u, -2.6 * u), (longueur, -2.6 * u), (longueur, 2.6 * u), (-10 * u, 2.6 * u)], vif)
        for part, demi in ((-0.04, 46), (0.22, 41), (0.48, 37), (0.74, 34), (1.0, 31)):
            q = part * longueur
            demi = demi * longueur / 190
            poly([(q - 2 * u, -demi), (q + 2 * u, -demi), (q + 2 * u, demi), (q - 2 * u, demi)], clair)
        pastille(0.22 * longueur, 3 * u, noir)
        poly([(bout + 6 * u, 0), (bout - 12 * u, -7 * u), (bout - 12 * u, 7 * u)], vif)
        return [(p(0) + p(longueur), 6)]
    # Faisceau : un pinceau de lumiere qui s'ouvre vers le bord
    calques = 9
    for i in range(calques):
        demi = 15 * (1 - i / calques)
        bords = [polaire(c, az + v * demi / 6, rayon - 2 * u) for v in range(-6, 7)]
        d.polygon([v for q in [(c, c)] + bords for v in q],
                  fill=tuple(min(255, v + 9 * i) for v in couleur) + (70 + 20 * i,))
    return []


class CadranElevation:
    """Quart de cercle (0 a 90 degres) ou demi-cercle (0 a 180), 0 a droite, comme l'antenne
    vue de cote. Le decor est dessine une fois ; dessiner() y ajoute l'aiguille."""

    def __init__(self, rayon, reglages, theme):
        self.rayon, self.theme, self.fin = rayon, theme, 180 if reglages["el_max"] > 90 else 90
        self.marge = m = max(4, rayon // 14)
        self.px, self.py = m + (rayon if self.fin == 180 else 0), m + rayon       # pivot
        self.taille = self.px + rayon + m, rayon + 2 * m
        self.vue = None
        k = 3
        im = Image.new("RGBA", (self.taille[0] * k, self.taille[1] * k), (0, 0, 0, 0))
        d, trait, boite = ImageDraw.Draw(im), max(k, round(rayon * k / 130)), self.boite(rayon, k)
        d.pieslice(boite, -self.fin, 0, fill=rvb(theme["champ"], 255))
        for a, b in ((0, reglages["el_min"]), (reglages["el_max"], self.fin)):      # hors limites
            if b > a:
                d.pieslice(boite, -b, -a, fill=rvb(theme["stop"], 70))
        gros, petit = (15, 5) if rayon > 60 else (30, 10)
        for a in range(0, self.fin + 1, petit):
            grand = a % gros == 0
            d.line(self.point(a, rayon * (0.87 if grand else 0.94), k) + self.point(a, rayon, k),
                   fill=rvb(theme["grad" if grand else "petit_grad"], 255), width=trait * (2 if grand else 1))
        arc = theme.get("arc")
        for i in range(self.fin if arc else 1):                 # multicolore : degre par degre
            if arc:
                n, t = divmod(i / self.fin * (len(arc) - 1), 1)
                a, b = rvb(arc[int(n)]), rvb(arc[int(n) + 1])
                teinte = tuple(round(v + (w - v) * t) for v, w in zip(a, b)) + (255,)
                d.arc(boite, -i - 1.3, -i, fill=teinte, width=trait * 2)
            else:
                d.arc(boite, -self.fin, 0, fill=rvb(theme["cercle"], 255), width=trait * 2)
        d.line(self.point(self.fin, rayon, k) + self.point(0, 0, k) + self.point(0, rayon, k),
               fill=rvb(theme["bord"], 255), width=trait)
        self.decor = im.resize(self.taille, Image.LANCZOS)

    def boite(self, r_, k):
        return tuple(v * k for v in (self.px - r_, self.py - r_, self.px + r_, self.py + r_))

    def point(self, angle, r_, k=1):
        a = math.radians(angle)
        return (self.px + r_ * math.cos(a)) * k, (self.py - r_ * math.sin(a)) * k

    def dessiner(self, el, vise, couleur):
        if el is None:
            return self.decor
        k, rayon = 2, self.rayon
        el = min(self.fin, max(0, el))
        im = Image.new("RGBA", (self.taille[0] * k, self.taille[1] * k), rvb(couleur, 0))
        d, trait = ImageDraw.Draw(im), max(k, round(rayon * k / 75))
        if el:
            d.pieslice(self.boite(rayon * 0.8, k), -el, 0, fill=rvb(couleur, 60))
        if vise is not None:
            d.line(self.point(0, 0, k) + self.point(vise, rayon * 0.84, k), fill=rvb(self.theme["discret"], 255),
                   width=max(k, trait // 2))
        d.line(self.point(0, 0, k) + self.point(el, rayon * 0.93, k), fill=rvb(couleur, 255), width=trait)
        for r_, teinte in ((max(3, rayon / 38), couleur), (rayon / 80, self.theme["texte"])):
            d.ellipse(self.boite(r_, k), fill=teinte)
        return Image.alpha_composite(self.decor, im.resize(self.taille, Image.LANCZOS))


def epingle(d, x, y, h, couleur):
    """Une epingle de carte : sa pointe est exactement sur (x, y)."""
    q = h * 0.36
    cy = y - h + q
    contour = []
    for a in range(-50, 231, 10):           # le rond, ouvert vers le bas
        b = math.radians(a)
        contour.append((x + q * math.cos(b), cy - q * math.sin(b)))
    ombre = [(px, py) for px, py in contour] + [(x, y)]
    d.polygon([v for pt in ombre for v in pt], fill=couleur, outline=(10, 16, 34, 255),
              width=max(1, round(h * 0.055)))
    d.ellipse((x - q * 0.42, cy - q * 0.42, x + q * 0.42, cy + q * 0.42), fill=(255, 255, 255, 255))


def marquer_station(d, c, u, genre, couleur, pivot):
    """Ma station, au centre. pivot : l'aiguille a deja son axe dessine."""
    blanc, sombre = (255, 255, 255, 255), (10, 16, 34, 255)
    if genre == "Épingle":
        epingle(d, c, c, 25 * u, couleur + (255,))
    elif genre == "Antenne":                # un petit pylone et ses ondes
        h, l = 24 * u, 6 * u
        sommet = (c, c - h)
        for teinte, large in ((sombre, 3.6), (blanc, 1.5)):
            w = max(1, round(large * u))
            d.line((c - l, c) + sommet + (c + l, c), fill=teinte, width=w)
            for k in (0.3, 0.6):
                d.line((c - l * (1 - k), c - h * k, c + l * (1 - k), c - h * k), fill=teinte, width=w)
            for q in (6 * u, 10.5 * u):
                for debut in (-42, 138):
                    d.arc((c - q, sommet[1] - q, c + q, sommet[1] + q), debut, debut + 84,
                          fill=teinte, width=w)
        d.ellipse((c - 2.2 * u, sommet[1] - 2.2 * u, c + 2.2 * u, sommet[1] + 2.2 * u),
                  fill=couleur + (255,))
    elif genre == "Point" and not pivot:
        d.ellipse(rond(c, 3.6 * u), fill=sombre)
        d.ellipse(rond(c, 2.5 * u), fill=blanc)
    elif genre == "Viseur" and not pivot:   # un cercle fin, quatre traits, un point
        for teinte, large, bord in ((sombre, 3.0, 0.8), (blanc, 1.3, 0)):
            w = max(1, round(large * u))
            d.ellipse(rond(c, (6 + bord) * u), outline=teinte, width=w)
            for a in range(0, 360, 90):
                d.line(polaire(c, a, (6 - bord) * u) + polaire(c, a, (10.5 + bord) * u), fill=teinte, width=w)
        d.ellipse(rond(c, 1.7 * u), fill=blanc)


def dessiner_aiguille(base, e, r, dx, taille, style, couleurs, marque="Viseur"):
    """Ajoute au disque l'aiguille, celle de l'autre antenne, la cible, le correspondant
    et les limites. couleurs : antenne 1, antenne 2."""
    couleur, seconde = couleurs if r.antenne == 1 else couleurs[::-1]
    im, n = base.copy(), base.size[0]
    N = 2 * n
    c, u, rayon = n, 2 * e, 2 * round(taille * e)
    calque = Image.new("RGBA", (N, N), (255, 242, 204, 0))
    d = ImageDraw.Draw(calque)
    if r.az is not None and r.reglages["ouverture"]:
        q, demi = Image.new("L", (n, n), 0), r.reglages["ouverture"] / 2
        ImageDraw.Draw(q).pieslice(rond(n / 2, rayon / 2 - 1), r.az - demi - 90, r.az + demi - 90, fill=42)
        if style != "Faisceau":
            im.paste(Image.new("RGB", (n, n), couleur), (0, 0), q)
    bas, haut = limites_rotor(r.reglages)
    dec = r.decalage()
    if haut - bas < 360:                    # secteur interdit
        d.arc(rond(c, rayon - 2 * u), haut + dec - 90, bas + dec + 270, fill=(216, 52, 79, 255),
              width=round(5 * u))
    if dx:
        q = rayon * dx["km"] / (6371 * math.pi)
        x, y = polaire(c, dx["court"], q)
        debut, fin = (q, rayon) if dx["long"] else (0, q)
        segments = [(dx["court"], debut, fin)] + ([(dx["court"] + 180, 0, rayon)] if dx["long"] else [])
        for cap, a, b in segments:
            while a < b:
                d.line(polaire(c, cap, a) + polaire(c, cap, min(b, a + 7 * u)),
                       fill=(255, 122, 184, 255), width=round(1.4 * u))
                a += 12 * u
        epingle(d, x, y, 21 * u, (255, 96, 168, 255))
    if r.cap_vise is not None:
        a = math.radians(r.cap_vise)        # un curseur sur le bord, pointe vers le centre
        s, k = math.sin(a), -math.cos(a)
        d.polygon([v for q, w in ((rayon - 17 * u, 0), (rayon - 2 * u, -7 * u), (rayon - 6 * u, 0),
                                  (rayon - 2 * u, 7 * u)) for v in (c + q * s - w * k, c + q * k + w * s)],
                  fill=(95, 212, 255, 255), outline=(10, 16, 34, 255), width=max(1, round(0.9 * u)))

    def poser(az, teinte, dessin, force):
        halo = trace_aiguille(style, teinte, dessin, c, az, rayon, u * min(1, 0.5 + taille / 600))
        if halo:
            q = Image.new("L", (n // 2, n // 2), 0)
            dq = ImageDraw.Draw(q)
            for trait, large in halo:
                dq.line([v / 4 for v in trait], fill=force, width=max(1, round(large * e)))
            q = q.filter(ImageFilter.GaussianBlur(3 * e)).resize((n, n), Image.BILINEAR)
            im.paste(Image.new("RGB", (n, n), teinte), (0, 0), q)

    if r.az_autre is not None:              # l'autre antenne, un peu effacee
        autre = Image.new("RGBA", (N, N), seconde + (0,))
        poser(r.az_autre, seconde, ImageDraw.Draw(autre), 120)
        autre = autre.resize((n, n), Image.LANCZOS)
        im.paste(autre, (0, 0), autre.getchannel("A").point([v * 65 // 100 for v in range(256)]))
    if r.az is not None:
        poser(r.az, couleur, d, 240)
    marquer_station(d, c, u * min(1, 0.6 + taille / 750), marque, couleur,
                    r.az is not None and style in ("Classique", "Boussole"))
    calque = calque.resize((n, n), Image.LANCZOS)
    im.paste(calque, (0, 0), calque)
    return im


# --------------------------------------------------------- Fenetre principale
def colorer_titre(fenetre, fond, texte):
    """Barre de titre de la couleur de la fenetre (Windows 11), ou seulement sombre ou claire
    (Windows 10).  Ailleurs la barre appartient au systeme. -> vrai si la couleur est prise."""
    if os.name != "nt":
        return False
    import ctypes
    try:
        fenetre.update_idletasks()
        poignee = ctypes.c_void_p(ctypes.windll.user32.GetParent(ctypes.c_void_p(fenetre.winfo_id())))

        def regler(attribut, valeur):
            v = ctypes.c_int(valeur)
            return ctypes.windll.dwmapi.DwmSetWindowAttribute(poignee, attribut, ctypes.byref(v), 4) == 0

        r, v, b = rvb(fond)[:3]
        sombre = int(r * 0.3 + v * 0.59 + b * 0.11 < 128)
        if not regler(20, sombre):              # 19 sur les premiers Windows 10
            regler(19, sombre)
        prise = True
        for attribut, couleur in ((34, fond), (35, fond), (36, texte)):     # bord, fond, texte
            r, v, b = rvb(couleur)[:3]
            prise = regler(attribut, r | v << 8 | b << 16) and prise
        return prise
    except (AttributeError, OSError):           # Windows 7
        return False


class Dessin:
    """Textes et boutons dessines sur une toile. Il faut : toile, images, config_, et la place du
    dessin (e : echelle, ox et oy : coin)."""

    def police(self, taille, gras=False, famille=POLICE_TEXTE):
        return (famille, -max(8, round(taille * self.e)), "bold" if gras else "normal")

    def texte(self, x, y, texte, taille, couleur, gras=False, ancre="w", marque="", largeur=0,
              police=POLICE_TEXTE):
        return self.toile.create_text(
            self.ox + x * self.e, self.oy + y * self.e, text=tr(texte) if texte else "", fill=couleur, anchor=ancre,
            font=self.police(taille, gras, police), tags=marque, width=round(largeur * self.e))

    def placer_vent(self, x, y, taille, largeur, ancre="w"):
        """La place des rafales, ecrites ensuite par rafraichir_ecran(). Le bandeau les a dans
        sa barre de titre, et les toutes petites fenetres sur la ligne du bas."""
        self.texte(x, y, "", taille, self.T["discret"], True, ancre, "vent")
        self.place_vent = taille, largeur

    def tenir(self, texte, taille, largeur, gras=True):
        """Taille de police reduite s'il le faut pour tenir dans 'largeur' (autres langues)."""
        if not texte:
            return taille
        mesure = tkfont.Font(self, font=self.police(taille, gras)).measure(tr(texte)) / self.e
        return taille if mesure <= largeur else max(7.5, taille * largeur / mesure)

    def t_fin(self, element):
        """Bord droit d'un texte, en unites du dessin."""
        return (self.toile.bbox(element)[2] - self.ox) / self.e

    def lien(self, x, y, texte, action, ancre="e", taille=14):
        n = self.texte(x, y, texte, taille, self.T["texte"], ancre=ancre)
        t = self.toile
        t.tag_bind(n, "<Button-1>", lambda ev: action())
        t.tag_bind(n, "<Enter>", lambda ev: (t.itemconfig(n, fill=self.T["accent"]), t.config(cursor="hand2")))
        t.tag_bind(n, "<Leave>", lambda ev: (t.itemconfig(n, fill=self.T["texte"]), t.config(cursor="")))
        return n

    @property
    def T(self):
        return THEMES[self.config_["style"]]

    IDENTITES = {"◀ 10°": "moins", "10° ▶": "plus", "Park": "park", "Tourner": "tourner", "STOP": "stop"}

    def bouton_rond(self, x, y, l, h, texte, action, genre="normal", taille=13, dessous="",
                    marque="", cle="", legende=None):
        """Bouton de la fenetre, plat ou en relief. cle : son nom pour le choix de couleur.
        legende : (texte sous le bouton, largeur permise)."""
        t, e, T = self.toile, self.e, self.T
        if not cle:
            cle = "antenne" if fr(texte).startswith("Ant. ") else self.IDENTITES.get(
                fr(texte).replace("  ", " "), "")
        perso = self.config_["couleurs_boutons"].get(cle)
        teinte = rvb(perso or T.get(genre) or {"choisi": T["normal"], "attention": "#8a5a12"}[genre])
        bord = T["accent"] if genre == "choisi" else T["champ_bord"] if genre in ("normal", "vide") else None
        if T.get("arc") and cle.startswith("mem"):
            bord = T["arc"][int(cle[3:]) % len(T["arc"])]
        couleur = T["discret"] if genre == "vide" else lisible_sur(teinte) if perso or genre in (
            "or", "stop", "attention") else T["texte"]
        L, H, r_ = round(l * e), round(h * e), round(min(16, h / 4) * e)
        en_relief = self.config_["boutons"] == "Relief 3D" and genre != "vide"
        ep = max(2, round(h * e * 0.09)) if en_relief else 0
        forme = self.config_["forme_boutons"]
        if forme == "Rond" and l != h:          # un cercle demande un bouton carre
            forme = "Pastille"
        etats = []
        for nom, k in (("repos", 0), ("survol", 0.16), ("appui", 0.05)):
            c = nuance(teinte, -k * 0.5 if sum(teinte) > 600 else k)
            ref = (L, H, c, en_relief, nom == "appui", bord, forme)
            if ref not in self.images:
                self.images[ref] = ImageTk.PhotoImage(
                    relief(L, H, r_, c, nom == "appui", ep, bord if T.get("neon") and not perso else None,
                           forme)
                    if en_relief
                    else rectangle(L, H, r_, c + (255,), rvb(bord, 255) if bord and not perso else None,
                                   forme))
            etats.append(self.images[ref])
        n = t.create_image(round(self.ox + x * e), round(self.oy + y * e), image=etats[0], anchor="nw")
        serre = dessous and h < 42              # deux lignes dans un petit bouton
        cote = {"Pointu": 28 if dessous else 20, "Pastille": 16, "Rond": 4}.get(forme, 10)      # pris par la forme
        taille = self.tenir(texte, 12 if serre else taille, l - cote)
        monte = ep / 2 / e
        haut, bas = (6, 7.5) if serre else (8, 10)
        textes = [self.texte(x + l / 2, y + h / 2 - monte - (haut if dessous else 0), texte, taille, couleur,
                             True, "center", marque)]
        if dessous:
            doux = "#%02x%02x%02x" % tuple((3 * a + 2 * b_) // 5 for a, b_ in zip(rvb(couleur), teinte))
            textes.append(self.texte(x + l / 2, y + h / 2 + bas - monte, dessous, 10.5 if serre else 11.5,
                                     couleur if serre else doux, ancre="center"))
        zones = [n] + textes
        if legende:
            zones.append(self.texte(x + l / 2, y + h + 8, legende[0], self.tenir(legende[0], 12, legende[1]),
                                    T["texte"], True, "center"))
        if en_relief and genre == "choisi":
            t.itemconfig(textes[0], fill=T["accent"])

        def relever():
            t.itemconfig(n, image=etats[0])
            for q in textes:
                t.move(q, 0, -ep)

        def appuyer(ev):
            if en_relief:
                t.itemconfig(n, image=etats[2])
                for q in textes:
                    t.move(q, 0, ep)
                self.after(130, relever)
            action()

        for q in zones:
            if cle == "stop":
                t.addtag_withtag("stop", q)     # rien ne doit le couvrir
            t.tag_bind(q, "<Button-1>", appuyer)
            t.tag_bind(q, "<Enter>", lambda ev: (t.itemconfig(n, image=etats[1]), t.config(cursor="hand2")))
            t.tag_bind(q, "<Leave>", lambda ev: (t.itemconfig(n, image=etats[0]), t.config(cursor="")))
            if cle:
                t.addtag_withtag("bouton", q)
                t.tag_bind(q, "<Button-3>", lambda ev: self.menu_bouton(ev, cle, "#%02x%02x%02x" % teinte))

    def cadre(self, x, y, l, h, fond, bord=None, rayon=10, marque=""):
        """Un rectangle arrondi, sous les textes et boutons poses ensuite."""
        ref = "cadre", round(l * self.e), round(h * self.e), fond, bord, rayon
        if ref not in self.images:
            self.images[ref] = ImageTk.PhotoImage(rectangle(ref[1], ref[2], round(rayon * self.e), rvb(fond, 255),
                                                            rvb(bord, 255) if bord else None))
        return self.toile.create_image(round(self.ox + x * self.e), round(self.oy + y * self.e),
                                       image=self.images[ref], anchor="nw", tags=marque)

    def au_clic(self, marque, action):
        """Rend cliquables tous les elements de cette marque."""
        t = self.toile
        t.tag_bind(marque, "<Button-1>", lambda ev: action())
        t.tag_bind(marque, "<Enter>", lambda ev: t.config(cursor="hand2"))
        t.tag_bind(marque, "<Leave>", lambda ev: t.config(cursor=""))


class DessinRadio(Dessin):
    """Le bloc Radio, dans la fenetre principale et dans « Radio et Doppler ». maitre : l'Appli."""
    vue_radio = None

    def dessiner_radio(self, x, y):
        """384 x 114, le cadre deja dessine."""
        T, marche = self.T, self.maitre.pilote is not None
        clair = "#%02x%02x%02x" % nuance(rvb(T["carte"]), -0.05 if sum(rvb(T["carte"])) > 600 else 0.09)
        self.texte(x + 20, y + 19, "Radio", 14, T["texte"], True)
        self.texte(x + 72, y + 19.5, "", 12, T["ok"], True, marque="radio_etat")
        self.bouton_rond(x + 262, y + 6, 106, 26, "DOPPLER  ON" if marche else "DOPPLER  OFF", self.maitre.basculer_doppler,
                         "or" if marche else "normal", 11.5, cle="doppler")
        for k, (dx, titre) in enumerate(((14, tr("Réception")), (196, tr("Émission")))):
            self.cadre(x + dx, y + 38, 174, 68, clair, None, 9)
            titre = titre.upper()
            self.texte(x + dx + 10, y + 49, titre, self.tenir(titre, 9.5, 110), T["discret"], True)
            self.texte(x + dx + 164, y + 49, "", 9.5, T["texte"], True, "e", "radio_mode%d" % k)
            self.texte(x + dx + 87, y + 71, "", 23, T["accent" if k else "grad"], True, "center", "radio_f%d" % k)
            self.texte(x + dx + 10, y + 94, "", 10.5, T["texte"], True, marque="radio_d%d" % k)
        for dx, signe, pas in ((328, "−", -100), (354, "+", 100)):
            self.cadre(x + dx - 11, y + 84, 22, 19, T["champ"], T["champ_bord"], 5, "calage%s" % signe)
            self.texte(x + dx, y + 93, signe, 14, T["accent"], True, "center", "calage%s" % signe)
            self.au_clic("calage%s" % signe, lambda v=pas: self.maitre.caler(v))
        self.vue_radio = None

    def rafraichir_radio(self):
        """Appele souvent : ne touche a l'ecran que si quelque chose a change."""
        a, t, T = self.maitre, self.toile, self.T
        if not t.find_withtag("radio_etat"):
            return
        p, numero = a.pilote, a.numero_radio()
        f = a.frequences_de(numero)
        vue = (numero, a.calage(numero), f, p and (p.etat, p.recu, p.emis, round(p.ecart_recu / 10), round(p.ecart_emis / 10)))
        if vue == self.vue_radio:
            return
        self.vue_radio = vue
        etat, couleur = a.etat_radio()
        t.itemconfig("radio_etat", text=etat, fill=couleur, font=self.police(self.tenir(etat, 12, 184), True))
        fm = bool(f) and f[4] == "FM"
        modes = ("FM", "FM") if fm else ("USB", "LSB" if f and f[5] else "USB")
        calage = " %+.1f" % (vue[1] / 1000) if vue[1] else ""
        # Sans correction : les frequences au satellite, en gris
        repos = (0, 0) if not f else ((f[2] + f[3]) // 2, radio.en_face(f, (f[2] + f[3]) / 2))
        for k, (hz, ecart) in enumerate(((p.recu, p.ecart_recu), (p.emis, p.ecart_emis)) if p else ((None, 0), (None, 0))):
            t.itemconfig("radio_mode%d" % k, text=modes[k] if repos[k] else "")
            t.itemconfig("radio_f%d" % k, text=radio.ecrire_mhz(int(hz or repos[k]) or None),
                         fill=T["accent" if k else "grad"] if hz else T["discret"])
            v = "" if not repos[k] else "Doppler %+.2f" % (ecart / 1000) if hz else tr("au satellite")
            v += calage if k and repos[k] else ""
            large = 108 if k else 154
            t.itemconfig("radio_d%d" % k, text=v + (" kHz" if hz else ""),
                         font=self.police(self.tenir(v + (" kHz" if hz else ""), 10.5, large), True))


class Appli(tk.Tk, DessinRadio):
    derniere_erreur = ""

    def __init__(self):
        super().__init__()
        self.title("AxeRotor F4GOP %s" % VERSION)
        self.configure(bg=FOND)
        self.minsize(230, 250)
        choisir_langue("")
        self.reprise = ""                       # pourquoi la copie de secours a servi
        self.config_ = self.charger()
        choisir_langue(self.config_["langue"])
        zoom = max(0.7, min(self.winfo_fpixels("1i") / 96, 0.92 * self.winfo_screenwidth() / LARGE.l,
                            0.86 * self.winfo_screenheight() / LARGE.h))
        self.geometry("%dx%d" % (LARGE.l * zoom, LARGE.h * zoom))
        self.replacer_fenetre()
        self.calculer_carte()
        self.dx, self.simulation = None, self.config_["simulation"]
        self.ordres, self.etat_udp, self.ecoutes = queue.Queue(), [(None, None, None)] * 2, []
        self.journal, self.lignes = queue.Queue(), deque(maxlen=500)
        self.fichier_journal = veille.JournalFichier(os.path.join(os.path.dirname(FICHIER_CONFIG), "journaux"))
        self.veilleurs, self.sonnerie = [veille.Veilleur(), veille.Veilleur()], son.Sonnerie()
        self.fen_alarme = None
        self.journal.put("%s  AxeRotor F4GOP %s" % (time.strftime("%H:%M:%S"), VERSION))
        self.fen_journal = self.fen_reglages = self.fen_telephone = None
        self.serveur_tel, self.panne_tel, self.etat_tel, self.carte_tel = None, "", None, (None, b"")
        self.attributes("-topmost", self.config_["dessus"])
        self.style_ttk()
        self.long, self.texte_dx, self.udp_bloque = False, "", False
        self.visibles, self.actif = [0], self.config_["actif"]
        self.images, self.attente, self.vue, self.gris, self.minute = {}, None, None, None, 0
        self.avec_el = None                     # vrai si un rotor montre a l'elevation
        self.cadran, self.ecran_el = None, None      # cadran d'elevation, si le rotor en a une
        self.orbites, self.t_orbites = satellites.relire(FICHIER_ORBITES)
        self.cherche_orbites, self.t_essai, self.panne_orbites = False, 0, False
        self.dernier_satellite = self.config_["sat_choisi"] or satellites.CONNUS[0][0]
        self.passages, self.cle_passages, self.calcule = [], None, False      # calcules dans un fil a part
        self.fen_satellites, self.decor_ciel, self.vue_ciel, self.t_satellites = None, None, None, 0
        self.pilote, self.fen_radio, self.lignes_radio = None, None, queue.Queue()      # correction Doppler
        self.fiches, self.info_dx, self.cherche_om, self.t_om = {}, "", "", None
        self.version_logo, self.digital, self.titre_colore = 0, None, False
        self.bind_class("Toplevel", "<Map>", lambda ev: colorer_titre(ev.widget, ev.widget["bg"], TEXTE), add="+")
        self.barre, self.t_barre, self.fen_bienvenue = None, None, None
        self.maj, self.maj_prete, self.maj_demandee, self.nouvelles = None, "", False, queue.Queue()

        self.toile = tk.Canvas(self, bg=FOND, highlightthickness=0)
        self.toile.pack(fill="both", expand=True)
        self.bas_meteo = tk.Label(self, font=(POLICE_TEXTE, 9), pady=2, cursor="hand2")
        self.bas_meteo.bind("<Button-1>", lambda ev: self.ouvrir_avance(ONGLET_METEO))
        self.bas_meteo.bind("<Button-3>", lambda ev: self.meteo.menu(ev))
        self.champ_dx = tk.Entry(self.toile, bg="#060a18", fg=TEXTE, insertbackground=TEXTE,
                                 relief="flat", bd=0, justify="center", highlightthickness=0)
        self.champ_dx.bind("<KeyRelease>", lambda ev: self.calculer_dx())
        self.champ_dx.bind("<Return>", lambda ev: self.tourner_saisie())
        self.champ_el = tk.Entry(self.toile, bg="#060a18", fg=TEXTE, insertbackground=TEXTE,
                                 relief="flat", bd=0, justify="center", highlightthickness=0)
        self.champ_el.bind("<Return>", lambda ev: self.elever_saisie())
        self.rotors = [Rotor(self, i) for i in range(2)]
        self.vent, self.meteo, self.face = AlerteVent(self), Meteo(self), FaceAuVent(self)
        self.logo_axerotor = self.lire_logo()
        self.icone = self.dessiner_icones()
        self.iconphoto(True, *self.icone)

        self.plan, self.dessus = LARGE, tk.BooleanVar(value=self.config_["dessus"])
        self.t_fenetre = None
        self.bind("<Configure>", self.fenetre_bougee)
        self.toile.bind("<Configure>", self.redimensionner)
        self.toile.bind("<Button-3>", self.menu)
        self.toile.bind("<Button-1>", lambda ev: self.clic(ev, False))
        self.toile.bind("<Double-Button-1>", lambda ev: self.clic(ev, True))
        self.bind("<Escape>", lambda ev: self.stop_tout())
        self.protocol("WM_DELETE_WINDOW", self.quitter)
        self.demarrer_mode()
        self.demarrer_udp()
        self.demarrer_telephone()
        self.boucle()
        if not self.config_["accueil"]:
            self.after(300, self.bienvenue)
        elif not self.simulation and not any(map(est_configure, self.config_["rotors"])):
            self.after(300, self.ouvrir_reglages)
        fait = maj.bilan()
        if fait:
            self.montrer_barre(tr("Mise à jour faite : version %s") % VERSION if fait == "ok" else
                               tr("La mise à jour n'a pas réussi, la version %s est gardée") % VERSION,
                               (("♥  " + tr("Faire un don"), self.faire_un_don, "#b8325a"),) if fait == "ok" else (),
                               duree=12)
        if self.reprise:
            texte = tr("Réglages abîmés : la copie de secours a été reprise")
            self.journal.put("%s  %s (%s)" % (time.strftime("%H:%M:%S"), fr(texte), self.reprise))
            self.montrer_barre(texte, ((tr("Fermer"), self.fermer_barre, BOUTON),))
        if not os.environ.get("AXEROTOR_SANS_MAJ"):
            self.after(5000, self.veiller_maj)

    @staticmethod
    def faire_un_don():
        """Ouvre la page PayPal de F4GOP dans le navigateur. Rien n'est paye dans le programme."""
        webbrowser.open(DON)

    # --- premier lancement
    def bienvenue(self):
        """Demande la langue, l'indicatif et le locator avant tout le reste."""
        if self.fen_bienvenue:
            self.fen_bienvenue.destroy()
        f = self.fen_bienvenue = tk.Toplevel(self, bg=PANNEAU, padx=24, pady=18)
        f.title("AxeRotor F4GOP")
        f.transient(self)
        f.resizable(False, False)
        f.geometry("+%d+%d" % (self.winfo_rootx() + 80, self.winfo_rooty() + 80))
        if self.logo_axerotor:
            f.logo = ImageTk.PhotoImage(self.logo_axerotor.resize((170, 170), Image.LANCZOS))
            tk.Label(f, image=f.logo, bg=PANNEAU).grid(row=0, column=2, rowspan=7, padx=(26, 0))
        tk.Label(f, text=tr("Bienvenue"), bg=PANNEAU, fg=AIGUILLE, font=(POLICE_TEXTE, 16, "bold")).grid(
            row=0, column=0, columnspan=2, sticky="w")
        tk.Label(f, text=tr("Ton locator place la carte et calcule les azimuts."), bg=PANNEAU, fg=DISCRET,
                 font=(POLICE_TEXTE, 10)).grid(row=1, column=0, columnspan=2, sticky="w", pady=(0, 12))
        noms = list(LANGUES.values())
        langue = f.langue = ttk.Combobox(f, values=noms, state="readonly", width=12, font=(POLICE_TEXTE, 10))
        langue.set(LANGUES[LANGUE])
        indicatif, lieu = self.champ(f, 12), self.champ(f, 12)
        for k, (nom, c) in enumerate(((tr("Langue"), langue), (tr("Mon indicatif"), indicatif),
                                      (tr("Mon locator"), lieu)), 2):
            tk.Label(f, text=nom, bg=PANNEAU, fg=TEXTE, font=(POLICE_TEXTE, 10)).grid(
                row=k, column=0, sticky="w", padx=(0, 16), pady=5)
            c.grid(row=k, column=1, sticky="w", ipady=3 if c is not langue else 0)
        etat = tk.Label(f, bg=PANNEAU, fg=ORANGE, font=(POLICE_TEXTE, 10))
        etat.grid(row=5, column=0, columnspan=2, sticky="w")

        def changer(ev=None):
            saisie = indicatif.get(), lieu.get()
            self.choisir_la_langue(list(LANGUES)[noms.index(langue.get())])
            self.bienvenue()
            for c, v in zip(self.fen_bienvenue.champs, saisie):
                c.insert(0, v)

        def valider(ev=None):
            nouveau = dict(self.config_, indicatif=indicatif.get().strip().upper(),
                           locator=lieu.get().strip().upper(), accueil=True)
            try:
                verifier_config(nouveau)
            except ValueError as e:
                etat["text"] = str(e)
                return
            nouveau["memoires"] = memoires_du_lieu(self.config_["memoires"], self.config_["locator"],
                                                   nouveau["locator"])
            self.config_ = nouveau
            self.enregistrer(f)
            f.destroy()
            self.fen_bienvenue = None
            self.calculer_carte()
            self.calculer_dx()
            self.dessiner()
            if not self.simulation and not any(map(est_configure, self.config_["rotors"])):
                self.ouvrir_reglages()

        langue.bind("<<ComboboxSelected>>", changer)
        f.champs, f.valider, f.changer, f.etat = (indicatif, lieu), valider, changer, etat
        f.bind("<Return>", valider)
        self.bouton(f, tr("Commencer"), valider, fond=SELECTION, gras=True).grid(row=6, column=1, sticky="e", pady=(12, 0))
        indicatif.focus_set()

    # --- mise a jour
    def montrer_barre(self, texte, boutons=(), duree=0):
        """Bandeau en bas de la fenetre, avec ses boutons. Rien d'autre n'est cache."""
        self.fermer_barre()
        b = self.barre = tk.Frame(self, bg=SELECTION, padx=10, pady=4)
        b.pack(side="bottom", fill="x", before=self.toile)
        b.boutons = [self.bouton(b, nom, action, fond=fond, taille=9, gras=True) for nom, action, fond in boutons]
        for c in reversed(b.boutons):
            c.pack(side="right", padx=(8, 0))
        b.texte = tk.Label(b, text=texte, bg=SELECTION, fg="white", font=(POLICE_TEXTE, 10), anchor="w")
        b.texte.pack(side="left", fill="x", expand=True)
        if duree:
            self.t_barre = self.after(duree * 1000, self.fermer_barre)

    def plan_sans_ligne(self):
        """La disposition qu'aurait la fenetre sans la ligne de meteo : elle ne fait jamais perdre la grande."""
        return choisir_plan(*self.taille_sans_ligne(), self.deux_ecrans())

    def taille_sans_ligne(self):
        plus = self.bas_meteo.winfo_height() if self.bas_meteo.winfo_ismapped() else 0
        return max(100, self.toile.winfo_width()), max(100, self.toile.winfo_height() + plus)

    def ligne_meteo(self, morceaux, souci):
        """La meteo sur une ligne, sous la carte. morceaux : [(rang, texte)], vide pour l'enlever."""
        ligne = self.bas_meteo
        if not morceaux:
            ligne.pack_forget()
            return
        mesure = tkfont.Font(self, font=(POLICE_TEXTE, 9)).measure
        morceaux = list(morceaux)
        while len(morceaux) > 1 and mesure("  ·  ".join(t for _, t in morceaux)) > self.toile.winfo_width() - 20:
            morceaux.remove(max(morceaux))
        ligne.config(text="  ·  ".join(t for _, t in morceaux), bg=self.T["ciel"][2],
                     fg=self.T["attente"] if souci else self.config_["meteo_couleur"] or self.T["discret"])
        if not ligne.winfo_ismapped():
            ligne.pack(side="bottom", fill="x", before=self.toile)

    def fermer_barre(self):
        if self.t_barre:
            self.after_cancel(self.t_barre)
        if self.barre:
            self.barre.destroy()
        self.barre = self.t_barre = None

    def en_arriere_plan(self, travail):
        """travail() dans un fil a part ; ce qu'il rend est une fonction, faite ensuite a l'ecran."""
        def fil():
            try:
                suite = travail()
            except Exception as e:      # reseau, disque, GitHub : jamais bloquant pour piloter le rotor
                suite = lambda e=e: self.maj_ratee(e)
            self.nouvelles.put(suite)
        threading.Thread(target=fil, daemon=True).start()

    def veiller_maj(self):
        """Au demarrage, puis toutes les 6 heures : beaucoup laissent le programme ouvert."""
        if self.config_["chercher_maj"] and self.barre is None:
            self.chercher_maj()
        self.after(6 * 3600 * 1000, self.veiller_maj)

    def chercher_maj(self, demande=False):
        """demande : l'OM l'a demande au menu, on lui repond dans tous les cas."""
        if self.maj in ("cherche", "telecharge", "installe"):
            return
        self.maj, self.maj_demandee = "cherche", demande

        def travail():
            info = maj.chercher()
            return lambda: self.maj_trouvee(info)
        self.en_arriere_plan(travail)

    def maj_trouvee(self, info):
        self.maj = None
        if info and maj.plus_recente(info["version"], VERSION):
            direct = maj.installable() and info["adresse"]
            self.montrer_barre(tr("AxeRotor %s est disponible") % info["version"], (
                (tr("Nouveautés"), lambda: webbrowser.open(maj.PAGE), BOUTON),
                (tr("Mettre à jour"), lambda: self.telecharger_maj(info), "#2fa860") if direct else
                (tr("Télécharger"), lambda: webbrowser.open(maj.PAGE), "#2fa860"),
                (tr("Plus tard"), self.fermer_barre, BOUTON)))
        elif self.maj_demandee:
            self.montrer_barre(tr("AxeRotor est à jour (version %s)") % VERSION, duree=6)

    def maj_ratee(self, erreur):
        etape, self.maj = self.maj, None
        texte = tr(str(erreur)) if isinstance(erreur, ValueError) else str(erreur)
        self.journal.put(tr("%s  mise à jour : %s") % (time.strftime("%H:%M:%S"), texte))
        if etape != "cherche" or self.maj_demandee:
            self.montrer_barre(tr("Mise à jour impossible pour l'instant (détail dans le Journal)"), duree=10)

    def telecharger_maj(self, info):
        if self.maj:
            return
        self.maj, self.maj_pourcent = "telecharge", 0
        self.montrer_barre(tr("Téléchargement : %d %%") % 0)

        def travail():
            neuf = maj.telecharger(info, lambda p: setattr(self, "maj_pourcent", p))
            return lambda: self.maj_telechargee(neuf)
        self.en_arriere_plan(travail)

    def maj_telechargee(self, neuf):
        self.maj, self.maj_prete = "installe", neuf

    def antenne_tourne(self):
        """Rotation ou poursuite en cours, ou STOP encore surveille."""
        return any(p.moteur is not None and (p.suivi or p.moteur.tourne or getattr(p.moteur, "t_stop", None) is not None)
                   for p in self.rotors)

    def suivre_maj(self):
        """Appele par boucle() : avance du telechargement, puis installation antenne arretee."""
        while not self.nouvelles.empty():
            self.nouvelles.get()()
        if self.maj == "telecharge" and self.barre:
            self.barre.texte["text"] = tr("Téléchargement : %d %%") % self.maj_pourcent
        if self.maj != "installe":
            return False
        if self.antenne_tourne():
            texte = tr("L'antenne tourne : la mise à jour attend son arrêt")
            if not self.barre or self.barre.texte["text"] != texte:
                self.montrer_barre(texte)
            return False
        try:
            maj.installer(self.maj_prete)
        except OSError as e:
            self.maj_ratee(e)
            return False
        self.quitter()
        return True

    def replacer_fenetre(self):
        """Reprend la taille et la place de la derniere fois, en restant a l'ecran."""
        texte = self.config_["fenetre"]
        m = re.fullmatch(r"(max )?(\d+)x(\d+)\+(-?\d+)\+(-?\d+)", texte)
        if not m:
            return
        l, h, x, y = map(int, m.groups()[1:])
        gauche, haut = self.winfo_vrootx(), self.winfo_vrooty()
        largeur = max(self.winfo_vrootwidth(), self.winfo_screenwidth())
        hauteur = max(self.winfo_vrootheight(), self.winfo_screenheight())
        l, h = max(230, min(l, largeur)), max(250, min(h, hauteur))
        x = max(gauche - 10, min(x, gauche + largeur - 150))
        y = max(haut, min(y, haut + hauteur - 100))
        self.geometry("%dx%d+%d+%d" % (l, h, x, y))
        if m.group(1):
            try:
                self.state("zoomed")
            except tk.TclError:                 # n'existe que sous Windows
                pass

    def retenir_fenetre(self):
        """Note la taille et la place, un instant apres chaque changement."""
        self.t_fenetre = None
        etat = self.state()
        if etat == "normal":
            texte = self.geometry()
        elif etat == "zoomed":                  # garde la taille d'avant l'agrandissement
            texte = "max " + (self.config_["fenetre"].replace("max ", "") or "1180x780+40+40")
        else:
            return
        if texte != self.config_["fenetre"]:
            self.config_["fenetre"] = texte
            self.enregistrer()

    def fenetre_bougee(self, ev):
        if ev.widget is self:
            if self.t_fenetre:
                self.after_cancel(self.t_fenetre)
            self.t_fenetre = self.after(700, self.retenir_fenetre)

    def nouveau_menu(self, parent=None):
        return tk.Menu(parent or self, tearoff=False, bg=PANNEAU, fg=TEXTE, activebackground=SELECTION,
                       activeforeground=TEXTE, font=(POLICE_TEXTE, 10))

    def remplir_menu_degres(self, m):
        c = self.config_
        sous = self.nouveau_menu(m)
        for nom, (famille, gras) in POLICES.items():
            sous.add_command(label=("✓  " if nom == c["police_degres"] else "     ") + tr(nom),
                             font=(famille or POLICE_FIXE, 11, "bold" if gras else "normal"),
                             command=lambda v=nom: self.regler("police_degres", v))
        perso = c["police_degres"] not in POLICES
        sous.add_command(label="✓  %s..." % c["police_degres"] if perso else "     " + tr("Autre police..."),
                         command=self.choisir_police)
        m.add_cascade(label=tr("Police"), menu=sous)
        sous = self.nouveau_menu(m)
        sous.add_command(label=("     " if c["couleur_degres"] else "✓  ") + tr("Automatique"),
                         command=lambda: self.regler("couleur_degres", ""))
        for nom, v in PALETTE.items():
            sous.add_command(label="  %s  " % tr(nom), background=v, foreground=lisible_sur(rvb(v)),
                             command=lambda k=v: self.regler("couleur_degres", k))
        sous.add_command(label="     " + tr("Autre couleur..."), command=self.autre_couleur_degres)
        m.add_cascade(label=tr("Couleur"), menu=sous)
        m.add_command(label=("✓  " if c["degres_cadran"] else "     ") + tr("Aussi autour du cadran"),
                      command=lambda: self.regler("degres_cadran", not c["degres_cadran"]))

    def menu_degres(self, ev):
        """Clic droit sur le grand azimut."""
        m = self.menu_ = self.nouveau_menu()
        self.remplir_menu_degres(m)
        m.tk_popup(ev.x_root, ev.y_root)

    def autre_couleur_degres(self):
        couleur = colorchooser.askcolor(self.config_["couleur_degres"] or self.T["accent"], parent=self,
                                        title="Couleur des degrés")[1]
        if couleur:
            self.regler("couleur_degres", couleur.lower())

    def choisir_police(self):
        """Toutes les polices du PC. Un clic l'essaie tout de suite."""
        f = self.fen_police = tk.Toplevel(self, bg=PANNEAU, padx=14, pady=12)
        f.title(tr("Police des degrés"))
        f.transient(self)
        f.geometry("+%d+%d" % (self.winfo_rootx() + 40, self.winfo_rooty() + 40))
        cadre = tk.Frame(f, bg=PANNEAU)
        cadre.pack(fill="both", expand=True)
        noms = sorted({n for n in tkfont.families(self) if not n.startswith("@")}, key=str.lower)
        barre = tk.Scrollbar(cadre)
        l = f.liste = tk.Listbox(cadre, bg=CHAMP, fg=TEXTE, selectbackground=SELECTION, height=18, width=34,
                                 font=(POLICE_TEXTE, 11), relief="flat", highlightthickness=0,
                                 exportselection=False, yscrollcommand=barre.set)
        barre.config(command=l.yview)
        barre.pack(side="right", fill="y")
        l.pack(side="left", fill="both", expand=True)
        l.insert("end", *noms)
        if self.config_["police_degres"] in noms:
            k = noms.index(self.config_["police_degres"])
            l.selection_set(k)
            l.see(k)
        l.bind("<<ListboxSelect>>", lambda ev: l.curselection() and self.regler(
            "police_degres", l.get(l.curselection()[0])))
        self.bouton(f, tr("Fermer"), f.destroy).pack(anchor="e", pady=(10, 0))

    def menu(self, ev):
        """Clic droit : les reglages et les fenetres. Les directions et Park n'y sont que dans
        la toute petite fenetre, qui n'a pas leurs boutons."""
        t = self.toile
        if {"bouton", "meteo"} & set(t.gettags("current")):
            return
        m = self.menu_ = self.nouveau_menu()
        sans_boutons, descente = not (self.plan.a or self.plan.compact), self.rotors[self.actif].cap_descente()
        if sans_boutons:
            for n, (nom, az) in enumerate(self.config_["memoires"]):
                if nom:
                    m.add_command(label="%s   %d°" % (tr(nom), az),
                                  command=lambda k=n: self.rotors[self.actif].memoire(k))
            m.add_command(label=tr("Park"), command=lambda: self.rotors[self.actif].parquer())
        if descente is not None:                # n'a pas de bouton dans la fenetre
            m.add_command(label="%s   %d°" % (tr("Descente du mât"), descente),
                          command=lambda: self.rotors[self.actif].descendre())
        if sans_boutons or descente is not None:
            m.add_separator()
        m.add_command(label=("✓  " if self.config_["vue_satellites"] and self.config_["sat_choisi"] != lune.NUMERO
                             else "     ") + tr("Vue du ciel (satellites)"),
                      command=self.basculer_satellites)
        m.add_command(label=("✓  " if self.config_["vue_satellites"] and self.config_["sat_choisi"] == lune.NUMERO
                             else "     ") + tr("Lune (EME)"), command=self.basculer_lune)
        m.add_command(label="     " + tr("Satellites et passages..."), command=self.ouvrir_satellites)
        m.add_command(label="     " + tr("Radio et Doppler") + "...", command=self.ouvrir_radio)
        m.add_separator()
        if len(self.visibles) > 1:
            for i in self.visibles:
                m.add_command(label=tr("Rotor %d : %s") % (i + 1, self.rotors[i].reglages["nom"]),
                              command=lambda k=i: self.choisir(k))
            m.add_separator()
        p = self.rotors[self.actif]
        ecart = p.ecart_antennes()
        reglages = [(tr("Style d'écran"), "style", THEMES), (tr("Boutons"), "boutons", BOUTONS),
                    (tr("Forme des boutons"), "forme_boutons", FORMES),
                    (tr("Taille des directions"), "taille_boutons", TAILLES),
                    (tr("Marque de ma station"), "marque", MARQUES),
                    (tr("Aiguille"), "aiguille", AIGUILLES), (tr("Couleur de l'aiguille"), "couleur", COULEURS)]
        if ecart is not None:
            reglages.append((tr("Couleur de la 2e antenne"), "couleur2", COULEURS))
        for titre, cle, choix in reglages:
            self.sous_menu(m, titre, cle, choix)
        sous = self.nouveau_menu(m)
        for nom, v in ((tr("Aucune"), None), ("+90°", 90), ("-90°", -90), ("180°", 180), ("+45°", 45), ("-45°", -45)):
            sous.add_command(label=("✓  " if v == ecart else "     ") + tr(nom),
                             command=lambda k=v: self.regler_antenne2(k))
        special = ecart not in (None, 90, -90, 180, 45, -45)
        sous.add_command(label=("✓  " + tr("Autre (%+d°)...") % ecart) if special else "     " + tr("Autre..."),
                         command=self.saisir_antenne2)
        m.add_cascade(label=tr("2e antenne décalée de"), menu=sous)
        sous = self.nouveau_menu(m)
        self.remplir_menu_degres(sous)
        m.add_cascade(label=tr("Degrés"), menu=sous)
        sous = self.nouveau_menu(m)
        logo = self.logo_actif()
        actuel = "Logo" if logo else "Photo" if self.config_["fond"] == "Photo" else "Carte"
        for nom, v in ((tr("Carte du monde"), "Carte"), (tr("Photo satellite"), "Photo"), (tr("Mon logo"), "Logo")):
            sous.add_command(label=("✓  " if v == actuel else "     ") + tr(nom),
                             command=lambda k=v: self.choisir_fond(k))
        sous.add_command(label="     " + tr("Choisir une image..."), command=self.choisir_logo)
        if logo:
            sous.add_separator()
            for v in (70, 85, 100, 115, 130, 150):
                sous.add_command(label=("✓  " if v == self.config_["taille_logo"] else "     ")
                                 + tr("Taille %d %%") % v, command=lambda k=v: self.regler("taille_logo", k))
        m.add_cascade(label=tr("Fond"), menu=sous)
        if not logo:
            m.add_command(label=tr("Ligne grise : %s") % (tr("masquer") if self.config_["ligne_grise"] else tr("afficher")),
                          command=lambda: self.regler("ligne_grise", not self.config_["ligne_grise"]))
        m.add_checkbutton(label=tr("Toujours au-dessus"), variable=self.dessus, selectcolor=TEXTE,
                          command=self.changer_dessus)
        m.add_command(label=tr("Taille normale"), command=self.taille_normale)
        sous = self.nouveau_menu(m)
        for code, nom in LANGUES.items():
            sous.add_command(label=("✓  " if code == LANGUE else "     ") + nom,
                             command=lambda k=code: self.choisir_la_langue(k))
        m.add_cascade(label=tr("Langue") + ("" if LANGUE == "en" else " / Language"), menu=sous)
        m.add_command(label=tr("Réglages"), command=self.ouvrir_reglages)
        m.add_command(label=tr("Téléphone"), command=self.ouvrir_telephone)
        m.add_command(label=tr("Journal"), command=self.ouvrir_journal)
        m.add_command(label=tr("Rechercher une mise à jour"), command=lambda: self.chercher_maj(True))
        m.add_command(label="♥  " + tr("Faire un don"), command=self.faire_un_don)
        m.tk_popup(ev.x_root, ev.y_root)

    def sous_menu(self, m, titre, cle, choix):
        """Les valeurs possibles d'un reglage, l'actuelle cochee."""
        sous = self.nouveau_menu(m)
        for nom in choix:
            sous.add_command(label=("✓  " if nom == self.config_[cle] else "     ") + tr(nom),
                             command=lambda v=nom: self.regler(cle, v))
        m.add_cascade(label=tr(titre), menu=sous)

    def logo_actif(self):
        return self.config_["fond"] == "Logo" and os.path.exists(FICHIER_LOGO)

    def choisir_fond(self, fond):
        if fond == "Logo" and not os.path.exists(FICHIER_LOGO):
            self.choisir_logo()
        else:
            self.regler("fond", fond)

    def choisir_logo(self):
        chemin = filedialog.askopenfilename(
            parent=self, title=tr("Choisis ton logo ou ta photo"),
            filetypes=[(tr("Images"), "*.png *.jpg *.jpeg *.bmp *.gif *.webp"), (tr("Tous les fichiers"), "*.*")])
        if not chemin:
            return
        try:
            preparer_logo(chemin)
        except (OSError, ValueError, Image.DecompressionBombError) as e:
            messagebox.showerror(tr("Mon logo"), tr("Cette image ne peut pas être utilisée :\n%s") % e, parent=self)
            return
        self.version_logo += 1
        self.regler("fond", "Logo")

    def regler_antenne2(self, ecart):
        self.rotors[self.actif].regler_antenne2(ecart)
        self.enregistrer()
        self.dessiner()

    def saisir_antenne2(self):
        """Petite fenetre pour un decalage quelconque."""
        p = self.rotors[self.actif]
        f = self.fen_antenne = tk.Toplevel(self, bg=PANNEAU, padx=18, pady=14)
        f.title(tr("2e antenne"))
        f.transient(self)
        f.resizable(False, False)
        f.geometry("+%d+%d" % (self.winfo_rootx() + 60, self.winfo_rooty() + 60))
        tk.Label(f, text=tr("Décalage par rapport à l'antenne 1, en degrés.\n"
                 "+90 = 90° à droite.  -90 = 90° à gauche.  Vide = une seule antenne."), bg=PANNEAU,
                 fg=TEXTE, font=(POLICE_TEXTE, 10), justify="left").pack(anchor="w")
        champ = f.champ = self.champ(f, 10)
        champ.insert(0, "" if p.ecart_antennes() is None else "%+d" % p.ecart_antennes())
        champ.pack(pady=8, ipady=3)
        etat = tk.Label(f, bg=PANNEAU, fg=ORANGE, font=(POLICE_TEXTE, 10))
        etat.pack(anchor="w")

        def valider(ev=None):
            try:
                ecart = lire_decalage(champ.get(), tr("2e antenne"))
            except ValueError as e:
                etat["text"] = str(e)
                return
            f.destroy()
            self.regler_antenne2(ecart)

        f.valider = valider
        f.bind("<Return>", valider)
        self.bouton(f, tr("Enregistrer"), valider, fond=SELECTION, gras=True).pack(anchor="e")
        champ.focus_set()

    def regler(self, cle, valeur):
        self.config_[cle] = valeur
        self.enregistrer()
        self.dessiner()

    def changer_dessus(self):
        self.config_["dessus"] = self.dessus.get()
        self.attributes("-topmost", self.config_["dessus"])
        self.enregistrer()

    def taille_normale(self):
        plan = LARGE_EL if self.deux_ecrans() else LARGE
        self.geometry("%dx%d" % (min(plan.l, self.winfo_screenwidth() * 0.92),
                                 min(LARGE.h, self.winfo_screenheight() * 0.86)))

    def calculer_carte(self):
        self.centre = locator_vers_latlon(self.config_["locator"])
        self.terres = projeter_carte(*self.centre)
        self.frontieres = projeter_frontieres(*self.centre)

    @staticmethod
    def lire_logo():
        """Logo d'AxeRotor, livre avec le programme. None s'il manque : rien de grave."""
        return lire_image("axerotor.png", "RGBA")

    def dessiner_icones(self):
        """Le logo, et une simple aiguille pour les tailles ou il serait illisible."""
        simple = self.dessiner_icone()
        return [ImageTk.PhotoImage((simple if n < 24 or self.logo_axerotor is None else self.logo_axerotor)
                                   .resize((n, n), Image.LANCZOS)) for n in (256, 64, 48, 32, 24, 16)]

    def dessiner_icone(self):
        im = Image.new("RGBA", (256, 256), (10, 15, 38, 0))
        d = ImageDraw.Draw(im)
        d.ellipse((8, 8, 248, 248), fill="#14397a", outline="#9cc9ff", width=10)
        for q in (40, 78):
            d.ellipse(rond(128, q), outline="#3f6bb5", width=4)
        d.line((128, 128) + polaire(128, 40, 92), fill=AIGUILLE, width=16)
        x, y = polaire(128, 40, 92)
        d.ellipse((x - 16, y - 16, x + 16, y + 16), fill="#fff2cc")
        d.ellipse(rond(128, 15), fill="#ffffff")
        return im

    # --- ecran
    def redimensionner(self, ev=None):
        if self.attente:
            self.after_cancel(self.attente)
        self.attente = self.after(60, self.dessiner)

    def dessiner(self):
        """Redessine toute la fenetre (demarrage, changement de taille ou de reglage)."""
        if self.attente:
            self.after_cancel(self.attente)
        self.attente = None
        self.habiller()
        t = self.toile
        l, h = t.winfo_width(), t.winfo_height()
        if l < 100 or h < 100:
            return
        plan = self.plan = choisir_plan(l, h, self.deux_ecrans())
        e = self.e = plan.echelle(l, h)
        self.ox, self.oy = (l - plan.l * e) / 2, (h - plan.h * e) / 2
        cle = (l, h, self.config_["locator"], self.config_["ligne_grise"],
               self.logo_actif(), self.config_["fond"], self.config_["taille_logo"], self.version_logo,
               self.config_["style"], self.config_["boutons"], plan.l, plan.h, self.config_["vue_satellites"])
        if self.images.get("cle") != cle:
            fond = dessiner_fond(plan, l, h, e, self.ox, self.oy, *self.centre, self.terres,
                                 self.frontieres, self.T, self.config_["fond"] == "Photo",
                                 self.config_["vue_satellites"])
            b = round(plan.rayon * e) + MARGE
            cx, cy = round(self.ox + plan.cx * e), round(self.oy + plan.cy * e)
            haut = fond.resize((1, 1), Image.BOX, (0, 0, l, min(h, 6))).getpixel((0, 0))
            self.titre_colore = colorer_titre(self, "#%02x%02x%02x" % haut[:3], self.T["texte"])
            self.base = self.base_nue = fond.crop((cx - b, cy - b, cx + b, cy + b))
            self.gris, rayon = None, round(plan.rayon * e)
            if self.logo_actif():
                self.base_nue.paste(dessiner_logo(rayon, self.config_["taille_logo"]), (MARGE, MARGE),
                                    disque_lisse(rayon))
            elif self.config_["ligne_grise"]:
                self.gris, self.minute = LigneGrise(round(plan.rayon * e), *self.centre, self.terres,
                                                    self.frontieres, self.T, self.config_["fond"] == "Photo"), 0
            self.images = {"cle": cle, "fond": ImageTk.PhotoImage(fond),
                           "disque": ImageTk.PhotoImage(self.base), "coin": (cx - b, cy - b)}
        t.delete("all")
        t.config(bg=self.T["ciel"][1])
        for champ in (self.champ_dx, self.champ_el):
            champ.config(bg=self.T["champ"], fg=self.T["texte"], insertbackground=self.T["texte"])
        t.create_image(0, 0, image=self.images["fond"], anchor="nw")
        t.create_image(*self.images["coin"], image=self.images["disque"], anchor="nw")
        self.vue = None                         # force le dessin de l'aiguille
        for a in range(0, 360, 30):
            nom = {0: 0, 90: 1, 180: 2, 270: 3}.get(a)
            nom = None if nom is None else CARDINAUX[LANGUE][nom]
            cote = 5 if not nom and a % 180 in (60, 120) else 0    # les nombres larges, a cote des traits
            x, y = polaire(0, a, plan.rayon + (19 + cote if plan.compact else 33 + cote))
            if nom or plan.compact or e > 0.4:  # en tout petit : N, E, S, O seulement
                couleur, famille, gras = self.T["accent"] if nom else self.T["azimuts"], POLICE_TEXTE, bool(nom)
                if self.config_["degres_cadran"]:
                    choix = self.config_["police_degres"]
                    famille, gras = POLICES.get(choix, (choix, bool(nom)))
                    famille = famille or POLICE_FIXE
                    couleur = self.config_["couleur_degres"] or couleur
                self.texte(plan.cx + x, plan.cy + y, nom or str(a),
                           (14 if nom else 11) if plan.compact else (18 if nom else 13) if plan.a else (26 if nom else 17),
                           couleur, gras, "center", police=famille)
        if plan.a:
            self.dessiner_entete()
            self.dessiner_bloc_a(*plan.a)
            self.dessiner_bloc_b(*plan.b)
            self.afficher_dx()
        elif plan.compact:
            self.dessiner_compact(*plan.compact)
            self.afficher_dx()
        else:
            self.dessiner_mini()
        self.cadran = self.vue_ciel = self.decor_ciel = None
        if self.config_["vue_satellites"] and plan.el:
            self.dessiner_ciel()
        elif self.rotors[self.actif].reglages["elevation"]:
            self.dessiner_elevation()
        self.meteo.prise = None
        self.meteo.dessinee = None              # tout vient d'etre efface
        self.meteo.afficher()
        self.rafraichir_ecran()

    def dessiner_elevation(self):
        """L'ecran d'elevation. En tout petit : un cadran et deux boutons dans les coins sous la carte."""
        p, r = self.plan, self.rotors[self.actif].reglages
        if not p.el:
            gauche, droite, bas, bl, bh = p.cx - 340, p.cx + 340, p.cy + 340, 50, 40
            c = self.poser_cadran(48 if r["el_max"] > 90 else 78, r)
            self.placer_cadran(gauche + c.px / self.e, bas - c.marge / self.e)
            for x, texte, sens in ((droite - 2 * bl - 4, "▼", -1), (droite - bl, "▲", 1)):
                self.bouton_rond(x, bas - bh, bl, bh, texte,
                                 lambda s=sens: self.rotors[self.actif].pas_elevation(s), taille=14)
            self.texte(droite, bas - bh - 23, "", 32, self.T["accent"], True, "e", "elevation")
            return
        (x, y), demi, grand = p.el, r["el_max"] > 90, bool(p.a)
        # pivot, rayon, taille des nombres du cadran ; valeur : place, taille, ancre
        px, py, rayon, chiffre, vx, vy, taille, ancre = {
            (True, False): (48, 420, 308, 15, 362, 84, 64, "e"), (True, True): (192, 278, 150, 15, 192, 374, 86, "center"),
            (False, False): (34, 198, 158, 12, 270, 44, 40, "e"), (False, True): (142, 152, 104, 12, 142, 191, 42, "center"),
        }[grand, demi]
        self.poser_cadran(rayon, r)
        self.placer_cadran(x + px, y + py)
        for a in range(0, 181 if demi else 91, 30 if demi else 15):
            s, c = math.sin(math.radians(a)), math.cos(math.radians(a))
            loin = rayon + chiffre * 1.35
            self.texte(x + px + loin * c, y + py - loin * s, str(a), chiffre,
                       self.T["accent" if a % 90 == 0 else "azimuts"], True, "center")
        self.texte(x + vx, y + vy, "", taille, self.T["accent"], True, ancre, "elevation")

        def tourner(el):
            return lambda: self.rotors[self.actif].elever(el)

        def pas(sens):
            return lambda: self.rotors[self.actif].pas_elevation(sens)

        if grand:
            self.texte(x + 20, y + 25, tr("Élévation"), 16, self.T["texte"], True)
            self.texte(x + 364, y + 25, tr("0 à 180°") if demi else tr("0 à 90°"), 13, self.T["discret"], ancre="e")
            self.texte(x + 20, y + 496, "EL", 18, self.T["texte"], True)
            self.bouton_rond(x + 256, y + 473, 108, 46, "GO", self.elever_saisie, "or", 18)
            self.bouton_rond(x, y + 548, 188, 50, "−  5°", pas(-1), taille=17)
            self.bouton_rond(x + 196, y + 548, 188, 50, "+  5°", pas(1), taille=17)
            for k, el in enumerate((0, 45, 90)):
                self.bouton_rond(x + k * 131, y + 614, 122, 48, "%d°" % el, tourner(el), taille=15)
            cx, cy, large, haut = 152, 496, 160, 30
        else:
            self.bouton_rond(x + 12, y + 224, 46, 36, "−", pas(-1), taille=18)
            self.bouton_rond(x + 154, y + 224, 64, 36, "GO", self.elever_saisie, "or", 15)
            self.bouton_rond(x + 226, y + 224, 46, 36, "+", pas(1), taille=18)
            cx, cy, large, haut = 106, 242, 66, 26
        self.champ_el.config(font=(POLICE_TEXTE, -max(9, round((17 if grand else 15) * self.e)), "bold"))
        self.toile.create_window(self.ox + (x + cx) * self.e, self.oy + (y + cy) * self.e, window=self.champ_el,
                                 width=round(large * self.e), height=round(haut * self.e))

    def poser_cadran(self, rayon, reglages):
        """Garde le decor d'un dessin a l'autre s'il n'a pas change."""
        cle = max(12, round(rayon * self.e)), reglages["el_min"], reglages["el_max"], self.config_["style"]
        if self.ecran_el is None or self.ecran_el[0] != cle:
            self.ecran_el = cle, CadranElevation(cle[0], reglages, self.T)
        self.cadran = self.ecran_el[1]
        self.cadran.vue = None
        return self.cadran

    def placer_cadran(self, x, y):
        """Le pivot du cadran en (x, y)."""
        t, c = self.toile, self.cadran
        t.create_image(round(self.ox + x * self.e) - c.px, round(self.oy + y * self.e) - c.py, anchor="nw",
                       tags="cadran_el")
        t.tag_bind("cadran_el", "<Button-1>", lambda ev: self.clic_elevation(ev, False))
        t.tag_bind("cadran_el", "<Double-Button-1>", lambda ev: self.clic_elevation(ev, True))

    def elever_saisie(self):
        """Bouton GO : l'elevation tapee dans la case."""
        texte = self.champ_el.get().replace("°", "").strip()
        if re.fullmatch(r"\d{1,3}", texte):
            self.rotors[self.actif].elever(int(texte))
        else:
            self.rotors[self.actif].dire(tr("Tape une élévation en degrés, par exemple 45"))

    def clic_elevation(self, ev, double):
        """Clic sur le cadran d'elevation, comme sur la carte."""
        if self.config_["double_clic"] and not double:
            return
        c = self.cadran
        x0, y0 = self.toile.coords("cadran_el")
        x, y = ev.x - x0 - c.px, y0 + c.py - ev.y
        if 0.1 * c.rayon < math.hypot(x, y) <= c.rayon + c.marge:
            self.focus_set()
            self.rotors[self.actif].elever(min(c.fin, max(0, math.degrees(math.atan2(max(0, y), x)))))

    def rafraichir_elevation(self, p, couleur):
        el = None if p.el is None else round(p.el)
        vue = el, p.el_vise, couleur
        if self.cadran.vue == vue:
            return
        self.cadran.vue = vue
        self.images["elevation"] = ImageTk.PhotoImage(self.cadran.dessiner(el, p.el_vise, couleur))
        self.toile.itemconfig("cadran_el", image=self.images["elevation"])
        self.toile.itemconfig("elevation", text="--°" if el is None else "%d°" % el, fill=couleur)

    def dessiner_entete(self):
        fin = self.plan.l - 28 if self.plan.nom == "large" else self.plan.l - 20
        x = self.t_fin(self.texte(28, 37, "AxeRotor ", 21, self.T["texte"], True))
        self.texte(x, 37, self.config_["indicatif"] or "F4GOP", 21, self.T["accent"], True)
        if self.simulation:
            self.texte(28, 62, tr("SIMULATION : aucune antenne ne bouge"), 12, self.T["accent"], True)
        self.placer_vent(fin, 62, 12, 400, "e")
        if self.plan.nom == "large":
            self.texte(fin, 37, "", 14, self.T["discret"], ancre="e", marque="heure")
            fin -= 116
        bord = self.toile.bbox(self.lien(fin, 37, tr("Journal"), self.ouvrir_journal))[0]
        self.lien((bord - self.ox) / self.e - 20, 37, tr("Réglages"), self.ouvrir_reglages)
        large = 170 if self.plan.nom == "large" else 150
        if len(self.visibles) > 1:
            for k, i in enumerate(self.visibles):
                self.bouton_rond(250 + k * (large + 8), 18, large, 38, "", lambda n=i: self.choisir(n),
                                 "choisi" if i == self.actif else "normal", 13, marque="onglet%d" % i)
        vue, sur_lune = self.config_["vue_satellites"], self.config_["sat_choisi"] == lune.NUMERO
        choix = "choisi" if vue and not sur_lune else "normal"
        choix_lune = "choisi" if vue and sur_lune else "normal"
        x = 258 + len(self.visibles) * (large + 8) if len(self.visibles) > 1 else 250
        if self.plan.nom == "large":
            # Fenetre sans deuxieme ecran : moins de place, surtout avec deux rotors
            l_sat, l_lune = (130, 86) if self.plan.el or len(self.visibles) < 2 else (92, 60)
            self.bouton_rond(x, 18, l_sat, 38, tr("Satellites"), self.basculer_satellites, choix)
            self.bouton_rond(x + l_sat + 8, 18, l_lune, 38, tr("Lune"), self.basculer_lune, choix_lune)
            x += l_sat + l_lune + 16
        else:
            self.bouton_rond(516, 66, 88, 32, tr("Lune"), self.basculer_lune, choix_lune, 12)
            self.bouton_rond(612, 66, 120, 32, tr("Satellites"), self.basculer_satellites, choix, 12)
        if self.udp_bloque:
            long_ = self.plan.nom == "large" and (self.plan.el or len(self.visibles) < 2)
            x, y = (x, 18) if self.plan.nom == "large" else (28, 66)
            large = 150 if self.plan.nom != "large" else 226 if self.plan.el else 180 if long_ else 118
            self.bouton_rond(x, y, large, 38,
                             tr("Ferme PstRotator, puis clique ici") if long_
                             else tr("Ferme PstRotator"), self.demarrer_udp, "attention", 12)

    def dessiner_bloc_a(self, x0, y0):
        """Azimut, correspondant, commandes."""
        t, e, p = self.toile, self.e, self.rotors[self.actif]
        self.texte(x0 + 20, y0 + 25, p.reglages["nom"], 16, self.T["texte"], True)
        self.texte(x0 + DL - 20, y0 + 25, "", 13, self.T["ok"], True, "e", "liaison")
        self.degres(x0 + 18, y0 + 90, 86, 228 if p.reglages["decalage2"] is not None else 316)
        self.texte(x0 + 20, y0 + 154, "", 13, self.T["discret"], marque="etat", largeur=DL - 36)
        if p.reglages["decalage2"] is not None:
            self.bouton_rond(x0 + DL - 96, y0 + 66, 76, 36, tr("Ant. %d") % p.antenne, self.changer_antenne)
            self.texte(x0 + DL - 20, y0 + 120, "", 13, self.T["discret"], True, "e", "autre")
        self.texte(x0 + 20, y0 + 209, tr("Indicatif, locator ou azimut"), 12, self.T["discret"])
        self.champ_dx.config(font=(POLICE_TEXTE, -max(9, round(17 * e)), "bold"))
        t.create_window(self.ox + (x0 + 95) * e, self.oy + (y0 + 243) * e, window=self.champ_dx,
                        width=round(134 * e), height=round(28 * e))
        self.texte(x0 + 186, y0 + 236, "", 16, self.T["accent"], True, marque="dx")
        x = self.t_fin(self.texte(x0 + 186, y0 + 259, "court", 12.5, self.T["discret"], True, marque="court"))
        self.texte(x + 12, y0 + 259, "long", 12.5, self.T["discret"], True, marque="long")
        t.tag_bind("court", "<Button-1>", lambda ev: self.choisir_chemin(False))
        t.tag_bind("long", "<Button-1>", lambda ev: self.choisir_chemin(True))
        aide = tr("Clique sur la carte, ou tape puis Tourner")
        self.texte(x0 + 20, y0 + 282, aide, self.tenir(aide, 11.5, DL - 36, False), self.T["discret"], marque="aide")
        for x, l_, nom, action, genre in (
                (0, 82, "◀  10°", lambda: self.rotors[self.actif].pas(-1), "normal"),
                (91, 82, "10°  ▶", lambda: self.rotors[self.actif].pas(1), "normal"),
                (182, 82, tr("Park"), lambda: self.rotors[self.actif].parquer(), "normal"),
                (273, 83, tr("Tourner"), self.tourner_saisie, "or")):
            self.bouton_rond(x0 + x, y0 + 312, l_, 46, nom, action, genre, 14)

    def dessiner_bloc_b(self, x0, y0):
        """STOP et memoires."""
        self.bouton_rond(x0, y0, DL, 62, "STOP", self.stop_tout, "stop", 24)
        self.dessiner_directions(x0, y0 + 76, 3, 121.5, 113, 48)

    def hauteur_direction(self, h):
        """Hauteur d'un bouton de direction dans la taille choisie. h : en taille Grand."""
        k = TAILLES.index(self.config_["taille_boutons"])
        if self.config_["forme_boutons"] == "Rond":             # le nom passe sous le bouton
            return h - (h - 42) * k / 2
        return (h, h * 0.75, max(32, h * 0.56))[k]

    def dessiner_directions(self, x0, y0, colonnes, pas, l, h):
        """Les 12 memoires. h : hauteur d'un bouton en taille Grand."""
        rond, h = self.config_["forme_boutons"] == "Rond", self.hauteur_direction(h)
        d = h - 16
        for n, (nom, az) in enumerate(self.config_["memoires"]):
            x, y = x0 + (n % colonnes) * pas, y0 + (n // colonnes) * (h + 8)
            aller, editer = lambda i=n: self.rotors[self.actif].memoire(i), lambda i=n: self.editer_memoire(i)
            if rond:
                self.bouton_rond(x + (l - d) / 2, y, d, d, "%d°" % az if nom else "+", aller if nom else editer,
                                 "normal" if nom else "vide", d * 0.3 if nom else 16,
                                 cle="mem%d" % n if nom else "", legende=(nom, l) if nom else None)
            elif nom:
                self.bouton_rond(x, y, l, h, nom, aller, "normal", 13, "%d°" % az, cle="mem%d" % n)
            else:
                self.bouton_rond(x, y, l, h, "+", editer, "vide", 16)

    def dessiner_compact(self, azimut, saisie, liens, b):
        """Toutes les commandes, en version ramassee (bandeau ou colonne)."""
        t, e, p = self.toile, self.e, self.rotors[self.actif]
        x, y = azimut
        fin = self.t_fin(self.texte(x, y + 10, self.config_["indicatif"] or "F4GOP", 15, self.T["accent"], True))
        self.texte(fin + 9, y + 11, p.reglages["nom"][:13] + ("  ▸" if len(self.visibles) > 1 else ""),
                   12, self.T["texte"], True, marque="nom")
        self.texte(x + 204, y + 10, "SIMU" if self.simulation else "●", 11, self.T["ok"], True, "e", "point")
        self.degres(x, y + 56, 62, 142 if p.reglages["decalage2"] is not None else 204)
        if p.reglages["decalage2"] is not None:
            self.bouton_rond(x + 146, y + 32, 58, 28, tr("Ant. %d") % p.antenne, self.changer_antenne, taille=12)
            self.texte(x + 204, y + 74, "", 11, self.T["discret"], True, "e", "autre")
        self.texte(x, y + 103, "", 12, self.T["discret"], marque="etat", largeur=208)
        if len(self.visibles) > 1:              # un clic sur le nom passe a l'autre rotor
            t.tag_bind("nom", "<Button-1>", lambda ev: self.rotor_suivant())
        x, y = saisie
        cadre = self.images["cadre"] = ImageTk.PhotoImage(rectangle(
            round(108 * e), round(32 * e), round(8 * e), rvb(self.T["champ"], 255),
            rvb(self.T["champ_bord"], 255)))
        t.create_image(round(self.ox + x * e), round(self.oy + y * e), image=cadre, anchor="nw")
        self.champ_dx.config(font=(POLICE_TEXTE, -max(9, round(15 * e)), "bold"))
        t.create_window(self.ox + (x + 54) * e, self.oy + (y + 16) * e, window=self.champ_dx,
                        width=round(94 * e), height=round(23 * e))
        self.bouton_rond(x + 116, y, 88, 32, tr("Tourner"), self.tourner_saisie, "or", 13)
        aide = tr("Indicatif, locator, azimut")
        self.taille_dx = self.tenir(aide, 12, 124)
        self.texte(x, y + 47, aide, self.taille_dx, self.T["accent"], True, marque="dx")
        # cale a droite : "long" finit au bord du bandeau, quelle que soit la langue
        petit = self.tenir(tr("court") + tr("long"), 11.5, 62)
        n = self.texte(x + 134, y + 47, "court", petit, self.T["discret"], True, marque="court")
        q = self.t_fin(n)
        self.texte(q + 8, y + 47, "long", petit, self.T["discret"], True, marque="long")
        t.tag_bind("court", "<Button-1>", lambda ev: self.choisir_chemin(False))
        t.tag_bind("long", "<Button-1>", lambda ev: self.choisir_chemin(True))
        for k, (nom, action) in enumerate((("◀ 10°", lambda: self.rotors[self.actif].pas(-1)),
                                           ("10° ▶", lambda: self.rotors[self.actif].pas(1)),
                                           (tr("Park"), lambda: self.rotors[self.actif].parquer()))):
            self.bouton_rond(x + k * 70, y + 62, 64, 36, nom, action, taille=12.5)
        x, y = liens
        if self.udp_bloque:
            self.bouton_rond(x, y - 13, 204, 27, tr("Ferme PstRotator, puis clique"), self.demarrer_udp,
                             "attention", 11.5)
        else:
            suite = self.t_fin(self.lien(x, y, tr("Réglages"), self.ouvrir_reglages, "w", 12.5)) + 20
            self.lien(suite, y, tr("Journal"), self.ouvrir_journal, "w", 12.5)
        if self.plan.nom == "colonne":          # a cote d'eux ; le bandeau les ecrit dans la barre de titre
            self.placer_vent(saisie[0], y, 11.5, 204)
        x, y = b
        self.bouton_rond(x, y, 424, 50, "STOP", self.stop_tout, "stop", 22)
        self.dessiner_directions(x, y + 60, 4, 108, 100, 60)

    def rotor_suivant(self):
        self.choisir(self.visibles[(self.visibles.index(self.actif) + 1) % len(self.visibles)])

    def degres(self, x, y, taille, largeur):
        """Prepare l'affichage du grand azimut : (x, y) = bord gauche, milieu."""
        t, e, choix = self.toile, self.e, self.config_["police_degres"]
        X, Y = self.ox + x * e, self.oy + y * e
        famille, gras = POLICES.get(choix, (choix, False))
        self.digital = None
        if famille is None:
            h = round(taille * 0.74 * e)
            im = chiffres_digitaux("888°", h, (0, 0, 0), 0)
            if im.width > largeur * e:
                h = int(h * largeur * e / im.width)
            self.digital = [max(12, h), None]
            t.create_image(X, Y, anchor="w", tags="azimut")
        else:
            px = max(10, round(taille * e))
            police = tkfont.Font(self, family=famille, size=-px, weight="bold" if gras else "normal")
            for modele in ("288°", "300°", "044°"):     # jamais plus large que la place
                mesure = police.measure(modele)
                if mesure > largeur * e:
                    px = max(10, int(px * largeur * e / mesure))
                    police.configure(size=-px)
            self.police_azimut = police                 # garde en vie
            t.create_text(X, Y, anchor="w", font=police, tags="azimut", text="")
        t.addtag_withtag("bouton", "azimut")            # clic droit : son propre menu
        t.tag_bind("azimut", "<Button-3>", self.menu_degres)

    def ecrire_degres(self, texte, couleur):
        t = self.toile
        if not self.digital:
            t.itemconfig("azimut", text=texte, fill=couleur)
        elif self.digital[1] != (texte, couleur):
            self.digital[1] = (texte, couleur)
            clair = self.config_["style"] == "Clair"
            self.images["digital"] = ImageTk.PhotoImage(
                chiffres_digitaux(texte, self.digital[0], rvb(couleur), 22 if clair else 30))
            t.itemconfig("azimut", image=self.images["digital"])

    def dessiner_mini(self):
        """Petite fenetre : la carte, l'azimut, l'etat et STOP. Le reste au clic droit."""
        nom = self.rotors[self.actif].reglages["nom"]
        if self.plan is MINI_LARGE:
            self.texte(722, 190, self.config_["indicatif"] or "F4GOP", 34, self.T["texte"], True)
            self.texte(722, 240, nom, 26, self.T["discret"], True, marque="nom")
            self.degres(718, 330, 110, 250)
            self.bouton_rond(722, 420, 240, 100, "STOP", self.stop_tout, "stop", 44)
            self.texte(722, 580, "", 21, self.T["discret"], marque="etat", largeur=245)
        else:
            self.degres(26, 742, 104, 262)
            self.texte(300, 716, nom, 26, self.T["texte"], True, marque="nom")
            self.texte(300, 762, "", 20, self.T["discret"], marque="etat", largeur=185)
            self.bouton_rond(490, 696, 190, 90, "STOP", self.stop_tout, "stop", 42)
        if len(self.visibles) > 1:              # un clic sur le nom passe a l'autre rotor
            self.toile.tag_bind("nom", "<Button-1>", lambda ev: self.rotor_suivant())

    def colorier(self, cle, couleur, tous=False):
        """couleur None : celle du style. tous : aussi les autres boutons, sauf STOP."""
        choix = self.config_["couleurs_boutons"]
        cles = [cle] + (["moins", "plus", "park", "tourner", "antenne"]
                        + ["mem%d" % n for n in range(12)] if tous else [])
        for k in cles:
            if couleur:
                choix[k] = couleur
            else:
                choix.pop(k, None)
        self.enregistrer()
        self.dessiner()

    def autre_couleur(self, cle, actuelle):
        couleur = colorchooser.askcolor(actuelle, parent=self, title="Couleur du bouton")[1]
        if couleur:
            self.colorier(cle, couleur.lower())

    def menu_bouton(self, ev, cle, actuelle):
        """Clic droit sur un bouton : sa couleur, et la memoire si c'en est une."""
        m = self.menu_ = self.nouveau_menu()
        if cle.startswith("mem"):
            m.add_command(label=tr("Modifier la mémoire..."), command=lambda: self.editer_memoire(int(cle[3:])))
            m.add_separator()
        for nom, c in PALETTE.items():
            m.add_command(label="  %s  " % tr(nom), background=c, foreground=lisible_sur(rvb(c)),
                          command=lambda v=c: self.colorier(cle, v))
        m.add_command(label=tr("Autre couleur..."), command=lambda: self.autre_couleur(cle, actuelle))
        m.add_separator()
        m.add_command(label=tr("Couleur d'origine"), command=lambda: self.colorier(cle, None))
        if cle != "stop":
            m.add_command(label=tr("Cette couleur pour tous, sauf STOP"),
                          command=lambda: self.colorier(cle, actuelle, True))
            m.add_command(label=tr("Tous à l'origine"), command=lambda: self.colorier(cle, None, True))
        m.add_separator()
        self.sous_menu(m, tr("Forme des boutons"), "forme_boutons", FORMES)
        if cle.startswith("mem"):
            self.sous_menu(m, tr("Taille des directions"), "taille_boutons", TAILLES)
        m.tk_popup(ev.x_root, ev.y_root)

    def rafraichir_ecran(self):
        """Ce qui change en route : azimut, etat, aiguille."""
        t, p = self.toile, self.rotors[self.actif]
        t.itemconfig("heure", text=time.strftime("%H:%M:%S UTC", time.gmtime()))
        texte, fort = self.vent.texte()
        titre = "AxeRotor F4GOP %s" % VERSION
        if texte and self.plan.nom == "bandeau":
            # espaces larges (U+2003), bien a l'ecart de la version ; moins si la fenetre est etroite
            titre += "\u2003" * (6 if self.winfo_width() >= 640 else 2) + ("⚠ " if fort else "") + texte
        if titre != self.title():
            self.title(titre)
        if t.find_withtag("vent") and t.itemcget("vent", "text") != texte:
            t.itemconfig("vent", text=texte, font=self.police(self.tenir(texte, *self.place_vent), True))
        t.itemconfig("vent", fill=self.T["attente" if fort else "discret"])
        for i in self.visibles:
            t.itemconfig("onglet%d" % i, text="%s   %s" % (self.rotors[i].reglages["nom"][:12],
                                                           self.rotors[i].texte_az))
        couleur = self.T["accent"]
        if p.reglages["decalage2"] is not None:
            teintes = ["#%02x%02x%02x" % COULEURS[self.config_[k]] for k in ("couleur", "couleur2")]
            couleur = teintes[p.antenne - 1]
            t.itemconfig("autre", fill=teintes[2 - p.antenne], text=tr("Ant. %d : %s") % (
                3 - p.antenne, "---" if p.az_autre is None else "%03d°" % (round(p.az_autre) % 360)))
        self.ecrire_degres(p.texte_az, self.config_["couleur_degres"] or couleur)
        if self.cadran:
            self.rafraichir_elevation(p, self.config_["couleur_degres"] or couleur)
        if self.vue_sat:
            self.rafraichir_ciel(p, self.config_["couleur_degres"] or couleur)
        lie = self.simulation or bool(p.moteur) and p.moteur.connecte
        t.itemconfig("liaison", text=tr("●  Simulation") if self.simulation else tr("●  Connecté") if lie
                     else tr("●  Non connecté"), fill=self.T["ok"] if lie else self.T["alerte"])
        t.itemconfig("point", fill=self.T["accent"] if self.simulation else self.T["ok"] if lie else self.T["alerte"])
        calme = fr(p.texte_info) in ("Liaison OK", "Arrêté", "Arrêtée (dernière position reçue)")
        if calme and self.info_dx and self.plan.compact:
            t.itemconfig("etat", text=self.info_dx, fill=self.T["discret"])
        elif calme and p.az is not None:
            t.itemconfig("etat", text=(self.face.texte(p) or tr("%s  ·  arrêtée")) % tr(VENTS[round(p.az / 22.5) % 16]), fill=self.T["discret"])
        else:
            t.itemconfig("etat", text=p.texte_info, fill=self.T[{VERT: "ok", ROUGE: "alerte", ORANGE: "attente"}.get(p.couleur, "discret")])
        if self.gris and time.time() // 60 != self.minute:      # la ligne grise avance
            self.minute = time.time() // 60
            self.base = self.gris.dessiner(self.base_nue, self.e)
            self.vue = None
        vue = (self.config_["marque"], self.config_["aiguille"], self.config_["couleur"], self.config_["couleur2"], self.actif,
               None if p.az_autre is None else round(p.az_autre, 1), None if p.az is None else round(p.az, 1), p.cap_vise, p.antenne,
               tuple(self.dx.values()) if self.dx else None)
        if vue != self.vue:
            self.vue = vue
            dx = self.dx
            if dx and self.logo_actif():        # sur un logo, seule la direction a un sens
                dx = {"court": dx["court"] + 180 * dx["long"], "km": 17500, "long": False}
            self.images["disque"].paste(dessiner_aiguille(self.base, self.e, p, dx,
                                                                self.plan.rayon, self.config_["aiguille"],
                                                                (COULEURS[self.config_["couleur"]],
                                                                 COULEURS[self.config_["couleur2"]]),
                                                                self.config_["marque"]))

    # --- actions
    def clic(self, ev, double):
        """Clic sur la carte."""
        if not hasattr(self, "e") or self.config_["double_clic"] and not double:
            return
        if "meteo" in self.toile.gettags("current"):        # deplacer la case ne fait pas tourner l'antenne
            return
        x, y = ev.x - self.ox - self.plan.cx * self.e, ev.y - self.oy - self.plan.cy * self.e
        if 12 * self.e < math.hypot(x, y) <= (self.plan.rayon + (10 if self.plan.compact else 22)) * self.e:
            self.focus_set()
            self.rotors[self.actif].aller(math.degrees(math.atan2(x, -y)))

    def choisir(self, i):
        self.actif = self.config_["actif"] = i
        self.enregistrer()
        self.dessiner()

    def changer_antenne(self):
        self.rotors[self.actif].changer_antenne()
        self.enregistrer()
        self.dessiner()

    def choisir_chemin(self, long_):
        self.long = long_
        self.calculer_dx()

    def tourner_saisie(self):
        self.calculer_dx()                      # aussi apres un collage a la souris
        texte, p = self.champ_dx.get().strip().upper(), self.rotors[self.actif]
        azel = lire_azel(texte) if p.reglages["elevation"] else None
        if azel:
            p.elever(azel[1]) if azel[0] is None else p.aller(*azel)
        elif re.fullmatch(r"\d{1,3}", texte) and int(texte) <= 360:
            p.aller(int(texte))
        elif self.dx:
            p.aller(self.dx["court"] + (180 if self.long else 0))
        elif annuaire.est_indicatif(texte):     # pas encore trouve : chercher, sans tourner
            if self.fiches.get(texte, {}).get("panne"):
                del self.fiches[texte]
            if texte not in self.fiches:
                self.chercher_om(texte)
        else:
            p.dire(tr("Tape un indicatif (W1AW), un locator (FN20) ou un azimut (290)"))

    def editer_memoire(self, n):
        """Petite fenetre : nom et azimut d'une memoire."""
        nom, az = self.config_["memoires"][n]
        p = self.rotors[self.actif]
        f = self.fen_memoire = tk.Toplevel(self, bg=PANNEAU, padx=18, pady=14)
        f.title(tr("Mémoire %d") % (n + 1))
        f.transient(self)
        f.resizable(False, False)
        f.geometry("+%d+%d" % (self.winfo_rootx() + 300, self.winfo_rooty() + 300))
        champs = []
        for k, (titre, v) in enumerate(((tr("Nom"), tr(nom) if nom else ""), (tr("Azimut (°)"), az if az is not None else
                                                      "" if p.az is None else round(p.az) % 360))):
            tk.Label(f, text=titre, bg=PANNEAU, fg=TEXTE, font=(POLICE_TEXTE, 10)).grid(
                row=k, column=0, sticky="w", padx=(0, 12), pady=4)
            c = self.champ(f, 16)
            c.insert(0, str(v))
            c.grid(row=k, column=1, ipady=3)
            champs.append(c)
        etat = tk.Label(f, bg=PANNEAU, fg=ORANGE, font=(POLICE_TEXTE, 10))
        etat.grid(row=2, column=0, columnspan=2, sticky="w")

        def garder(valeur):
            self.config_["memoires"][n] = valeur
            self.enregistrer(f)
            f.destroy()
            self.dessiner()

        def valider(ev=None):
            a, b = champs[0].get().strip(), champs[1].get().strip()
            if not a or not b.isdigit() or int(b) > 360:
                etat["text"] = tr("Il faut un nom et un azimut de 0 à 360.")
                return
            garder([a, int(b)])

        f.champs, f.valider = champs, valider
        f.bind("<Return>", valider)
        self.bouton(f, tr("Enregistrer"), valider, fond=SELECTION, gras=True).grid(
            row=3, column=1, sticky="e", pady=(10, 0))
        if nom:
            self.bouton(f, tr("Effacer"), lambda: garder(["", None])).grid(row=3, column=0, pady=(10, 0))
        champs[0].focus_set()

    # --- petits elements
    def bouton(self, parent, texte, action, fond=None, taille=10, gras=False):
        fond = fond or BOUTON
        return tk.Button(parent, text=tr(texte), command=action or (lambda: None), bg=fond, fg="white",
                         activebackground=fond, activeforeground="white", relief="flat", bd=0,
                         padx=10, pady=5, cursor="hand2", disabledforeground="#6b7b8b",
                         takefocus=0, highlightthickness=0,
                         font=(POLICE_TEXTE, taille, "bold" if gras else "normal"))

    def champ(self, parent, largeur):
        return tk.Entry(parent, width=largeur, bg=CHAMP, fg=TEXTE, insertbackground=TEXTE,
                        relief="flat", justify="center", font=(POLICE_FIXE, 12),
                        highlightthickness=1, highlightbackground=GRILLE, highlightcolor=CIBLE)

    def choisir_la_langue(self, code):
        """Change la langue tout de suite, dans toutes les fenetres."""
        self.config_["langue"] = code
        choisir_langue(code)
        self.enregistrer()
        self.dessiner()
        if self.fen_telephone and self.fen_telephone.winfo_exists():
            self.fen_telephone.destroy()
            self.ouvrir_telephone()

    def habiller(self):
        """Donne aux autres fenetres les couleurs du style neon, ou celles d'origine."""
        global FOND, PANNEAU, CHAMP, DISCRET, BOUTON, GRILLE, SELECTION, AIGUILLE
        T = self.T
        voulu = ((T["ciel"][2], T["carte"], T["champ"], T["discret"], T["normal"], T["bord"], T["or"], T["accent"])
                 if T.get("neon") else FENETRES)
        if voulu != (FOND, PANNEAU, CHAMP, DISCRET, BOUTON, GRILLE, SELECTION, AIGUILLE):
            FOND, PANNEAU, CHAMP, DISCRET, BOUTON, GRILLE, SELECTION, AIGUILLE = voulu
            self.style_ttk()

    def style_ttk(self):
        st = ttk.Style(self)
        st.theme_use("clam")
        st.configure("TNotebook", background=PANNEAU, borderwidth=0,
                     bordercolor=GRILLE, lightcolor=PANNEAU, darkcolor=PANNEAU)
        st.configure("TNotebook.Tab", background=BOUTON, foreground=TEXTE, padding=(14, 6),
                     font=(POLICE_TEXTE, 10), borderwidth=0)
        st.map("TNotebook.Tab", background=[("selected", SELECTION)])
        st.configure("TCombobox", fieldbackground=CHAMP, background=BOUTON, foreground=TEXTE,
                     arrowcolor=TEXTE, bordercolor=GRILLE, lightcolor=CHAMP, darkcolor=CHAMP)
        st.map("TCombobox", fieldbackground=[("readonly", CHAMP)], foreground=[("readonly", TEXTE)],
               selectbackground=[("readonly", CHAMP)], selectforeground=[("readonly", TEXTE)])
        for cle, v in (("background", CHAMP), ("foreground", TEXTE)):
            self.option_add("*TCombobox*Listbox." + cle, v)

    # --- configuration
    def charger(self):
        cfg = json.loads(json.dumps(CONFIG_DEFAUT))
        secours = veille.fichier_secours(FICHIER_CONFIG)
        try:
            source = FICHIER_CONFIG
            if self.reprise or not os.path.exists(source) and os.path.exists(secours):
                source, self.reprise = secours, self.reprise or "axerotor_f4gop.json absent"
            if not os.path.exists(source):
                source = next((a for a in ANCIENS if os.path.exists(a)), source)
                logo = os.path.join(os.path.dirname(source), "logo_perso.png")
                if os.path.exists(logo) and not os.path.exists(FICHIER_LOGO):
                    shutil.copyfile(logo, FICHIER_LOGO)
            with open(source, encoding="utf-8") as f:
                lu = json.load(f)
            # Les reglages absents (fichier de la 0.1) gardent leur valeur d'origine.
            cfg["accueil"] = lu.get("accueil", True)        # deja utilise : pas de bienvenue
            for cle in ("chercher_maj", "annuaires", "langue", "indicatif", "fenetre", "locator", "double_clic", "unite", "dessus", "simulation", "reseau_local", "alarme", "telephone", "tel_code",
                        "ligne_grise", "aiguille", "couleur", "couleur2",
                        "fond", "taille_logo", "actif", "style", "boutons", "couleurs_boutons", "forme_boutons", "taille_boutons",
                        "police_degres", "couleur_degres", "degres_cadran", "marque",
                        "vue_satellites", "sat_choisi", "lune", "satellites", "sat_mini", "sat_avance", "sat_fin",
                        "radio", "frequences", "calages",
                        "vent_alerte", "vent_seuil", "vent_avance", "vent_rappel", "vent_bip", "face_vent", "face_attente", "face_mini", "meteo", "meteo_lieu", "meteo_place",
                        "meteo_coins", "meteo_fond", "meteo_couleur", "meteo_voir", "memoires"):
                cfg[cle] = lu.get(cle, cfg[cle])
            cfg["radio"] = dict(CONFIG_DEFAUT["radio"], **cfg["radio"])
            for a, b in zip(cfg["rotors"], lu["rotors"]):
                a.update({k: b[k] for k in a if k in b})
            verifier_config(cfg)
            return cfg
        except FileNotFoundError:
            pass
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
            if not isinstance(e, OSError):
                veille.mettre_de_cote(source)
            if source == FICHIER_CONFIG and os.path.exists(secours):
                self.reprise = str(e) or type(e).__name__
                return self.charger()
            self.reprise = ""
            messagebox.showwarning(tr("Réglages"), tr("Le fichier de réglages n'est pas valable :\n%s\n\n"
                                   "Le programme démarre avec les réglages d'origine.") % e)
        return json.loads(json.dumps(CONFIG_DEFAUT))

    def enregistrer(self, parent=None):
        try:
            veille.enregistrer(FICHIER_CONFIG, json.dumps(self.config_, ensure_ascii=False, indent=2),
                               any(v[1] for v in self.config_["annuaires"].values()))
        except OSError as e:
            messagebox.showwarning(tr("Réglages"), tr("Réglages non enregistrés :\n%s") % e,
                                   parent=parent or self)

    # --- modes
    def demarrer_mode(self):
        for i, p in enumerate(self.rotors):
            if p.moteur:
                p.moteur.fermer()
            r = self.config_["rotors"][i]
            p.cap_vise, p.alerte, p.suivi = None, ("", 0), None
            p.appliquer(r)
            if self.simulation:
                p.moteur = RotorSimule((300, 60)[i], r)
            elif est_configure(r):
                p.moteur = (LiaisonReelle if r["boitier"] == AUTO and r["protocole"] != ROTCTL
                            else LiaisonHamlib)(r, self.journal)
            else:
                p.moteur = None
        # On ne montre que les rotors regles (les deux en simulation).
        self.visibles = [i for i, r in enumerate(self.config_["rotors"])
                         if self.simulation or est_configure(r)] or [0]
        if self.actif not in self.visibles:
            self.actif = self.visibles[0]
        self.faire_place()
        self.redimensionner()

    def faire_place(self):
        """Elevation mise ou enlevee dans les reglages : la fenetre s'agrandit ou se reduit d'autant."""
        avant, self.avec_el = self.avec_el, any(self.rotors[i].reglages["elevation"] for i in self.visibles) or self.config_["vue_satellites"]
        if avant in (None, self.avec_el) or self.state() != "normal" or not hasattr(self, "e"):
            return
        plus = {"large": (398, 0), "bandeau": (300, 0), "colonne": (0, 288)}.get(self.plan.nom, (0, 0))
        sens = self.e if self.avec_el else -self.e if self.plan.el else 0
        l, h = (round(v + p * sens) for v, p in zip((self.winfo_width(), self.winfo_height()), plus))
        l, h = min(l, self.winfo_screenwidth()), min(h, round(self.winfo_screenheight() * 0.92))
        self.geometry("%dx%d" % (l, h))
        x = self.winfo_x()
        if 0 <= x < self.winfo_screenwidth() < x + l:       # ne pas depasser a droite de l'ecran
            self.geometry("+%d+%d" % (self.winfo_screenwidth() - l, self.winfo_y()))

    def demarrer_udp(self):
        """Ecoute les autres logiciels sur les ports de PstRotator."""
        for e in self.ecoutes:
            e.fermer()
        self.ecoutes, occupes = [], []
        adresse = "0.0.0.0" if self.config_["reseau_local"] else "127.0.0.1"
        for i, ports in enumerate(PORTS_UDP):
            for port in ports:
                try:
                    self.ecoutes.append(EcouteUDP(self, i, port, adresse))
                except OSError:
                    occupes.append(port)
                    self.journal.put(tr("%s  UDP %-6d port occupé : PstRotator est-il ouvert ?")
                                     % (time.strftime("%H:%M:%S"), port))
        self.udp_bloque = any(p in occupes for p in PORTS_UDP[0])
        self.redimensionner()

    def stop_tout(self):
        for p in self.rotors:
            p.stop()

    # --- telephone (axerotor_telephone.py)
    def demarrer_telephone(self):
        """Ouvre ou ferme la page du telephone, selon les reglages."""
        if self.serveur_tel:
            self.serveur_tel.fermer()
        self.serveur_tel, self.panne_tel = None, ""
        if not self.config_["telephone"]:
            return
        self.photographier_etat()
        try:
            self.serveur_tel = telephone.Serveur(PourTelephone(self), self.config_["tel_code"])
        except OSError as e:
            self.panne_tel = str(e)
            self.noter_telephone(tr("page impossible à ouvrir : %s") % e)

    def noter_telephone(self, texte):
        self.journal.put(Texte.de("%s  %-10s %s", "%s  %-10s %s") % (time.strftime("%H:%M:%S"), tr("Téléphone"), texte))

    def photographier_etat(self):
        """Ce que le telephone montrera. Fait ici, car il lit depuis un autre fil."""
        couleurs = {VERT: self.T["ok"], ROUGE: self.T["alerte"], ORANGE: self.T["attente"]}
        self.etat_tel = time.monotonic(), {
            "actif": self.actif,
            "simulation": tr("SIMULATION : aucune antenne ne bouge") if self.simulation else "",
            "rotors": [{"n": i, "nom": (p.reglages["nom"] or tr("Rotor %d") % (i + 1))
                         + ("" if p.reglages["decalage2"] is None else " · %d" % p.antenne), "texte_az": p.texte_az,
                        "az": None if p.az is None else round(p.az, 1), "cible": p.cap_vise,
                        "el": None if p.el is None else round(p.el), "info": p.texte_info,
                        "descente": p.cap_descente(), "arretee": p.arretee(),
                        "couleur": couleurs.get(p.couleur, self.T["discret"])}
                       for i, p in enumerate(self.rotors) if i in self.visibles]}

    def ouvrir_telephone(self):
        """Fenetre du QR code."""
        if self.fen_telephone and self.fen_telephone.winfo_exists():
            self.fen_telephone.lift()
            return
        f = self.fen_telephone = tk.Toplevel(self, bg=PANNEAU, padx=20, pady=16)
        f.title(tr("Téléphone"))
        f.transient(self)
        f.attributes("-topmost", self.config_["dessus"])
        f.resizable(False, False)
        taille = min(self.winfo_fpixels("1i") / 96, 1.6)
        large = round(400 * taille)

        def ligne(parent, texte="", taille_=10, couleur=TEXTE, gras=False, **options):
            return tk.Label(parent, text=texte, bg=parent["bg"], fg=couleur,
                            font=(POLICE_TEXTE, taille_, "bold" if gras else "normal"), **options)

        haut = tk.Frame(f, bg=PANNEAU)
        haut.pack(fill="x")
        ligne(haut, tr("Azimut, STOP et Tourner sur le téléphone")).pack(side="left", padx=(0, 16))
        f.choix = Choix(haut, values=("Non", "Oui"), state="readonly", width=6, justify="center", font=(POLICE_TEXTE, 10))
        f.choix.set("Oui" if self.config_["telephone"] else "Non")
        f.choix.pack(side="right")
        f.corps = None

        def remplir():
            if f.corps:
                f.corps.destroy()
            c = f.corps = tk.Frame(f, bg=PANNEAU)
            c.pack(fill="x", pady=(14, 0))
            f.compte, f.adresse = None, ""
            if not self.config_["telephone"]:
                ligne(c, tr("Choisis « Oui » pour afficher le QR code."), couleur=DISCRET, wraplength=large).pack(anchor="w")
                return
            adresses = telephone.adresses()
            if not self.serveur_tel or not adresses:
                ligne(c, tr("page impossible à ouvrir : %s") % (self.panne_tel or tr("pas de réseau")), couleur="#ff7a7a",
                      wraplength=large, justify="left").pack(anchor="w")
                return
            f.image = tk.Label(c, bg=PANNEAU, bd=0)
            f.image.pack()
            ligne(c, tr("Scanne ce code avec ton téléphone"), 13, gras=True, wraplength=large).pack(pady=(10, 2))
            ligne(c, tr("Téléphone en Wi-Fi sur la même box que ce PC.\nLe PC peut rester en Ethernet."),
                  couleur=DISCRET, wraplength=large).pack()
            boite = tk.Frame(c, bg=CHAMP, padx=14, pady=8, highlightthickness=1, highlightbackground=GRILLE)
            boite.pack(fill="x", pady=(12, 10))
            boite.columnconfigure(0, weight=1)
            code = self.config_["tel_code"]
            ligne(boite, tr("Ou tape cette adresse"), 9, DISCRET).grid(row=0, column=0, sticky="w")
            ligne(boite, tr("Code"), 9, DISCRET).grid(row=0, column=1, sticky="w")
            ligne(boite, code[:3] + " " + code[3:], 14, AIGUILLE, True).grid(row=1, column=1, sticky="w")

            def montrer(adresse):
                f.adresse = "http://%s:%d/#%s" % (adresse, self.serveur_tel.port, code)
                qr = telephone.qr_code(f.adresse)
                n, pas = len(qr) + 8, max(4, round(260 * taille / (len(qr) + 8)))       # 4 cases de marge
                im = Image.new("L", (n, n), 255)
                im.putdata([0 if 4 <= l < n - 4 and 4 <= k < n - 4 and qr[l - 4][k - 4] else 255
                            for l in range(n) for k in range(n)])
                f.photo = ImageTk.PhotoImage(im.resize((n * pas, n * pas), Image.NEAREST), master=f)
                f.image["image"] = f.photo

            if len(adresses) > 1:       # plusieurs cartes reseau : laisser choisir
                a = ttk.Combobox(boite, values=["%s:%d" % (v, self.serveur_tel.port) for v in adresses],
                                 state="readonly", width=20, font=(POLICE_TEXTE, 11))
                a.current(0)
                a.bind("<<ComboboxSelected>>", lambda ev: montrer(adresses[a.current()]))
                a.grid(row=1, column=0, sticky="w")
                ligne(c, tr("Si la page ne s'ouvre pas, essaie l'autre adresse."), 9, DISCRET, wraplength=large).pack(anchor="w")
            else:
                ligne(boite, "%s:%d" % (adresses[0], self.serveur_tel.port), 14, gras=True).grid(row=1, column=0, sticky="w")
            montrer(adresses[0])
            f.compte = ligne(c, "", 11, VERT)
            f.compte.pack(anchor="w")
            if os.name == "nt":
                ligne(c, tr("La première fois, Windows demande une autorisation : clique sur « Autoriser l'accès »."), 9,
                      ORANGE, wraplength=large, justify="left").pack(anchor="w", pady=(6, 0))
            ligne(c, tr("Avant de tourner, vérifie que personne n'est sur le pylône. "
                        "Pour une urgence, l'arrêt du boîtier reste le plus sûr."), 9,
                  ORANGE, wraplength=large, justify="left").pack(anchor="w", pady=(6, 0))
            compter()

        def compter():
            """Une fois par seconde, tant que cette partie de la fenetre existe."""
            if f.compte is None or not f.compte.winfo_exists():
                return
            n = self.serveur_tel.telephones() if self.serveur_tel else 0
            f.compte["text"] = "● " + (tr("Téléphones connectés : %d") % n if n else tr("Aucun téléphone connecté"))
            f.compte["fg"] = VERT if n else DISCRET
            f.minuterie = f.after(1000, compter)

        def relancer():
            if getattr(f, "minuterie", None):
                f.after_cancel(f.minuterie)
                f.minuterie = None
            self.enregistrer(f)
            self.demarrer_telephone()
            remplir()

        def changer(ev=None):
            oui = f.choix.get() == "Oui"
            if oui != self.config_["telephone"]:
                if oui and not self.config_["tel_code"]:
                    self.config_["tel_code"] = "%06d" % secrets.randbelow(10 ** 6)
                self.config_["telephone"] = oui
                relancer()

        def nouveau_code():
            """Les telephones deja connectes devront scanner a nouveau."""
            self.config_["tel_code"] = "%06d" % secrets.randbelow(10 ** 6)
            relancer()

        f.changer, f.nouveau_code = changer, nouveau_code
        f.choix.bind("<<ComboboxSelected>>", changer)
        bas = tk.Frame(f, bg=PANNEAU)
        bas.pack(side="bottom", fill="x", pady=(16, 0))
        self.bouton(bas, "Changer le code", nouveau_code).pack(side="left")
        self.bouton(bas, "Fermer", f.destroy).pack(side="right")
        remplir()

    # --- correspondant
    def calculer_dx(self):
        texte = self.champ_dx.get().strip().upper()
        self.dx, self.texte_dx, self.info_dx, fiche = None, "", "", None
        if self.t_om:
            self.after_cancel(self.t_om)
        self.t_om = None
        try:
            lat, lon = locator_vers_latlon(texte)
        except ValueError:
            azel = lire_azel(texte) if self.rotors[self.actif].reglages["elevation"] else None
            if azel:
                self.texte_dx = (tr("Élévation %d°") % azel[1] if azel[0] is None else "%d° / %d°" % azel)
            elif re.fullmatch(r"\d{1,3}", texte) and int(texte) <= 360:
                self.texte_dx = tr("Azimut %d°") % int(texte)
            elif annuaire.est_indicatif(texte):
                fiche = self.fiches.get(texte)
                if fiche is None:               # on attend la fin de la frappe avant de chercher
                    self.texte_dx = tr("Recherche...") if texte == self.cherche_om else "..."
                    self.t_om = self.after(900, lambda: self.chercher_om(texte))
                elif "raison" in fiche:
                    self.texte_dx, self.info_dx = tr(fiche["titre"]), tr(fiche["raison"])
            elif len(texte) >= 6:
                self.texte_dx = tr("Non reconnu")
            if not fiche or "raison" in fiche:
                self.afficher_dx()
                return
            lat, lon = fiche["lat"], fiche["lon"]
            self.info_dx = ("%s · %s · %s" % (texte, fiche["locator"], fiche["site"]) if fiche["precis"] else
                            tr("%s · %s (position du pays)") % (texte, fiche["pays"][:24]))
        court, km = cap_distance(*self.centre, lat, lon)
        cap = round(court + 180 if self.long else court) % 360
        self.dx = {"court": court, "km": km, "long": self.long}
        dist = 2 * math.pi * 6371 - km if self.long else km
        if self.config_["unite"] == "miles":
            dist /= 1.609344
        self.texte_dx = "%s%d° · %s %s" % ("≈ " if fiche and not fiche["precis"] else "", cap,
                                           format(round(dist), ",").replace(",", " "), self.config_["unite"])
        self.afficher_dx()

    def afficher_dx(self):
        t = self.toile
        texte = self.texte_dx or (tr("Indicatif, locator, azimut") if self.plan.compact else "")
        t.itemconfig("dx", text=texte, fill=self.T["accent"] if self.texte_dx else self.T["discret"])
        if self.plan.compact:
            taille = self.tenir(texte, 12, 124)
        else:
            taille = self.tenir(texte, 16, 150)
            aide = tr("290/45 : azimut et élévation.  /45 : élévation") if self.rotors[self.actif].reglages[
                "elevation"] else tr("Clique sur la carte, ou tape puis Tourner")
            t.itemconfig("aide", text=self.info_dx or aide, font=self.police(self.tenir(aide, 11.5, DL - 36, False)),
                         fill=self.T["texte"] if self.info_dx else self.T["discret"])
        t.itemconfig("dx", font=self.police(taille, True))
        t.itemconfig("court", fill=self.T["discret"] if self.long else self.T["accent"])
        t.itemconfig("long", fill=self.T["accent"] if self.long else self.T["discret"])

    # --- recherche d'un OM par son indicatif
    def chercher_om(self, appel):
        """Cherche sa position sur Internet. L'antenne ne bouge pas : l'OM voit d'abord
        l'azimut, puis clique sur Tourner."""
        if appel == self.cherche_om:
            return
        self.cherche_om = appel
        comptes = {site: (nom, annuaire.retrouver(garde))
                   for site, (nom, garde) in self.config_["annuaires"].items()}

        def noter(site, cause):
            self.journal.put(tr("%s  annuaire %s : %s") % (time.strftime("%H:%M:%S"), site, (
                tr("compte refusé, à vérifier dans Options avancées") if cause == "refuse" else
                tr("pas de réponse (%s)") % cause)))

        def travail():
            try:
                fiche = annuaire.chercher(appel, comptes, noter)
            except annuaire.Introuvable as e:
                fiche = {"titre": "Introuvable", "raison": "En mer ou en vol : pas de position"
                         if "mer" in str(e) else "Indicatif inconnu : tape son locator"}
            except Exception:       # panne d'Internet ou reponse inattendue
                fiche = {"titre": "Pas de réponse", "raison": "Annuaire injoignable : tape son locator",
                         "panne": True}
            return lambda: self.om_trouve(appel, fiche)

        self.en_arriere_plan(travail)
        self.calculer_dx()

    def om_trouve(self, appel, fiche):
        if self.cherche_om == appel:
            self.cherche_om = ""
        self.fiches[appel] = fiche
        if self.champ_dx.get().strip().upper() == appel:
            self.calculer_dx()

    # --- satellites
    @property
    def vue_sat(self):
        """Vrai si la vue du ciel est a l'ecran (la fenetre peut etre trop petite pour elle)."""
        return self.decor_ciel is not None

    def deux_ecrans(self):
        """Vrai s'il faut la place d'un ecran a cote de la carte : elevation ou ciel."""
        return self.config_["vue_satellites"] or self.rotors[self.actif].reglages["elevation"]

    def basculer_satellites(self):
        self.basculer_ciel(self.config_["sat_choisi"] or self.dernier_satellite)

    def basculer_lune(self):
        self.basculer_ciel(lune.NUMERO)

    def basculer_ciel(self, numero):
        """Montre la vue du ciel sur la Lune ou un satellite, ou la ferme si elle y est deja."""
        if self.config_["vue_satellites"] and numero != self.config_["sat_choisi"]:
            if self.rotors[self.actif].suivi:
                self.rotors[self.actif].dire(tr("Arrête d'abord le suivi en cours"))
            else:
                self.choisir_satellite(numero)
            return
        self.config_["vue_satellites"] = not self.config_["vue_satellites"]
        if self.config_["vue_satellites"] and not self.rotors[self.actif].suivi:
            self.choisir_satellite(numero)
        self.enregistrer()
        self.faire_place()
        self.redimensionner()

    def liste_satellites(self):
        """La Lune, puis les satellites de l'OM : [[numero, nom, coche]]."""
        return [[lune.NUMERO, tr("Lune"), self.config_["lune"]]] + self.config_["satellites"]

    def orbite(self, numero):
        """L'orbite a utiliser, ou None si elle manque ou si elle est trop vieille."""
        if numero == lune.NUMERO:
            return lune.Lune()
        o = self.orbites.get(numero)
        return o if o and abs(time.time() - o.epoque) <= satellites.PERIMEES else None

    def nom_satellite(self, numero):
        return next((nom for n, nom, _ in self.liste_satellites() if n == numero), str(numero))

    def passage_montre(self):
        """Celui que suit le rotor affiche, sinon le prochain du satellite choisi, ou None."""
        suivi, t = self.rotors[self.actif].suivi, time.time()
        return suivi.passage if suivi else next(
            (p for p in self.passages if p.numero == self.config_["sat_choisi"] and p.coucher > t), None)

    def veiller_satellites(self):
        """Une fois par seconde, si les satellites servent : orbites du jour et passages."""
        if time.monotonic() - self.t_satellites < 1:
            return
        self.t_satellites = time.monotonic()
        fenetre = self.fen_satellites if self.fen_satellites and self.fen_satellites.winfo_exists() else None
        if not (self.config_["vue_satellites"] or fenetre):
            return
        if time.time() - self.t_orbites > satellites.FRAICHES and not self.cherche_orbites \
                and (not self.t_essai or time.monotonic() - self.t_essai > 2 * 3600) \
                and not os.environ.get("AXEROTOR_SANS_MAJ"):
            self.chercher_orbites([v[0] for v in self.config_["satellites"]])
        choisis = tuple(n for n, _, coche in self.liste_satellites() if coche)
        cle = choisis, self.centre, self.config_["sat_mini"], self.t_orbites, time.time() // 600
        if cle != self.cle_passages and not self.calcule:
            self.calcule = True
            orbites, station, debut = [self.orbites[n] for n in choisis if n in self.orbites], \
                satellites.Station(*self.centre), time.time()

            def travail():
                trouves = []
                for o in orbites:
                    if abs(debut - o.epoque) < satellites.PERIMEES:
                        trouves += satellites.passages(o, station, debut, 24, cle[2])
                if lune.NUMERO in choisis:
                    trouves += lune.passages(station, debut)
                trouves.sort(key=lambda p: p.lever)
                return lambda: self.passages_calcules(cle, trouves)
            self.en_arriere_plan(travail)
        if fenetre:
            fenetre.rafraichir()

    def passages_calcules(self, cle, trouves):
        self.passages, self.cle_passages, self.calcule, self.vue_ciel = trouves, cle, False, None

    def chercher_orbites(self, numeros, suite=None):
        """Telecharge les orbites. suite(trouvees) : pour le satellite que l'OM vient de demander."""
        self.cherche_orbites, self.t_essai = True, time.monotonic()

        def travail():
            try:
                trouvees = satellites.telecharger(numeros)
            except Exception as e:      # pas d'Internet : les orbites d'avant servent encore
                trouvees, raison = None, annuaire.raison(e)
                self.journal.put(tr("%s  orbites : pas de réponse (%s)") % (time.strftime("%H:%M:%S"), raison))
            return lambda: self.orbites_trouvees(trouvees, suite)
        self.en_arriere_plan(travail)

    def orbites_trouvees(self, trouvees, suite):
        self.cherche_orbites, self.panne_orbites = False, trouvees is None
        if trouvees:
            self.orbites, self.t_orbites = trouvees, time.time()
            try:
                satellites.ecrire(FICHIER_ORBITES, trouvees)
            except OSError as e:
                self.journal.put("%s  %s" % (time.strftime("%H:%M:%S"), e))
        if suite:
            suite(trouvees)

    def age_orbites(self):
        """-> (texte, vrai si c'est un souci)."""
        if self.cherche_orbites:
            return tr("Recherche des orbites..."), False
        if not self.orbites:
            return tr("Pas d'orbites : il faut Internet une première fois"), True
        jours = int((time.time() - self.t_orbites) / 86400)
        if jours < 1:
            return tr("Orbites mises à jour : aujourd'hui"), False
        return tr("Orbites mises à jour : il y a %d jours") % jours, jours > 7

    def suivre_passage(self, passage):
        """Commence, ou arrete si ce passage est deja suivi."""
        p = self.rotors[self.actif]
        if p.suivi and p.suivi.passage.numero == passage.numero \
                and abs(p.suivi.passage.lever - passage.lever) < 60:
            p.stop()
            return
        if p.moteur is None:
            p.dire(tr("Clique sur Réglages pour le connecter"))
            return
        self.choisir_satellite(passage.numero)
        p.suivre(Poursuite(p, passage, self.nom_satellite(passage.numero), self.config_["sat_avance"],
                           self.config_["sat_fin"]))
        if p.suivi.franchit:
            p.dire(tr("Ce passage franchit la butée : l'antenne fera un tour"), duree=8)

    def bouton_suivre(self):
        p = self.rotors[self.actif]
        if p.suivi:
            p.stop()
            return
        passage = self.passage_montre()
        if passage:
            self.suivre_passage(passage)
        else:
            p.dire(tr("Pas de passage de %s dans les 24 heures") % self.nom_satellite(self.config_["sat_choisi"]))

    def choisir_satellite(self, numero):
        if self.pilote and self.pilote.passage.numero != numero:
            self.arreter_doppler()
        if numero != self.config_["sat_choisi"]:
            avant = self.config_["sat_choisi"]
            self.dernier_satellite = numero or avant
            self.config_["sat_choisi"], self.vue_ciel = numero, None
            self.enregistrer()
            if lune.NUMERO in (avant, numero):  # le bouton allume change
                self.redimensionner()

    def menu_satellites(self):
        """Choix du satellite montre. Un suivi en cours continue : il faut l'arreter pour changer."""
        if self.rotors[self.actif].suivi:
            self.rotors[self.actif].dire(tr("Arrête d'abord le suivi en cours"))
            return
        m = self.menu_ = self.nouveau_menu()
        for numero, nom, coche in self.liste_satellites():
            if coche:
                m.add_command(label=("✓  " if numero == self.config_["sat_choisi"] else "     ") + nom,
                              command=lambda n=numero: self.choisir_satellite(n))
        m.add_separator()
        m.add_command(label="     " + tr("Satellites et passages..."), command=self.ouvrir_satellites)
        m.add_command(label="     " + tr("Radio et Doppler") + "...", command=self.ouvrir_radio)
        m.tk_popup(self.winfo_pointerx(), self.winfo_pointery())

    def ouvrir_satellites(self):
        if self.fen_satellites and self.fen_satellites.winfo_exists():
            self.fen_satellites.lift()
            return
        self.fen_satellites, self.t_satellites = FenetreSatellites(self), 0

    def dessiner_ciel(self):
        """Ce qui ne bouge pas dans la vue du ciel : le radar, les cases, les boutons.
        rafraichir_ciel() y met le satellite, l'antenne et les heures."""
        (x, y), grand, T, t = self.plan.el, bool(self.plan.a), self.T, self.toile
        # radar ; cases : coin, taille, pas ; tailles du titre et de la valeur
        rayon, cx, cy, o = (102, x + 140, y + 196, 14) if grand else (66, x + 95, y + 120, 10)
        quatre = self.rotors[self.actif].reglages["elevation"]
        if grand:
            bx, by, bl, bh, pas, petit, gros = x + 272, y + 62, 96, 60, 69, 10, 20
        else:
            bx, by, bl, bh, pas, petit, gros = (x + 184, y + 42, 88, 40, 44, 8, 15) if quatre else (
                x + 184, y + 48, 88, 43, 50, 8, 17)
        self.decor_ciel = self.decor_radar(rayon), rayon
        for nom, a in zip(CARDINAUX[LANGUE], (0, 90, 180, 270)):
            dx, dy = polaire(0, a, rayon + (18 if grand else 13))
            self.texte(cx + dx, cy + dy, nom, o, T["accent" if a == 0 else "texte"], True, "center")
        t.create_image(round(self.ox + cx * self.e), round(self.oy + cy * self.e), tags="ciel")
        clair = "#%02x%02x%02x" % nuance(rvb(T["carte"]), -0.05 if sum(rvb(T["carte"])) > 600 else 0.09)
        for k, marque in enumerate(("lever", "maxi", "coucher") + (("el",) if quatre else ())):
            self.cadre(bx, by + k * pas, bl, bh, clair, None, 9)
            self.texte(bx + bl / 2, by + k * pas + bh * 0.28, "", petit, T["discret"], True, "center", marque + "_titre")
            self.texte(bx + bl / 2, by + k * pas + bh * 0.66, "", gros, T["accent" if marque == "el" else "texte"], True,
                       "center", marque + "_sat")
        self.place_case = bl - 8, petit
        if grand:
            self.texte(x + 20, y + 25, tr("Ciel"), 16, T["texte"], True)
            self.texte(x + 364, y + 25, "", 12, T["discret"], ancre="e", marque="legende_ciel")
            self.texte(x + 20, y + 366, "", 13, T["discret"], True, marque="reste_titre")
            self.texte(x + 20, y + 401, "", 40, T["grad"], True, marque="reste_sat")
            self.texte(x + 32, y + 497, "", 18, T["texte"], True, marque=("choix_sat", "nom_sat"))
            self.texte(x + 170, y + 497, "▼", 12, T["accent"], True, "e", "choix_sat")
            self.bouton_rond(x + 196, y + 473, 172, 48, tr("SUIVI EN COURS"), self.bouton_suivre, "or", 14,
                             marque="suivre_sat", cle="suivre")
            sur_radio = bool(self.config_["radio"]["com"]) and self.config_["sat_choisi"] != lune.NUMERO
            if sur_radio:                       # la radio prend la place des passages
                self.texte(x + 364, y + 366, tr("Passages") + "  ▸", 12, T["accent"], True, "e", "tout_sat")
                self.dessiner_radio(x, y + 548)
            else:
                self.texte(x + 20, y + 564, "", 12, T["discret"], True, marque="titre_suivants")
                self.texte(x + 364, y + 564, tr("Tout voir") + "  ▸", 12, T["accent"], True, "e", "tout_sat")
                for k in range(3):                  # la Lune : un titre a gauche, une valeur a droite
                    self.texte(x + 20, y + 588 + 25 * k, "", 13, T["discret"], marque="lune%d0" % k)
                    self.texte(x + 364, y + 588 + 25 * k, "", 14, T["texte"], True, "e", "lune%d1" % k)
            for k in range(0 if sur_radio else 3):
                for j, (dx, ancre) in enumerate(((20, "w"), (82, "w"), (240, "e"), (364, "e"))):
                    self.texte(x + dx, y + 588 + 25 * k, "", 14, T["discret" if j == 3 else "accent" if j == 1 else "texte"],
                               True, ancre, "passage%d%d" % (k, j))
        else:
            self.cadre(x + 12, y + 8, 94, 23, clair, T["accent"], 11, "choix_sat")
            self.texte(x + 22, y + 19.5, "", 12.5, T["texte"], True, marque=("choix_sat", "nom_sat"))
            self.texte(x + 98, y + 19.5, "▼", 8, T["accent"], True, "e", "choix_sat")
            self.texte(x + 272, y + 19.5, tr("Tout voir"), 11, T["accent"], True, "e", "tout_sat")
            self.texte(x + 12, y + 230, "", 8.5, T["discret"], True, marque="reste_titre")
            self.texte(x + 12, y + 249, "", 21, T["grad"], True, marque="reste_sat")
            self.bouton_rond(x + 146, y + 230, 126, 33, tr("SUIVI EN COURS"), self.bouton_suivre, "or", 12.5,
                             marque="suivre_sat", cle="suivre")
        self.au_clic("choix_sat", self.menu_satellites)
        self.au_clic("tout_sat", self.ouvrir_satellites)
        if not self.logo_actif():               # sur la carte : trace, zone couverte, satellite
            t.create_image(round(self.ox + self.plan.cx * self.e), round(self.oy + self.plan.cy * self.e), tags="carte_sat")
        self.vue_ciel = None

    def decor_radar(self, rayon):
        """L'ecran radar : disque, cercles a 30 et 60 degres, graduations. En double taille."""
        T, u = self.T, 2 * self.e
        n = round((rayon + 9) * self.e) * 2
        im, r_ = Image.new("RGBA", (2 * n, 2 * n), (0, 0, 0, 0)), rayon * u
        vif, fond = rvb(T["grad"]), rvb(T["champ"])
        centre, bord = (tuple(round(b + (a - b) * k) for a, b in zip(vif, fond)) for k in (0.28, 0.07))
        g = Image.radial_gradient("L").resize((round(2 * r_),) * 2, Image.BILINEAR)
        disque = Image.new("L", im.size, 0)
        ImageDraw.Draw(disque).ellipse(rond(n, r_), fill=255)
        lueur = Image.new("L", (n // 2, n // 2), 0)     # halo autour du cercle, fait en petit
        ImageDraw.Draw(lueur).ellipse(rond(n / 4, r_ / 4), outline=170, width=max(1, round(u)))
        lueur = lueur.filter(ImageFilter.GaussianBlur(u * 0.8)).resize(im.size, Image.BILINEAR)
        im = Image.composite(Image.new("RGBA", im.size, vif + (255,)), Image.new("RGBA", im.size, vif + (0,)), lueur)
        plein = Image.new("RGBA", im.size, bord + (255,))
        plein.paste(ImageOps.colorize(g, centre, bord, blackpoint=0, whitepoint=181), (round(n - r_), round(n - r_)))
        im.paste(plein, (0, 0), disque)
        traits = Image.new("RGBA", im.size, vif + (0,))
        d, fin = ImageDraw.Draw(traits), max(2, round(0.8 * u))
        d.line((n - r_, n, n + r_, n), fill=vif + (75,), width=fin)
        d.line((n, n - r_, n, n + r_), fill=vif + (75,), width=fin)
        for k in (1 / 3, 2 / 3):
            d.ellipse(rond(n, r_ * k), outline=vif + (115,), width=fin)
        for a in range(0, 360, 10):
            d.line(polaire(n, a, r_ + 2 * u) + polaire(n, a, r_ + (6 if a % 30 == 0 else 4) * u),
                   fill=vif + (210 if a % 30 == 0 else 110,), width=max(2, round(0.9 * u)))
        d.ellipse(rond(n, r_), outline=vif + (255,), width=max(2, round(1.7 * u)))
        return Image.alpha_composite(im, traits)

    def rafraichir_ciel(self, p, couleur):
        """Une fois par seconde, ou des que l'antenne bouge."""
        t, T, h = self.toile, self.T, time.time()
        suivi = p.suivi
        numero = suivi.passage.numero if suivi else self.config_["sat_choisi"]
        vue = (int(h), numero, id(suivi), None if p.az is None else round(p.az), None if p.el is None else round(p.el),
               couleur, len(self.passages))
        if vue == self.vue_ciel:
            return
        carte = self.vue_ciel is None or vue[1] != self.vue_ciel[1] or vue[0] // 5 != self.vue_ciel[0] // 5
        self.vue_ciel = vue
        passage, orbite = self.passage_montre(), suivi.passage.orbite if suivi else self.orbite(numero)
        try:
            ici = satellites.Station(*self.centre).viser(orbite, h) if orbite else None
        except ValueError:
            ici = orbite = None
        texte = lambda marque, v, **options: t.itemconfig(marque, text=v, **options)
        nom = self.nom_satellite(numero)
        texte("nom_sat", nom, font=self.police(self.tenir(nom, *((18, 118) if self.plan.a else (12.5, 62))), True))
        texte("suivre_sat", tr("SUIVRE") if not suivi else tr("SUIVI EN COURS") if h >= suivi.passage.lever
              else tr("EN ATTENTE"))

        def case(marque, titre, v):
            titre = str(titre).upper()
            texte(marque + "_titre", titre, font=self.police(self.tenir(titre, self.place_case[1], self.place_case[0]), True))
            texte(marque + "_sat", v)

        def reste(titre, v, taille):
            titre = str(titre).upper()
            texte("reste_titre", titre, font=self.police(self.tenir(titre, 13 if grand else 8.5, 340 if grand else 128), True))
            texte("reste_sat", v, font=self.police(taille if titre else min(taille, 15 if grand else 10), True),
                  width=round((340 if grand else 128) * self.e))

        grand = bool(self.plan.a)
        case("lever", tr("Lever"), heure_utc(passage.lever) if passage else "--")
        case("coucher", tr("Coucher"), heure_utc(passage.coucher) if passage else "--")
        if passage and ici and ici[1] > 0 and p.el is None:         # azimut seul : l'elevation du satellite
            case("maxi", tr("Élévation"), "%d°" % round(ici[1]))
        else:
            case("maxi", tr("maxi à %s") % heure_utc(passage.t_maxi) if passage else tr("Élévation maxi"),
                 "%d°" % round(passage.maxi) if passage else "--")
        case("el", tr("Antenne"), "--°" if p.el is None else "%d°" % round(p.el))
        t.itemconfig("el_sat", fill=couleur)
        if passage:
            fin, titre = (passage.coucher, tr("coucher dans")) if h >= passage.lever else (passage.lever, tr("lever dans"))
            v = duree(fin - h)
            reste(titre, v, self.tenir(v, 40 if grand else 21, 340 if grand else 128))
        else:
            souci, grave = ("", False) if numero == lune.NUMERO else self.age_orbites()
            reste("", souci if grave or self.cherche_orbites or not orbite else tr("pas de passage dans les 24 h"), 15)
        if self.plan.a:
            la_lune = numero == lune.NUMERO
            legende = "━ %s   ● %s" % (tr("antenne"), tr("Lune") if la_lune else tr("satellite"))
            texte("legende_ciel", legende, font=self.police(self.tenir(legende, 12, 250, False)))
            titre = tr("Lune, pour l'EME") if la_lune else tr("Prochains passages (UTC)")
            texte("titre_suivants", titre, font=self.police(self.tenir(titre, 12, 230), True))
            suivants = [] if la_lune else [q for q in self.passages if q.lever > h and q is not passage or q is passage and h < q.lever][:3]
            for k in range(3):
                q = suivants[k] if k < len(suivants) else None
                for j, v in enumerate((heure_utc(q.lever), self.nom_satellite(q.numero), tr("maxi %d°") % round(q.maxi),
                                       "%03d° → %03d°" % (round(q.points[0][1]) % 360, round(q.points[-1][1]) % 360))
                                      if q else ("",) * 4):
                    texte("passage%d%d" % (k, j), v)
            for k, ligne in enumerate(self.infos_lune(passage, h) if la_lune else (("", ""),) * 3):
                texte("lune%d0" % k, ligne[0], font=self.police(self.tenir(ligne[0], 13, 200, False)))
                texte("lune%d1" % k, ligne[1])
        self.images["ciel"] = ImageTk.PhotoImage(self.image_ciel(p, passage, ici, h))
        t.itemconfig("ciel", image=self.images["ciel"])
        if carte and t.find_withtag("carte_sat"):
            self.images["carte_sat"] = ImageTk.PhotoImage(self.image_trace(orbite, nom, h))
            t.itemconfig("carte_sat", image=self.images["carte_sat"])
            t.delete("etiquette_sat")
            if self.place_sat:
                x, y = (self.place_sat[0] / self.e + self.plan.cx, self.place_sat[1] / self.e + self.plan.cy)
                y += -24 if self.place_sat[1] > -0.8 * self.plan.rayon * self.e else 24
                n = self.texte(x, y, nom, 13, "#ffffff", True, "center", "etiquette_sat")
                a, b, c, d = t.bbox(n)
                m = round(6 * self.e)
                t.tag_raise(n, self.cadre((a - m - self.ox) / self.e, (b - m / 3 - self.oy) / self.e, (c - a + 2 * m) / self.e,
                                          (d - b + 2 * m / 3) / self.e, "#05050f", T["cercle"], 8, "etiquette_sat"))

    def infos_lune(self, passage, h):
        """Trois lignes : (titre, valeur)."""
        km = lune.ecliptique(h)[2]
        q = next((q for q in self.passages if q.numero == lune.NUMERO and q.lever > h and q is not passage), None)
        return ((tr("Distance"), "{:,} km".format(100 * round(km / 100)).replace(",", " ")),
                (tr("Perte due à la distance"), en_dB(lune.perte(km))),
                (tr("Lever suivant (UTC)"), "%s   %s" % (time.strftime("%d/%m %H:%M", time.gmtime(q.lever)),
                                                      tr("maxi %d°") % round(q.maxi)) if q else "--"))

    def image_ciel(self, p, passage, ici, h):
        """Le radar, le faisceau de l'antenne, la trajectoire du passage et le satellite."""
        T, u, (im, rayon) = self.T, 2 * self.e, self.decor_ciel
        c, r_, vif, accent = im.width / 2, rayon * u, rvb(T["grad"]), rvb(T["accent"])

        def lieu(az, el):
            return polaire(c, az, r_ * (90 - max(0, el)) / 90)

        def point(d, q, k, **traits):
            d.ellipse((q[0] - k * u, q[1] - k * u, q[0] + k * u, q[1] + k * u), **traits)

        if p.az is not None:                    # la trainee du radar suit l'azimut de l'antenne
            calque = Image.new("RGBA", im.size, vif + (0,))
            d = ImageDraw.Draw(calque)
            for k in range(0, 60, 2):
                d.pieslice(rond(c, r_ - u), p.az - 90 - k - 2, p.az - 90 - k, fill=vif + (round(150 * (1 - k / 60) ** 1.6),))
            d.line((c, c) + lieu(p.az, 0), fill=rvb(T["ok"], 255), width=round(2 * u))
            im = Image.alpha_composite(im, calque)
        calque = Image.new("RGBA", im.size, vif + (0,))
        d = ImageDraw.Draw(calque)
        if passage:
            pts = [(q[0], lieu(*q[1:])) for q in passage.points]
            for k, ((_, a), (heure, b)) in enumerate(zip(pts, pts[1:])):
                x = k / max(1, len(pts) - 2)
                teinte = tuple(round(v + (w - v) * x) for v, w in zip(vif, accent)) + (255,)
                large = 2.2 if heure <= h else 1.4         # deja parcouru : plus epais
                d.line(a + b, fill=teinte, width=round(2 * large * u))
                point(d, b, large * 0.98, fill=teinte)
            petit = calque.resize((im.width // 4, im.height // 4), Image.BILINEAR).filter(ImageFilter.GaussianBlur(u * 0.7))
            im = Image.alpha_composite(im, petit.resize(im.size, Image.BILINEAR))
            im = Image.alpha_composite(im, calque)
        d = ImageDraw.Draw(im)
        if p.az is not None and p.el is not None:
            az, el = satellites.retourner(p.az, p.el) if p.el > 90 else (p.az, p.el)
            point(d, lieu(az, el), 10 if self.plan.a else 8, outline=rvb(T["ok"], 255), width=round(2.2 * u))
        visible = ici and ici[1] > 0
        if visible or passage and h < passage.lever:        # avant le lever : la ou il apparaitra
            x, y = lieu(*ici) if visible else pts[0][1]
            k = u * (1.15 if self.plan.a else 0.95)
            if passage and passage.numero == lune.NUMERO or not passage and self.config_["sat_choisi"] == lune.NUMERO:
                dessiner_lune(d, x, y, 8.5 * k, h, self.centre[0] >= 0)
                return im.resize((im.width // 2, im.height // 2), Image.LANCZOS)
            for a in (-1, 1):
                g, q = sorted((x + a * 4 * k, x + a * 10 * k))
                d.rectangle((g, y - 3 * k, q, y + 3 * k), fill=(77, 141, 255, 255), outline=(255, 255, 255, 255),
                            width=max(1, round(0.7 * k)))
            d.rectangle((x - 3.4 * k, y - 4.2 * k, x + 3.4 * k, y + 4.2 * k), fill=(255, 255, 255, 255),
                        outline=(10, 12, 26, 255), width=max(1, round(0.6 * k)))
        return im.resize((im.width // 2, im.height // 2), Image.LANCZOS)

    def image_trace(self, orbite, nom, h):
        """Sur la carte : la trace au sol de l'heure qui vient, la zone couverte et le satellite."""
        rayon = round(self.plan.rayon * self.e)
        im = Image.new("RGBA", (4 * rayon, 4 * rayon), (255, 255, 255, 0))
        self.place_sat = None
        if not orbite:
            return im.resize((2 * rayon, 2 * rayon))
        d, c, u = ImageDraw.Draw(im), 2 * rayon, 2 * self.e

        def lieu(lat, lon):
            cap, km = cap_distance(*self.centre, lat, lon)
            return polaire(c, cap, 2 * rayon * km / (6371 * math.pi))

        try:
            for k in range(-5, 91):
                a, b = (lieu(*orbite.dessous(h + 60 * k + s)[:2]) for s in (0, 34))
                if math.dist(a, b) < rayon / 3:         # le bord du disque est l'autre bout du monde
                    for teinte, large in (((10, 12, 26, 150), 3.4), ((255, 255, 255, 225), 1.7)):
                        d.line(a + b, fill=teinte, width=max(1, round(large * u)))
            lat, lon, haut = orbite.dessous(h)
        except ValueError:                              # retombe
            return im.resize((2 * rayon, 2 * rayon))
        g, la, zone = math.acos(6371 / (6371 + max(1, haut))), math.radians(lat), []
        for b in range(0, 361, 4):
            b = math.radians(b)
            l2 = math.asin(math.sin(la) * math.cos(g) + math.cos(la) * math.sin(g) * math.cos(b))
            o2 = math.radians(lon) + math.atan2(math.sin(b) * math.sin(g) * math.cos(la),
                                                math.cos(g) - math.sin(la) * math.sin(l2))
            zone.append(lieu(math.degrees(l2), math.degrees(o2)))
        for a, b in zip(zone, zone[1:]):
            if math.dist(a, b) < rayon / 2:
                d.line(a + b, fill=(255, 255, 255, 255), width=max(1, round(1.6 * u)))
        x, y = lieu(lat, lon)
        if orbite.numero == lune.NUMERO:
            dessiner_lune(d, x, y, 10 * u, h, self.centre[0] >= 0)
        for a, b, l_, teinte in () if orbite.numero == lune.NUMERO else ((-9, -4, 2.5, self.T["accent"]), (4, 9, 2.5, self.T["accent"]), (-3, 3, 3, "#ffffff")):
            d.rectangle((x + a * u, y - l_ * u, x + b * u, y + l_ * u), fill=rvb(teinte, 255), outline=(10, 12, 26, 255),
                        width=max(1, round(u)))
        # Le nom du satellite est un texte de la toile, plus net.
        self.place_sat = x / 2 - rayon, y / 2 - rayon
        return im.resize((2 * rayon, 2 * rayon), Image.LANCZOS)

    # --- radio (Doppler)
    @property
    def maitre(self):
        return self

    def ouvrir_radio(self):
        if self.fen_radio and self.fen_radio.winfo_exists():
            self.fen_radio.lift()
            return
        self.fen_radio = FenetreRadio(self)

    def numero_radio(self):
        """Le satellite que montre le bloc Radio."""
        suivi = self.rotors[self.actif].suivi
        return self.pilote.passage.numero if self.pilote else suivi.passage.numero if suivi else self.config_["sat_choisi"]

    def frequences_de(self, numero):
        f = self.config_["frequences"].get(str(numero)) or radio.FREQUENCES.get(numero)
        return f and tuple(f)

    def calage(self, numero):
        """Correction de l'emission trouvee par l'OM, en Hz."""
        return self.config_["calages"].get(str(numero), 0)

    def caler(self, pas):
        n = self.numero_radio()
        v = max(-CALAGE_MAXI, min(CALAGE_MAXI, self.calage(n) + pas))
        self.config_["calages"][str(n)] = v
        if not v:
            del self.config_["calages"][str(n)]
        if self.pilote:
            self.pilote.calage = v

    ETATS_RADIO = {"liaison": "Recherche de la radio...", "emission": "En émission : relâche le micro",
                   "refus": "Fréquence refusée", "panne": "La radio ne répond pas"}

    def etat_radio(self):
        """-> (texte court, couleur)."""
        if self.pilote:
            etat = self.pilote.etat
            if etat == "actif":
                return "● " + self.config_["radio"]["modele"], self.T["ok"]
            if etat in self.ETATS_RADIO:
                return tr(self.ETATS_RADIO[etat]), self.T["attente"]
        return self.config_["radio"]["modele"], self.T["discret"]

    def basculer_doppler(self):
        if self.pilote:
            self.arreter_doppler()
            return
        numero = self.numero_radio()
        f, passage = self.frequences_de(numero), self.passage_montre()
        souci = tr("Choisis d'abord le port de la radio") if not self.config_["radio"]["com"] else \
            tr("Pas de fréquences pour %s") % self.nom_satellite(numero) if not f else \
            tr("Pas de passage de %s dans les 24 heures") % self.nom_satellite(numero) if not passage else ""
        if souci:
            self.rotors[self.actif].dire(souci, duree=6)
            self.ouvrir_radio()
            self.fen_radio.dire(souci, False)
            return
        q = self.config_["radio"]
        self.pilote = radio.Pilote(q["com"], q["vitesse"], passage, f, (q["SSB"], q["FM"]), self.calage(numero),
                                   lambda etat, detail: self.lignes_radio.put((etat, detail)),
                                   ouvrir=lambda port, v, modele=q["modele"]: radio.ouvrir(port, v, modele))
        self.noter_radio(tr("Doppler demandé pour %s") % self.nom_satellite(numero))
        self.pilote.start()
        self.redessiner_radio()

    def noter_radio(self, texte):
        self.journal.put(Texte.de("%s  %-10s %s", "%s  %-10s %s") % (time.strftime("%H:%M:%S"), self.config_["radio"]["modele"], texte))

    def arreter_doppler(self, attendre=0):
        """La radio retrouve son mode d'avant. attendre : secondes, a la fermeture du programme."""
        if self.pilote:
            self.pilote.arreter()
            if attendre and self.pilote.is_alive():
                self.pilote.join(attendre)
            self.ancien_pilote, self.pilote = self.pilote, None
            self.redessiner_radio()

    def redessiner_radio(self):
        if self.vue_sat and self.toile.find_withtag("radio_etat"):
            self.dessiner()
        if self.fen_radio and self.fen_radio.winfo_exists():
            self.fen_radio.dessiner()

    def veiller_radio(self):
        """Appele par boucle() : etats annonces par le pilote, puis les chiffres."""
        while not self.lignes_radio.empty():
            etat, detail = self.lignes_radio.get()
            texte = {"actif": tr("Doppler actif"), "fini": tr("passage terminé"),
                     "coupe": tr("Mode satellite coupé sur la radio : Doppler arrêté") if radio.MODELES[self.config_["radio"]["modele"]].DUPLEX
                     else tr("Split coupé sur la radio : Doppler arrêté")}.get(etat) or tr(self.ETATS_RADIO.get(etat, ""))
            self.noter_radio(texte)
            if detail:
                self.noter_radio(detail)
            if etat in ("coupe", "panne", "refus"):
                self.rotors[self.actif].dire(texte, duree=6)
        if self.pilote and self.pilote.etat in ("fini", "coupe"):
            self.arreter_doppler()
        self.rafraichir_radio()
        if self.fen_radio and self.fen_radio.winfo_exists():
            self.fen_radio.rafraichir_radio()

    # --- fenetres annexes
    def ouvrir_reglages(self):
        """Fenetre simple : nom, liaison, port, Connecter."""
        if self.fen_reglages and self.fen_reglages.winfo_exists():
            self.fen_reglages.lift()
            return
        f = self.fen_reglages = tk.Toplevel(self, bg=FOND, padx=14, pady=12)
        f.title(tr("Réglages"))
        f.transient(self)
        f.attributes("-topmost", self.config_["dessus"])
        f.resizable(False, False)
        ports = ports_com()
        c = tk.Frame(f, bg=PANNEAU, padx=16, pady=12)
        c.pack(fill="x", pady=(0, 8))
        c.columnconfigure(4, weight=1)
        moi = []
        for k, (texte, valeur) in enumerate(((tr("Mon indicatif"), self.config_["indicatif"]),
                                             (tr("Mon locator"), self.config_["locator"]))):
            tk.Label(c, text=texte, bg=PANNEAU, fg=TEXTE, font=(POLICE_TEXTE, 10)).grid(
                row=0, column=2 * k, sticky="w", padx=(0 if k == 0 else 16, 8))
            champ = self.champ(c, 9)
            champ.insert(0, valeur)
            champ.grid(row=0, column=2 * k + 1, ipady=3)
            moi.append(champ)
        f.moi = moi
        tk.Label(c, text=tr("Langue"), bg=PANNEAU, fg=TEXTE, font=(POLICE_TEXTE, 10)).grid(
            row=2, column=0, sticky="w", pady=(10, 0))
        noms = list(LANGUES.values())
        f.langue = ttk.Combobox(c, values=noms, state="readonly", width=12, font=(POLICE_TEXTE, 10))
        f.langue.set(LANGUES[LANGUE])
        f.langue.grid(row=2, column=1, columnspan=2, sticky="w", pady=(10, 0))

        def changer_langue(ev=None):
            code = list(LANGUES)[noms.index(f.langue.get())]
            if f.occupe or code == LANGUE:
                f.langue.set(LANGUES[LANGUE])
                return
            place = f.geometry()
            f.fermer()
            if f.winfo_exists():                # indicatif ou locator a corriger d'abord
                f.langue.set(LANGUES[LANGUE])
                return
            self.choisir_la_langue(code)
            self.ouvrir_reglages()
            self.fen_reglages.geometry("+" + place.split("+", 1)[1])

        f.langue.bind("<<ComboboxSelected>>", changer_langue)
        f.changer_langue = changer_langue
        self.bouton(c, "Téléphone", self.ouvrir_telephone).grid(row=2, column=3, sticky="e", pady=(10, 0))
        f.erreur = tk.Label(c, bg=PANNEAU, fg="#ff7a7a", font=(POLICE_TEXTE, 10))
        f.cartes = [self.carte_rotor(f, i, ports) for i in range(2)]

        def fermer():
            if f.occupe:
                return
            essai = dict(self.config_, indicatif=moi[0].get().strip().upper(),
                         locator=moi[1].get().strip().upper(), rotors=[dict(r) for r in self.config_["rotors"]])
            for r, k in zip(essai["rotors"], f.cartes):
                regler_elevation(r, k["elevation"].get())
            try:
                verifier_config(essai)
                ecarts = [lire_decalage(k["antenne2"].get(), tr("Rotor %d, 2e antenne") % (i + 1))
                          for i, k in enumerate(f.cartes)]
            except ValueError as e:
                f.erreur["text"] = str(e)
                f.erreur.grid(row=1, column=0, columnspan=5, sticky="w", pady=(6, 0))
                return
            relancer = essai["rotors"] != self.config_["rotors"]
            for r, neuf in zip(self.config_["rotors"], essai["rotors"]):
                r.update(neuf)
            essai["rotors"] = self.config_["rotors"]        # les memes objets que dans self.rotors
            nouveau_lieu = essai["locator"] != self.config_["locator"]
            essai["memoires"] = memoires_du_lieu(essai["memoires"], self.config_["locator"], essai["locator"])
            self.config_ = essai
            if nouveau_lieu:
                self.calculer_carte()
                self.calculer_dx()
            for i, k in enumerate(f.cartes):
                nom = k["nom"].get().strip()
                if nom:
                    self.config_["rotors"][i]["nom"] = nom
                self.rotors[i].regler_antenne2(ecarts[i])
            self.enregistrer(f)
            f.destroy()
            self.redimensionner()
            if relancer:
                self.demarrer_mode()

        def avance():
            fermer()
            if not f.winfo_exists():
                self.ouvrir_avance()

        f.occupe, f.fermer = False, fermer
        f.protocol("WM_DELETE_WINDOW", fermer)
        bas = tk.Frame(f, bg=FOND)
        bas.pack(fill="x", pady=(8, 0))
        self.bouton(bas, tr("Options avancées"), avance).pack(side="left")
        f.don = self.bouton(bas, "♥  " + tr("Faire un don"), self.faire_un_don, fond="#b8325a")
        f.don.pack(side="left", padx=10)
        self.bouton(bas, tr("Fermer"), fermer).pack(side="right")

    def carte_rotor(self, f, i, ports):
        r = self.config_["rotors"][i]
        c = tk.Frame(f, bg=PANNEAU, padx=16, pady=12)
        c.pack(fill="x", pady=(0, 8))
        tk.Label(c, text=tr("Rotor %d") % (i + 1), bg=PANNEAU, fg=AIGUILLE,
                 font=(POLICE_TEXTE, 12, "bold")).grid(row=0, column=0, sticky="w")

        def etiquette(texte, n):
            e = tk.Label(c, text=tr(texte), bg=PANNEAU, fg=TEXTE, font=(POLICE_TEXTE, 10))
            e.grid(row=n, column=0, sticky="w", padx=(0, 14), pady=3)
            return e

        etiquette(tr("Nom"), 1)
        nom = self.champ(c, 24)
        nom.insert(0, r["nom"])
        nom.grid(row=1, column=1, sticky="ew", ipady=3)
        etiquette(tr("Boîtier"), 7)
        boitier = Choix(c, values=[AUTO] + ["%s (non testé)" % b for b in BOITIERS],
                               state="readonly", font=(POLICE_TEXTE, 10), width=30, height=15)
        boitier.set(r["boitier"] if r["boitier"] == AUTO else r["boitier"] + " (non testé)")
        boitier.grid(row=7, column=1, sticky="ew", ipady=2)
        etiquette(tr("Élévation"), 9)
        elevation = Choix(c, values=ELEVATIONS, state="readonly", font=(POLICE_TEXTE, 10), width=30)
        elevation.set(choix_elevation(r))
        elevation.grid(row=9, column=1, sticky="ew", ipady=2)
        cadre = tk.Frame(c, bg=PANNEAU)
        cadre.grid(row=8, column=1, sticky="w", pady=2)
        etiquette(tr("2e antenne"), 8)
        antenne2 = self.champ(cadre, 6)
        ecart = self.rotors[i].ecart_antennes()
        antenne2.insert(0, "" if ecart is None else "%+d" % ecart)
        antenne2.pack(side="left", ipady=2)
        tk.Label(cadre, text=tr("° de décalage, vide = aucune"), bg=PANNEAU, fg=DISCRET,
                 font=(POLICE_TEXTE, 9)).pack(side="left", padx=8)
        etiquette(tr("Branché par"), 2)
        liaison = tk.StringVar(value="com" if r["liaison"] == "com" or not r["ip"] else "reseau")
        choix = tk.Frame(c, bg=PANNEAU)
        choix.grid(row=2, column=1, sticky="w")
        l_com, l_ip, l_port = etiquette("Port COM", 3), etiquette(tr("Adresse IP"), 4), etiquette(tr("Port"), 5)
        com = Choix(c, values=ports, font=(POLICE_FIXE, 12), justify="center", width=22)
        com.set(r["com"])
        com.grid(row=3, column=1, sticky="ew", ipady=2)
        ip, port = self.champ(c, 24), self.champ(c, 24)
        ip.insert(0, r["ip"])
        port.insert(0, r["port"])
        ip.grid(row=4, column=1, sticky="ew", ipady=3)
        port.grid(row=5, column=1, sticky="ew", ipady=3)
        etat = tk.Label(c, bg=PANNEAU, fg=DISCRET, font=(POLICE_TEXTE, 10), wraplength=360,
                        justify="left", text=tr("Connecté") if self.rotors[i].connecte() else "")
        etat.grid(row=10, column=0, columnspan=2, sticky="w", pady=(8, 4))
        if not etat["text"]:                    # pas de ligne vide : petits ecrans
            etat.grid_remove()

        def montrer():
            for w in (l_com, com):
                (w.grid if liaison.get() == "com" else w.grid_remove)()
            for w in (l_ip, l_port, ip, port):
                (w.grid if liaison.get() == "reseau" else w.grid_remove)()

        def choisir():
            if liaison.get() == "reseau" and not port.get():
                port.insert(0, "4533")          # le port habituel, comme dans PstRotator
            montrer()

        for texte, v in ((tr("USB / port COM"), "com"), (tr("Réseau"), "reseau")):
            tk.Radiobutton(choix, text=texte, value=v, variable=liaison, command=choisir, bg=PANNEAU,
                           fg=TEXTE, selectcolor=CHAMP, activebackground=PANNEAU,
                           activeforeground=TEXTE, font=(POLICE_TEXTE, 10),
                           highlightthickness=0).pack(side="left")
        montrer()

        def connecter():
            if f.occupe:
                return
            etat.grid()
            n = dict(self.config_["rotors"][i], nom=nom.get().strip() or r["nom"],
                     liaison=liaison.get(), com=nom_du_port(com.get()))
            n["boitier"] = boitier.get().replace(" (non testé)", "")
            regler_elevation(n, elevation.get())
            if n["boitier"] == AUTO and n["protocole"] == PROSISTEL and n["elevation"]:
                n["protocole"] = "GS-232A"      # le vrai protocole va etre cherche
            if n["boitier"] != self.config_["rotors"][i]["boitier"]:
                n["vitesse"] = 9600 if n["boitier"] == AUTO else BOITIERS[n["boitier"]][1]
            if n["liaison"] == "reseau":
                n.update(ip=ip.get().strip(), port=port.get().strip())
            elif n["protocole"] == ROTCTL:
                n["protocole"] = "GS-232A"      # rotctl n'existe pas sur un port COM
            if not est_configure(n):
                etat.config(text=tr("Choisis d'abord le port COM.") if n["liaison"] == "com"
                            else tr("Il faut l'adresse IP et le port."), fg=ORANGE)
                return
            nouveau = dict(self.config_, simulation=False, rotors=list(self.config_["rotors"]))
            nouveau["rotors"][i] = n
            try:
                verifier_config(nouveau)
            except ValueError as e:
                etat.config(text=str(e), fg=ORANGE)
                return
            f.occupe = True
            b["state"] = "disabled"
            etat.config(text=tr("Recherche du boîtier..."), fg=ORANGE)
            f.update_idletasks()
            if self.rotors[i].moteur:         # libere le port avant de chercher
                self.rotors[i].moteur.fermer()
                self.rotors[i].moteur = None
            resultat = queue.Queue()

            def chercher():
                try:
                    resultat.put((True, detecter(n)))
                except Exception as e:          # toujours rendre la main a la fenetre
                    resultat.put((False, str(e)))

            threading.Thread(target=chercher, daemon=True).start()

            def attendre():
                if resultat.empty():
                    f.after(100, attendre)
                    return
                bon, valeur = resultat.get()
                f.occupe = False
                b["state"] = "normal"
                if not bon:
                    etat.config(text=valeur, fg="#ff7a7a")
                    self.demarrer_mode()        # reprend les reglages d'avant
                    return
                n["protocole"], n["vitesse"], az = valeur
                n["derniere"] = az
                self.config_, self.simulation = nouveau, False
                self.enregistrer(f)
                self.demarrer_mode()
                nom_ = n["protocole"] if n["boitier"] == AUTO else n["boitier"]
                etat.config(text=tr("Trouvé : %s, antenne à %d°") % (nom_, az) if az is not None else
                            tr("%s : port ouvert. Ce boîtier ne donne pas sa position.") % nom_, fg=VERT)

            attendre()

        b = self.bouton(c, tr("Connecter"), connecter, fond=SELECTION, taille=11, gras=True)
        b.grid(row=11, column=0, columnspan=2, sticky="ew", pady=(6, 0))
        return {"nom": nom, "liaison": liaison, "com": com, "ip": ip, "port": port, "etat": etat,
                "montrer": montrer, "choisir": choisir, "connecter": connecter, "boitier": boitier,
                "antenne2": antenne2, "elevation": elevation}

    def ouvrir_avance(self, onglet=0):
        if self.fen_reglages and self.fen_reglages.winfo_exists():
            self.fen_reglages.lift()
            return
        f = self.fen_reglages = tk.Toplevel(self, bg=PANNEAU, padx=14, pady=12)
        f.title(tr("Options avancées"))
        f.transient(self)
        f.attributes("-topmost", self.config_["dessus"])
        livre = f.livre = ttk.Notebook(f)
        livre.pack(fill="both", expand=True)
        c = self.config_

        def page(titre):
            p = tk.Frame(livre, bg=PANNEAU, padx=16, pady=10)
            livre.add(p, text=tr(titre))
            p.columnconfigure(1, weight=1)
            return p

        def etiquette(p, n, texte, aide=""):
            tk.Label(p, text=tr(texte), bg=PANNEAU, fg=TEXTE, font=(POLICE_TEXTE, 10)).grid(
                row=n, column=0, sticky="w", pady=3, padx=(0, 12))
            if aide:
                tk.Label(p, text=tr(aide), bg=PANNEAU, fg=DISCRET, font=(POLICE_TEXTE, 9)).grid(
                    row=n, column=2, sticky="w", padx=(10, 0))

        def saisie(p, n, texte, valeur, aide=""):
            etiquette(p, n, texte, aide)
            e = self.champ(p, 18)
            e.insert(0, "" if valeur is None else str(valeur).replace(".", ",")
                     if isinstance(valeur, float) else str(valeur))
            e.grid(row=n, column=1, sticky="ew", ipady=2)
            return e

        def liste(p, n, texte, valeur, choix, aide="", libre=False):
            etiquette(p, n, texte, aide)
            e = Choix(p, values=choix, state="normal" if libre else "readonly",
                             font=(POLICE_FIXE, 11), justify="center", width=18, height=15)
            e.set(valeur)
            e.grid(row=n, column=1, sticky="ew", pady=1)
            return e

        ports = ports_com()
        rotors = []
        for i, r in enumerate(c["rotors"]):
            p = page(tr("Rotor %d") % (i + 1))
            rotors.append({
                "nom": saisie(p, 0, "Nom", r["nom"]),
                "liaison": liste(p, 1, "Liaison", "Port COM" if r["liaison"] == "com" else "Réseau",
                                 ("Réseau", "Port COM")),
                "ip": saisie(p, 2, "Adresse IP", r["ip"], "réseau, comme dans PstRotator"),
                "port": saisie(p, 3, "Port réseau", r["port"], "réseau, comme dans PstRotator"),
                "com": liste(p, 4, "Port COM", r["com"], ports,
                             "exemple : COM5" if serial and os.name == "nt" else "exemple : /dev/ttyUSB0" if serial else "il faut installer pyserial", True),
                "vitesse": liste(p, 5, "Vitesse (bauds)", r["vitesse"], VITESSES, "port COM"),
                "protocole": liste(p, 6, "Protocole", r["protocole"], PROTOCOLES,
                                   "le même que dans PstRotator"),
                "course": liste(p, 7, "Course du rotor (°)", r["course"], (360, 450)),
                "butee": liste(p, 8, "Butée", r["butee"], ("Nord", "Sud"), "bout de la course du rotor"),
                "decalage1": saisie(p, 9, "Décalage antenne 1 (°)", r["decalage1"],
                                    "par rapport au rotor, de -180 à +180"),
                "decalage2": saisie(p, 10, "Décalage antenne 2 (°)", r["decalage2"],
                                    "par rapport au rotor.  Vide = une seule antenne"),
                "lim_min": saisie(p, 11, "Limite mini (°)", r["lim_min"],
                                  "vide = toute la course.  Butée nord : 0 à 450"),
                "lim_max": saisie(p, 12, "Limite maxi (°)", r["lim_max"],
                                  "vide = toute la course.  Butée sud : 180 à 630"),
                "parking": saisie(p, 13, "Parking (°)", r["parking"], "azimut de l'antenne"),
                "ouverture": saisie(p, 14, "Ouverture à 3 dB (°)", r["ouverture"], "0 = ne pas dessiner"),
                "lecture": saisie(p, 15, "Lecture toutes les (s)", r["lecture"], "de 0,5 à 5"),
            })
        p = page(tr("Mémoires"))
        for k, t in enumerate((tr("Nom"), tr("Azimut (°)"))):
            tk.Label(p, text=t, bg=PANNEAU, fg=DISCRET, font=(POLICE_TEXTE, 10)).grid(row=0, column=k + 1)
        memoires = []
        for i, (nom, az) in enumerate(c["memoires"], 1):
            tk.Label(p, text=str(i), bg=PANNEAU, fg=TEXTE, font=(POLICE_TEXTE, 10)).grid(
                row=i, column=0, padx=(0, 10))
            a, b = self.champ(p, 18), self.champ(p, 8)
            a.insert(0, nom)
            b.insert(0, "" if az is None else str(az))
            a.grid(row=i, column=1, sticky="ew", ipady=2, pady=2)
            b.grid(row=i, column=2, ipady=2, padx=(8, 0))
            memoires.append((a, b))
        p = page(tr("Général"))
        loc = saisie(p, 0, tr("Mon locator"), c["locator"])
        clic = liste(p, 1, tr("Tourner depuis la carte"), "Double clic" if c["double_clic"] else "Simple clic",
                     ("Simple clic", "Double clic"))
        unite = liste(p, 2, tr("Distances"), c["unite"], ("km", "miles"))
        dessus = liste(p, 3, tr("Toujours au-dessus"), "Oui" if c["dessus"] else "Non", ("Non", "Oui"))
        simu = liste(p, 4, tr("Simulation (essai sans antenne)"), "Oui" if c["simulation"] else "Non",
                     ("Non", "Oui"))
        autres = liste(p, 5, tr("Ordres venant d'un autre PC"), "Oui" if c["reseau_local"] else "Non",
                       ("Non", "Oui"), tr("Non = seulement les logiciels de ce PC"))
        aiguille = liste(p, 6, tr("Aiguille"), c["aiguille"], AIGUILLES, tr("ou clic droit sur la carte"))
        couleur = liste(p, 7, tr("Couleur de l'aiguille"), c["couleur"], tuple(COULEURS))
        couleur2 = liste(p, 9, tr("Couleur de la 2e antenne"), c["couleur2"], tuple(COULEURS))
        gris = liste(p, 8, tr("Ligne grise (jour et nuit)"), "Oui" if c["ligne_grise"] else "Non", ("Oui", "Non"))
        style = liste(p, 10, tr("Style d'écran"), c["style"], tuple(THEMES), tr("ou clic droit dans la fenêtre"))
        boutons = liste(p, 11, tr("Boutons"), c["boutons"], BOUTONS, tr("couleur : clic droit sur un bouton"))
        forme = liste(p, 12, tr("Forme des boutons"), c["forme_boutons"], FORMES)
        taille = liste(p, 13, tr("Taille des directions"), c["taille_boutons"], TAILLES, tr("STOP reste toujours grand"))
        cherche = liste(p, 14, tr("Chercher les mises à jour"), "Oui" if c["chercher_maj"] else "Non",
                        ("Oui", "Non"), tr("au démarrage et toutes les 6 heures"))
        alarme = liste(p, 15, tr("Alarme sonore"), "Oui" if c["alarme"] else "Non", ("Oui", "Non"),
                       tr("antenne bloquée ou liaison perdue"))
        self.bouton(p, tr("Essayer le son"), lambda: self.sonnerie.sonner(repeter=False), taille=9).grid(
            row=16, column=1, sticky="w", pady=(4, 0))
        p = page(tr("Annuaires"))
        tk.Label(p, text=tr("Pour trouver un OM par son indicatif.\n"
                            "Sans compte : position du pays seulement."), bg=PANNEAU, fg=TEXTE, justify="left",
                 font=(POLICE_TEXTE, 10)).grid(row=0, column=0, columnspan=3, sticky="w", pady=(0, 10))
        comptes, n = {}, 1
        for site, aide in (("HamQTH", "HamQTH.com : compte gratuit"), ("QRZ.com", "QRZ.com : abonnement XML payant")):
            nom, garde = c["annuaires"][site]
            tk.Label(p, text=tr(aide), bg=PANNEAU, fg=AIGUILLE, font=(POLICE_TEXTE, 11, "bold")).grid(
                row=n, column=0, columnspan=3, sticky="w", pady=(8, 2))
            a, b = saisie(p, n + 1, tr("Nom d'utilisateur"), nom), saisie(p, n + 2, tr("Mot de passe"), "")
            b.config(show="•")
            b.insert(0, annuaire.retrouver(garde))
            comptes[site], n = (a, b), n + 3
        tk.Label(p, text=tr("Les mots de passe restent sur ce PC, et ne vont qu'à leur site."), bg=PANNEAU, fg=DISCRET,
                 font=(POLICE_TEXTE, 9)).grid(row=n, column=0, columnspan=3, sticky="w", pady=(10, 0))
        p, n = page(tr("Élévation")), 0
        for i, r in enumerate(c["rotors"]):
            tk.Label(p, text=tr("Rotor %d") % (i + 1), bg=PANNEAU, fg=AIGUILLE, font=(POLICE_TEXTE, 11, "bold")).grid(
                row=n, column=0, sticky="w", pady=(8, 2))
            rotors[i].update({
                "elevation": liste(p, n + 1, "Rotor azimut + élévation", "Oui" if r["elevation"] else "Non", ("Non", "Oui"),
                                   "Yaesu G-5500 (GS-232, ERC)..."),
                "el_min": saisie(p, n + 2, "Élévation mini (°)", r["el_min"], "de 0 à 180"),
                "el_max": saisie(p, n + 3, "Élévation maxi (°)", r["el_max"], "de 0 à 180"),
                "el_parking": saisie(p, n + 4, "Parking en élévation (°)", r["el_parking"], "vide = ne pas y toucher"),
            })
            n += 5
        p = page(tr("Vent"))
        vents = {
            "vent_alerte": liste(p, 0, "Prévenir en cas de vent fort", "Oui" if c["vent_alerte"] else "Non", ("Non", "Oui")),
            "vent_seuil": saisie(p, 1, "Rafales à partir de (km/h)", c["vent_seuil"], "de 20 à 200"),
            "vent_avance": liste(p, 2, "Prévenir à l'avance (heures)", c["vent_avance"], VENT_AVANCE, "0 = le vent actuel seulement"),
            "vent_rappel": liste(p, 3, "Rappel après « Plus tard » (heures)", c["vent_rappel"], VENT_RAPPEL),
            "vent_bip": liste(p, 4, "Bip", "Oui" if c["vent_bip"] else "Non", ("Oui", "Non")),
        }

        def note(p, n, texte, teinte=DISCRET):
            tk.Label(p, text=texte, bg=PANNEAU, fg=teinte, justify="left", font=(POLICE_TEXTE, 9)).grid(
                row=n, column=0, columnspan=3, sticky="w", pady=(10, 0))
        source = tr("Prévisions d'Open-Meteo.com, toutes les 15 minutes, pour ton secteur : garde une marge.\n"
                    "AxeRotor lui envoie seulement une position arrondie à 10 km environ, sans ton indicatif.")
        note(p, 5, tr("Cette alerte ne fait pas bouger l'antenne : c'est toi qui cliques sur « Mettre au parking ».\n"
                      "L'azimut de parking se règle dans l'onglet du rotor."), TEXTE)
        tk.Frame(p, bg=GRILLE, height=1).grid(row=6, column=0, columnspan=3, sticky="ew", pady=(12, 8))
        vents.update({
            "face_vent": liste(p, 7, "Antenne face au vent au repos", "Oui" if c["face_vent"] else "Non", ("Non", "Oui")),
            "face_attente": liste(p, 8, "Rotor inutilisé depuis (minutes)", c["face_attente"], FACE_ATTENTE),
            "face_mini": liste(p, 9, "Rafales à partir de (km/h)", c["face_mini"], FACE_MINI),
        })
        note(p, 10, tr("⚠  L'antenne tourne toute seule, même si tu n'es pas là. Avant de monter au pylône ou de\n"
                       "toucher au mât : mets cette option sur Non et coupe le boîtier du rotor."), ORANGE)
        note(p, 11, tr("Après un STOP ou une descente du mât, elle attend que tu te serves à nouveau du rotor."), TEXTE)
        note(p, 12, tr("Toujours pour ton locator, même si la météo affichée est celle d'une autre ville."), TEXTE)
        note(p, 13, source)
        lire_meteo = self.page_meteo(f, page(tr("Météo")), etiquette, liste, note, source)
        livre.select(onglet)

        def entier(texte, quoi, vide=False):
            texte = texte.strip()
            if vide and not texte:
                return None
            if not re.fullmatch(r"[+-]?\d+", texte):
                raise ValueError(tr("%s : nombre entier attendu.") % quoi)
            return int(texte)

        def lire():
            n = {"accueil": c["accueil"],
                 "annuaires": {site: [a.get().strip(), annuaire.proteger(b.get()) if b.get() !=
                                      annuaire.retrouver(c["annuaires"][site][1]) else c["annuaires"][site][1]]
                               for site, (a, b) in comptes.items()},
                 "chercher_maj": cherche.get() == "Oui", "alarme": alarme.get() == "Oui",
                 "langue": c["langue"], "indicatif": c["indicatif"], "fenetre": c["fenetre"], "fond": c["fond"], "couleurs_boutons": c["couleurs_boutons"],
                 "police_degres": c["police_degres"], "couleur_degres": c["couleur_degres"],
                 "degres_cadran": c["degres_cadran"], "marque": c["marque"],
                 "taille_logo": c["taille_logo"], "actif": c["actif"], "locator": loc.get().strip().upper(), "double_clic": clic.get() == "Double clic",
                 "unite": unite.get(), "dessus": dessus.get() == "Oui",
                 "simulation": simu.get() == "Oui",
                 "reseau_local": autres.get() == "Oui",
                 "aiguille": aiguille.get(), "couleur": couleur.get(),
                 "couleur2": couleur2.get(), "style": style.get(),
                 **{k: c[k] for k in ("telephone", "tel_code", "vue_satellites", "sat_choisi", "lune", "satellites", "sat_mini", "sat_avance", "sat_fin",
                                      "radio", "frequences", "calages")},
                 "vent_alerte": vents["vent_alerte"].get() == "Oui", "vent_bip": vents["vent_bip"].get() == "Oui",
                 **lire_meteo(),
                 "vent_seuil": entier(vents["vent_seuil"].get(), tr("Vent fort, rafales")),
                 "face_vent": vents["face_vent"].get() == "Oui",
                 "face_attente": int(vents["face_attente"].get()), "face_mini": int(vents["face_mini"].get()),
                 "vent_avance": int(vents["vent_avance"].get()), "vent_rappel": int(vents["vent_rappel"].get()),
                 "boutons": boutons.get(), "forme_boutons": forme.get(), "taille_boutons": taille.get(),
                 "ligne_grise": gris.get() == "Oui", "rotors": [], "memoires": []}
            for i, ch in enumerate(rotors, 1):
                r = {k: e.get().strip() for k, e in ch.items()}
                r["liaison"] = "com" if r["liaison"] == "Port COM" else "reseau"
                r["com"] = nom_du_port(r["com"])
                avant = c["rotors"][i - 1]
                meme = all(r[k] == avant[k] for k in ("liaison", "ip", "port", "com"))
                r["derniere"] = avant["derniere"] if meme else None
                r["boitier"], r["antenne"], r["descente"] = avant["boitier"], avant["antenne"], avant["descente"]
                r["elevation"] = r["elevation"] == "Oui"
                for k, quoi in (("el_min", tr("élévation mini")), ("el_max", tr("élévation maxi")),
                                ("vitesse", "vitesse"), ("course", "course"),
                                ("decalage1", tr("décalage antenne 1")), ("parking", "parking"),
                                ("ouverture", "ouverture")):
                    r[k] = entier(r[k], tr("Rotor %d, %s") % (i, quoi))
                for k, quoi in (("decalage2", tr("décalage antenne 2")), ("lim_min", tr("limite mini")),
                                ("lim_max", tr("limite maxi")), ("el_parking", tr("parking en élévation"))):
                    r[k] = entier(r[k], tr("Rotor %d, %s") % (i, quoi), True)
                try:
                    r["lecture"] = float(r["lecture"].replace(",", "."))
                except ValueError:
                    raise ValueError(tr("Rotor %d, lecture : de 0,5 à 5 secondes.") % i) from None
                n["rotors"].append(r)
            for i, (a, b) in enumerate(memoires, 1):
                n["memoires"].append([a.get().strip(), entier(b.get(), tr("Mémoire %d") % i, True)])
            verifier_config(n)
            return n

        def valider():
            try:
                nouveau = lire()
            except ValueError as e:
                messagebox.showerror(tr("Réglages"), str(e), parent=f)
                return
            if nouveau["locator"] != c["locator"]:
                nouveau["memoires"] = memoires_du_lieu(nouveau["memoires"], c["locator"], nouveau["locator"])
                self.config_ = nouveau
                self.calculer_carte()
            if nouveau["annuaires"] != c["annuaires"]:      # nouveaux comptes : tout rechercher
                self.fiches.clear()
                annuaire.REFUSES.clear()
                annuaire.SESSIONS.clear()
            self.config_, self.simulation = nouveau, nouveau["simulation"]
            self.enregistrer(f)
            f.destroy()
            self.attributes("-topmost", nouveau["dessus"])
            self.dessus.set(nouveau["dessus"])
            self.demarrer_mode()
            self.demarrer_udp()
            self.calculer_dx()

        f.valider, f.champs, f.memoires, f.comptes, f.vents = valider, rotors, memoires, comptes, vents
        bas = tk.Frame(f, bg=PANNEAU)
        bas.pack(fill="x", pady=(12, 0))
        self.bouton(bas, tr("Enregistrer"), valider, fond=SELECTION, gras=True).pack(side="right")
        self.bouton(bas, tr("Annuler"), f.destroy).pack(side="right", padx=8)

    def page_meteo(self, f, p, etiquette, liste, note, source):
        """L'onglet Meteo. Rend la fonction qui lit ses reglages."""
        c = self.config_
        m = f.meteo = {"lieu": c["meteo_lieu"], "couleur": c["meteo_couleur"]}
        m["montrer"] = liste(p, 0, "Afficher la météo locale", "Oui" if c["meteo"] else "Non", ("Non", "Oui"))
        etiquette(p, 1, "Ville")
        m["ville"] = self.champ(p, 18)
        m["ville"].grid(row=1, column=1, sticky="ew", ipady=2)
        etiquette(p, 3, "Position")
        ligne = tk.Frame(p, bg=PANNEAU)
        ligne.grid(row=3, column=1, sticky="ew", pady=3)
        for k, nom in enumerate(("lat.", "lon.")):
            tk.Label(ligne, text=tr(nom), bg=PANNEAU, fg=DISCRET, font=(POLICE_TEXTE, 9)).pack(side="left", padx=(0 if k == 0 else 10, 4))
            m[nom] = self.champ(ligne, 8)
            m[nom].pack(side="left", ipady=2, expand=True, fill="x")
        trouvees = tk.Listbox(p, bg=CHAMP, fg=TEXTE, font=(POLICE_TEXTE, 10), relief="flat", highlightthickness=1,
                              highlightbackground=GRILLE, selectbackground=SELECTION, activestyle="none")
        m["trouvees"], m["villes"] = trouvees, []

        def ecrire(lieu):
            """lieu None : le locator."""
            m["lieu"], (lat, lon) = lieu, lieu[1:] if lieu else self.centre
            m["ecrit"] = [lieu[0] if lieu else "", "%.4f" % lat, "%.4f" % lon]
            for champ, texte in zip(("ville", "lat.", "lon."), m["ecrit"]):
                m[champ].delete(0, "end")
                m[champ].insert(0, texte)
            trouvees.grid_forget()

        def montrer(villes, texte=""):
            """Reponse de la recherche : les villes a choisir, ou pourquoi il n'y en a pas."""
            if not f.winfo_exists():
                return
            m["villes"] = villes
            trouvees.delete(0, "end")
            for nom, region, _, _ in villes:
                trouvees.insert("end", " %s  (%s)" % (nom, region) if region else " " + nom)
            if texte:
                trouvees.insert("end", " " + texte)
            trouvees.config(height=min(5, max(1, len(villes))))
            trouvees.grid(row=2, column=1, columnspan=2, sticky="ew", pady=2)

        def choisir(ev=None):
            k = trouvees.curselection()
            if k and k[0] < len(m["villes"]):
                nom, _, lat, lon = m["villes"][k[0]]
                ecrire([nom, lat, lon])

        def chercher(ev=None):
            nom, langue = m["ville"].get().strip(), LANGUE
            if len(nom) < 2:
                return "break"
            montrer([], tr("Recherche..."))

            def travail():
                try:
                    villes, texte = vent.chercher_ville(nom, langue), "Aucune ville trouvée"
                except Exception as e:
                    villes, texte = [], "Recherche impossible : pas de réponse"
                    self.journal.put(tr("%s  météo : pas de réponse (%s)") % (time.strftime("%H:%M:%S"), annuaire.raison(e)))
                return lambda: montrer(villes, "" if villes else tr(texte))
            self.en_arriere_plan(travail)
            return "break"

        m["chercher"], m["choisir"], m["locator"] = chercher, choisir, lambda: ecrire(None)
        trouvees.bind("<<ListboxSelect>>", choisir)
        m["ville"].bind("<Return>", chercher)
        self.bouton(p, tr("Rechercher"), chercher, taille=9).grid(row=1, column=2, sticky="w", padx=(10, 0))
        self.bouton(p, tr("Utiliser mon locator"), m["locator"], taille=9).grid(row=3, column=2, sticky="w", padx=(10, 0))
        ecrire(c["meteo_lieu"])
        m["place"] = liste(p, 4, "Emplacement", c["meteo_place"], METEO_PLACES, "clic droit sur la météo pour changer")
        m["fond"] = liste(p, 5, "Opacité du fond (%)", c["meteo_fond"], tuple(range(0, 101, 10)))
        etiquette(p, 6, "Couleur de l'écriture")

        def colorer(couleur):
            m["couleur"] = couleur
            montre = couleur or self.T["texte"]
            temoin.config(text=couleur or tr("D'origine"), bg=montre, activebackground=montre,
                          fg=lisible_sur(rvb(montre)), activeforeground=lisible_sur(rvb(montre)))

        temoin = self.bouton(p, "", lambda: colorer(colorchooser.askcolor(
            m["couleur"] or self.T["texte"], parent=f, title=tr("Couleur de l'écriture"))[1] or m["couleur"]), taille=9)
        temoin.grid(row=6, column=1, sticky="ew", pady=2)
        self.bouton(p, tr("D'origine"), lambda: colorer(""), taille=9).grid(row=6, column=2, sticky="w", padx=(10, 0))
        colorer(c["meteo_couleur"])
        etiquette(p, 7, "Afficher")
        cases = tk.Frame(p, bg=PANNEAU)
        cases.grid(row=7, column=1, columnspan=2, sticky="w", pady=(4, 0))
        m["voir"] = {}
        for k, (cle, nom) in enumerate(METEO_VOIR.items()):
            m["voir"][cle] = tk.BooleanVar(f, cle in c["meteo_voir"])
            tk.Checkbutton(cases, text=tr(nom), variable=m["voir"][cle], bg=PANNEAU, fg=TEXTE, selectcolor=CHAMP, bd=0,
                           activebackground=PANNEAU, activeforeground=TEXTE, highlightthickness=0, font=(POLICE_TEXTE, 10)).grid(
                row=k // 3, column=k % 3, sticky="w", padx=(0, 14))
        note(p, 8, source)

        def lire():
            ecrit = [m[k].get().strip() for k in ("ville", "lat.", "lon.")]
            if ecrit[0] != m["ecrit"][0] and ecrit[1:] == m["ecrit"][1:] and ecrit[0]:
                raise ValueError(tr("Météo : clique sur Rechercher, puis choisis la ville dans la liste."))
            lieu = m["lieu"]
            if ecrit[1:] != m["ecrit"][1:]:             # position tapee a la main
                try:
                    lat, lon = (float(v.replace(",", ".")) for v in ecrit[1:])
                except ValueError:
                    raise ValueError(tr("Météo : position non valable.")) from None
                lieu = [ecrit[0] if ecrit[0] != m["ecrit"][0] or not ecrit[0] else "", lat, lon]
                lieu[0] = lieu[0] or "%.1f / %.1f" % (lat, lon)
            elif not ecrit[0]:
                lieu = None if m["lieu"] is None or m["ecrit"][0] else lieu
            return {"meteo": m["montrer"].get() == "Oui", "meteo_lieu": lieu, "meteo_place": m["place"].get(),
                    "meteo_coins": c["meteo_coins"], "meteo_fond": int(m["fond"].get()), "meteo_couleur": m["couleur"],
                    "meteo_voir": [k for k, v in m["voir"].items() if v.get()]}
        return lire

    def ouvrir_journal(self):
        if self.fen_journal and self.fen_journal.winfo_exists():
            self.fen_journal.lift()
            return
        f = self.fen_journal = tk.Toplevel(self, bg=PANNEAU, padx=10, pady=10)
        f.title(tr("Journal de la liaison"))
        f.geometry("700x380")

        def copier():
            self.clipboard_clear()
            self.clipboard_append("\n".join(fr(l) for l in self.lignes))

        bas = tk.Frame(f, bg=PANNEAU)
        bas.pack(side="bottom", fill="x", pady=(8, 0))
        self.bouton(bas, tr("Copier tout"), copier).pack(side="right")
        self.bouton(bas, tr("Jours précédents"), self.ouvrir_dossier_journal).pack(side="right", padx=8)
        self.texte_journal = tk.Text(f, bg=CHAMP, fg=TEXTE, relief="flat", font=(POLICE_FIXE, 10))
        self.texte_journal.pack(fill="both", expand=True)
        self.texte_journal.insert("end", "".join(l + "\n" for l in self.lignes))
        self.texte_journal.see("end")

    def ouvrir_dossier_journal(self):
        """Le dossier des journaux des derniers jours, dans l'explorateur de fichiers."""
        dossier = self.fichier_journal.dossier
        try:
            if os.name == "nt":
                os.startfile(dossier)
            else:
                subprocess.Popen(["xdg-open", dossier], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            messagebox.showinfo(tr("Journal"), dossier, parent=self.fen_journal)

    def report_callback_exception(self, *erreur):
        """Erreur du programme : gardee dans le journal, sinon elle serait perdue."""
        texte = "".join(traceback.format_exception(*erreur))
        if texte != self.derniere_erreur:       # la meme peut revenir a chaque image
            self.derniere_erreur = texte
            self.journal.put("%s  %s" % (time.strftime("%H:%M:%S"), texte.rstrip()))
        super().report_callback_exception(*erreur)

    # --- alarme
    def veiller_alarmes(self):
        """Appele par boucle() : antenne bloquee, ou liaison perdue."""
        if self.sonnerie.bip:                   # pas de carte son : le bip du systeme
            self.sonnerie.bip = False
            self.bell()
        for p, v in zip(self.rotors, self.veilleurs):
            nouvelle = v.observer(p.moteur, time.monotonic())
            if nouvelle == "perdue":
                texte = tr("LIAISON PERDUE : le boîtier ne répond plus")
                p.moteur.note(texte)
                self.alerter(p, texte, "perdue")
            elif nouvelle == "revenue":
                p.moteur.note(tr("La liaison est revenue"))
                if self.fen_alarme:
                    self.fen_alarme.liaison_revenue(p)
            elif nouvelle:
                self.alerter(p, nouvelle)

    def alerter(self, p, texte, genre=""):
        if not self.fen_alarme:
            self.fen_alarme = FenetreAlarme(self)
        self.fen_alarme.ajouter(p, texte, genre)
        if self.config_["alarme"]:
            self.sonnerie.sonner()

    # --- rafraichissement
    def boucle(self):
        neuves = []
        while not self.journal.empty():
            l = self.journal.get()
            self.lignes.append(l)
            neuves.append(fr(l))
            if self.fen_journal and self.fen_journal.winfo_exists():
                self.texte_journal.insert("end", l + "\n")
                self.texte_journal.see("end")
        self.fichier_journal.ecrire(neuves)
        while not self.ordres.empty():
            numero, ordre = self.ordres.get()
            self.rotors[numero].ordre_logiciel(ordre)
        for p in self.rotors:
            p.rafraichir()
        self.veiller_alarmes()
        if self.serveur_tel:
            self.photographier_etat()
        if "disque" in self.images and not self.attente:
            self.rafraichir_ecran()
        self.veiller_satellites()
        self.veiller_radio()
        self.vent.veiller()
        self.face.veiller()
        self.meteo.veiller()
        self.minuterie = self.after(80, self.boucle)
        self.suivre_maj()

    def quitter(self):
        if self.attente:
            self.after_cancel(self.attente)
        self.after_cancel(self.minuterie)
        if self.t_fenetre:
            self.after_cancel(self.t_fenetre)
        if self.pilote:                         # rendre la radio comme elle etait
            self.pilote.arreter()
            self.pilote.join(2)
        self.retenir_fenetre()
        self.enregistrer()
        for e in self.ecoutes:
            e.fin.set()
        if self.serveur_tel:
            self.serveur_tel.fermer()
        for p in self.rotors:
            if p.moteur:
                p.moteur.fermer()
        self.sonnerie.taire()
        self.journal.put("%s  AxeRotor F4GOP : fermé" % time.strftime("%H:%M:%S"))
        self.fichier_journal.ecrire([fr(self.journal.get()) for _ in range(self.journal.qsize())])
        self.destroy()


class FenetreAlarme(tk.Toplevel):
    """Passe devant tout le reste, meme si AxeRotor est reduit dans la barre des taches."""
    FOND = "#7d1024"

    def __init__(self, appli):
        super().__init__(appli, bg=self.FOND, padx=26, pady=18)
        self.appli, self.lignes = appli, []
        self.title("AxeRotor F4GOP - " + tr("ALARME"))
        self.resizable(False, False)
        self.attributes("-topmost", True)
        tk.Label(self, text="⚠  " + tr("ALARME"), bg=self.FOND, fg="#ffd866", font=(POLICE_TEXTE, 22, "bold")).pack(anchor="w")
        self.texte = tk.Label(self, bg=self.FOND, fg="white", font=(POLICE_TEXTE, 13, "bold"), justify="left",
                              wraplength=560)
        self.texte.pack(anchor="w", pady=(8, 4))
        self.suite = tk.Label(self, bg=self.FOND, fg="#ffd866", font=(POLICE_TEXTE, 11), justify="left", wraplength=560)
        self.suite.pack(anchor="w")
        bas = tk.Frame(self, bg=self.FOND)
        bas.pack(fill="x", pady=(14, 0))
        self.vu = appli.bouton(bas, tr("J'ai vu"), self.fermer, taille=13, gras=True)
        self.vu.pack(side="right")
        self.stop = appli.bouton(bas, "STOP", self.stopper, fond="#e0203c", taille=13, gras=True)
        self.stop.pack(side="left", ipadx=24)
        self.bind("<Escape>", lambda ev: self.stopper())
        self.protocol("WM_DELETE_WINDOW", self.fermer)

    def ajouter(self, p, texte, genre=""):
        heure = time.strftime("%H:%M")
        self.lignes = (self.lignes + [(p, genre, "%s   %s : %s" % (heure, p.reglages["nom"], texte))])[-4:]
        self.texte["text"] = "\n".join(l[2] for l in self.lignes)
        self.suite["text"] = ""
        self.update_idletasks()
        l, h = self.winfo_reqwidth(), self.winfo_reqheight()
        self.geometry("+%d+%d" % ((self.winfo_screenwidth() - l) // 2, (self.winfo_screenheight() - h) // 3))
        self.deiconify()
        self.lift()

    def liaison_revenue(self, p):
        """Le son s'arrete si rien d'autre n'est a signaler ; la fenetre reste, pour l'OM absent."""
        self.suite["text"] = "%s   %s : %s" % (time.strftime("%H:%M"), p.reglages["nom"], tr("La liaison est revenue"))
        if all(q is p and genre == "perdue" for q, genre, _ in self.lignes):
            self.appli.sonnerie.taire()

    def stopper(self):
        self.appli.sonnerie.taire()
        self.appli.stop_tout()
        self.suite["text"] = "\n".join("%s : %s" % (self.appli.rotors[i].reglages["nom"], self.appli.rotors[i].alerte[0])
                                       for i in self.appli.visibles if self.appli.rotors[i].moteur)

    def fermer(self):
        self.appli.sonnerie.taire()
        self.appli.fen_alarme = None
        self.destroy()


class PourTelephone:
    """Ce que la page du telephone peut lire et demander. Appele depuis d'autres fils : ne touche
    jamais a l'ecran, et passe les ordres par la meme file que les autres logiciels."""

    def __init__(self, appli):
        self.appli, self.verrou = appli, threading.Lock()

    def etat(self):
        quand, etat = self.appli.etat_tel
        return dict(etat, age=round(time.monotonic() - quand, 2))

    def ordre(self, ordre, ip):
        a = self.appli
        if ordre["ordre"] != "stop":
            i, v = ordre["rotor"], ordre["valeur"]
            vu = next((r for r in a.etat_tel[1]["rotors"] if r["n"] == i), None)
            if a.rotors[i].moteur is None or vu is None:
                return {"ok": False, "raison": tr("pas de liaison")}
            if ordre["ordre"] == "descente":
                if vu["descente"] is None:
                    return {"ok": False, "raison": tr("Position de descente pas encore enregistrée")}
                a.noter_telephone(tr("%s : rotor %d, descente du mât (%d°)") % (ip, i + 1, vu["descente"]))
                a.ordres.put((i, {"descente": None}))
                return {"ok": True}
            if ordre["ordre"] == "garder":
                if not vu["arretee"] or ecart_angle(vu["az"], v) > 2:
                    return {"ok": False, "raison": tr("Position non enregistrée : l'antenne doit être arrêtée")}
                a.noter_telephone(tr("%s : rotor %d, descente du mât enregistrée à %d°") % (ip, i + 1, v))
                a.ordres.put((i, {"descente": v}))
                return {"ok": True}
            tourner = ordre["ordre"] == "tourner"
            a.noter_telephone((tr("%s : rotor %d, tourner à %d°") if tourner else tr("%s : rotor %d, %+d°"))
                              % (ip, i + 1, v if tourner else 10 * v))
            a.ordres.put((i, {"azimut": v} if tourner else {"pas": v}))
            return {"ok": True}
        # STOP : tout de suite ici, puis encore une fois par la file (qui arrete aussi un suivi de satellite).
        a.noter_telephone(tr("%s : STOP") % ip)
        rates, partis = [], 0
        for i, p in enumerate(a.rotors):
            moteur = p.moteur
            if moteur is None:
                continue
            a.ordres.put((i, {"stop": True}))
            raison = moteur.stop()
            if raison:
                rates.append("%s, %s" % (p.reglages["nom"] or tr("Rotor %d") % (i + 1), raison))
            else:
                partis += 1
        if rates or not partis:
            return {"ok": False, "raison": " ; ".join(rates) or tr("pas de liaison")}
        return {"ok": True}

    def page(self):
        a = self.appli
        return telephone.fabriquer_page(a.T, LANGUE, CARDINAUX[LANGUE], a.config_["indicatif"] or "F4GOP", tr,
                                        lisible_sur(rvb(a.T["or"])))

    def carte(self):
        a = self.appli
        photo = a.config_["fond"] == "Photo"
        cle = a.config_["locator"], a.config_["style"], photo
        with self.verrou:
            if a.carte_tel[0] != cle:
                im = dessiner_terre(300, *a.centre, a.terres, a.frontieres, "jour", a.T, photo)
                sortie = io.BytesIO()
                im.convert("RGB").save(sortie, "JPEG", quality=88)
                a.carte_tel = cle, sortie.getvalue()
            return a.carte_tel[1]


class FenetreSatellites(tk.Toplevel, Dessin):
    """Mes satellites, les prochains passages, et les reglages du suivi."""
    L, H, LIGNES, SATS = 1180, 760, 10, 9

    def __init__(self, appli):
        super().__init__(appli, bg=appli.T["ciel"][1])
        self.appli, self.images, self.vue, self.attente = appli, {}, None, None
        self.haut_p = self.haut_s = 0           # premiere ligne montree, passages et satellites
        self.title(tr("Satellites"))
        zoom = min(1.25, max(0.6, appli.winfo_fpixels("1i") / 96 * 0.85), 0.9 * appli.winfo_screenwidth() / self.L,
                   0.85 * appli.winfo_screenheight() / self.H)
        self.geometry("%dx%d" % (self.L * zoom, self.H * zoom))
        self.minsize(560, 360)
        self.toile = tk.Canvas(self, bg=appli.T["ciel"][1], highlightthickness=0)
        self.toile.pack(fill="both", expand=True)
        self.toile.bind("<Configure>", lambda ev: self.taille_changee())
        for nom in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            self.toile.bind(nom, self.molette)

    @property
    def config_(self):
        return self.appli.config_

    def taille_changee(self):
        if self.attente:
            self.after_cancel(self.attente)
        self.attente = self.after(80, self.dessiner)

    def molette(self, ev):
        sens = -1 if ev.num == 4 or ev.delta > 0 else 1
        if ev.x < self.ox + 332 * self.e:
            self.haut_s += sens
        else:
            self.haut_p += sens
        self.dessiner()

    def rafraichir(self):
        """Une fois par seconde : redessine seulement si quelque chose a change."""
        a = self.appli
        vue = (int(time.time() // 30), a.cle_passages, a.cherche_orbites, a.panne_orbites, a.actif, LANGUE,
               str([self.config_[k] for k in ("style", "satellites", "lune", "sat_mini", "sat_avance", "sat_fin", "boutons",
                                              "forme_boutons")]),
               tuple(id(p.suivi) for p in a.rotors), time.time() > getattr(a.rotors[a.actif].suivi, "debut", 1e12))
        if vue != self.vue:
            self.dessiner()
            self.vue = vue

    def dessiner(self):
        self.attente = None
        t, T, a, maintenant = self.toile, self.T, self.appli, time.time()
        l, h = t.winfo_width(), t.winfo_height()
        if l < 100 or h < 100:
            return
        e = min(l / self.L, h / self.H)
        if e != getattr(self, "e", None):
            self.images = {}
        self.e, self.ox, self.oy = e, (l - self.L * e) / 2, (h - self.H * e) / 2
        t.delete("all")
        t.config(bg=T["ciel"][1], cursor="")
        self.title(tr("Satellites"))
        self.texte(28, 34, tr("Satellites"), 22, T["texte"], True)
        self.texte(1152, 34, "%s  ·  UTC" % self.config_["locator"], 14, T["discret"], ancre="e")
        suivi = a.rotors[a.actif].suivi
        # --- mes satellites
        self.cadre(24, 62, 300, 424, T["carte"], T["bord"], 16)
        self.texte(44, 86, tr("Mes satellites"), 16, T["texte"], True)
        liste = a.liste_satellites()
        self.haut_s = max(0, min(self.haut_s, len(liste) - self.SATS))
        for k, (numero, nom, coche) in enumerate(liste[self.haut_s:self.haut_s + self.SATS]):
            y, marque = 104 + 34 * k, "sat%d" % k
            self.cadre(44, y, 260, 30, T["champ"], T["champ_bord"], 9, marque)
            self.texte(58, y + 16, "✓" if coche else "–", 15, T["ok"] if coche else T["discret"], True, marque=marque)
            self.texte(84, y + 16, nom, self.tenir(nom, 14.5, 104), T["accent"] if coche else T["discret"], True, marque=marque)
            q = next((p for p in a.passages if p.numero == numero and p.coucher > maintenant), None)
            etat = "" if not coche else tr("orbite absente") if a.orbites and numero and numero not in a.orbites else "" if not q else \
                tr("en vue") if q.lever <= maintenant else tr("dans %s") % duree(max(60, q.lever - maintenant)).split(" min")[0]
            if q and q.lever - maintenant < 3600 and coche and q.lever > maintenant:
                etat += " min"
            self.texte(292, y + 16, etat, self.tenir(etat, 12.5, 100), T["ok"] if q and q.lever <= maintenant else T["discret"],
                       ancre="e", marque=marque)
            self.au_clic(marque, lambda n=numero: self.cocher(n))
            t.tag_bind(marque, "<Button-3>", lambda ev, n=numero, m=nom: self.menu_satellite(ev, n, m))
        self.bouton_rond(44, 414, 260, 38, "+  " + tr("Ajouter un satellite"), self.ajouter, taille=14)
        texte, souci = a.age_orbites()
        self.texte(44, 469, texte, self.tenir(texte, 12, 262), T["attente"] if souci else T["discret"])
        # --- reglages du suivi
        self.cadre(24, 498, 300, 196, T["carte"], T["bord"], 16)
        self.texte(44, 522, tr("Suivi"), 16, T["texte"], True)
        for k, (titre, cle, valeurs, ecrire) in enumerate((
                (tr("Passages au-dessus de"), "sat_mini", SAT_MINI, lambda v: "%d°" % v),
                (tr("Placer l'antenne avant"), "sat_avance", SAT_AVANCE, lambda v: "%d min" % v),
                (tr("Après le passage"), "sat_fin", SAT_FIN, tr))):
            y, marque, valeur = 542 + 49 * k, "option%d" % k, ecrire(self.config_[cle])
            self.texte(44, y + 20, titre, self.tenir(titre, 13.5, 160), T["texte"])
            self.cadre(212, y, 96, 38, T["champ"], T["champ_bord"], 10, marque)
            self.texte(260, y + 19, valeur, self.tenir(valeur, 14, 84), T["accent"], True, "center", marque)
            self.au_clic(marque, lambda c=cle, v=valeurs, f=ecrire: self.menu_option(c, v, f))
        # --- passages
        self.cadre(340, 62, 816, 632, T["carte"], T["bord"], 16)
        self.texte(364, 86, tr("Prochains passages"), 16, T["texte"], True)
        for x, large, titre in ((372, 90, tr("Satellite")), (480, 80, tr("Lever")), (570, 90, tr("Coucher")), (670, 75, tr("Durée")),
                                (755, 125, tr("Direction")), (890, 220, tr("Élévation maxi"))):
            self.texte(x, 114, titre, self.tenir(titre, 12, large), T["discret"], True)
        tous = [p for p in a.passages if p.coucher > maintenant]
        self.haut_p = max(0, min(self.haut_p, len(tous) - self.LIGNES))
        if not tous:
            texte = tr("Calcul en cours...") if a.calcule or a.cherche_orbites else a.age_orbites()[0] if not a.orbites \
                else tr("Pas de passage dans les 24 heures")
            self.texte(748, 380, texte, 15, T["discret"], ancre="center")
        for k, p in enumerate(tous[self.haut_p:self.haut_p + self.LIGNES]):
            y, vu = 130 + 55 * k, p.lever <= maintenant
            choisi = bool(suivi) and suivi.passage.numero == p.numero and abs(suivi.passage.lever - p.lever) < 60
            self.cadre(356, y, 784, 48, T["normal"] if vu or choisi else T["champ"], T["bord"], 14)
            nom, long_ = a.nom_satellite(p.numero), p.coucher - p.lever
            long_ = "%d min" % round(long_ / 60) if long_ < 3600 else duree(long_)
            for x, texte, teinte in ((372, nom, "accent"), (480, heure_utc(p.lever), "texte"), (570, heure_utc(p.coucher), "texte"),
                                     (670, long_, "texte"),
                                     (755, "%03d° → %03d°" % (round(p.points[0][1]) % 360, round(p.points[-1][1]) % 360), "texte"),
                                     (988, "%d°" % round(p.maxi), "texte")):
                self.texte(x, y + 24, texte, self.tenir(texte, 14.5, 100) if x == 372 else 14.5, T[teinte], True)
            self.cadre(890, y + 19, 86, 10, T["petit_grad"], None, 5)
            self.cadre(890, y + 19, max(10, round(86 * p.maxi / 90)), 10, T["accent"], None, 5)
            texte = tr("Suivre") if not choisi else tr("En cours") if vu else tr("En attente")
            self.bouton_rond(1034, y + 6, 98, 36, texte, lambda q=p: self.appli.suivre_passage(q), "or" if choisi else "normal", 13)
        aide = tr("« Suivre » : l'antenne attend au point de lever, puis suit le satellite. STOP coupe le suivi à tout moment.")
        self.texte(28, 726, aide, self.tenir(aide, 14, 1120, False), T["discret"])

    def garder(self):
        self.appli.enregistrer(self)
        self.appli.vue_ciel = None
        self.appli.t_satellites = 0             # recalcul tout de suite
        self.vue = None

    def cocher(self, numero):
        if numero == lune.NUMERO:
            self.config_["lune"] = not self.config_["lune"]
        for v in self.config_["satellites"]:
            if v[0] == numero:
                v[2] = not v[2]
        self.garder()

    def menu_satellite(self, ev, numero, nom):
        if numero == lune.NUMERO:               # toujours dans la liste
            return
        m = self.menu_ = self.appli.nouveau_menu(self)
        m.add_command(label=tr("Retirer %s de la liste") % nom, command=lambda: self.retirer(numero))
        m.tk_popup(ev.x_root, ev.y_root)

    def retirer(self, numero):
        self.config_["satellites"][:] = [v for v in self.config_["satellites"] if v[0] != numero]
        self.garder()

    def menu_option(self, cle, valeurs, ecrire):
        m = self.menu_ = self.appli.nouveau_menu(self)
        for v in valeurs:
            m.add_command(label=("✓  " if v == self.config_[cle] else "     ") + ecrire(v),
                          command=lambda x=v: (self.config_.__setitem__(cle, x), self.garder()))
        m.tk_popup(self.winfo_pointerx(), self.winfo_pointery())

    def ajouter(self):
        """Petite fenetre : un nom de la liste, ou un numero de catalogue."""
        a = self.appli
        f = self.fen_ajout = tk.Toplevel(self, bg=PANNEAU, padx=18, pady=14)
        f.title(tr("Ajouter un satellite"))
        f.transient(self)
        f.resizable(False, False)
        f.geometry("+%d+%d" % (self.winfo_rootx() + 60, self.winfo_rooty() + 60))
        tk.Label(f, text=tr("Nom, ou numéro de catalogue (NORAD)"), bg=PANNEAU, fg=TEXTE, font=(POLICE_TEXTE, 10)).pack(anchor="w")
        c = self.champ_ajout = a.champ(f, 30)
        c.pack(fill="x", ipady=3, pady=(4, 8))
        choix = tk.Listbox(f, height=12, width=40, bg=CHAMP, fg=TEXTE, selectbackground=SELECTION, relief="flat",
                           highlightthickness=1, highlightbackground=GRILLE, font=(POLICE_TEXTE, 10), exportselection=False)
        choix.pack(fill="both", expand=True)
        etat = tk.Label(f, bg=PANNEAU, fg=ORANGE, font=(POLICE_TEXTE, 10), text="")
        etat.pack(anchor="w", pady=(6, 0))
        montres = []

        def filtrer(ev=None):
            deja, texte = {v[0] for v in self.config_["satellites"]}, c.get().strip().upper()
            montres[:] = sorted((o for o in a.orbites.values() if o.numero not in deja
                                 and (texte in o.nom.upper() or texte == str(o.numero))), key=lambda o: o.nom)
            choix.delete(0, "end")
            for o in montres:
                choix.insert("end", "%s   (%d)" % (o.nom, o.numero))
            if len(montres) == 1:
                choix.selection_set(0)

        def prendre(o):
            if all(v[0] != o.numero for v in self.config_["satellites"]):
                self.config_["satellites"].append([o.numero, satellites.nom_court(o.nom), True])
            f.destroy()
            self.garder()

        def valider(ev=None):
            texte = c.get().strip()
            if choix.curselection():
                prendre(montres[choix.curselection()[0]])
            elif re.fullmatch(r"[1-9]\d{0,8}", texte) and not a.cherche_orbites:
                numero = int(texte)
                etat["text"] = tr("Recherche...")

                def suite(trouvees):
                    if not f.winfo_exists():
                        return
                    if trouvees and numero in trouvees:
                        prendre(trouvees[numero])
                    else:
                        etat["text"] = tr("Pas de réponse") if trouvees is None else tr("Introuvable, ou orbite trop haute")
                a.chercher_orbites([v[0] for v in self.config_["satellites"]] + [numero], suite)
            else:
                etat["text"] = tr("Choisis un satellite dans la liste")

        c.bind("<KeyRelease>", filtrer)
        f.bind("<Return>", valider)
        choix.bind("<Double-Button-1>", valider)
        f.valider = valider
        a.bouton(f, tr("Ajouter"), valider, fond=SELECTION, gras=True).pack(anchor="e", pady=(8, 0))
        filtrer()
        c.focus_set()


class FenetreRadio(tk.Toplevel, DessinRadio):
    """La radio, les frequences des satellites et la correction Doppler."""
    L, H, LIGNES = 1084, 640, 9
    MARQUES = {n: {"I": "Icom ", "T": "Kenwood ", "F": "Yaesu "}[n[0]] + n for n in radio.MODELES}

    def __init__(self, appli):
        super().__init__(appli, bg=appli.T["ciel"][1])
        self.appli = self.maitre = appli
        self.images, self.attente, self.haut, self.essai, self.message = {}, None, 0, False, ("", True)
        self.title(tr("Radio et Doppler"))
        zoom = min(1.25, max(0.6, appli.winfo_fpixels("1i") / 96 * 0.85), 0.9 * appli.winfo_screenwidth() / self.L,
                   0.85 * appli.winfo_screenheight() / self.H)
        self.geometry("%dx%d" % (self.L * zoom, self.H * zoom))
        self.minsize(560, 330)
        self.toile = tk.Canvas(self, bg=appli.T["ciel"][1], highlightthickness=0)
        self.toile.pack(fill="both", expand=True)
        self.toile.bind("<Configure>", lambda ev: self.taille_changee())
        for nom in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            self.toile.bind(nom, self.molette)

    @property
    def config_(self):
        return self.appli.config_

    def taille_changee(self):
        if self.attente:
            self.after_cancel(self.attente)
        self.attente = self.after(80, self.dessiner)

    def molette(self, ev):
        self.haut += -1 if ev.num == 4 or ev.delta > 0 else 1
        self.dessiner()

    def dire(self, texte, bon=True):
        self.message = texte, bon
        self.dessiner()

    @staticmethod
    def vitesse(v):
        return str(v) if v else tr("Automatique")

    @staticmethod
    def etendue(a, b):
        """'145.935 – 145.995'."""
        a, b = (("%.4f" % (v / 1e6)).rstrip("0").ljust(7, "0") for v in (a, b))
        return a if a == b else "%s – %s" % (a, b)

    def dessiner(self):
        self.attente = None
        t, T, q = self.toile, self.T, self.config_["radio"]
        l, h = t.winfo_width(), t.winfo_height()
        if l < 100 or h < 100:
            return
        e = min(l / self.L, h / self.H)
        if (e, self.config_["style"]) != getattr(self, "aspect", None):
            self.images, self.aspect = {}, (e, self.config_["style"])
        self.e, self.ox, self.oy = e, (l - self.L * e) / 2, (h - self.H * e) / 2
        t.delete("all")
        t.config(bg=T["ciel"][1], cursor="")
        self.title(tr("Radio et Doppler"))
        self.texte(28, 34, tr("Radio et Doppler"), 22, T["texte"], True)
        # --- la radio
        self.cadre(24, 62, 384, 282, T["carte"], T["bord"], 16)
        self.texte(44, 86, tr("Ma radio"), 16, T["texte"], True)
        for k, (titre, cle, valeur, action) in enumerate((
                (tr("Modèle"), "modele_r", self.MARQUES[q["modele"]],
                 lambda: self.menu_valeurs("modele", tuple(radio.MODELES), self.MARQUES.get)),
                (tr("Port"), "port_r", tr("Radio fictive") if q["com"] == radio.FICTIVE else q["com"] or tr("Choisir..."), self.menu_port),
                (tr("Vitesse"), "vitesse_r", self.vitesse(q["vitesse"]),
                 lambda: self.menu_valeurs("vitesse", (0,) + radio.MODELES[q["modele"]].VITESSES, self.vitesse)))):
            y = 102 + 40 * k
            self.texte(44, y + 17, titre, 13.5, T["texte"])
            self.cadre(180, y, 212, 34, T["champ"], T["champ_bord"], 10, cle)
            self.texte(192, y + 17, valeur, self.tenir(valeur, 14, 170), T["accent"], True, marque=cle)
            self.texte(382, y + 17, "▼", 9, T["discret"], ancre="e", marque=cle)
            self.au_clic(cle, action)
        self.bouton_rond(44, 226, 348, 38, tr("Essai en cours...") if self.essai else tr("Essayer la radio"), self.essayer, "or", 14, cle="essai")
        texte, bon = self.message
        genre = radio.MODELES[q["modele"]]
        aide = tr("Cette radio ne peut corriger que la réception.") if genre.RECEPTION_SEULE else \
            tr("L'essai vérifie que %s reçoit et que %s émet, puis remet la radio comme avant. Il n'émet pas.") % genre.NOMS \
            if genre.DUPLEX else tr("%s reçoit, %s émet. Cette radio n'écoute pas pendant qu'elle émet.") % genre.NOMS
        if q["modele"] != "IC-9700":
            aide += "\n" + tr("%s : pas encore essayé sur une vraie radio.") % q["modele"]
        self.texte(44, 304, texte or aide,
                   12.5, T["discret"] if not texte else T["ok"] if bon else T["attente"], bool(texte), largeur=344)
        # --- la correction
        self.cadre(24, 356, 384, 96, T["carte"], T["bord"], 16)
        titre = tr("Corriger à partir d'un écart de")
        self.texte(44, 378, titre, self.tenir(titre, 13.5, 344), T["texte"], True)
        for k, mode in enumerate(("SSB", "FM")):
            x, cle = 44 + 178 * k, "pas_" + mode
            self.texte(x, 418, mode, 13.5, T["discret"], True)
            self.cadre(x + 46, 399, 122, 38, T["champ"], T["champ_bord"], 10, cle)
            self.texte(x + 107, 418, "%d Hz" % q[mode], 14, T["accent"], True, "center", cle)
            self.au_clic(cle, lambda m=mode: self.menu_valeurs(m, PAS_RADIO[m], lambda v: "%d Hz" % v))
        # --- en direct
        self.cadre(24, 464, 384, 114, T["carte"], T["bord"], 16)
        self.dessiner_radio(24, 464)
        # --- les frequences
        self.cadre(424, 62, 636, 516, T["carte"], T["bord"], 16)
        self.texte(444, 86, tr("Fréquences des satellites (MHz)"), 16, T["texte"], True)
        colonnes = ((452, 78), (538, 160), (706, 160), (874, 84), (966, 70))
        for (x, large), titre in zip(colonnes, (tr("Satellite"), tr("Émission"), tr("Réception"), tr("Mode"), tr("Tonalité"))):
            self.texte(x, 114, titre, self.tenir(titre, 12, large), T["discret"], True)
        liste = self.config_["satellites"]
        self.haut = max(0, min(self.haut, len(liste) - self.LIGNES))
        montre = self.maitre.numero_radio()
        for k, (numero, nom, _) in enumerate(liste[self.haut:self.haut + self.LIGNES]):
            y, marque, f = 128 + 49 * k, "freq%d" % k, self.maitre.frequences_de(numero)
            self.cadre(440, y, 604, 42, T["normal"] if numero == montre else T["champ"], T["bord"], 12, marque)
            if f:
                e1, e2, r1, r2, mode, inverse, ton = f
                valeurs = (nom, self.etendue(e1, e2) if e1 else "--", self.etendue(r1, r2),
                           "FM" if mode == "FM" else "LSB / USB" if inverse else "USB", "%.1f Hz" % (ton / 10) if ton else "--")
            else:
                valeurs = nom, tr("à remplir"), "", "", ""
            for (x, large), v, teinte in zip(colonnes, valeurs, ("accent",) + ("texte" if f else "discret",) * 4):
                self.texte(x, y + 21, v, self.tenir(v, 13.5, large), T[teinte], True, marque=marque)
            self.au_clic(marque, lambda n=numero, m=nom: self.modifier(n, m))
        aide = tr("Tourne le bouton de réception : l'émission suit. AxeRotor ne passe jamais la radio en émission.")
        self.texte(28, 609, aide, self.tenir(aide, 14, 1028, False), T["discret"])
        self.rafraichir_radio()

    def garder(self, message=("", True)):
        self.appli.enregistrer(self)
        self.message = message
        self.appli.dessiner()                   # la case Radio apparait avec le port
        self.dessiner()

    def libre(self):
        """Faux, avec un message, si le Doppler se sert de la radio."""
        if self.appli.pilote:
            self.dire(tr("Coupe d'abord le Doppler"), False)
            return False
        return True

    def menu_valeurs(self, cle, valeurs, ecrire):
        if not self.libre():
            return
        q, m = self.config_["radio"], self.appli.nouveau_menu(self)
        self.menu_ = m
        for v in valeurs:
            m.add_command(label=("✓  " if v == q[cle] else "     ") + ecrire(v),
                          command=lambda x=v: self.choisir(cle, x))
        m.tk_popup(self.winfo_pointerx(), self.winfo_pointery())

    def choisir(self, cle, valeur):
        q = self.config_["radio"]
        if cle == "modele" and valeur != q["modele"]:
            q["com"], q["vitesse"] = "", 0      # une autre radio, un autre port
        q[cle] = valeur
        self.garder()

    def menu_port(self):
        """Les ports de ce PC, sauf ceux des rotors."""
        if not self.libre():
            return
        q, m = self.config_["radio"], self.appli.nouveau_menu(self)
        self.menu_ = m
        pris = {r["com"] for r in self.config_["rotors"] if r["liaison"] == "com" and r["com"]}
        noms = {x.device: x.description or "" for x in list_ports.comports()} if serial else {}
        ports = [(n, noms.get(n, "")) for n in ports_com() if n not in pris]
        for n, detail in ports + [(radio.FICTIVE, ""), ("", "")]:
            nom = tr("Radio fictive") if n == radio.FICTIVE else n or tr("Pas de radio")
            detail = detail.replace("(%s)" % n, "").strip()
            m.add_command(label=("✓  " if n == q["com"] else "     ") + nom + ("   " + detail if detail else ""),
                          command=lambda x=n: (q.__setitem__("com", x), self.garder()))
        m.tk_popup(self.winfo_pointerx(), self.winfo_pointery())

    def essayer(self):
        """L'essai sans emission, dans un fil a part."""
        q = dict(self.config_["radio"])
        if self.essai or not self.libre():
            return
        if not q["com"]:
            self.dire(tr("Choisis d'abord le port de la radio"), False)
            return
        ancien = getattr(self.appli, "ancien_pilote", None)

        def travail():
            r, etapes, souci = None, [], ""
            try:
                if ancien:                      # il rend d'abord le port
                    ancien.join(3)
                r = radio.ouvrir(q["com"], q["vitesse"], q["modele"])
                etapes = radio.essayer(r)
            except radio.Refus as e:
                etapes = [("sens", False, str(e))]
            except OSError as e:
                souci = str(e)
            finally:
                if r:
                    r.fermer()
            return lambda: self.essai_fini(q["com"], etapes, souci)
        self.essai = True
        self.dire("")
        self.appli.en_arriere_plan(travail)

    def essai_fini(self, port, etapes, souci):
        self.essai = False
        note, modele = self.appli.noter_radio, self.config_["radio"]["modele"]
        genre = radio.MODELES[modele]
        if souci:
            bon, texte = False, tr("%s est occupé : ferme l'autre logiciel radio.") % port if "PermissionError" in souci or "Access" in souci \
                else tr("Pas de réponse sur %s. Vérifie le câble (RTS et CTS compris) et la vitesse, menu 56 de la radio.") % port \
                if modele == "TS-2000" else tr("Pas de réponse sur %s. Choisis le port « Enhanced » de la radio, et vérifie sa vitesse CAT.") % port \
                if issubclass(genre, radio.FT991) else \
                tr("Pas de réponse sur %s. Essaie l'autre port de la radio, et vérifie son adresse CI-V : %s.") % (port, "%02X" % genre.ADRESSE)
            note(souci)
        elif etapes[0][0] == "emission":
            bon, texte = False, tr("En émission : relâche le micro")
        else:
            bon = all(v[1] for v in etapes)
            texte = tr("La radio ne réagit pas comme prévu. N'utilise pas le Doppler, et copie le Journal.") if not bon else \
                tr("Tout est bon en réception. La radio est remise comme avant.") if genre.RECEPTION_SEULE else \
                tr("Tout est bon : %s reçoit, %s émet. La radio est remise comme avant.") % genre.NOMS
        for nom, ok, detail in etapes:
            note("%s : %s %s" % (nom, "OK" if ok else "ECHEC", detail))
        note(texte)
        if self.winfo_exists():
            self.dire(texte, bon)

    def modifier(self, numero, nom):
        """Petite fenetre : les frequences d'un satellite."""
        if not self.libre():
            return
        a, avant = self.appli, self.maitre.frequences_de(numero) or (0, 0, 0, 0, "FM", False, 0)
        f = self.fen_freq = tk.Toplevel(self, bg=PANNEAU, padx=18, pady=14)
        f.title(nom)
        f.transient(self)
        f.resizable(False, False)
        f.geometry("+%d+%d" % (self.winfo_rootx() + 60, self.winfo_rooty() + 60))
        champs = {}
        for k, (cle, titre) in enumerate((("emission", tr("Émission (MHz)")), ("reception", tr("Réception (MHz)")), ("mode", tr("Mode")),
                                          ("inverse", tr("Bande inversée")), ("ton", tr("Tonalité (Hz)")))):
            tk.Label(f, text=titre, bg=PANNEAU, fg=TEXTE, font=(POLICE_TEXTE, 10)).grid(row=k, column=0, sticky="w", padx=(0, 14), pady=4)
            c = champs[cle] = Choix(f, values={"mode": ("FM", "SSB"), "inverse": ("Oui", "Non")}[cle], state="readonly", width=20) \
                if cle in ("mode", "inverse") else a.champ(f, 22)
            c.grid(row=k, column=1, sticky="ew", pady=4)
        champs["mode"].set(avant[4])
        champs["inverse"].set("Oui" if avant[5] else "Non")
        for cle, v in (("emission", self.etendue(*avant[:2]) if avant[0] else ""), ("reception", self.etendue(*avant[2:4]) if avant[2] else ""),
                       ("ton", "%.1f" % (avant[6] / 10) if avant[6] else "")):
            champs[cle].insert(0, v)
        tk.Label(f, text=tr("Une fréquence, ou une bande : 145.935 - 145.995\nSans émission : laisse vide."), bg=PANNEAU, fg=DISCRET,
                 justify="left", font=(POLICE_TEXTE, 9)).grid(row=5, column=0, columnspan=2, sticky="w")
        etat = tk.Label(f, bg=PANNEAU, fg=ORANGE, font=(POLICE_TEXTE, 10))
        etat.grid(row=6, column=0, columnspan=2, sticky="w")

        def lire(texte):
            v = [round(float(x.replace(",", ".")) * 1e6) for x in re.split(r"\s*[-–]\s*", texte.strip())] if texte.strip() else [0]
            if len(v) > 2:
                raise ValueError(texte)
            return v[0], v[-1]

        def valider(ev=None):
            try:
                n = lire(champs["emission"].get()) + lire(champs["reception"].get()) + (
                    champs["mode"].get(), champs["inverse"].get() == "Oui", round(10 * float(champs["ton"].get().replace(",", ".") or 0)))
                radio.verifier(n)
            except (ValueError, OverflowError):
                etat["text"] = tr("Fréquences à vérifier : 2 m, 70 cm ou 23 cm, et deux bandes différentes.")
                return
            finir(n)

        def finir(n=None):
            """n : frequences choisies, ou None pour celles d'origine."""
            self.config_["frequences"].pop(str(numero), None)
            if n and n != radio.FREQUENCES.get(numero):
                self.config_["frequences"][str(numero)] = list(n)
            f.destroy()
            self.garder()

        f.champs, f.valider = champs, valider
        f.bind("<Return>", valider)
        bas = tk.Frame(f, bg=PANNEAU)
        bas.grid(row=7, column=0, columnspan=2, sticky="e", pady=(8, 0))
        if str(numero) in self.config_["frequences"]:
            a.bouton(bas, tr("Valeurs d'origine"), finir).pack(side="left", padx=8)
        a.bouton(bas, tr("Enregistrer"), valider, fond=SELECTION, gras=True).pack(side="left")


def installer_modules():
    """Premier lancement : installe Pillow et pyserial, puis relance le programme."""
    commande = "py -m pip install pillow pyserial"
    f = tk.Tk()
    f.title("AxeRotor F4GOP")
    f.configure(bg=FOND, padx=30, pady=24)
    f.resizable(False, False)
    tk.Label(f, text=tr("Premier lancement : installation de deux petits modules...\n"
             "Cela prend moins d'une minute, avec Internet."), bg=FOND, fg=TEXTE,
             font=(POLICE_TEXTE, 11), justify="left").pack()
    resultat = queue.Queue()

    def installer():
        try:
            resultat.put(subprocess.run(
                [sys.executable, "-m", "pip", "install", "pillow", "pyserial"],
                capture_output=True, text=True, errors="replace",
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).returncode == 0)
        except OSError:
            resultat.put(False)

    def attendre():
        if resultat.empty():
            f.after(200, attendre)
        elif resultat.get():
            f.destroy()
            subprocess.Popen([sys.executable] + sys.argv, env=dict(os.environ, ROTORS_INSTALLE="1"))
        else:
            messagebox.showerror("AxeRotor F4GOP", tr("L'installation n'a pas réussi.\nTape cette commande "
                                 "dans une fenêtre de commandes, puis relance :\n\n") + commande)
            f.destroy()

    if os.environ.get("ROTORS_INSTALLE"):       # deja tente : ne pas tourner en rond
        resultat.put(False)
    else:
        threading.Thread(target=installer, daemon=True).start()
    attendre()
    f.mainloop()


def autotest(rapport):
    """AxeRotor_F4GOP.exe --autotest rapport.txt : essaie le programme tout seul, dans un
    dossier provisoire et en simulation. Rien n'est envoye a un rotor."""
    global FICHIER_CONFIG, FICHIER_LOGO, FICHIER_ORBITES, ANCIENS
    import tempfile
    lignes, hamlib = [], chercher_rotctld()
    provisoire = tempfile.mkdtemp()
    FICHIER_CONFIG, FICHIER_LOGO, ANCIENS = (os.path.join(provisoire, "axerotor_f4gop.json"),
                                             os.path.join(provisoire, "logo_perso.png"), [])
    FICHIER_ORBITES = os.path.join(provisoire, "axerotor_orbites.csv")
    os.environ["AXEROTOR_SANS_MAJ"] = "1"

    def dire(nom, bon):
        lignes.append(("OK     " if bon else "ECHEC  ") + nom)

    def laisser(secondes):
        fin = time.monotonic() + secondes
        while time.monotonic() < fin:
            a.update()
            time.sleep(0.01)

    try:
        a = Appli()
        a.report_callback_exception = lambda *e: lignes.append("ECHEC  " + "".join(traceback.format_exception(*e)))
        laisser(1)
        f = a.fen_bienvenue
        f.champs[0].insert(0, "W1AW")
        f.valider()
        dire("premier lancement : locator exige", f.winfo_exists())
        secret = "Essai é & 73"
        garde = annuaire.proteger(secret)
        dire("mot de passe garde et relu", secret not in garde and annuaire.retrouver(garde) == secret)
        dire("logo du programme", a.logo_axerotor is not None)
        f.champs[1].insert(0, "FN31PR")
        f.valider()
        laisser(0.3)
        dire("premier lancement", a.config_["indicatif"] == "W1AW" and a.config_["locator"] == "FN31PR")
        a.fen_reglages.fermer()
        for code in LANGUES:
            a.choisir_la_langue(code)
            for style in THEMES:
                a.regler("style", style)
                a.update()
            for taille in ("1180x780", "805x250", "240x260"):
                a.geometry(taille)
                laisser(0.2)
            a.ouvrir_reglages()
            a.update()
            a.fen_reglages.fermer()
            for onglet in range(8):
                a.ouvrir_avance(onglet)
                a.update()
                a.fen_reglages.valider()
        if os.environ.get("AXEROTOR_CAPTURE"):          # image de controle de la fabrication
            from PIL import ImageGrab
            a.choisir_la_langue("fr")
            a.regler("style", "Satellite")
            for k, taille in enumerate(("1180x780", "805x250")):
                a.geometry(taille + "+0+0")
                laisser(0.8)
                x, y = a.winfo_rootx(), a.winfo_rooty()
                ImageGrab.grab((x, y, x + a.winfo_width(), y + a.winfo_height())).save(
                    os.path.join(os.environ["AXEROTOR_CAPTURE"], "ecran%d.png" % k))
            a.ouvrir_reglages()
            laisser(0.6)
            f = a.fen_reglages
            x, y = f.winfo_rootx(), f.winfo_rooty()
            ImageGrab.grab((x, y, x + f.winfo_width(), y + f.winfo_height())).save(
                os.path.join(os.environ["AXEROTOR_CAPTURE"], "ecran2.png"))
            f.fermer()
        if os.name == "nt":
            a.geometry("805x250+40+40")
            a.attributes("-topmost", True)
            laisser(1)
            numero, x, y = sys.getwindowsversion().build, a.winfo_rootx() + 300, a.winfo_rooty()
            from PIL import ImageGrab
            vu = [ImageGrab.grab((x, y + k, x + 1, y + k + 1)).getpixel((0, 0))[:3] for k in (-12, 1)]
            dire("barre de titre (Windows %d) : %s, couleurs vues %s" % (
                numero, "coloree" if a.titre_colore else "d'origine", vu), a.titre_colore or numero < 22000)
        ouvrir, tk.Menu.tk_popup = tk.Menu.tk_popup, lambda *_: None    # sous Windows, il attend un clic
        try:
            for taille, attendu in (("1180x780", False), ("805x250", False), ("240x260", True)):
                a.geometry(taille)
                fin = time.monotonic() + 10
                laisser(0.3)
                while (a.attente or "%dx%d" % (a.toile.winfo_width(), a.toile.winfo_height()) != taille) \
                        and time.monotonic() < fin:     # sur un PC lent, le dessin peut venir plus tard
                    laisser(0.1)
                a.toile.dtag("current", "bouton")       # la souris peut etre sur un bouton
                clic = tk.Event()
                clic.x_root = clic.y_root = 0
                a.menu(clic)
                noms = [a.menu_.entrycget(i, "label") for i in range(a.menu_.index("end") + 1)
                        if a.menu_.type(i) != "separator"]
                dire("menu du clic droit en %s : %d lignes" % (taille, len(noms)),
                     (tr("Park") in noms) == attendu and tr("Réglages") in noms)
        finally:
            tk.Menu.tk_popup = ouvrir
        dire("photos de la Terre", projeter_photo(200, 48.7, -0.6) is not None)
        a.regler("fond", "Photo")
        for style in ("Néon trio", "Clair", "Rouge nuit", "Satellite"):
            a.regler("style", style)
            for taille in ("1180x780", "805x250", "240x260"):
                a.geometry(taille)
                laisser(0.2)
        if os.environ.get("AXEROTOR_CAPTURE"):
            from PIL import ImageGrab
            for k, style in enumerate(("Néon trio", "Satellite")):
                a.regler("style", style)
                a.geometry("1180x780+0+0")
                laisser(1)
                x, y = a.winfo_rootx(), a.winfo_rooty()
                ImageGrab.grab((x, y, x + a.winfo_width(), y + a.winfo_height())).save(
                    os.path.join(os.environ["AXEROTOR_CAPTURE"], "photo%d.png" % k))
        a.regler("fond", "Carte")
        for forme in FORMES:
            for dim in TAILLES:
                a.config_.update(forme_boutons=forme, taille_boutons=dim)
                for taille in ("1180x780", "805x250", "440x848", "240x260"):
                    a.geometry(taille)
                    laisser(0.15)
                if os.environ.get("AXEROTOR_CAPTURE") and dim == "Petit":
                    from PIL import ImageGrab
                    a.geometry("805x250+0+0")
                    laisser(0.5)
                    x, y = a.winfo_rootx(), a.winfo_rooty()
                    ImageGrab.grab((x, y, x + a.winfo_width(), y + a.winfo_height())).save(
                        os.path.join(os.environ["AXEROTOR_CAPTURE"], "boutons_%s.png" % forme))
        dire("%d formes et %d tailles de boutons" % (len(FORMES), len(TAILLES)), True)
        a.config_.update(forme_boutons="Arrondi", taille_boutons="Grand")
        dire("%d langues, %d styles, 3 tailles" % (len(LANGUES), len(THEMES)), True)
        a.config_["simulation"] = a.simulation = True
        a.demarrer_mode()
        laisser(0.5)
        a.rotors[0].aller(320)
        laisser(1.5)
        dire("rotation (simulation)", a.rotors[0].moteur.cible is not None)
        a.rotors[0].stop()
        laisser(0.3)
        dire("STOP (simulation)", a.rotors[0].moteur.cible is None)
        a.config_["rotors"][0].update(elevation=True, el_max=180)
        a.demarrer_mode()
        for taille in ("1578x780", "1180x780", "760x1160", "1050x250", "440x1136", "240x260"):
            a.geometry(taille)
            laisser(0.3)
        a.rotors[0].aller(320, 60)
        laisser(1.5)
        if os.environ.get("AXEROTOR_CAPTURE"):
            from PIL import ImageGrab
            for k, taille in enumerate(("1500x741", "1050x250")):
                a.geometry(taille + "+0+0")
                laisser(0.8)
                x, y = a.winfo_rootx(), a.winfo_rooty()
                ImageGrab.grab((x, y, x + a.winfo_width(), y + a.winfo_height())).save(
                    os.path.join(os.environ["AXEROTOR_CAPTURE"], "elevation%d.png" % k))
            a.rotors[0].aller(100, 60)
            laisser(0.3)
        dire("rotation azimut et elevation (simulation)", a.rotors[0].moteur.cible_el == 60 and a.rotors[0].el > 5)
        a.rotors[0].stop()
        laisser(0.3)
        dire("STOP azimut et elevation (simulation)", not a.rotors[0].moteur.tourne)
        # Un satellite invente, en plein passage au-dessus de la station
        station, t = satellites.Station(*a.centre), time.time()
        ligne = dict(zip(satellites.COLONNES, (
            "ESSAI (ISS)", time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(t)), 15.49, 0.0006, 51.6, 0, 40, 0, 25544, 0.0001)))
        for k in range(72 * 90):
            ligne.update(RA_OF_ASC_NODE=k // 90 * 5, MEAN_ANOMALY=k % 90 * 4)
            o = satellites.Orbite(ligne)
            if 30 < station.viser(o, t)[1] < station.viser(o, t + 20)[1] < 50:
                break
        o.ligne = ligne
        satellites.ecrire(FICHIER_ORBITES, {25544: o})
        a.orbites, a.t_orbites = satellites.relire(FICHIER_ORBITES)
        a.geometry("1500x741+0+0")              # en tout petit, il n'y a pas de place pour le ciel
        laisser(0.5)
        a.basculer_satellites()
        a.ouvrir_satellites()
        laisser(3)
        dire("satellites : %d passages" % len(a.passages), len(a.passages) > 2 and a.vue_sat)
        for code in LANGUES:
            a.choisir_la_langue(code)
            for taille in ("1578x780", "760x1160", "1050x250", "440x1136", "240x260"):
                a.geometry(taille)
                laisser(0.2)
        a.choisir_la_langue("fr")
        a.geometry("1500x741+0+0")
        laisser(1)
        a.bouton_suivre()
        for _ in range(25):                     # le temps d'arriver, meme par-dessus la tete
            laisser(1)
            if a.rotors[0].suivi and abs(a.rotors[0].el - a.rotors[0].suivi.pointer(time.time())[1]) < 4 \
                    and ecart_angle(a.rotors[0].az, a.rotors[0].suivi.pointer(time.time())[0]) < 6:
                break
        if os.environ.get("AXEROTOR_CAPTURE"):
            from PIL import ImageGrab
            for nom, f in (("satellites0", a), ("satellites1", a.fen_satellites)):
                f.lift()
                laisser(0.8)
                x, y = f.winfo_rootx(), f.winfo_rooty()
                ImageGrab.grab((x, y, x + f.winfo_width(), y + f.winfo_height())).save(
                    os.path.join(os.environ["AXEROTOR_CAPTURE"], nom + ".png"))
        p = a.rotors[0]
        vise = p.suivi.pointer(time.time()) if p.suivi else (0, 0)
        dire("suivi d'un satellite (simulation) : antenne %d/%d, satellite %d/%d" % ((p.az, p.el) + vise),
             p.suivi is not None and abs(p.el - vise[1]) < 6 and p.suivi.actif)
        a.config_["radio"]["com"] = radio.FICTIVE
        a.dessiner()
        a.ouvrir_radio()
        a.fen_radio.essayer()
        laisser(2)
        dire("essai de la radio fictive", a.fen_radio.message[1] and bool(a.fen_radio.message[0]))
        a.basculer_doppler()
        laisser(2)
        dire("Doppler (radio fictive) : %s" % (a.pilote and a.pilote.recu),
             a.pilote is not None and a.pilote.etat == "actif" and abs(a.pilote.recu - 437800000) < 12000)
        for code in LANGUES:
            a.choisir_la_langue(code)
            a.fen_radio.dessiner()
            laisser(0.2)
        a.choisir_la_langue("fr")
        a.fen_radio.dessiner()
        if os.environ.get("AXEROTOR_CAPTURE"):
            from PIL import ImageGrab
            for nom, f in (("radio0", a), ("radio1", a.fen_radio)):
                f.lift()
                laisser(0.8)
                x, y = f.winfo_rootx(), f.winfo_rooty()
                ImageGrab.grab((x, y, x + f.winfo_width(), y + f.winfo_height())).save(
                    os.path.join(os.environ["AXEROTOR_CAPTURE"], nom + ".png"))
        a.arreter_doppler(2)
        dire("Doppler coupe", a.pilote is None)
        a.stop_tout()
        laisser(1)
        dire("STOP coupe le suivi", p.suivi is None and not p.moteur.tourne)
        for code in LANGUES:
            a.choisir_la_langue(code)
            a.alerter(p, tr("NE BOUGE PLUS à %d° (demandé %d°)") % (120, 290))
            laisser(0.3)
            if code != "fr":
                a.fen_alarme.fermer()
        a.choisir_la_langue("fr")
        a.alerter(p, tr("NE BOUGE PLUS à %d° (demandé %d°)") % (120, 290))
        laisser(1)
        if os.environ.get("AXEROTOR_CAPTURE"):
            from PIL import ImageGrab
            f = a.fen_alarme
            x, y = f.winfo_rootx(), f.winfo_rooty()
            ImageGrab.grab((x, y, x + f.winfo_width(), y + f.winfo_height())).save(
                os.path.join(os.environ["AXEROTOR_CAPTURE"], "alarme.png"))
        dire("alarme : fenetre et son", bool(a.fen_alarme) and a.fen_alarme.winfo_viewable() == 1)
        a.fen_alarme.fermer()
        a.basculer_lune()                       # la Lune, levee ou non a cette heure
        for code in LANGUES:
            a.choisir_la_langue(code)
            for taille in ("1578x780", "760x1160", "1050x250"):
                a.geometry(taille)
                laisser(0.2)
        a.choisir_la_langue("fr")
        a.geometry("1500x741+0+0")
        laisser(1.5)
        if os.environ.get("AXEROTOR_CAPTURE"):
            from PIL import ImageGrab
            a.fen_satellites.destroy()
            laisser(0.8)
            x, y = a.winfo_rootx(), a.winfo_rooty()
            ImageGrab.grab((x, y, x + a.winfo_width(), y + a.winfo_height())).save(
                os.path.join(os.environ["AXEROTOR_CAPTURE"], "lune.png"))
        a.bouton_suivre()
        laisser(0.5)
        dire("suivi de la Lune (simulation) : " + fr(p.texte_info), p.suivi is not None and p.suivi.lune)
        a.stop_tout()
        a.ouvrir_telephone()
        for oui in ("Non", "Oui"):
            a.fen_telephone.choix.set(oui)
            a.fen_telephone.changer()
            laisser(0.3)
        for code in LANGUES:
            a.choisir_la_langue(code)
            laisser(0.2)
        a.choisir_la_langue("fr")
        laisser(1)
        if os.environ.get("AXEROTOR_CAPTURE"):
            from PIL import ImageGrab
            f = a.fen_telephone
            f.lift()
            laisser(0.8)
            x, y = f.winfo_rootx(), f.winfo_rooty()
            ImageGrab.grab((x, y, x + f.winfo_width(), y + f.winfo_height())).save(
                os.path.join(os.environ["AXEROTOR_CAPTURE"], "telephone.png"))
        reponses = queue.Queue()

        def envoyer(corps=None):
            import urllib.request
            with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(urllib.request.Request(
                    "http://127.0.0.1:%d/%s" % (a.serveur_tel.port, "ordre" if corps else "etat"),
                    json.dumps(corps).encode() if corps else None, {"X-Code": a.config_["tel_code"]}), timeout=5) as r:
                return json.loads(r.read().decode())

        def demander(corps=None):
            try:
                if corps and "heure" in corps:      # l'heure du moment : sur un PC lent, l'ecran peut se figer
                    corps["heure"] = envoyer()["heure"]     # plus de 3 s, et l'ordre serait refuse, en retard
                reponses.put(envoyer(corps))
            except Exception as e:
                reponses.put({"erreur": str(e)})

        def telephoner(corps=None):
            threading.Thread(target=demander, args=(corps,), daemon=True).start()
            while reponses.empty():
                laisser(0.02)
            return reponses.get()

        p.moteur.az = 100.0                     # loin de 200, ou que le satellite ait laisse l'antenne
        laisser(0.3)
        etat = telephoner()
        r = telephoner({"ordre": "tourner", "rotor": 0, "azimut": 200, "heure": etat.get("heure")})
        laisser(0.5)
        etat = telephoner()
        dire("telephone : pas d'enregistrement en rotation", not telephoner(
            {"ordre": "garder", "rotor": 0, "azimut": 200, "heure": etat.get("heure")}).get("ok") and p.reglages["descente"] is None)
        dire("telephone : tourner (simulation) %s" % (r if not r.get("ok") else ""),
             p.cap_vise == 200 or p.cap_vise is None and ecart_angle(p.az, 200) < 3)     # deja arrivee si elle etait tout pres
        r = telephoner({"ordre": "stop"})
        laisser(0.3)
        dire("telephone : STOP (simulation) %s" % (r if not r.get("ok") else ""), r.get("ok") and not p.moteur.tourne)
        laisser(2.5)
        etat, ici = telephoner(), round(p.az) % 360
        r = telephoner({"ordre": "garder", "rotor": 0, "azimut": ici, "heure": etat.get("heure")})
        laisser(0.3)
        dire("telephone : position de descente gardee %s" % (r if not r.get("ok") else ""), p.cap_descente() == ici)
        p.aller(ici + 40)
        laisser(1)
        telephoner({"ordre": "descente", "rotor": 0, "heure": telephoner().get("heure")})
        laisser(0.3)
        dire("telephone : descente du mat (simulation)", p.cap_vise == ici)
        p.stop()
        a.config_["vent_alerte"] = a.config_["meteo"] = True
        a.vent.lieu = tuple(round(v, 1) for v in a.centre)
        heure = int(time.time() // 3600) * 3600
        a.vent.prevision = vent.Prevision({"current": {
            "relative_humidity_2m": 81, "pressure_msl": 1009.6, "weather_code": 61, "is_day": 1, "wind_gusts_10m": 48, "temperature_2m": 9.6, "wind_speed_10m": 27, "wind_direction_10m": 230}, "hourly": {
            "precipitation": [0, 0.4, 1.1, 2], "weather_code": [3, 61, 95, 61],
            "time": [heure + 3600 * k for k in range(1, 5)], "wind_gusts_10m": [50, 60, 75, 70]}})
        laisser(1.5)
        dire("vent fort : l'antenne attend l'accord", bool(getattr(a.barre, "vent", None)) and not p.moteur.tourne)
        for taille, place, boutons in (("1180x780", "case", "Grand"), ("805x250", "case", "Moyen"), ("805x250", "case", "Petit"),
                                       ("440x848", "case", "Moyen"), ("440x848", "ligne", "Grand"), ("240x260", "ligne", "Grand")):
            a.geometry(taille)
            a.regler("taille_boutons", boutons)
            laisser(1.5)
            dit = " ".join(a.toile.itemcget(n, "text") for n in a.toile.find_withtag("meteo") if a.toile.type(n) == "text")
            ligne = a.bas_meteo["text"] if a.bas_meteo.winfo_ismapped() else ""
            boite, stop = a.toile.bbox("meteo"), a.toile.bbox("stop")
            dire("meteo locale en %s, boutons %s : %s" % (taille, boutons, dit or ligne),
                 ("⚡" if taille == "240x260" else "10 °C") in (dit if place == "case" else ligne) and not (ligne if place == "case" else dit))
            if taille != "240x260":             # la, c'est l'alerte qui les donne
                rafales = a.title() if taille == "805x250" else a.toile.itemcget("vent", "text")
                dire("rafales au locator : " + rafales, "km/h" in rafales)
            dire("vent fort : alerte a l'ecran, avec Park", a.barre and a.barre.boutons[0].winfo_ismapped()
                 and a.barre.boutons[0].winfo_rootx() + a.barre.boutons[0].winfo_width() <= a.winfo_rootx() + a.winfo_width()
                 and a.barre.texte.winfo_width() > 60)
            dire("meteo locale : STOP libre", bool(stop) and (not boite or boite[0] >= stop[2] or boite[2] <= stop[0]
                                                               or boite[1] >= stop[3] or boite[3] <= stop[1]))
        a.regler("taille_boutons", "Grand")
        for code in LANGUES:
            a.choisir_la_langue(code)
            for taille in ("1180x780", "805x250", "240x260"):
                a.geometry(taille)
                laisser(1.2 if taille == "240x260" else 0.2)
        if os.environ.get("AXEROTOR_CAPTURE"):
            from PIL import ImageGrab
            a.choisir_la_langue("fr")
            a.fen_satellites.destroy()
            for k, taille in enumerate(("1180x780", "805x250", "240x260")):
                a.geometry(taille + "+0+0")
                laisser(1.8)
                x, y = a.winfo_rootx(), a.winfo_rooty()
                ImageGrab.grab((x, y, x + a.winfo_width(), y + a.winfo_height())).save(
                    os.path.join(os.environ["AXEROTOR_CAPTURE"], "vent%d.png" % k))
            a.ouvrir_avance(ONGLET_METEO)
            laisser(0.8)
            f = a.fen_reglages
            x, y = f.winfo_rootx(), f.winfo_rooty()
            ImageGrab.grab((x, y, x + f.winfo_width(), y + f.winfo_height())).save(
                os.path.join(os.environ["AXEROTOR_CAPTURE"], "vent_reglage.png"))
            f.destroy()
        a.vent.parquer()
        laisser(0.3)
        dire("vent fort : parking sur un clic", p.moteur.tourne and p.cap_vise == p.reglages["parking"] % 360)
        a.stop_tout()
        a.config_["vent_alerte"], a.config_["face_vent"], a.face.PREAVIS = False, True, 3
        p.t_usage -= 5 * 3600
        laisser(4)
        dire("face au vent : jamais apres un STOP", a.face.depart is None and not p.moteur.tourne and p.tenu)
        p.aller(p.az + 5)
        laisser(5)
        p.t_usage -= 5 * 3600
        laisser(1.5)
        dire("face au vent : preavis a l'ecran", bool(getattr(a.barre, "face", False)) and not p.moteur.tourne)
        laisser(3.5)
        dire("face au vent : l'antenne part", p.moteur.tourne and p.cap_vise == 230 and a.barre is None)
        a.stop_tout()
        a.config_["face_vent"] = False
        a.quitter()
        dire("fermeture", True)
        dire("reglages gardes, avec leur copie", all(
            os.path.getsize(f) > 500 for f in (FICHIER_CONFIG, veille.fichier_secours(FICHIER_CONFIG))))
        dire("journal du jour", os.listdir(os.path.join(provisoire, "journaux")) != [])
        if serial is not None:
            dire("ports COM : %d" % len(list(list_ports.comports())), True)
        else:
            dire("module des ports COM", False)
        if not hamlib and os.name != "nt":
            raise RuntimeError("Hamlib absent")
        sortie = subprocess.run([hamlib or "rotctld", "-l"], capture_output=True, text=True, timeout=30,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
        absents = [nom for nom, m in BOITIERS.items() if not re.search(r"^\s*%d\s" % m[0], sortie, re.M)]
        # Windows : Hamlib est livre avec le programme. Linux : celui du systeme, parfois ancien.
        dire("hamlib : %d boitiers sur %d%s" % (len(BOITIERS) - len(absents), len(BOITIERS),
             " (absents : %s)" % ", ".join(absents) if absents else ""),
             not absents or os.name != "nt" and len(absents) <= 1)
    except Exception:
        lignes.append("ECHEC  " + traceback.format_exc())
    bon = not any(l.startswith("ECHEC") for l in lignes)
    with open(rapport, "w", encoding="utf-8") as f:
        f.write("\n".join(["AxeRotor F4GOP %s" % VERSION] + lignes + ["RESULTAT : " + ("OK" if bon else "ECHEC"), ""]))
    shutil.rmtree(provisoire, ignore_errors=True)
    return 0 if bon else 1


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--autotest":
        sys.exit(autotest(sys.argv[2]))
    try:                                        # texte net sur les ecrans Windows agrandis
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except (ImportError, AttributeError, OSError):
        pass
    if Image is None or serial is None:
        installer_modules()
    else:
        Appli().mainloop()
