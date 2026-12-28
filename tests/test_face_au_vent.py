"""Antenne face au vent au repos : quand elle part, et surtout quand elle ne doit pas partir."""
import os
import queue
import sys
import time
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))
import AxeRotor_F4GOP as axe  # noqa: E402

T0 = 1_000_000.0


class Moteur:
    """Un boitier qui arrive tout de suite, sauf si bloque."""
    alarme, el, cible_el, prosistel, aveugle = "", None, None, False, False

    def __init__(self, az):
        self.az, self.cible, self.ordres = az, None, []

    @property
    def tourne(self):
        return self.cible is not None

    def etat(self):
        return self.az, "", axe.VERT

    def aller(self, position, elevation=None):
        self.ordres.append(position)
        self.cible = position

    def stop(self):
        self.cible = None
        return ""


class Appli:
    maj, simulation, centre = None, True, (48.85, 2.29)

    def __init__(self):
        self.config_ = dict(axe.CONFIG_DEFAUT, face_vent=True)
        self.journal, self.barre, self.visibles, self.etat_udp = queue.Queue(), None, [0], {}
        p = axe.Rotor(self, 0)
        p.appliquer(dict(axe.ROTOR_DEFAUT, nom="Essai"))
        p.moteur, self.rotors = Moteur(100), [p]
        self.vent = types.SimpleNamespace(prevision=None)
        self.face = axe.FaceAuVent(self)
        self.enregistrer = mock.Mock()

    def montrer_barre(self, texte, boutons=(), duree=0):
        self.barre = mock.MagicMock()
        self.barre.boutons, self.barre.message = boutons, texte

    def fermer_barre(self):
        self.barre = None


class Face(unittest.TestCase):
    def setUp(self):
        self.t = 1000.0
        mock.patch.object(axe.time, "monotonic", lambda: self.t).start()
        mock.patch.object(axe.time, "time", lambda: T0 + self.t).start()
        self.addCleanup(mock.patch.stopall)
        self.addCleanup(axe.choisir_langue, axe.LANGUE)
        axe.choisir_langue("fr")
        self.a = Appli()
        self.p, self.m = self.a.rotors[0], self.a.rotors[0].moteur
        self.vent(230)

    def vent(self, direction, rafales=35):
        self.a.vent.prevision = types.SimpleNamespace(direction=direction, actuelle=rafales, recue=T0 + self.t)

    def passer(self, minutes, frais=True):
        """Le temps passe ; le moteur arrive a chaque tour."""
        for _ in range(round(minutes * 12)):
            self.t += 5
            if frais:
                self.a.vent.prevision.recue = T0 + self.t
            if self.m.cible is not None:
                self.m.az, self.m.cible = self.m.cible, None
            self.p.rafraichir()
            self.a.face.veiller()

    def test_eteinte_au_depart(self):
        self.assertFalse(axe.CONFIG_DEFAUT["face_vent"])
        self.a.config_["face_vent"] = False
        self.passer(300)
        self.assertEqual(self.m.ordres, [])

    def test_part_apres_l_attente(self):
        self.passer(59)
        self.assertEqual(self.m.ordres, [])
        self.assertIsNone(self.a.barre)
        self.passer(1.5)
        self.assertEqual(self.m.ordres, [])             # le preavis est a l'ecran
        self.assertIn("Face au vent dans", self.a.barre.message)
        self.passer(3)
        self.assertEqual(self.m.ordres, [230])
        self.assertIsNone(self.a.barre)
        self.assertIn("face au vent", self.a.face.texte(self.p))
        self.passer(300)
        self.assertEqual(self.m.ordres, [230])          # le vent n'a pas tourne

    def test_suit_le_vent_sans_s_agiter(self):
        self.passer(63)
        self.vent(255)
        self.passer(120)
        self.assertEqual(self.m.ordres, [230])
        self.vent(270)
        self.passer(120)
        self.assertEqual(self.m.ordres, [230, 270])

    def test_pas_maintenant_et_desactiver(self):
        self.passer(60.5)
        self.a.barre.boutons[0][1]()
        self.passer(59)
        self.assertEqual(self.m.ordres, [])
        self.passer(1.5)
        self.a.barre.boutons[1][1]()
        self.assertFalse(self.a.config_["face_vent"])
        self.passer(200)
        self.assertEqual(self.m.ordres, [])

    def test_un_ordre_remet_l_attente_a_zero(self):
        self.passer(50)
        self.p.aller(10)
        self.passer(55)
        self.assertEqual(self.m.ordres, [10])
        self.passer(10)
        self.assertEqual(self.m.ordres, [10, 230])

    def test_boutons_du_boitier(self):
        self.passer(50)
        self.m.az = 140                                 # tourne sans passer par AxeRotor
        self.passer(55)
        self.assertEqual(self.m.ordres, [])

    def test_jamais_apres_un_stop(self):
        self.p.stop()
        self.passer(600)
        self.assertEqual(self.m.ordres, [])
        self.assertIn("pause", self.a.face.texte(self.p))
        self.p.aller(10)                                # un nouvel ordre leve la pause
        self.passer(64)
        self.assertEqual(self.m.ordres, [10, 230])

    def test_stop_pendant_le_mouvement(self):
        self.passer(60)
        while not self.m.ordres:
            self.t += 1
            self.a.vent.prevision.recue = T0 + self.t
            self.p.rafraichir()
            self.a.face.veiller()
        self.p.stop()
        self.passer(600)
        self.assertEqual(self.m.ordres, [230])

    def test_jamais_mat_descendu(self):
        self.p.reglages["descente"] = 45
        self.p.descendre()
        self.passer(600)
        self.assertEqual(self.m.ordres, [45])
        self.p.utiliser()                               # AxeRotor relance : la position suffit
        self.passer(600)
        self.assertEqual(self.m.ordres, [45])

    def test_jamais_pendant_un_suivi(self):
        self.p.suivi = mock.MagicMock()
        self.p.suivi.avancer.return_value = True
        self.p.suivi.texte.return_value = ""
        self.passer(300)
        self.assertEqual(self.m.ordres, [])

    def test_jamais_apres_une_alarme(self):
        self.m.alarme = "NE BOUGE PLUS"
        self.passer(10)
        self.m.alarme = ""
        self.passer(300)
        self.assertEqual(self.m.ordres, [])

    def test_vent_faible_ou_prevision_ancienne(self):
        self.vent(230, 15)
        self.passer(300)
        self.assertEqual(self.m.ordres, [])
        self.vent(230)
        self.t += 3700                                  # et le PC sort de veille
        self.passer(300, frais=False)
        self.assertEqual(self.m.ordres, [])

    def test_sortie_de_veille(self):
        self.passer(50)
        self.t += 8 * 3600
        self.passer(55)
        self.assertEqual(self.m.ordres, [])

    def test_hors_limites(self):
        self.p.reglages.update(lim_min=0, lim_max=180, butee="Nord", course=360)
        self.passer(63)
        self.assertEqual(self.m.ordres, [50])           # dos au vent
        self.p.utiliser()
        self.p.reglages.update(lim_max=30)
        self.passer(300)
        self.assertEqual(self.m.ordres, [50])

    def test_deja_face(self):
        self.vent(95)
        self.passer(300)
        self.assertEqual(self.m.ordres, [])
        self.assertIn("face au vent", self.a.face.texte(self.p))


if __name__ == "__main__":
    unittest.main()
