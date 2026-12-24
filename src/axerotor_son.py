# -*- coding: utf-8 -*-
"""
Sons d'AxeRotor F4GOP. Rien n'est affiche, et aucune erreur ne sort d'ici.
  biper("vent")                  joue le son une fois, dans un fil a part
  Sonnerie().sonner("alarme")    le repete jusqu'a taire(), ou DUREE secondes
"""
import io
import math
import os
import struct
import subprocess
import tempfile
import threading
import time
import wave

DUREE = 120             # secondes de sonnerie au plus, si personne ne repond
# Notes (hertz, secondes) et volume de 0 a 1 ; 0 hertz = silence
SONS = {
    "alarme": (((880, 0.16), (0, 0.06), (1100, 0.16), (0, 0.06), (1320, 0.3), (0, 0.05)), 0.7),
    "vent": (((587, 0.25), (0, 0.05), (440, 0.45), (0, 0.05)), 0.3),
}
FABRIQUES = {}


def fabriquer(nom):
    """Le son au format WAV."""
    notes, volume = SONS[nom]
    taux, trames = 22050, bytearray()
    for note, duree in notes:
        n = int(taux * duree)
        for k in range(n):
            bord = min(1, k / 150, (n - k) / 150)       # sans claquement
            trames += struct.pack("<h", int(32000 * volume * bord * math.sin(2 * math.pi * note * k / taux)))
    fichier = io.BytesIO()
    with wave.open(fichier, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(taux)
        w.writeframes(bytes(trames))
    return fichier.getvalue()


def jouer(nom):
    """Joue le son et attend sa fin. Faux si ce PC ne sait pas le jouer."""
    if nom not in FABRIQUES:
        FABRIQUES[nom] = fabriquer(nom)
    son = FABRIQUES[nom]
    if os.name == "nt":
        import winsound
        try:
            winsound.PlaySound(son, winsound.SND_MEMORY | winsound.SND_NODEFAULT)
            return True
        except RuntimeError:            # pas de carte son
            return False
    try:
        with tempfile.TemporaryDirectory() as dossier:
            chemin = os.path.join(dossier, "son.wav")
            with open(chemin, "wb") as f:
                f.write(son)
            for commande in (["paplay"], ["pw-play"], ["aplay", "-q"]):
                try:
                    if subprocess.run(commande + [chemin], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                      timeout=10).returncode == 0:
                        return True
                except (OSError, subprocess.TimeoutExpired):
                    pass
    except OSError:
        pass
    return False


def biper(nom="alarme"):
    threading.Thread(target=jouer, args=(nom,), daemon=True).start()


class Sonnerie:
    def __init__(self):
        self.fin, self.bip = None, False        # bip : au programme de faire le bip du systeme

    def sonner(self, nom="alarme", repeter=True):
        self.taire()
        fin = self.fin = threading.Event()

        def fil():
            debut = time.monotonic()
            while not fin.is_set():
                if not jouer(nom):
                    self.bip = True
                if not repeter or time.monotonic() - debut > DUREE:
                    return
                fin.wait(2)
        threading.Thread(target=fil, daemon=True).start()

    def taire(self):
        if self.fin:
            self.fin.set()
