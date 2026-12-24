# -*- coding: utf-8 -*-
"""
Fiabilite d'AxeRotor F4GOP : reglages ecrits sans risque, journal garde plusieurs jours,
surveillance de la liaison. Aucun affichage ici.
"""
import math
import os
import re
import time

JOURS = 7                       # jours de journal gardes
TAILLE_MAXI = 5_000_000         # octets par fichier du journal
PERTE = 10                      # secondes sans liaison avant l'alarme, antenne arretee


# ---------------------------------------------------------------- Reglages
def fichier_secours(chemin):
    """axerotor_f4gop.json -> axerotor_f4gop.secours.json"""
    return "%s.secours%s" % os.path.splitext(chemin)


def ecrire_sur(chemin, texte, prive=False):
    """Ecrit a cote, puis remplace d'un coup : une coupure de courant laisse l'ancien
    fichier ou le nouveau, jamais un fichier vide ou coupe."""
    neuf = chemin + ".neuf"
    try:
        with open(neuf, "w", encoding="utf-8") as f:
            if prive and os.name != "nt":
                os.chmod(neuf, 0o600)
            f.write(texte)
            f.flush()
            os.fsync(f.fileno())
        for essai in range(5):
            try:
                os.replace(neuf, chemin)
                return
            except PermissionError:     # Windows : un antivirus tient le fichier un instant
                if essai == 4:
                    raise
                time.sleep(0.03)
    except OSError:                     # disque plein, dossier protege : ne rien laisser trainer
        try:
            os.remove(neuf)
        except OSError:
            pass
        raise


def enregistrer(chemin, texte, prive=False):
    """La copie de secours d'abord, les reglages ensuite : il y en a toujours un de bon."""
    try:
        ecrire_sur(fichier_secours(chemin), texte, prive)
    except OSError:
        pass                            # les reglages eux-memes comptent plus que la copie
    try:
        ecrire_sur(chemin, texte, prive)
    except PermissionError:             # remplacement refuse : ecriture directe, comme avant
        with open(chemin, "w", encoding="utf-8") as f:
            f.write(texte)


def mettre_de_cote(chemin):
    """Garde le fichier abime sous un autre nom, pour pouvoir le regarder."""
    try:
        os.replace(chemin, "%s.abime%s" % os.path.splitext(chemin))
    except OSError:
        pass


# ---------------------------------------------------------------- Journal
class JournalFichier:
    """Un fichier par jour dans un dossier ; les plus vieux sont effaces.
    Un disque plein ou protege ne doit jamais gener le pilotage : les erreurs sont ignorees."""

    def __init__(self, dossier):
        self.dossier, self.jour = dossier, None

    def ecrire(self, lignes):
        if not lignes:
            return
        jour = time.strftime("%Y-%m-%d")
        chemin = os.path.join(self.dossier, "journal_%s.txt" % jour)
        try:
            if jour != self.jour:
                os.makedirs(self.dossier, exist_ok=True)
                self.jour = jour
                self.nettoyer()
            if os.path.exists(chemin) and os.path.getsize(chemin) > TAILLE_MAXI:
                os.replace(chemin, chemin[:-4] + "_debut.txt")
            with open(chemin, "a", encoding="utf-8") as f:
                f.write("".join(l + "\n" for l in lignes))
        except OSError:
            pass

    def nettoyer(self):
        limite = time.strftime("%Y-%m-%d", time.localtime(time.time() - (JOURS - 1) * 86400))
        for nom in os.listdir(self.dossier):
            m = re.fullmatch(r"journal_(\d{4}-\d\d-\d\d)(_debut)?\.txt", nom)
            if m and m.group(1) < limite:
                try:
                    os.remove(os.path.join(self.dossier, nom))
                except OSError:
                    pass


# ---------------------------------------------------------------- Surveillance
class Veilleur:
    """Regarde la liaison d'un rotor et dit quand il faut alerter, une fois par incident."""

    def __init__(self):
        self.suivre(None)

    def suivre(self, moteur):
        self.moteur, self.alarme, self.t_alarme = moteur, "", -math.inf
        self.vu, self.t_perte = False, None     # vu : la liaison a deja ete bonne
        self.coupee = False                     # vrai pendant une panne de plus de PERTE secondes

    @staticmethod
    def liaison(moteur):
        """Vrai si le boitier repond. Certains ne donnent pas toujours leur position."""
        return moteur.connecte and (moteur.az is not None or moteur.prosistel or moteur.aveugle)

    def observer(self, moteur, t):
        """-> "" (rien de neuf), le texte d'une alarme du moteur, "perdue" ou "revenue"."""
        if moteur is not self.moteur:           # reglages changes : on repart de zero
            self.suivre(moteur)
        if not hasattr(moteur, "alarme"):       # aucun rotor, ou simulation
            return ""
        alarme, avant = moteur.alarme, self.alarme
        self.alarme = alarme
        if alarme and alarme != avant:
            self.t_alarme = t
            return alarme
        if self.liaison(moteur):
            revenue, self.coupee = self.coupee, False
            self.vu, self.t_perte = True, None
            return "revenue" if revenue else ""
        if self.t_perte is None:
            self.t_perte = t
        if self.vu and t - self.t_perte > PERTE:
            self.vu, self.coupee = False, True
            if self.t_alarme < self.t_perte - 2:        # sinon, deja annoncee en rotation
                return "perdue"
        return ""
