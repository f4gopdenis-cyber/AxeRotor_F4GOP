"""Page du telephone : QR code, code d'acces, STOP et ordres de rotation."""
import json
import os
import queue
import sys
import unittest
import urllib.error
import urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))
import AxeRotor_F4GOP as axe  # noqa: E402
import axerotor_telephone as tel  # noqa: E402

CODE = "482913"
WEB = urllib.request.build_opener(urllib.request.ProxyHandler({}))


class Appli:
    """Note les ordres recus."""

    def __init__(self):
        self.ordres = []

    def etat(self):
        return {"age": 0, "rotors": []}

    def ordre(self, ordre, ip):
        self.ordres.append(ordre)
        return {"ok": True}

    def page(self):
        return axe.telephone.fabriquer_page(axe.THEMES["Satellite"], "fr", "NESO", "</script><b>", axe.tr, "#000000")

    def carte(self):
        return b"image"


class Telephone(unittest.TestCase):
    def setUp(self):
        self.appli = Appli()
        self.s = tel.Serveur(self.appli, CODE, port=0, adresse="127.0.0.1")
        self.addCleanup(self.s.fermer)

    def demander(self, chemin, corps=None, code=CODE):
        q = urllib.request.Request("http://127.0.0.1:%d%s" % (self.s.port, chemin),
                                   None if corps is None else json.dumps(corps).encode(), {"X-Code": code})
        try:
            with WEB.open(q, timeout=5) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            with e:
                return e.code, e.read()

    def ordonner(self, **corps):
        numero, texte = self.demander("/ordre", corps)
        return json.loads(texte.decode()) if numero == 200 else numero

    def heure(self):
        return json.loads(self.demander("/etat")[1].decode())["heure"]

    def test_code(self):
        self.assertEqual(self.demander("/")[0], 200)
        for chemin, corps in (("/etat", None), ("/carte", None), ("/ordre", {"ordre": "stop"})):
            for faux in ("", "000000", "é"):
                self.assertEqual(self.demander(chemin, corps, faux.encode().decode("latin-1"))[0], 403)
        self.assertEqual(self.appli.ordres, [])
        self.demander("/etat", None, "1")
        self.assertEqual(self.demander("/etat")[0], 429)        # trop d'essais, meme avec le bon code

    def test_tourner(self):
        self.assertEqual(self.ordonner(ordre="tourner", rotor=1, azimut=312, heure=self.heure()), {"ok": True})
        self.assertEqual(self.ordonner(ordre="pas", rotor=0, sens=-1, heure=self.heure()), {"ok": True})
        self.assertEqual(self.appli.ordres, [{"ordre": "tourner", "rotor": 1, "valeur": 312},
                                             {"ordre": "pas", "rotor": 0, "valeur": -1}])

    def test_descente(self):
        self.assertEqual(self.ordonner(ordre="garder", rotor=0, azimut=123, heure=self.heure()), {"ok": True})
        self.assertEqual(self.ordonner(ordre="descente", rotor=0, heure=self.heure()), {"ok": True})
        self.assertEqual([o["ordre"] for o in self.appli.ordres], ["garder", "descente"])
        self.assertEqual(self.ordonner(ordre="garder", rotor=0, azimut=360, heure=self.heure()), 400)
        self.assertEqual(self.ordonner(ordre="descente", rotor=0, heure=self.heure() - 10), {"ok": False, "raison": "retard"})

    def test_refus(self):
        h = self.heure()
        for faux in ({"azimut": 361}, {"azimut": -1}, {"azimut": "90"}, {"azimut": 90.5}, {"azimut": True}, {"rotor": 2},
                     {"heure": "x"}, {"heure": None}, {"ordre": "pas", "sens": 0}, {"ordre": "pas", "sens": 5}, {"ordre": "autre"}):
            self.assertEqual(self.ordonner(**dict({"ordre": "tourner", "rotor": 0, "azimut": 90, "heure": h}, **faux)), 400, faux)
        self.assertEqual(self.demander("/ordre", [1])[0], 400)
        self.assertEqual(self.demander("/ordre", {"x": "a" * 2000})[0], 400)
        self.assertEqual(self.appli.ordres, [])

    def test_retard(self):
        """Une rotation en retard, ou demandee avant un STOP, ne part jamais."""
        for heure in (self.heure() - 10, self.heure() + 100, float("nan")):
            self.assertEqual(self.ordonner(ordre="tourner", rotor=0, azimut=90, heure=heure), {"ok": False, "raison": "retard"})
        h = self.heure()
        self.assertEqual(self.ordonner(ordre="stop"), {"ok": True})
        self.assertEqual(self.ordonner(ordre="tourner", rotor=0, azimut=90, heure=h), {"ok": False, "raison": "retard"})
        self.assertEqual(self.appli.ordres, [{"ordre": "stop"}])
        self.assertEqual(self.ordonner(ordre="tourner", rotor=0, azimut=90, heure=self.heure()), {"ok": True})

    def test_adresses(self):
        for ip, bon in (("192.168.1.30", True), ("10.0.0.4", True), ("127.0.0.1", True), ("8.8.8.8", False)):
            self.assertEqual(self.s.verify_request(None, (ip, 1)), bon)

    def test_page(self):
        page = self.demander("/")[1].decode("utf-8")
        self.assertEqual(page.count("</script>"), 1)            # un indicatif ne peut pas fermer la balise
        self.assertNotIn(CODE, page)

    def test_textes(self):
        for texte in tel.TEXTES.values():
            self.assertIn(texte, axe.TRADUCTIONS)

    def test_telephones(self):
        self.assertEqual(self.s.telephones(), 0)
        self.heure()
        self.assertEqual(self.s.telephones(), 1)


class Rotors(unittest.TestCase):
    """Les vrais rotors du programme (en simulation), sans fenetre."""

    def test_stop(self):
        class Faux:
            ordres = queue.Queue()

            etat_tel = 0, {"rotors": []}

            def noter_telephone(self, texte):
                pass

        a = Faux()
        r = dict(axe.ROTOR_DEFAUT, nom="Essai")
        a.rotors = [axe.Rotor(a, i) for i in range(2)]
        pour = axe.PourTelephone(a)
        self.assertFalse(pour.ordre({"ordre": "stop"}, "ip")["ok"])      # aucun rotor : ne pas mentir
        self.assertFalse(pour.ordre({"ordre": "pas", "rotor": 0, "valeur": 1}, "ip")["ok"])
        a.rotors[0].reglages, a.rotors[0].moteur = r, axe.RotorSimule(100, r)
        a.rotors[0].moteur.aller(300)
        self.assertTrue(pour.ordre({"ordre": "stop"}, "ip")["ok"])
        self.assertFalse(a.rotors[0].moteur.tourne)              # sans attendre l'ecran
        self.assertEqual(a.ordres.get_nowait(), (0, {"stop": True}))
        a.rotors[0].moteur.stop = lambda: "pas de liaison"
        self.assertEqual(pour.ordre({"ordre": "stop"}, "ip"), {"ok": False, "raison": "Essai, pas de liaison"})


    def test_descente(self):
        """La position gardee est celle du mat : elle suit l'antenne choisie, et seulement a l'arret."""
        class Faux:
            simulation, etat_udp, gardes = True, [None, None], 0

            def enregistrer(self):
                self.gardes += 1
        a = Faux()
        p = axe.Rotor(a, 0)
        p.appliquer(dict(axe.ROTOR_DEFAUT, decalage1=10, decalage2=100))
        p.descendre()                                   # rien d'enregistre : ne bouge pas
        p.moteur = axe.RotorSimule(200, p.reglages)
        p.descendre()
        self.assertFalse(p.moteur.tourne)
        p.rafraichir()
        p.garder_descente(210)                          # pas encore sur que l'antenne est arretee
        self.assertIsNone(p.reglages["descente"])
        p.repos = (p.repos[0], p.repos[1] - 5)
        p.garder_descente(190)                          # ce n'est pas l'azimut confirme
        self.assertIsNone(p.reglages["descente"])
        p.garder_descente(210)
        self.assertEqual((p.reglages["descente"], p.cap_descente(), a.gardes), (200, 210, 1))
        p.changer_antenne()
        self.assertEqual(p.cap_descente(), 300)
        p.moteur.az = 100.0
        p.descendre()
        self.assertEqual(p.moteur.cible % 360, 200)     # le mat revient au meme endroit
        p.rafraichir()
        self.assertFalse(p.arretee())

    def test_reglage(self):
        c = json.loads(json.dumps(axe.CONFIG_DEFAUT))
        for v, bon in ((None, True), (0, True), (359, True), (360, False), ("9", False)):
            c["rotors"][0]["descente"] = v
            if bon:
                axe.verifier_config(c)
            else:
                self.assertRaises(ValueError, axe.verifier_config, c)


class QR(unittest.TestCase):
    def test_correction(self):
        """Exemple connu : "HELLO WORLD", version 1-M."""
        donnees = [32, 91, 11, 120, 209, 114, 220, 77, 67, 64, 236, 17, 236, 17, 236, 17]
        self.assertEqual(tel._correction(donnees, 10), [196, 35, 39, 119, 235, 215, 231, 226, 93, 23])

    def test_tailles(self):
        for longueur, cote in ((10, 21), (17, 21), (18, 25), (32, 25), (42, 29), (78, 33), (106, 37)):
            q = tel.qr_code("a" * longueur)
            self.assertEqual((len(q), {len(l) for l in q}), (cote, {cote}))
            self.assertTrue(all(v in (0, 1) for l in q for v in l))
        with self.assertRaises(ValueError):
            tel.qr_code("a" * 107)


if __name__ == "__main__":
    unittest.main()
