# -*- coding: utf-8 -*-
"""
Page web d'AxeRotor F4GOP pour le telephone : azimut en direct, STOP et Tourner.
Le telephone doit etre sur le meme reseau que le PC (Wi-Fi de la box ; le PC peut etre en Ethernet).

Surete :
  - rien n'est lu ni commande sans le code a 6 chiffres, contenu dans le QR code ;
  - seules les adresses du reseau local sont acceptees ;
  - un STOP est toujours accepte et part tout de suite, sans attendre l'ecran du programme ;
  - un ordre de rotation arrive en retard (Wi-Fi faible), ou donne avant un STOP, est refuse.
"""
import hmac
import ipaddress
import json
import socket
import socketserver
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

PORT = 8350             # puis les suivants s'il est pris
ESSAIS = 10             # codes faux acceptes par adresse et par minute
RETARD = 3.0            # age maximal d'un ordre de rotation, en secondes (perf_counter : sous Windows,
                        # monotonic n'avance que par pas de 16 ms, trop gros pour classer STOP et rotation)
CONNEXIONS = 40


# ----------------------------------------------------------------- QR code
# Versions 1 a 5, correction L : un seul bloc. (octets de donnees, octets de correction)
_TAILLES = ((19, 7), (34, 10), (55, 15), (80, 20), (108, 26))


def _correction(donnees, n):
    """Octets de correction Reed-Solomon (corps de Galois 0x11D)."""
    exp, log, x = [0] * 512, [0] * 256, 1
    for i in range(255):
        exp[i], log[x] = x, i
        x = x * 2 ^ (0x11D if x & 0x80 else 0)
    for i in range(255, 512):
        exp[i] = exp[i - 255]
    generateur = [1]
    for i in range(n):
        suite = generateur + [0]
        for j, v in enumerate(generateur):
            if v:
                suite[j + 1] ^= exp[log[v] + i]
        generateur = suite
    reste = list(donnees) + [0] * n
    for i in range(len(donnees)):
        v = reste[i]
        if v:
            for j, g in enumerate(generateur):
                if g:
                    reste[i + j] ^= exp[log[g] + log[v]]
    return reste[-n:]


_MASQUES = (lambda l, c: (l + c) % 2 == 0, lambda l, c: l % 2 == 0, lambda l, c: c % 3 == 0,
            lambda l, c: (l + c) % 3 == 0, lambda l, c: (l // 2 + c // 3) % 2 == 0,
            lambda l, c: l * c % 2 + l * c % 3 == 0, lambda l, c: (l * c % 2 + l * c % 3) % 2 == 0,
            lambda l, c: ((l + c) % 2 + l * c % 3) % 2 == 0)


def _defauts(m):
    """Note d'un dessin : plus elle est basse, plus il est facile a lire."""
    n, note = len(m), 0
    motif = [1, 0, 1, 1, 1, 0, 1]
    for lignes in (m, [list(c) for c in zip(*m)]):
        for ligne in lignes:
            suite = 1
            for a, b in zip(ligne, ligne[1:] + [None]):
                if a == b:
                    suite += 1
                else:
                    note += suite - 2 if suite >= 5 else 0
                    suite = 1
            for i in range(n - 10):
                if ligne[i:i + 11] in (motif + [0] * 4, [0] * 4 + motif):
                    note += 40
    note += 3 * sum(m[l][c] == m[l + 1][c] == m[l][c + 1] == m[l + 1][c + 1]
                    for l in range(n - 1) for c in range(n - 1))
    return note + 10 * int(abs(sum(map(sum, m)) * 20 / n ** 2 - 10))


def qr_code(texte):
    """Le QR code d'un texte court : liste de lignes de 0 et de 1 (1 = noir), sans la marge."""
    octets = texte.encode("utf-8")
    version = next((v for v, (d, _) in enumerate(_TAILLES, 1) if len(octets) + 2 <= d), None)
    if version is None:
        raise ValueError("texte trop long")
    place, secours = _TAILLES[version - 1]
    bits = "0100" + format(len(octets), "08b") + "".join(format(o, "08b") for o in octets) + "0000"
    donnees = [int(bits[i:i + 8], 2) for i in range(0, len(bits), 8)]
    donnees += [(0xEC, 0x11)[i % 2] for i in range(place - len(donnees))]
    bits = "".join(format(o, "08b") for o in donnees + _correction(donnees, secours)) + "0" * 7

    n = 17 + 4 * version
    m = [[None] * n for _ in range(n)]
    for l0, c0 in ((0, 0), (0, n - 7), (n - 7, 0)):         # les trois grands carres
        for l in range(-1, 8):
            for c in range(-1, 8):
                if 0 <= l0 + l < n and 0 <= c0 + c < n:
                    bord = max(abs(l - 3), abs(c - 3))
                    m[l0 + l][c0 + c] = int(bord in (0, 1, 3))
    if version > 1:
        for l in range(-2, 3):
            for c in range(-2, 3):
                m[n - 7 + l][n - 7 + c] = int(max(abs(l), abs(c)) != 1)
    for i in range(8, n - 8):
        m[6][i] = m[i][6] = int(i % 2 == 0)
    # Les 15 cases du format, ecrites deux fois
    coin = [(8, c) for c in (0, 1, 2, 3, 4, 5, 7, 8)] + [(l, 8) for l in (7, 5, 4, 3, 2, 1, 0)]
    double = [(n - 1 - i, 8) for i in range(7)] + [(8, n - 8 + i) for i in range(8)]
    for l, c in coin + double:
        m[l][c] = 0
    m[n - 8][8] = 1
    libres, col, monte = [], n - 1, True
    while col > 0:
        if col == 6:
            col -= 1
        for l in (range(n - 1, -1, -1) if monte else range(n)):
            libres += [(l, c) for c in (col, col - 1) if m[l][c] is None]
        col, monte = col - 2, not monte

    essais = []
    for k, masque in enumerate(_MASQUES):
        q = [list(ligne) for ligne in m]
        for (l, c), b in zip(libres, bits):
            q[l][c] = int(b) ^ masque(l, c)
        f = 0b01000 | k                                     # 01 = correction L
        r = f << 10
        for i in range(4, -1, -1):
            if r >> (i + 10) & 1:
                r ^= 0x537 << i
        f = (f << 10 | r) ^ 0x5412
        for i in range(15):
            for l, c in (coin[i], double[i]):
                q[l][c] = f >> (14 - i) & 1
        essais.append((_defauts(q), k, q))
    return min(essais)[2]


# ------------------------------------------------------------------ reseau
def adresses():
    """Adresses de ce PC sur le reseau local, la plus probable d'abord."""
    trouvees = []
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 9))         # n'envoie rien : demande seulement le chemin au systeme
            trouvees.append(s.getsockname()[0])
    except OSError:
        pass
    try:
        trouvees += socket.gethostbyname_ex(socket.gethostname())[2]
    except OSError:
        pass
    bonnes = []
    for a in trouvees:
        if a not in bonnes and not a.startswith(("127.", "169.254.", "0.")):
            bonnes.append(a)
    return bonnes


class Serveur(socketserver.ThreadingMixIn, HTTPServer):
    """appli fournit : etat() -> dict, ordre(dict, ip) -> dict, page() -> str, carte() -> octets."""
    daemon_threads = True
    # Sous Windows, cette option laisserait deux programmes prendre le meme port.
    allow_reuse_address = not hasattr(socket, "SO_EXCLUSIVEADDRUSE")

    def __init__(self, appli, code, port=PORT, essais=10, adresse="0.0.0.0"):
        self.appli, self.code = appli, code
        self.verrou, self.faux, self.vus = threading.Lock(), {}, {}
        self.t_stop, self.places = 0.0, threading.BoundedSemaphore(CONNEXIONS)
        for n in range(essais):
            try:
                super().__init__((adresse, port + n if port else 0), Page)
                break
            except OSError:
                if n == essais - 1:
                    raise
        self.port = self.server_address[1]
        threading.Thread(target=self.serve_forever, kwargs={"poll_interval": 0.1}, daemon=True).start()

    def server_bind(self):
        # Sans la recherche du nom de la machine, qui peut durer plusieurs secondes.
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]

    def verify_request(self, request, client_address):
        return ipaddress.ip_address(client_address[0]).is_private

    def process_request(self, request, client_address):
        if not self.places.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except Exception:
            self.places.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.places.release()

    def handle_error(self, request, client_address):
        pass                    # telephone parti au milieu d'une reponse

    def code_juste(self, ip, code):
        """Vrai, faux, ou None si cette adresse a fait trop d'essais."""
        t = time.monotonic()
        with self.verrou:
            recents = [v for v in self.faux.get(ip, ()) if t - v < 60]
            if len(recents) >= ESSAIS:
                return None
            if hmac.compare_digest(code.encode("utf-8", "replace"), self.code.encode()):
                self.vus[ip] = t
                return True
            if len(self.faux) > 1000:
                self.faux.clear()
            self.faux[ip] = recents + [t]
            return False

    def telephones(self):
        """Nombre de telephones qui regardent la page en ce moment."""
        t = time.monotonic()
        with self.verrou:
            self.vus = {ip: v for ip, v in self.vus.items() if t - v < 5}
            return len(self.vus)

    def ordonner(self, ordre, ip):
        if ordre.get("ordre") == "stop":
            with self.verrou:       # garde pendant l'ordre : une rotation ne peut pas se glisser apres
                self.t_stop = time.perf_counter()
                return self.appli.ordre({"ordre": "stop"}, ip)
        try:
            heure, rotor = float(ordre["heure"]), ordre["rotor"]
            if ordre["ordre"] == "tourner":
                valeur, bon = ordre["azimut"], (0, 360)
            elif ordre["ordre"] == "pas":
                valeur, bon = ordre["sens"], (-1, 1)
            elif ordre["ordre"] == "garder":        # position actuelle, pour descendre le mat
                valeur, bon = ordre["azimut"], (0, 359)
            elif ordre["ordre"] == "descente":      # y aller
                valeur, bon = 0, (0, 0)
            else:
                return None
        except (KeyError, TypeError, ValueError):
            return None
        if type(rotor) is not int or rotor not in (0, 1) or type(valeur) is not int \
                or not bon[0] <= valeur <= bon[1] or ordre["ordre"] == "pas" and not valeur:
            return None
        with self.verrou:
            if not 0 <= time.perf_counter() - heure <= RETARD or heure <= self.t_stop:
                return {"ok": False, "raison": "retard"}
            return self.appli.ordre({"ordre": ordre["ordre"], "rotor": rotor, "valeur": valeur}, ip)

    def fermer(self):
        self.shutdown()
        self.server_close()


class Page(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    timeout = 10

    def log_message(self, *a):
        pass

    def version_string(self):
        return "AxeRotor"

    def repondre(self, numero, corps=b"", genre="application/json"):
        if isinstance(corps, dict):
            corps = json.dumps(corps).encode()
        self.send_response(numero)
        for cle, v in (("Content-Type", genre), ("Content-Length", str(len(corps))), ("Cache-Control", "no-store"),
                       ("X-Content-Type-Options", "nosniff"), ("X-Frame-Options", "DENY"),
                       ("Referrer-Policy", "no-referrer")):
            self.send_header(cle, v)
        self.end_headers()
        self.wfile.write(corps)

    def permis(self):
        juste = self.server.code_juste(self.client_address[0], self.headers.get("X-Code", ""))
        if not juste:
            self.close_connection = True
            self.repondre(429 if juste is None else 403)
        return juste

    def do_GET(self):
        chemin = self.path.split("?")[0]
        if chemin == "/":
            self.repondre(200, self.server.appli.page().encode("utf-8"), "text/html; charset=utf-8")
        elif chemin == "/etat":
            if self.permis():
                self.repondre(200, dict(self.server.appli.etat(), heure=time.perf_counter()))
        elif chemin == "/carte":
            if self.permis():
                self.repondre(200, self.server.appli.carte(), "image/jpeg")
        else:
            self.repondre(404)

    def do_POST(self):
        try:
            taille = int(self.headers.get("Content-Length", ""))
        except ValueError:
            taille = -1
        if self.path != "/ordre" or not 0 <= taille <= 1000:
            self.close_connection = True
            self.repondre(400)
            return
        corps = self.rfile.read(taille)
        if not self.permis():
            return
        try:
            ordre = json.loads(corps.decode("utf-8"))
        except ValueError:
            ordre = None
        reponse = self.server.ordonner(ordre, self.client_address[0]) if isinstance(ordre, dict) else None
        self.repondre(200 if reponse else 400, reponse or {})


# -------------------------------------------------------- page du telephone
# Textes de la page, traduits par le programme avant l'envoi.
TEXTES = {
    "direct": "En direct", "coupe": "Coupé", "attente": "Connexion...",
    "perdu": "Plus de liaison avec le PC", "perdu2": "Le STOP peut ne pas arriver : arrête au boîtier.",
    "age": "Position reçue il y a %d s", "tourner": "Tourner", "azimut": "Azimut", "deux": "arrête les deux rotors",
    "envoi": "STOP : envoi...", "parti": "STOP envoyé", "rate": "STOP NON CONFIRMÉ : arrête au boîtier !",
    "non": "STOP NON ENVOYÉ : ", "retard": "Ordre arrivé trop tard, recommence", "pas_parti": "Ordre non reçu par le PC",
    "code": "Code affiché par AxeRotor sur le PC", "ok": "OK", "faux": "Code refusé",
    "mat": "Descente du mât", "vide": "à enregistrer", "garder": "Enregistrer cette position",
    "garder2": "Enregistrer %d° pour descendre le mât ?", "ancien": "Remplace %d°.", "oui": "Enregistrer", "annuler": "Annuler",
    "garde": "Position enregistrée : %d°", "bouge": "Attends que l'antenne soit arrêtée",
    "arrive": "En place : coupe le boîtier avant de toucher au mât",
    "trop": "Trop d'essais : attends une minute", "chiffres": "Un azimut de 0 à 360",
}

HTML = r"""<!DOCTYPE html>
<html lang="%(langue)s"><head><meta charset="utf-8"><title>AxeRotor F4GOP</title>
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="theme-color" content="%(ciel0)s"><link rel="icon" href="data:,">
<style>
*{box-sizing:border-box;-webkit-tap-highlight-color:transparent}
html,body{margin:0;height:100%%;overflow:hidden;background:%(ciel2)s;color:%(texte)s;
 font-family:system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;touch-action:manipulation;-webkit-user-select:none;user-select:none}
#tout{position:fixed;top:0;left:0;right:0;margin:auto;max-width:520px;height:100%%;display:flex;flex-direction:column;gap:8px;
 padding:max(12px,env(safe-area-inset-top)) 14px max(16px,env(safe-area-inset-bottom))}
body{background:linear-gradient(%(ciel0)s,%(ciel1)s 50%%,%(ciel2)s) fixed}
.ligne{display:flex;gap:8px;flex:none}.tete{justify-content:space-between;font-size:16px;font-weight:700;padding:0 4px}
.tete i{font-style:normal;color:%(accent)s}#lien{color:%(ok)s;font-weight:500}.perdu #lien{color:%(alerte)s}
button,input{font:inherit;color:inherit;border-radius:12px;border:0;margin:0;min-width:0}
.onglet{flex:1;display:flex;justify-content:space-between;gap:6px;background:%(carte)s;border:1.5px solid %(bord)s;padding:9px 11px;font-size:14px;color:%(discret)s}
.onglet span{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.onglet.actif{border-color:%(accent)s;color:%(texte)s}.onglet.actif b{color:%(accent)s}
#simu{color:%(accent)s;font-size:13px;font-weight:700;text-align:center;flex:none}
#alerte{display:none;flex:none;background:%(stop)s33;border:1.5px solid %(alerte)s;border-radius:12px;padding:8px 10px;text-align:center;font-size:15px;line-height:1.35}
.perdu #alerte{display:block}
#cadran{flex:1 1 0;min-height:0;width:100%%;display:block}.perdu #cadran{opacity:.4;filter:grayscale(1)}
#deg{flex:none;font-size:min(19vw,11vh,92px);font-weight:600;line-height:1;text-align:center;color:%(accent)s}.perdu #deg{color:%(discret)s}
#info{flex:none;min-height:1.3em;text-align:center;font-size:16px;line-height:1.3;color:%(discret)s}
.b{flex:1;background:%(normal)s;height:50px;font-size:18px;font-weight:700;box-shadow:inset 0 1px 0 #ffffff33,0 3px 0 #00000055}
.b:active{transform:translateY(2px)}.b.or{background:%(or)s;color:%(sur_or)s}
.perdu .b{opacity:.4}
#az{flex:1;width:50%%;height:50px;text-align:center;font-size:20px;background:%(champ)s;border:1.5px solid %(champ_bord)s;-webkit-user-select:text;user-select:text}
#stop{position:relative;z-index:2;flex:none;height:min(19vh,140px);min-height:76px;width:100%%;border-radius:22px;background:linear-gradient(#ffffff40,transparent 40%%,#00000038),%(stop)s;
 color:#fff;font-size:50px;font-weight:800;line-height:1.05;box-shadow:0 5px 0 #00000066}
#stop small{display:block;font-size:14px;font-weight:500}#stop:active{transform:translateY(3px)}
#mat{flex:1.5;font-size:15px;line-height:1.15;padding:0 6px}#mat small{display:block;font-size:14px;font-weight:600;color:%(accent)s}#garder{font-size:15px;line-height:1.15;padding:0 6px}
#mat:disabled,#garder:disabled{opacity:.45}
#question{position:fixed;left:0;right:0;bottom:0;top:0;background:#000000b0;z-index:1;display:none;align-items:center;justify-content:center;padding:20px}
#question>div{background:%(carte)s;border:1.5px solid %(accent)s;border-radius:18px;padding:22px 18px;max-width:400px;width:100%%;text-align:center;font-size:19px;line-height:1.35}
#question p{margin:0 0 6px;font-weight:700}#question small{display:block;min-height:1.4em;margin-bottom:14px;font-size:15px;color:%(discret)s}
#porte{position:fixed;z-index:3;top:0;right:0;bottom:0;left:0;background:%(ciel1)s;display:none;flex-direction:column;align-items:center;justify-content:center;gap:16px;padding:24px;text-align:center;font-size:18px}
#porte input{width:220px;height:60px;text-align:center;font-size:30px;letter-spacing:4px;background:%(champ)s;border:1.5px solid %(champ_bord)s}
#porte .b{flex:none;width:220px}#refus{color:%(alerte)s;min-height:1.3em}
.court #cadran,.court #deg,.court #simu,.court #descente{display:none}.court #stop{height:76px}
@media (max-height:600px){.b,#az{height:42px}#stop{height:84px}}
</style></head><body><div id="tout">
<div class="ligne tete"><span>AxeRotor <i id="moi"></i></span><span id="lien"></span></div>
<div id="simu" hidden></div><div class="ligne" id="onglets"></div>
<div id="alerte"><b></b><br><span></span></div>
<svg id="cadran" viewBox="0 0 332 332"><defs><clipPath id="k"><circle cx="166" cy="166" r="130"/></clipPath></defs>
<circle cx="166" cy="166" r="131" fill="%(mer)s" stroke="%(cercle)s" stroke-width="2"/>
<image id="carte" x="36" y="36" width="260" height="260" clip-path="url(#k)"/><g id="grad"></g>
<line id="but" x1="166" y1="36" x2="166" y2="58" stroke="%(ok)s" stroke-width="5" stroke-linecap="round" visibility="hidden"/>
<g id="aig" visibility="hidden"><path d="M166 166L102 53.1A130 130 0 0 1 230 53.1Z" fill="%(accent)s" opacity=".2"/>
<line x1="166" y1="166" x2="166" y2="40" stroke="%(accent)s" stroke-width="9" opacity=".4" stroke-linecap="round"/>
<line x1="166" y1="166" x2="166" y2="40" stroke="#fff3cf" stroke-width="4" stroke-linecap="round"/></g>
<circle cx="166" cy="166" r="6" fill="#fff"/></svg>
<div id="deg">---°</div><div id="info"></div>
<div class="ligne"><button class="b" id="moins">◀ 10°</button><button class="b" id="plus">10° ▶</button></div>
<div class="ligne"><input id="az" inputmode="numeric" maxlength="3" autocomplete="off"><button class="b or" id="tourner"></button></div>
<div class="ligne" id="descente"><button class="b" id="mat"><span></span><small></small></button><button class="b" id="garder"></button></div>
<div id="question"><div><p></p><small></small><div class="ligne"><button class="b" id="annuler"></button><button class="b or" id="oui"></button></div></div></div>
<button id="stop">STOP<small></small></button></div>
<form id="porte"><div></div><input id="code" inputmode="numeric" maxlength="7" autocomplete="off"><button class="b or"></button><div id="refus"></div></form>
<script>
"use strict";
var T=%(textes)s, N="%(cardinaux)s", $=function(i){return document.getElementById(i)};
var code="", rotor=null, etat=null, recu=0, bloque=true, mot="", motCouleur="", motFin=0, essaiStop=0, carteLue=false, tour=0, versMat=null, propose=null;
var C={ok:"%(ok)s",ko:"%(alerte)s",attention:"%(attente)s"};
$("moi").textContent=%(indicatif)s; $("tourner").textContent=T.tourner; $("az").placeholder=T.azimut;
document.querySelector("#alerte b").textContent=T.perdu; document.querySelector("#alerte span").textContent=T.perdu2;
document.querySelector("#porte div").textContent=T.code; document.querySelector("#porte button").textContent=T.ok;
$("lien").textContent="● "+T.attente;
document.querySelector("#mat span").textContent=T.mat;$("garder").textContent=T.garder;$("oui").textContent=T.oui;$("annuler").textContent=T.annuler;
function svg(n,a,t){var e=document.createElementNS("http://www.w3.org/2000/svg",n);for(var k in a)e.setAttribute(k,a[k]);if(t)e.textContent=t;$("grad").appendChild(e)}
for(var a=0;a<360;a+=10){var g=a%%30===0;svg("line",{x1:166,y1:32,x2:166,y2:g?22:27,stroke:g?"%(grad)s":"%(petit_grad)s","stroke-width":g?2:1.2,transform:"rotate("+a+" 166 166)"})}
[[166,17],[320,172],[166,328],[12,172]].forEach(function(p,i){svg("text",{x:p[0],y:p[1],"text-anchor":"middle",fill:"%(accent)s","font-size":17,"font-weight":700},N[i])});

function demander(chemin,corps,delai){
  var c=new AbortController(), m=setTimeout(function(){c.abort()},delai||1500);
  return fetch(chemin,{method:corps?"POST":"GET",body:corps?JSON.stringify(corps):undefined,headers:{"X-Code":code},cache:"no-store",signal:c.signal})
   .then(function(r){
     if(r.status===403||r.status===429){porte(r.status===429?T.trop:T.faux);throw 0}
     if(!r.ok)throw 0;
     return chemin==="/carte"?r.blob():r.json()})
   .finally(function(){clearTimeout(m)});
}
function porte(texte){bloque=true;$("porte").style.display="flex";$("refus").textContent=texte||""}
function garder(c){try{localStorage.setItem("code",c)}catch(e){}}
function entrer(c){code=c;bloque=false;$("porte").style.display="none";tour++;lire(tour)}
$("porte").onsubmit=function(e){e.preventDefault();var c=$("code").value.replace(/\D/g,"");if(c.length!==6){$("refus").textContent=T.faux;return}
  garder(c);location.hash=c;$("code").value="";$("code").blur();entrer(c)};
function age(){return (performance.now()-recu)/1000+(etat?etat.age:0)}
function dire(texte,couleur,s){mot=texte;motCouleur=C[couleur];motFin=performance.now()+s*1000;montrer()}
function lire(n){
  if(bloque||n!==tour)return;
  demander("/etat").then(function(e){etat=e;recu=performance.now();
    if(rotor===null||!e.rotors.some(function(r){return r.n===rotor}))rotor=e.actif;
    if(!carteLue){carteLue=true;demander("/carte",null,20000).then(function(b){$("carte").setAttribute("href",URL.createObjectURL(b))}).catch(function(){carteLue=false})}
  }).catch(function(){}).then(function(){montrer();if(n===tour&&!bloque)setTimeout(function(){lire(n)},document.hidden?2000:350)});
}
function choisi(){return etat&&etat.rotors.filter(function(r){return r.n===rotor})[0]}
function montrer(){
  var perdu=!etat||age()>2.5, r=choisi();
  document.body.className=(etat&&perdu?"perdu ":"")+(court?"court":"");
  if(etat)$("lien").textContent="● "+(perdu?T.coupe:T.direct);
  if(!r)return;
  $("simu").hidden=!etat.simulation;$("simu").textContent=etat.simulation;
  var o=$("onglets"),cle=etat.rotors.map(function(x){return x.n+x.nom}).join("|");
  if(o.dataset.cle!==cle){o.dataset.cle=cle;o.textContent="";
    etat.rotors.forEach(function(x){var b=document.createElement("button"),s=document.createElement("span");s.textContent=x.nom;
      b.appendChild(s);b.appendChild(document.createElement("b"));b.onclick=function(){rotor=x.n;$("az").value="";versMat=null;fermer();montrer()};o.appendChild(b)})}
  etat.rotors.forEach(function(x,i){o.children[i].className="onglet"+(x.n===rotor?" actif":"");o.children[i].lastChild.textContent=x.texte_az});
  document.querySelector("#stop small").textContent=etat.rotors.length>1?T.deux:"";
  $("deg").textContent=r.texte_az;
  $("aig").setAttribute("visibility",r.az===null?"hidden":"visible");
  if(r.az!==null)$("aig").setAttribute("transform","rotate("+r.az+" 166 166)");
  $("but").setAttribute("visibility",r.cible===null?"hidden":"visible");
  if(r.cible!==null)$("but").setAttribute("transform","rotate("+r.cible+" 166 166)");
  if(propose!==null&&(perdu||!r.arretee||r.az===null||Math.round(r.az)%%360!==propose)){fermer();dire(T.bouge,"attention",3)}
  document.querySelector("#mat small").textContent=r.descente===null?T.vide:r.descente+"°";$("mat").disabled=r.descente===null;
  var place=versMat===r.n&&r.arretee&&r.descente!==null&&r.az!==null&&Math.abs((r.az-r.descente+540)%%360-180)<=3;
  var i=$("info");
  if(performance.now()<motFin){i.textContent=mot;i.style.color=motCouleur}
  else if(perdu){i.textContent=T.age.replace("%%d",Math.round(age()));i.style.color=C.ko}
  else if(place){i.textContent=T.arrive;i.style.color=C.ok}
  else{i.textContent=(r.el===null?"":"EL "+r.el+"°   ")+r.info;i.style.color=r.couleur}
}
function ordre(o){
  versMat=o.ordre==="descente"?rotor:null;
  if(!etat||age()>2.5){dire(T.pas_parti,"ko",3);return}
  o.rotor=rotor;o.heure=etat.heure+(performance.now()-recu)/1000;
  demander("/ordre",o).then(function(r){
    if(!r.ok)dire(r.raison==="retard"?T.retard:r.raison,"ko",4);else if(o.ordre==="garder")dire(T.garde.replace("%%d",o.azimut),"ok",4)},function(){dire(T.pas_parti,"ko",4)});
}
function stop(){
  fermer();
  var n=++essaiStop, fin=performance.now()+15000;
  dire(T.envoi,"attention",20);
  (function encore(){
    if(n!==essaiStop)return;
    demander("/ordre",{ordre:"stop"}).then(function(r){
      if(n!==essaiStop)return;
      if(r.ok)dire(T.parti,"ok",2.5);else dire(T.non+r.raison,"ko",8);
      if(navigator.vibrate)navigator.vibrate(r.ok?150:[200,100,200]);
    },function(){
      if(n!==essaiStop)return;
      if(performance.now()<fin){dire(T.rate,"ko",20);setTimeout(encore,200)}else dire(T.rate,"ko",30)});
  })();
}
function fermer(){propose=null;$("question").style.display="none"}
$("mat").onclick=function(){ordre({ordre:"descente"})};
$("garder").onclick=function(){     // l'azimut montre dans la question est celui qui sera garde
  var r=choisi();if(!r||age()>2.5||!r.arretee||r.az===null){dire(T.bouge,"attention",3);return}
  propose=Math.round(r.az)%%360;document.querySelector("#question p").textContent=T.garder2.replace("%%d",propose);
  document.querySelector("#question small").textContent=r.descente===null?r.nom:r.nom+" : "+T.ancien.replace("%%d",r.descente);
  $("question").style.display="flex"};
$("annuler").onclick=fermer;$("oui").onclick=function(){var a=propose;fermer();if(a!==null)ordre({ordre:"garder",azimut:a})};
function azimut(){var v=$("az").value.trim();if(!/^\d{1,3}$/.test(v)||+v>360){dire(T.chiffres,"attention",3);return}
  $("az").blur();$("az").value="";ordre({ordre:"tourner",azimut:+v})}
var touche=0;               // STOP part des que le doigt touche, sans attendre qu'il se leve
$("stop").addEventListener("pointerdown",function(){touche=performance.now();stop()});
$("stop").addEventListener("click",function(){if(performance.now()-touche>1500)stop()});
$("moins").onclick=function(){ordre({ordre:"pas",sens:-1})};$("plus").onclick=function(){ordre({ordre:"pas",sens:1})};
$("tourner").onclick=azimut;$("az").onkeydown=function(e){if(e.key==="Enter")azimut()};
$("cadran").onclick=function(e){     // toucher la carte remplit la case ; Tourner confirme
  var p=$("cadran").createSVGPoint();p.x=e.clientX;p.y=e.clientY;p=p.matrixTransform($("cadran").getScreenCTM().inverse());
  var x=p.x-166,y=166-p.y;if(x*x+y*y<200||x*x+y*y>166*166)return;
  $("az").value=(Math.round(Math.atan2(x,y)*180/Math.PI)+360)%%360};
var court=false,vv=window.visualViewport;   // clavier ouvert : STOP reste visible au-dessus
function taille(){var h=vv?vv.height:innerHeight;$("tout").style.height=h+"px";$("tout").style.top=(vv?vv.offsetTop:0)+"px";court=h<430;montrer()}
if(vv){vv.addEventListener("resize",taille);vv.addEventListener("scroll",taille)}else addEventListener("resize",taille);
taille();setInterval(montrer,500);
document.addEventListener("visibilitychange",function(){if(!document.hidden&&!bloque){tour++;lire(tour)}});
function depart(){var c=location.hash.replace(/\D/g,"");if(!c)try{c=localStorage.getItem("code")||""}catch(e){}
  if(/^\d{6}$/.test(c)){garder(c);entrer(c)}else porte()}
addEventListener("hashchange",function(){if(location.hash.slice(1)!==code)depart()});
depart();
</script></body></html>
"""


def _js(valeur):
    """Pour un <script> : un nom ne doit pas pouvoir fermer la balise."""
    return json.dumps(valeur).replace("<", "\\u003c")


def fabriquer_page(theme, langue, cardinaux, indicatif, traduire, sur_or):
    couleurs = {k: theme[k] for k in ("texte", "discret", "accent", "ok", "alerte", "attente", "carte", "bord", "champ",
                                      "champ_bord", "stop", "or", "normal", "cercle", "grad", "petit_grad")}
    nord, est, sud, ouest = cardinaux
    return HTML % dict(couleurs, ciel0=theme["ciel"][0], ciel1=theme["ciel"][1], ciel2=theme["ciel"][2],
                       mer=theme["terre"]["jour"][1], langue=langue, cardinaux=nord + est + sud + ouest,
                       indicatif=_js(indicatif), sur_or=sur_or, textes=_js({k: traduire(v) for k, v in TEXTES.items()}))
