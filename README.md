<p align="center"><img src="docs/logo.png" width="320" alt="AxeRotor F4GOP"></p>

# AxeRotor F4GOP

**Programme Windows et Linux pour piloter un ou deux rotors d'antenne.** — [English below](#english)

📘 **[Notice d'utilisation (PDF, 21 pages)](docs/AxeRotor_F4GOP_Notice.pdf)** · [User guide in English (PDF)](docs/AxeRotor_F4GOP_User_Guide.pdf) · [Nouveautés](CHANGELOG.md)

![Fenêtre principale](docs/fenetre.png)

## Téléchargement

| Votre PC (64 bits) | Fichier |
|---|---|
| **Windows 10 / 11** | [AxeRotor_F4GOP_Windows.zip](https://github.com/f4gopdenis-cyber/AxeRotor_F4GOP/releases/latest/download/AxeRotor_F4GOP_Windows.zip) |
| **Windows 7 / 8** | [AxeRotor_F4GOP_Win7.zip](https://github.com/f4gopdenis-cyber/AxeRotor_F4GOP/releases/latest/download/AxeRotor_F4GOP_Win7.zip) |
| **Linux** (Ubuntu 22.04+, Debian 12, Mint 21…) | [AxeRotor_F4GOP_Linux.tar.gz](https://github.com/f4gopdenis-cyber/AxeRotor_F4GOP/releases/latest/download/AxeRotor_F4GOP_Linux.tar.gz) |

**Windows**

1. Décompressez le dossier `AxeRotor_F4GOP` où vous voulez (Documents, Bureau…), mais pas dans « Program Files ».
2. Lancez `AxeRotor_F4GOP.exe`. Si Windows affiche un avertissement : « Informations complémentaires », puis « Exécuter quand même ».
3. Indiquez votre indicatif et votre locator, choisissez le port, cliquez sur **Connecter**.

Windows 7 doit avoir le Service Pack 1 et ses mises à jour (KB2533623). Cette version n'a pas encore été essayée sur un vrai Windows 7 : vos retours sont les bienvenus.

**Linux**

1. Ouvrez l'archive dans votre dossier personnel, puis lancez `AxeRotor_F4GOP`. Pour l'ajouter au menu : `sh installer_menu.sh`.
2. Pour le port USB : `sudo usermod -aG dialout $USER`, puis redémarrez. Le port s'appelle par exemple `/dev/ttyUSB0`.
3. Pour les boîtiers par Hamlib seulement : `sudo apt install libhamlib-utils`. Celui d'Ubuntu 22.04 ne connaît pas le HyGain DCU-2 / DCU-3.

Ensuite, le programme se met à jour par un bandeau, en un clic. Vos réglages et votre logo sont gardés.

## Boîtiers

| Boîtier | État |
|---|---|
| D Prosistel (Visual Rotor), port COM | Essayé en vrai avec un Yaesu G-1000DXC |
| Yaesu GS-232A, par le réseau | Essayé en vrai avec un Yaesu G-450 et un boîtier fait maison par F4GOP |
| Yaesu GS-232A par port COM, GS-232B | Essayé seulement avec un boîtier simulé |
| **Azimut + élévation** : Yaesu G-5500 / G-5500DC avec GS-232A, GS-232B ou ERC (réglée en GS-232) | Essayé seulement avec un boîtier simulé |
| Hamlib NET rotctl, par le réseau (port 4533 d'habitude) | Essayé seulement avec le rotor fictif de Hamlib |
| HyGain DCU-1, DCU-2 / DCU-3, Green Heron RT-21, Rotor-EZ, ERC DF9GR, SPID RAK / RAU, SPID RAS / BIG-RAS, M2 RC2800, Easycom 1 et 2, Radant AZ-1, SARtek (par Hamlib) | **Non testé** : vos retours sont les bienvenus |

**Boîtier sur le réseau** (Wi-Fi ou Ethernet) : dans Réglages, choisissez **Réseau**, donnez l'adresse IP et le port, puis **Connecter**. AxeRotor trouve seul le protocole (GS-232, Prosistel ou Hamlib).

**Rotor azimut + élévation** : dans Réglages, laissez le boîtier sur **Automatique**, choisissez **Élévation : 0 à 90°** ou **0 à 180°**, puis **Connecter**. Élévation possible aussi, non testée, par Hamlib : SPID RAS / BIG-RAS, M2 RC2800, Easycom 2, Radant, NET rotctl.

![Écran d'élévation](docs/elevation.png)

**Changer l'élévation** : cliquez sur le cadran, ou tapez `290/45` (azimut et élévation) ou `/45` (élévation seule).

## Autres logiciels

AxeRotor écoute sur les mêmes ports UDP que PstRotator : 12000 et 12040 pour le rotor 1, 12002 et 12041 pour le rotor 2. Réglez votre logiciel (OpsLog, Log4OM, N1MM+, DXLog.net…) comme pour PstRotator, et fermez PstRotator.

## Ce qu'il fait

- Clic sur la carte, indicatif, locator, azimut ou mémoire pour tourner ; chemin court ou long.
- Recherche d'un OM par son **indicatif** : position du pays sans compte, position de l'OM avec un compte HamQTH (gratuit) ou un abonnement XML QRZ.com. Les mots de passe restent sur votre PC (chiffrés sous Windows) et ne vont qu'à leur site.
- Carte dessinée ou **photo satellite** de la Terre (clic droit → Fond), avec la ligne grise en temps réel, ou votre logo à la place.
- **Poursuite de satellites** radioamateurs et de l'ISS : prochains passages, vue du ciel et suivi automatique, en azimut et élévation ou en azimut seul (essayé seulement en simulation).
- **Correction Doppler** pendant un passage, avec 10 modèles Icom, Kenwood et Yaesu (pas encore essayé sur un vrai passage).
- **Suivi de la Lune** pour l'EME, sans Internet (essayé seulement en simulation).
- **Météo locale** de votre locator ou d'une ville, dans toutes les tailles de fenêtre, et **alerte de vent fort** avec parking en un clic (aucune vraie alerte n'a encore été vue).
- Deuxième antenne décalée sur le même mât.
- Fenêtre réductible jusqu'à un bandeau avec toutes les commandes.
- 14 styles (dont 8 néon), 7 aiguilles, 5 formes et 3 tailles de boutons, couleurs et polices au choix. Tout se règle par un clic droit dans la fenêtre.
- Français, anglais, allemand, espagnol, italien, russe, chinois. Les traductions ont été relues, mais pas encore par des OM de chaque pays : corrections bienvenues.

![Bandeau](docs/bandeau.png)
![Formes des boutons](docs/boutons.jpg)
![Styles](docs/styles.jpg)
![Styles néon](docs/neon.jpg)
![Photo satellite](docs/photo.jpg)

## Satellites

![Poursuite de satellites](docs/satellites.png)

1. Cliquez sur **Satellites**, choisissez le satellite, puis **SUIVRE**. L'antenne se place 2 minutes avant le lever, suit le satellite, puis va au parking.
2. **Tout voir** montre les passages des 24 heures, la liste des satellites (clic pour cocher, clic droit pour retirer) et les réglages du suivi.
3. L'heure du PC et le locator doivent être justes. Les orbites viennent de [CelesTrak](https://celestrak.org/), une fois par jour ; sans Internet, les dernières servent encore 30 jours.

![Prochains passages](docs/passages.png)

**Lune (EME) :** cliquez sur **Lune**, puis **SUIVRE**. Même suivi que pour un satellite, degré par degré, du lever au coucher. La carte entoure les pays qui voient la Lune en même temps que vous.

![Suivi de la Lune](docs/lune.png)

Les satellites très hauts (plus de 225 minutes par tour) ne sont pas suivis.

## Radio et Doppler

![Radio et Doppler](docs/radio.png)

| Radio | État |
|---|---|
| Icom IC-9700, en USB | Commandes essayées sur une vraie radio, pas encore sur un vrai passage |
| Icom IC-9100 et IC-910H, Kenwood TS-2000 | Reçoivent pendant l'émission. Essayées seulement avec une radio fictive |
| Icom IC-7000, IC-7100 et IC-7110, Yaesu FT-991A et FTX-1 | N'écoutent pas pendant l'émission. Essayées seulement avec une radio fictive |
| Icom IC-905 | Réception seulement : son split reste dans une seule bande. Essayée seulement avec une radio fictive |

1. Clic droit dans la fenêtre → **Radio et Doppler**. Choisissez la radio et son port, puis **Essayer la radio** : l'essai n'émet pas et remet la radio comme avant.
2. Pendant un passage, cliquez sur **DOPPLER OFF** : il passe à **ON** et la radio se met en mode satellite, MAIN en réception, SUB en émission. Sans mode satellite, elle se met en split : VFO A en réception, VFO B en émission (MAIN et SUB sur le FTX-1).
3. Tournez le bouton de réception : l'émission suit. **−** et **+** la décalent de 100 Hz.

Adresses CI-V, celles d'usine : IC-9700 **A2**, IC-9100 **7C**, IC-910H **60**, IC-7110 **BA**, IC-7100 **88**, IC-7000 **70**, IC-905 **AC**. TS-2000 : câble complet, avec RTS et CTS ; vitesse au menu 56. Yaesu : choisissez le port **Enhanced**, jamais le port Standard, qui peut faire passer la radio en émission. IC-7000 et IC-7100 : le son peut se couper un court instant quand l'émission est réglée, toutes les 5 secondes au plus. Les fréquences viennent des listes de l'[AMSAT](https://www.amsat.org/linear-satellite-frequency-summary/) ; cliquez sur une ligne pour les changer.

AxeRotor ne passe jamais la radio en émission. Vérifiez toujours la fréquence affichée par la radio avant d'émettre.

## Sur le téléphone

<img src="docs/telephone.png" width="260" alt="AxeRotor sur le téléphone">

1. **Réglages → Téléphone**, choisissez **Oui** : un QR code s'affiche. La première fois, Windows demande d'autoriser AxeRotor sur le réseau : acceptez.
2. Scannez-le avec le téléphone, en Wi-Fi sur la même box que le PC (qui peut rester en Ethernet). Rien à installer.
3. La page montre l'azimut en direct, **STOP**, 10° à gauche ou à droite et **Tourner**. AxeRotor doit rester ouvert sur le PC.

Coupé par défaut, protégé par un code. Essayé seulement en simulation. Vérifiez que personne n'est sur le pylône avant de tourner ; l'arrêt du boîtier reste la vraie sécurité.

**Descente du mât** (essayé seulement en simulation) :

1. Tournez l'antenne au bon endroit, attendez l'arrêt, puis touchez **Enregistrer cette position** et confirmez. Une position par rotor, séparée du parking.
2. Ensuite, un appui sur **Descente du mât** y ramène l'antenne. Sur le PC : clic droit dans la fenêtre → **Descente du mât**.
3. **Coupez le boîtier avant de toucher au mât.**

![Descente du mât](docs/descente.jpg)

## Vent fort et météo

![Alerte de vent fort et météo locale](docs/vent.png)

Ces fonctions sont éteintes au départ. Elles s'allument dans **Réglages → Options avancées**, onglets **Vent** et **Météo**.

**Alerte de vent fort** : un bandeau et un bip préviennent quand les rafales prévues atteignent votre seuil (60 km/h au départ). Cliquez sur **Mettre au parking** ou **Plus tard** : l'alerte ne fait jamais partir l'antenne toute seule. L'alerte est toujours celle de votre locator.

**Antenne face au vent au repos** (onglet **Vent**, essayé seulement en simulation) : quand le rotor n'a pas servi depuis 60 minutes et que les rafales prévues atteignent 20 km/h (réglables), l'antenne se met toute seule face au vent, puis le suit s'il tourne de 30° ou plus. Un bandeau l'annonce 60 secondes avant, avec **Pas maintenant** et **Désactiver**. Elle ne bouge pas pendant un suivi, ni après un STOP, une descente du mât ou une alarme, jusqu'à votre prochain ordre.

⚠ **L'antenne tourne sans vous.** Avant de monter au pylône ou de toucher au mât, mettez cette option sur Non **et** coupez le boîtier du rotor.

![Antenne face au vent](docs/face_au_vent.png)

**Deux valeurs de rafales, deux endroits** : celle qui porte votre locator (« JN18DU : rafales 48 km/h ») sert à l'alerte ; celle de la case météo est celle de la ville choisie. Elles peuvent donc être différentes. Quand l'alerte est allumée, la première se voit dans toutes les tailles de fenêtre : sous l'heure en grand, dans la barre de titre du bandeau. Donnez un **locator à 6 caractères** : avec 4, le point utilisé peut être à plus de 50 km de chez vous.

**Météo locale**, dans toutes les tailles de fenêtre :

- Celle de votre locator ou d'une ville : tapez son nom, cliquez sur **Rechercher**, puis choisissez-la dans la liste.
- Déplacez-la à la souris ; elle ne cache jamais STOP. Un clic droit dessus la met sur une ligne en bas, la remet à sa place ou la cache.
- À votre choix : icône du temps, température, vent, pression, humidité, pluie, orage, opacité du fond et couleur de l'écriture.

![Réglages de la météo](docs/meteo.png)
![La météo dans le bandeau](docs/meteo_bandeau.png)

**Ce qui est envoyé** à [Open-Meteo.com](https://open-meteo.com/) (CC BY 4.0, villes de GeoNames) :

- Pour la météo, l'alerte et l'antenne face au vent, seulement une position arrondie à 0,1 degré (10 km environ), toutes les 15 minutes. Rien si tout est éteint.
- Pour chercher une ville, le nom tapé et la langue du programme, quand vous lancez la recherche.
- Jamais votre indicatif ni votre locator.

La météo, la recherche de ville et la lecture des rafales marchent avec le vrai service. **Aucune vraie alerte de vent fort n'a encore été vue** : elle n'a été déclenchée qu'avec des valeurs inventées. Ce sont des prévisions pour votre secteur, pas des mesures sur le pylône : ne comptez pas sur l'alerte seule pour protéger l'antenne.

## Sécurité

- Le STOP est envoyé au boîtier dès le clic, ou avec la touche Échap.
- Arrêt automatique si l'antenne ne bouge plus pendant 8 secondes, ou si sa position est perdue pendant la rotation.
- Alarme si l'antenne se bloque ou si la liaison tombe : bips et fenêtre rouge devant tout le reste.
- Réglages gardés avec une copie de secours, et journal des 7 derniers jours. Pour repartir de zéro, effacez `axerotor_f4gop.json` **et** `axerotor_f4gop.secours.json`.
- La poursuite d'un satellite s'arrête avec STOP, avec tout autre ordre et à la première alarme. Elle peut faire partir l'antenne toute seule à l'heure prévue.
- L'option **Antenne face au vent au repos** fait aussi partir l'antenne toute seule. Avant de monter au pylône, mettez-la sur Non et coupez le boîtier.
- **Surveillez toujours votre antenne** et gardez la main sur l'arrêt du boîtier. Ce programme est fourni sans garantie.

## Soutenir AxeRotor

AxeRotor est **gratuit** et le restera. Si vous voulez soutenir son développement, un don est possible par PayPal :
👉 **[paypal.me/F4GOP](https://www.paypal.com/paypalme/F4GOP)**

Merci ! — 73, Denis F4GOP

## Contact

Denis, F4GOP (IN98QR) — f4gop.denis@gmail.com. En cas de problème : **Journal → Copier tout**, et envoyez-moi le texte.

Licence [GNU GPL v3](LICENSE). Composants tiers : [THIRD_PARTY.md](THIRD_PARTY.md).

---

## English

**Windows and Linux program to control one or two antenna rotators.** — 📘 **[User guide (PDF, 21 pages)](docs/AxeRotor_F4GOP_User_Guide.pdf)**

![Main window](docs/window.png)

### Download

| Your PC (64-bit) | File |
|---|---|
| **Windows 10 / 11** | [AxeRotor_F4GOP_Windows.zip](https://github.com/f4gopdenis-cyber/AxeRotor_F4GOP/releases/latest/download/AxeRotor_F4GOP_Windows.zip) |
| **Windows 7 / 8** | [AxeRotor_F4GOP_Win7.zip](https://github.com/f4gopdenis-cyber/AxeRotor_F4GOP/releases/latest/download/AxeRotor_F4GOP_Win7.zip) |
| **Linux** (Ubuntu 22.04+, Debian 12, Mint 21…) | [AxeRotor_F4GOP_Linux.tar.gz](https://github.com/f4gopdenis-cyber/AxeRotor_F4GOP/releases/latest/download/AxeRotor_F4GOP_Linux.tar.gz) |

**Windows**

1. Unzip the `AxeRotor_F4GOP` folder anywhere (Documents, Desktop…), but not in "Program Files".
2. Start `AxeRotor_F4GOP.exe`. If Windows shows a warning: "More info", then "Run anyway".
3. Enter your callsign and locator, choose the port, click **Connect**.

Windows 7 needs Service Pack 1 and its updates (KB2533623). This version has not been tried on a real Windows 7 yet: reports are welcome.

**Linux**

1. Unpack the archive in your home folder, then start `AxeRotor_F4GOP`. To add it to the menu: `sh installer_menu.sh`.
2. For the USB port: `sudo usermod -aG dialout $USER`, then restart. The port is for example `/dev/ttyUSB0`.
3. For Hamlib controllers only: `sudo apt install libhamlib-utils`. The one in Ubuntu 22.04 does not support the HyGain DCU-2 / DCU-3.

After that, a banner offers each update: one click installs it. Your settings and logo are kept.

### Controllers

| Controller | Status |
|---|---|
| D Prosistel (Visual Rotor), COM port | Tested on real hardware with a Yaesu G-1000DXC |
| Yaesu GS-232A, over the network | Tested on real hardware with a Yaesu G-450 and a controller built by F4GOP |
| Yaesu GS-232A by COM port, GS-232B | Tested with a simulated controller only |
| **Azimuth + elevation**: Yaesu G-5500 / G-5500DC with GS-232A, GS-232B or ERC (set to GS-232) | Tested with a simulated controller only |
| Hamlib NET rotctl, over the network (usually port 4533) | Tested with Hamlib's dummy rotator only |
| HyGain DCU-1, DCU-2 / DCU-3, Green Heron RT-21, Rotor-EZ, ERC DF9GR, SPID RAK / RAU, SPID RAS / BIG-RAS, M2 RC2800, Easycom 1 and 2, Radant AZ-1, SARtek (through Hamlib) | **Untested**: reports are welcome |

**Controller on the network** (Wi-Fi or Ethernet): in Settings, choose **Network**, enter the IP address and port, then **Connect**. AxeRotor finds the protocol by itself (GS-232, Prosistel or Hamlib).

**Azimuth + elevation rotator**: in Settings, leave the controller on **Automatic**, choose **Elevation: 0 to 90°** or **0 to 180°**, then **Connect**. Elevation is also possible, untested, through Hamlib: SPID RAS / BIG-RAS, M2 RC2800, Easycom 2, Radant, NET rotctl.

**Changing the elevation**: click the dial, or type `290/45` (azimuth and elevation) or `/45` (elevation only).

### Other software

AxeRotor listens on the same UDP ports as PstRotator: 12000 and 12040 for rotator 1, 12002 and 12041 for rotator 2. Set up your software (OpsLog, Log4OM, N1MM+, DXLog.net…) as you would for PstRotator, and close PstRotator.

### Look

Right-click in the window: 14 screen styles (8 of them neon), drawn map or satellite photo of the Earth, 7 needles, 5 button shapes and 3 sizes, 7 languages. The window shrinks down to a small banner with all the controls.

### Finding a station by its callsign

Type a **callsign** in the box: AxeRotor shows azimuth and distance, then turns when you click **Rotate**. Without an account you get the country position; with a free HamQTH account or a QRZ.com XML subscription you get the station position (Settings → Advanced options → Callbooks). Passwords stay on your PC (encrypted on Windows) and go only to their own site.

### Satellites

Click **Satellites**, choose one, then **TRACK**: the antenna moves into place 2 minutes before the satellite rises, follows it, then parks. **Show all** lists the passes of the next 24 hours, your satellites (click to tick, right-click to remove) and the tracking options. Works with azimuth + elevation or azimuth-only rotators; tested in simulation only. Your PC clock and locator must be right. Orbits come from [CelesTrak](https://celestrak.org/) once a day.

**Moon (EME):** click **Moon**, then **TRACK**. The antenna follows the Moon in 1° steps from rise to set. No Internet needed; tested in simulation only.

### Radio and Doppler

| Radio | Status |
|---|---|
| Icom IC-9700, USB | Commands tested on a real radio, not yet on a real pass |
| Icom IC-9100 and IC-910H, Kenwood TS-2000 | Receive while transmitting. Tested with a simulated radio only |
| Icom IC-7000, IC-7100 and IC-7110, Yaesu FT-991A and FTX-1 | Cannot listen while transmitting. Tested with a simulated radio only |
| Icom IC-905 | Reception only: its split stays within one band. Tested with a simulated radio only |

1. Right-click in the window → **Radio and Doppler**. Choose the radio and its port, then **Test the radio**: the test does not transmit and puts the radio back as it was.
2. During a pass, click **DOPPLER OFF**: it turns **ON** and the radio goes into satellite mode, MAIN receiving, SUB transmitting. Radios without a satellite mode use split: VFO A receives, VFO B transmits (MAIN and SUB on the FTX-1).
3. Turn the receive dial: the transmit frequency follows. **−** and **+** shift it by 100 Hz.

Factory CI-V addresses: IC-9700 **A2**, IC-9100 **7C**, IC-910H **60**, IC-7110 **BA**, IC-7100 **88**, IC-7000 **70**, IC-905 **AC**. TS-2000: full cable, with RTS and CTS; speed in menu 56. Yaesu: choose the **Enhanced** port, never the Standard one, which can key the transmitter. IC-7000 and IC-7100: the audio may drop briefly when the transmit frequency is set, every 5 seconds at most. Frequencies come from the [AMSAT](https://www.amsat.org/linear-satellite-frequency-summary/) lists; click a line to change them.

AxeRotor never keys the transmitter. Start with receive only, and always check the frequency on the radio before transmitting.

### On your phone

**Settings → Phone**, choose **Yes**, then scan the QR code: a page shows the live azimuth, **STOP**, 10° left or right and **Rotate**. Nothing to install. Accept the network permission Windows asks for the first time. The phone must be on the Wi-Fi of the same router as the PC (which can stay on Ethernet), and AxeRotor must stay open. Off by default, protected by a code. Tested in simulation only. Check that nobody is on the tower before rotating; the controller's own stop remains the real safety.

**Lower the mast** (tested in simulation only): turn the antenna to the right place, wait until it stops, then tap **Save this position** and confirm. After that, one tap on **Lower the mast** brings the antenna back there; on the PC, right-click in the window → **Lower the mast**. One position per rotator, separate from parking. **Switch off the controller before touching the mast.**

### Strong wind and weather

These features are off by default. Turn them on in **Settings → Advanced options**, tabs **Wind** and **Weather**.

**Strong wind warning**: a banner and a beep warn you when the forecast gusts reach your limit (60 km/h by default). Click **Park the antenna** or **Later**: the warning never moves the antenna on its own. The warning always uses your own locator.

**Face the wind when idle** (**Wind** tab, tested in simulation only): when the rotator has not been used for 60 minutes and the forecast gusts reach 20 km/h (both adjustable), the antenna turns on its own to face the wind, then follows it when it shifts by 30° or more. A banner announces the move 60 seconds before, with **Not now** and **Turn off**. The antenna does not move during tracking, nor after a STOP, lowering the mast or an alarm, until your next command.

⚠ **The antenna turns without you.** Before climbing the tower or touching the mast, set this option to No **and** switch off the rotator controller.

**Two gust values, two places**: the one showing your locator ("JN18DU: gusts 48 km/h") is used by the warning; the one in the weather box is for the city you chose. They can therefore differ. When the warning is on, the first one shows in every window size: below the clock in the large window, in the title bar of the wide one. Enter a **6-character locator**: with 4, the point used can be more than 50 km away from you.

**Local weather**, in every window size: for your locator or a city (type its name, click **Search**, then pick it in the list). Drag it anywhere with the mouse; it never covers STOP. Right-click it to put it on one line at the bottom, back in its place, or to hide it. You choose what it shows, the background opacity and the text colour.

**What is sent** to [Open-Meteo.com](https://open-meteo.com/) (CC BY 4.0, GeoNames cities): for the weather, the warning and facing the wind, only a position rounded to 0.1 degree (about 10 km), every 15 minutes, and nothing when everything is off. For a city search, the name you type and the program's language, when you start the search. Never your callsign or your locator.

The weather, the city search and the gust readings work with the real service. **No real strong wind warning has been seen yet**: it has only been triggered with made-up values. These are forecasts for your area, not measurements on your tower: do not rely on the warning alone to protect your antenna.

### Safety

- STOP is sent to the controller as soon as you click it, or with the Esc key.
- Automatic stop if the antenna has not moved for 8 seconds, or if its position is lost while turning.
- Alarm if the antenna gets stuck or the link is lost: beeps and a red window in front of everything.
- Settings are kept with a backup copy, and the log for 7 days. To start afresh, delete both `axerotor_f4gop.json` **and** `axerotor_f4gop.secours.json`.
- Satellite tracking ends with STOP, any other command, or the first alarm. It can start the antenna by itself at the planned time.
- **Face the wind when idle** also starts the antenna by itself. Before climbing the tower, set it to No and switch off the controller.
- **Always watch your antenna** and stay within reach of the controller. This program comes without any warranty.

### Support AxeRotor

AxeRotor is **free** and will stay free. If you wish to support its development, you can make a donation with PayPal:
👉 **[paypal.me/F4GOP](https://www.paypal.com/paypalme/F4GOP)**

Thank you! — 73, Denis F4GOP

### Contact

Denis, F4GOP (IN98QR) — f4gop.denis@gmail.com. If something goes wrong: **Log → Copy all**, and send me the text.

The translations have been reviewed, but not yet by native-speaking hams: corrections are welcome. Licence: [GNU GPL v3](LICENSE).
