"""Alerte de vent fort : ce qui est envoye, et quand prevenir."""
import io
import json
import os
import queue
import sys
import time
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))
import AxeRotor_F4GOP as axe  # noqa: E402
import axerotor_vent as vent  # noqa: E402

T = 1798113600      # debut d'une heure


def prevision(actuelle, *rafales):
    """rafales : une par heure, la premiere pour l'heure qui commence a T."""
    return vent.Prevision({"current": {"time": T, "wind_gusts_10m": actuelle},
                           "hourly": {"time": [T + 3600 * (i + 1) for i in range(len(rafales))],
                                      "wind_gusts_10m": list(rafales)}}, T)


class Vent(unittest.TestCase):
    def test_position_arrondie(self):
        a = vent.adresse(48.8541, 2.2916)
        self.assertIn("latitude=48.9&longitude=2.3&", a)
        self.assertNotIn("48.85", a)

    def test_calme(self):
        self.assertIsNone(prevision(20, 30, 40, 59).alerte(60, 3, T))

    def test_prevu(self):
        self.assertEqual(prevision(20, 30, 62, 75, 90).alerte(60, 3, T), (75, T + 7200))
        self.assertIsNone(prevision(20, 30, 40, 50, 90).alerte(60, 3, T))      # trop loin

    def test_maintenant(self):
        self.assertEqual(prevision(70, 30).alerte(60, 0, T), (70, None))
        self.assertIsNone(prevision(20, 90, 90).alerte(60, 0, T - 3600))
        self.assertEqual(prevision(65, 80, 30).alerte(60, 3, T + 60), (80, None))

    def test_perimee(self):
        self.assertIsNone(prevision(90, 90, 90, 90, 90, 90).alerte(60, 3, T + vent.PERIMEE + 1))

    def test_illisible(self):
        for r in ({}, {"current": {"wind_gusts_10m": None}, "hourly": {}}, [],
                  {"current": {"wind_gusts_10m": "nan"}, "hourly": {"time": [], "wind_gusts_10m": []}}):
            self.assertRaises(ValueError, vent.Prevision, r)


class Meteo(unittest.TestCase):
    def test_pluie_et_orage(self):
        heures = [T + 3600 * k for k in range(8)]
        p = vent.Prevision({"current": {"wind_gusts_10m": 30, "temperature_2m": -3.4, "wind_speed_10m": 12, "wind_direction_10m": 350},
                            "hourly": {"time": heures, "wind_gusts_10m": [30] * 8, "precipitation": [9, 0.5, 1, 0.2, 7, 7, 7, 7],
                                       "weather_code": [3, 3, 61, 61, 96, 95, 3, 3]}}, T)
        self.assertAlmostEqual(p.pluie_prevue(3, T + 60), 1.7)
        self.assertEqual(p.orage(6, T + 60), T + 4 * 3600)
        self.assertEqual(p.orage(2, T + 60), 0)
        self.assertEqual(p.temperature, -3.4)

    def test_donnees_absentes(self):
        """Il manque tout sauf les rafales : l'alerte marche encore, la meteo ne dit rien de faux."""
        p = prevision(70, 30)
        self.assertEqual((p.temperature, p.pluie_prevue(3, T), p.orage(6, T)), (None, None, None))
        self.assertIsNotNone(p.alerte(60, 0, T))

    def test_directions(self):
        self.addCleanup(axe.choisir_langue, axe.LANGUE)
        axe.choisir_langue("fr")
        self.assertEqual([axe.direction_vent(d) for d in (0, 45, 90, 135, 180, 225, 270, 315, 359)],
                         ["N", "NE", "E", "SE", "S", "SO", "O", "NO", "N"])


class Villes(unittest.TestCase):
    def chercher(self, reponse):
        with mock.patch.object(vent, "ouvrir", return_value=io.BytesIO(json.dumps(reponse).encode())) as ouvrir:
            return vent.chercher_ville("São Paulo", "fr"), ouvrir.call_args.args[0]

    def test_trouvees(self):
        villes, adresse = self.chercher({"results": [
            {"name": "São Paulo", "latitude": -23.5475, "longitude": -46.63611, "country": "Brésil", "admin1": "São Paulo"},
            {"name": "sans position"}]})
        self.assertEqual(villes, [("São Paulo", "São Paulo, Brésil", -23.5475, -46.6361)])
        self.assertIn("name=S%C3%A3o+Paulo&language=fr", adresse)

    def test_aucune(self):
        self.assertEqual(self.chercher({"generationtime_ms": 0.5})[0], [])


class Reglages(unittest.TestCase):
    def test_reglages_abimes(self):
        axe.verifier_config(dict(axe.CONFIG_DEFAUT, meteo_lieu=["Oslo", 59.9, 10.7], meteo_coins={"large": [0, 1]}))
        for mauvais in ({"meteo": 1}, {"meteo_lieu": ["Oslo", 99, 10]}, {"meteo_lieu": ["Oslo"]}, {"meteo_place": "?"},
                        {"meteo_couleur": "rouge"}, {"meteo_voir": ["?"]}, {"meteo_fond": 101}, {"meteo_coins": {"large": [0, 2]}}):
            with self.assertRaises(ValueError, msg=mauvais):
                axe.verifier_config(dict(axe.CONFIG_DEFAUT, **mauvais))


class FauxRotor:
    numero, cap_vise = 0, None

    def __init__(self, az):
        self.az, self.reglages, self.ordres = az, dict(axe.ROTOR_DEFAUT), 0
        self.moteur = types.SimpleNamespace(cible=None)

    au_parking = axe.Rotor.au_parking

    def parquer(self):
        self.ordres += 1
        self.moteur.cible = 0


class Appli:
    """Juste ce dont l'alerte a besoin, sans fenetre."""
    centre, maj = (48.8541, 2.2916), None

    def __init__(self, az=120):
        self.rotors, self.visibles, self.barre, self.journal = [FauxRotor(az)], [0], None, queue.Queue()
        self.config_ = dict(axe.CONFIG_DEFAUT, vent_alerte=True)
        self.toile, self.e = mock.MagicMock(), 1
        self.vent, self.meteo = axe.AlerteVent(self), axe.Meteo(self)

    def en_arriere_plan(self, travail):
        travail()()

    def antenne_tourne(self):
        return self.rotors[0].moteur.cible is not None

    def ligne_meteo(self, morceaux, souci):
        self.resume = morceaux, souci

    def plan_sans_ligne(self):
        return axe.MINI_LARGE

    def taille_sans_ligne(self):
        return 240, 260

    def winfo_width(self):
        return 1180

    def montrer_barre(self, texte, boutons=(), duree=0):
        self.barre = mock.MagicMock(vent=None)
        self.barre.message, self.barre.boutons = texte, boutons

    def fermer_barre(self):
        self.barre = None

    def tour(self):
        self.vent.t_tour = self.meteo.t_tour = 0
        self.vent.veiller()
        self.meteo.veiller()


def meteo(rafale):
    h = int(time.time() // 3600) * 3600
    return vent.Prevision({"current": {"wind_gusts_10m": 20},
                           "hourly": {"time": [h + 3600 * k for k in range(1, 6)], "wind_gusts_10m": [20, rafale, 20, 20, 20]}})


class Alerte(unittest.TestCase):
    def setUp(self):
        self.telecharger = mock.patch.object(vent, "telecharger", return_value=meteo(75)).start()
        self.biper = mock.patch.object(axe.son, "biper").start()
        mock.patch.dict(os.environ).start()
        os.environ.pop("AXEROTOR_SANS_MAJ", None)
        self.addCleanup(mock.patch.stopall)
        self.addCleanup(axe.choisir_langue, axe.LANGUE)     # un autre essai a pu la changer
        axe.choisir_langue("fr")
        self.a = Appli()

    def test_eteinte(self):
        self.a.config_["vent_alerte"] = False
        self.a.tour()
        self.telecharger.assert_not_called()        # aucune position envoyee
        self.assertIsNone(self.a.barre)
        self.assertFalse(axe.CONFIG_DEFAUT["vent_alerte"])

    def test_meteo_seule(self):
        self.a.config_.update(vent_alerte=False, meteo=True)
        self.a.tour()
        self.telecharger.assert_called_once()
        self.assertIsNone(self.a.barre)             # la meteo affichee n'alerte pas
        self.assertEqual(self.a.vent.texte(), ("", False))
        self.assertIn((5, self.a.config_["locator"]), self.a.resume[0])
        self.assertFalse(axe.CONFIG_DEFAUT["meteo"])

    def test_resume_petites_fenetres(self):
        self.a.tour()
        self.a.tour()
        self.assertEqual(self.a.resume, ([], False))        # meteo eteinte : pas de ligne
        self.a.config_["meteo"] = True
        self.a.tour()
        self.telecharger.assert_called_once()       # meme lieu : une seule demande pour les deux
        p = self.a.vent.prevision
        p.temperature, p.vent, p.direction = 6.2, 15, 230
        p.codes = [(int(time.time()) + 600, 95)]
        self.a.tour()
        morceaux, souci = self.a.resume
        self.assertTrue(souci)
        self.assertIn("Orage", min(morceaux)[1])            # l'orage est le dernier enleve
        self.assertIn((1, "6 °C"), morceaux)

    def test_meteo_d_une_autre_ville(self):
        """L'alerte de vent reste celle de la station."""
        self.a.config_.update(meteo=True, meteo_lieu=["Oslo", 59.9127, 10.7461])
        self.a.tour()
        self.assertEqual([c.args for c in self.telecharger.call_args_list], [(48.9, 2.3), (59.9, 10.7)])
        self.assertIn((5, "Oslo"), self.a.resume[0])
        self.a.config_["meteo"] = False
        self.a.tour()
        self.assertIsNone(self.a.meteo.lieu)

    def test_choix_de_ce_qui_s_affiche(self):
        self.a.config_.update(meteo=True, meteo_voir=["temperature"])
        self.a.tour()
        p = self.a.vent.prevision
        p.temperature, p.humidite, p.pression = 6.2, 80, 1013
        self.a.tour()
        self.assertEqual([t for _, t in self.a.resume[0]], [self.a.config_["locator"], "6 °C"])

    def test_previent_sans_bouger(self):
        for _ in range(5):
            self.a.tour()
        self.telecharger.assert_called_once_with(48.9, 2.3)
        self.assertIn("75", self.a.barre.message)
        self.biper.assert_called_once()
        self.assertEqual(self.a.rotors[0].ordres, 0)

    def test_rafales_au_locator(self):
        self.a.config_["locator"] = "JN18DU"
        self.a.tour()
        self.assertRegex(self.a.vent.texte()[0], r"^JN18DU : rafales 20 km/h  ·  75 à ")
        self.a.config_["vent_seuil"] = 90
        self.a.tour()
        self.assertEqual(self.a.vent.texte(), ("JN18DU : rafales 20 km/h", False))
        self.assertEqual(self.a.resume, ([(1, "JN18DU : rafales 20 km/h")], False))     # toute petite fenetre, sans la meteo

    def test_sans_bip(self):
        self.a.config_["vent_bip"] = False
        self.a.tour()
        self.assertIsNotNone(self.a.barre)
        self.biper.assert_not_called()

    def test_alarme_antenne_d_abord(self):
        self.a.fen_alarme = object()
        self.a.tour()
        self.assertIsNotNone(self.a.barre)
        self.biper.assert_not_called()
        self.a.fen_alarme = None
        self.a.tour()
        self.biper.assert_called_once()

    def test_deja_au_parking(self):
        self.a.rotors[0].az = 356
        self.a.tour()
        self.assertIsNone(self.a.barre)

    def test_parking(self):
        self.a.tour()
        self.a.barre.boutons[0][1]()
        p = self.a.rotors[0]
        self.assertEqual(p.ordres, 1)
        self.a.tour()
        self.assertIsNone(self.a.barre)             # en route
        p.moteur.cible, p.az = None, 60
        self.a.tour()
        self.assertIsNotNone(self.a.barre)          # arretee en chemin
        p.az = 1
        self.a.tour()
        self.assertIsNone(self.a.barre)             # arrivee

    def test_plus_tard(self):
        self.a.tour()
        self.a.barre.boutons[1][1]()
        self.a.tour()
        self.assertIsNone(self.a.barre)
        self.a.vent.silence = time.monotonic() - 1
        self.a.tour()
        self.assertIsNotNone(self.a.barre)
        self.assertEqual(self.biper.call_count, 2)

    def test_sans_internet(self):
        self.telecharger.side_effect = OSError()
        self.a.tour()
        self.a.tour()
        self.assertEqual(self.telecharger.call_count, 1)
        self.assertEqual(self.a.vent.texte(), ("Vent : météo injoignable", True))


if __name__ == "__main__":
    unittest.main()
