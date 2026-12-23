# -*- coding: utf-8 -*-
"""
Mise a jour d'AxeRotor F4GOP depuis les versions publiees sur GitHub.

chercher()    : derniere version publiee (numero, adresse, taille, empreinte SHA-256)
telecharger() : telecharge l'archive, controle taille et empreinte, la decompresse
installer()   : lance un petit script qui attend la fermeture du programme, remplace
                ses fichiers et le relance. En cas d'echec, l'ancienne version est remise.

Windows ne permet pas de remplacer un programme ouvert, d'ou le script.
Les reglages (axerotor_f4gop.json) et le logo ne sont jamais dans l'archive : ils restent.
Seuls les fichiers de github.com/f4gopdenis-cyber/AxeRotor_F4GOP sont acceptes.
"""
import hashlib
import json
import os
import re
import shutil
import ssl
import subprocess
import sys
import tarfile
import tempfile
import urllib.error
import urllib.request
import zipfile

DEPOT = "f4gopdenis-cyber/AxeRotor_F4GOP"
PAGE = "https://github.com/%s/releases/latest" % DEPOT
ESSAI = os.environ.get("AXEROTOR_MAJ_ESSAI")        # adresse locale, pour les essais seulement
API = ESSAI or "https://api.github.com/repos/%s/releases/latest" % DEPOT
PERMIS = "https://github.com/%s/releases/download/" % DEPOT
NOM = "AxeRotor_F4GOP"
WINDOWS = sys.platform == "win32"
ANCIEN = WINDOWS and sys.version_info < (3, 9)      # version Windows 7 / 8 : un seul fichier .exe
PROGRAMME = NOM + (".exe" if WINDOWS else "")
ARCHIVE = NOM + ("_Win7.zip" if ANCIEN else "_Windows.zip" if WINDOWS else "_Linux.tar.gz")
# Sous Linux, /tmp est partage entre les utilisateurs : on reste dans le dossier personnel.
TRAVAIL = os.path.join(tempfile.gettempdir() if sys.platform == "win32" else
                       os.path.join(os.path.expanduser("~"), ".cache"), NOM + "_maj")
MAXI = 200 * 1024 * 1024


def numero(texte):
    """'v0.22' -> (0, 22), sans les zeros de la fin. () si illisible."""
    m = re.fullmatch(r"v?(\d+(?:\.\d+)*)", (texte or "").strip())
    n = [int(x) for x in m.group(1).split(".")] if m else []
    while n and n[-1] == 0:
        n.pop()
    return tuple(n)


def plus_recente(autre, ici):
    return bool(numero(autre)) and numero(autre) > numero(ici)


def contexte_https():
    contexte = ssl.create_default_context()         # certificats de Windows...
    try:
        import certifi                              # ... et ceux livres avec le programme
        contexte.load_verify_locations(certifi.where())
    except (ImportError, OSError):
        pass
    return contexte


def ouvrir(adresse, delai):
    demande = urllib.request.Request(adresse, headers={"User-Agent": NOM})
    return urllib.request.urlopen(demande, timeout=delai, context=contexte_https())


def chercher():
    """Derniere version publiee, ou None s'il n'y en a pas encore."""
    try:
        with ouvrir(API, 10) as r:
            d = json.loads(r.read(2000000).decode("utf-8"))
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise
    info = {"version": str(d.get("tag_name", "")).lstrip("v"), "adresse": "", "taille": 0, "empreinte": ""}
    for a in d.get("assets", []):
        if a.get("name") == ARCHIVE:
            genre, _, somme = (a.get("digest") or "").partition(":")
            info.update(adresse=a.get("browser_download_url") or "", taille=a.get("size") or 0,
                        empreinte=somme.lower() if genre == "sha256" else "")
    return info


def dossier_programme():
    return os.path.dirname(os.path.abspath(sys.executable))


def installable():
    """Vrai pour le programme pris sur GitHub (AxeRotor_F4GOP et son dossier _internal),
    dans un dossier ou l'on a le droit d'ecrire. Sinon, on ouvre la page de telechargement."""
    d = dossier_programme()
    if not getattr(sys, "frozen", False) or not (ANCIEN or os.path.isdir(os.path.join(d, "_internal"))):
        return False
    try:
        with tempfile.TemporaryFile(dir=d):
            return True
    except OSError:
        return False


def controler_nom(nom):
    """Refuse tout fichier qui sortirait du dossier AxeRotor_F4GOP."""
    morceaux = nom.replace("\\", "/").split("/")
    if morceaux[0] != NOM or ".." in morceaux or ":" in nom:
        raise ValueError("archive refusée")


def telecharger(info, avance=lambda pourcent: None):
    """Dossier de la nouvelle version, controlee et decompressee."""
    if not (ESSAI or info["adresse"].startswith(PERMIS)):
        raise ValueError("adresse de téléchargement refusée")
    if not info["empreinte"] or not 0 < info["taille"] < MAXI:
        raise ValueError("version publiée sans empreinte de contrôle")
    shutil.rmtree(TRAVAIL, ignore_errors=True)
    os.makedirs(TRAVAIL)
    archive, somme, recu = os.path.join(TRAVAIL, ARCHIVE), hashlib.sha256(), 0
    with ouvrir(info["adresse"], 30) as r, open(archive, "wb") as f:
        while recu <= info["taille"]:
            bloc = r.read(131072)
            if not bloc:
                break
            f.write(bloc)
            somme.update(bloc)
            recu += len(bloc)
            avance(min(100, 100 * recu // info["taille"]))
    if recu != info["taille"] or somme.hexdigest() != info["empreinte"]:
        raise ValueError("fichier abîmé pendant le téléchargement")
    if archive.endswith(".zip"):
        with zipfile.ZipFile(archive) as z:
            for m in z.namelist():
                controler_nom(m)
            z.extractall(TRAVAIL)
    else:
        with tarfile.open(archive, "r:gz") as t:
            for m in t.getmembers():
                controler_nom(m.name)
                if m.issym():                   # lien : seulement a l'interieur du dossier
                    controler_nom(os.path.normpath(os.path.join(os.path.dirname(m.name), m.linkname)))
                elif not (m.isfile() or m.isdir()):
                    raise ValueError("archive refusée")
            if hasattr(tarfile, "data_filter"):
                t.extractall(TRAVAIL, filter="data")
            else:
                t.extractall(TRAVAIL)
    os.remove(archive)
    neuf = os.path.join(TRAVAIL, NOM)
    if not os.path.isfile(os.path.join(neuf, PROGRAMME)) \
            or not (ANCIEN or os.path.isdir(os.path.join(neuf, "_internal"))):
        raise ValueError("archive refusée")
    return neuf


# Les chemins passent par des variables : un nom de dossier avec espace, accent ou & ne gene pas.
SCRIPT = r"""@echo off
set "S=%SystemRoot%\System32"
set /a N=0
:attendre
"%S%\tasklist.exe" /FI "PID eq %AXR_PID%" /NH 2>nul | "%S%\find.exe" "%AXR_PID%" >nul
if errorlevel 1 goto ferme
set /a N+=1
if %N% GEQ 60 goto rate
"%S%\ping.exe" -n 2 127.0.0.1 >nul
goto attendre

:ferme
rem 1. la nouvelle version est posee a cote de l'ancienne
if not exist "%AXR_NEUF%\_internal\" goto copier_exe
"%S%\robocopy.exe" "%AXR_NEUF%\_internal" "%AXR_ICI%\_internal.neuf" /MIR /R:5 /W:1 >nul
if errorlevel 8 goto nettoyer
:copier_exe
copy /y /b "%AXR_NEUF%\AxeRotor_F4GOP.exe" "%AXR_ICI%\AxeRotor_F4GOP.neuf" >nul
if errorlevel 1 goto nettoyer
if exist "%AXR_ICI%\_internal.vieux\" rd /s /q "%AXR_ICI%\_internal.vieux"
if exist "%AXR_ICI%\AxeRotor_F4GOP.vieux" del /f /q "%AXR_ICI%\AxeRotor_F4GOP.vieux"

rem 2. echange, avec retour en arriere possible
set /a N=0
:echange
if not exist "%AXR_ICI%\_internal.neuf\" goto exe
ren "%AXR_ICI%\_internal" _internal.vieux 2>nul
if not errorlevel 1 goto exe
set /a N+=1
if %N% GEQ 20 goto nettoyer
"%S%\ping.exe" -n 2 127.0.0.1 >nul
goto echange
:exe
ren "%AXR_ICI%\AxeRotor_F4GOP.exe" AxeRotor_F4GOP.vieux 2>nul
if errorlevel 1 goto remettre
if not exist "%AXR_ICI%\_internal.neuf\" goto exe_neuf
ren "%AXR_ICI%\_internal.neuf" _internal 2>nul
if errorlevel 1 goto remettre
:exe_neuf
ren "%AXR_ICI%\AxeRotor_F4GOP.neuf" AxeRotor_F4GOP.exe 2>nul
if errorlevel 1 goto remettre

rem 3. le reste (hamlib, notices)
"%S%\robocopy.exe" "%AXR_NEUF%" "%AXR_ICI%" /E /XD _internal /XF AxeRotor_F4GOP.exe /R:5 /W:1 >nul
if exist "%AXR_ICI%\_internal.vieux\" rd /s /q "%AXR_ICI%\_internal.vieux"
del /f /q "%AXR_ICI%\AxeRotor_F4GOP.vieux" 2>nul
echo ok>"%AXR_TRAVAIL%\resultat.txt"
goto relancer

:remettre
if exist "%AXR_ICI%\_internal.vieux\" if exist "%AXR_ICI%\_internal\" rd /s /q "%AXR_ICI%\_internal"
if exist "%AXR_ICI%\_internal.vieux\" ren "%AXR_ICI%\_internal.vieux" _internal
if exist "%AXR_ICI%\AxeRotor_F4GOP.vieux" if not exist "%AXR_ICI%\AxeRotor_F4GOP.exe" ren "%AXR_ICI%\AxeRotor_F4GOP.vieux" AxeRotor_F4GOP.exe
:nettoyer
if exist "%AXR_ICI%\_internal.neuf\" rd /s /q "%AXR_ICI%\_internal.neuf"
if exist "%AXR_ICI%\AxeRotor_F4GOP.neuf" del /f /q "%AXR_ICI%\AxeRotor_F4GOP.neuf"
echo rate>"%AXR_TRAVAIL%\resultat.txt"
:relancer
if defined AXR_SANS_RELANCE exit /b
set PYINSTALLER_RESET_ENVIRONMENT=1
set _MEIPASS2=
start "" /d "%AXR_ICI%" "%AXR_ICI%\AxeRotor_F4GOP.exe"
exit /b
:rate
echo rate>"%AXR_TRAVAIL%\resultat.txt"
"""


SCRIPT_LINUX = r"""#!/bin/sh
i=0
while kill -0 "$AXR_PID" 2>/dev/null; do
  i=$((i+1)); [ $i -ge 120 ] && { echo rate > "$AXR_TRAVAIL/resultat.txt"; exit; }
  sleep 0.5
done
cd "$AXR_ICI" || exit
rm -rf _internal.neuf _internal.vieux AxeRotor_F4GOP.neuf AxeRotor_F4GOP.vieux
if cp -a "$AXR_NEUF/_internal" _internal.neuf && cp -p "$AXR_NEUF/AxeRotor_F4GOP" AxeRotor_F4GOP.neuf \
   && mv _internal _internal.vieux && mv AxeRotor_F4GOP AxeRotor_F4GOP.vieux \
   && mv _internal.neuf _internal && mv AxeRotor_F4GOP.neuf AxeRotor_F4GOP; then
  for f in "$AXR_NEUF"/*; do
    case "$f" in */AxeRotor_F4GOP|*/_internal) ;; *) cp -a "$f" . ;; esac
  done
  rm -rf _internal.vieux AxeRotor_F4GOP.vieux
  echo ok > "$AXR_TRAVAIL/resultat.txt"
else
  [ -d _internal.vieux ] && { rm -rf _internal; mv _internal.vieux _internal; }
  [ -f AxeRotor_F4GOP.vieux ] && mv -f AxeRotor_F4GOP.vieux AxeRotor_F4GOP
  rm -rf _internal.neuf AxeRotor_F4GOP.neuf
  echo rate > "$AXR_TRAVAIL/resultat.txt"
fi
[ -n "$AXR_SANS_RELANCE" ] && exit
PYINSTALLER_RESET_ENVIRONMENT=1 nohup ./AxeRotor_F4GOP >/dev/null 2>&1 &
"""


def installer(neuf, ici=None, pid=None):
    """Lance le script de remplacement. Le programme doit se fermer juste apres."""
    if not pid:                         # .exe en un seul fichier : c'est le processus pere qui le tient
        pid = os.getppid() if ANCIEN else os.getpid()
    variables = dict(os.environ, AXR_PID=str(pid), AXR_NEUF=neuf,
                     AXR_ICI=ici or dossier_programme(), AXR_TRAVAIL=TRAVAIL)
    options = dict(cwd=TRAVAIL, env=variables, close_fds=True, stdin=subprocess.DEVNULL,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if WINDOWS:
        with open(os.path.join(TRAVAIL, "maj.bat"), "wb") as f:
            f.write(SCRIPT.replace("\n", "\r\n").encode("ascii"))
        return subprocess.Popen(["cmd.exe", "/d", "/c", "maj.bat"], creationflags=subprocess.CREATE_NO_WINDOW, **options)
    with open(os.path.join(TRAVAIL, "maj.sh"), "wb") as f:
        f.write(SCRIPT_LINUX.encode("ascii"))
    return subprocess.Popen(["/bin/sh", "maj.sh"], start_new_session=True, **options)


def bilan():
    """Au demarrage : 'ok', 'rate' ou '' (pas de mise a jour juste avant). Fait le menage."""
    try:
        with open(os.path.join(TRAVAIL, "resultat.txt")) as f:
            texte = f.read().strip()
    except OSError:
        return ""
    shutil.rmtree(TRAVAIL, ignore_errors=True)
    return texte
