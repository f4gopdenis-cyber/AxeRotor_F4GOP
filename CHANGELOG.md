# Nouveautés

## Version 0.46
- **Antenne face au vent au repos** : quand le rotor n'a pas servi depuis un moment, l'antenne se met toute seule face au vent prévu à votre locator, puis suit le vent s'il tourne de 30° ou plus. À activer dans **Options avancées → Vent** (temps sans utiliser le rotor, rafales minimales). L'option est éteinte au départ.
- Un message l'annonce 60 secondes avant, avec **Pas maintenant** et **Désactiver**.
- L'antenne ne bouge pas pendant un suivi de satellite ou de la Lune, ni sans prévision récente. Après un STOP, une descente du mât ou une alarme, elle attend votre prochain ordre.
- ⚠ **L'antenne tourne sans vous.** Avant de monter au pylône ou de toucher au mât, mettez cette option sur Non et coupez le boîtier du rotor.
- Essayé seulement en simulation : vos retours sont les bienvenus.

*Face the wind when idle: when the rotator has not been used for a while, the antenna turns on its own to face the wind forecast for your locator, then follows it when it shifts by 30° or more. Turn it on in Advanced options → Wind (idle time, minimum gusts); it is off by default. A message announces the move 60 seconds before, with Not now and Turn off. The antenna does not move while tracking a satellite or the Moon, or without a recent forecast. After a STOP, lowering the mast or an alarm, it waits for your next command. WARNING: the antenna turns without you. Before climbing the tower or touching the mast, set this option to No and switch off the rotator controller. Tested in simulation only: reports are welcome.*

## Version 0.45
- **Traductions relues** dans les six autres langues (anglais, allemand, espagnol, italien, russe, chinois), avec le vocabulaire des radioamateurs. Les phrases ambiguës ou maladroites ont été corrigées.
- La plupart des messages d'erreur des réglages restaient en anglais : ils sont maintenant traduits. Les lignes techniques du Journal restent en anglais.
- Dans les **Options avancées**, l'aide de **Butée** ne parle plus d'un trait rouge que la carte ne dessine pas.
- Une erreur dans votre langue ? Écrivez-moi : f4gop.denis@gmail.com

*Translations reviewed in all six other languages (English, German, Spanish, Italian, Russian, Chinese), using amateur radio vocabulary. Most error messages in the settings were still in English and are now translated; technical lines in the Log stay in English. Found a mistake in your language? Write to f4gop.denis@gmail.com*

## Version 0.44
- **Rafales à votre locator** : la valeur sous l'heure porte maintenant votre locator (par exemple « JN18DU : rafales 41 km/h »). C'est elle qui sert à l'alerte de vent fort ; la case météo, elle, donne le temps de la ville choisie.
- **Ces rafales se voient aussi dans les petites fenêtres**, quand l'alerte de vent est activée : dans la barre de titre du bandeau, à la suite de la version, à côté des liens dans la colonne, et sur la ligne du bas dans la toute petite fenêtre.
- En fenêtre haute, la case météo ne se met plus sur les commandes au départ.

*Gusts at your locator: the value below the clock now shows your locator (for example “JN18DU: gusts 41 km/h”). It is the one used by the strong wind warning, while the weather box shows the city you chose. These gusts are now shown in small windows too, when the wind warning is on: in the title bar of the wide window, next to the links in the tall one, and on the bottom line of the very small one. In the tall large window, the weather box no longer starts on top of the controls.*

## Version 0.43
- **La météo locale s'affiche dans toutes les tailles de fenêtre.** En 0.42, elle n'apparaissait qu'en grande fenêtre. Dans le bandeau et la colonne, elle se met sous les boutons de direction ; s'il n'y a pas la place, elle tient sur une ligne en bas.
- **Déplacez-la à la souris** où vous voulez : sa place est gardée pour chaque disposition de la fenêtre, et elle ne cache jamais STOP. Un clic droit dessus permet de la mettre en ligne, de la remettre à sa place ou de la cacher.
- **Nouvel onglet Météo** dans les **Options avancées** : recherche d'une ville ou **Utiliser mon locator**, opacité du fond, couleur de l'écriture, et choix de ce qui s'affiche : icône du temps, température, vent, pression, humidité, pluie, orage.
- L'alerte de vent fort reste toujours celle de votre locator, même si la météo affichée est celle d'une autre ville.
- La recherche de ville passe par Open-Meteo.com (données GeoNames) : le nom tapé lui est envoyé quand vous cliquez sur **Rechercher**. Pour la météo, seule une position arrondie à 10 km environ est envoyée, toutes les 15 minutes, et seulement si la météo ou l'alerte est activée.

*Local weather now shows in every window size; in 0.42 it only appeared in the large window. In the wide and tall small layouts it sits below the direction buttons, or on one line at the bottom when there is no room. Drag it anywhere with the mouse: its place is kept for each window layout, and it never covers STOP. Right-click it to change or hide it. New Weather tab in Advanced options: search for a city or use your locator, background opacity, text colour, and what to show (weather icon, temperature, wind, pressure, humidity, rain, storm). The strong wind warning always uses your own locator. The city search uses Open-Meteo.com (GeoNames data): the name you type is sent when you click Search. For the weather, only a position rounded to about 10 km is sent, every 15 minutes, and only when the weather or the warning is on.*

## Version 0.42
- **Alerte de vent fort** : AxeRotor lit les rafales prévues pour votre région et vous prévient par un bandeau et un bip. **Mettre au parking** en un clic ; l'antenne ne part jamais toute seule. À activer dans **Options avancées → Vent et météo** (seuil, heures d'avance, rappel, bip).
- **Météo locale**, en option dans le même onglet : température, vent, rafales et direction, pluie des 3 heures et risque d'orage des 6 heures, sous la carte, en grande fenêtre. Le lieu est celui de votre locator (**Réglages → Mon locator**).
- Prévisions d'Open-Meteo.com (CC BY 4.0) : seule une position arrondie à 10 km environ est envoyée, et seulement si l'alerte ou la météo est activée. Ce sont des prévisions pour votre secteur, pas des mesures sur le pylône.
- **Pas encore essayé avec de vraies prévisions**, seulement avec des valeurs inventées. Les deux fonctions sont éteintes au départ : ne comptez pas sur l'alerte seule pour protéger l'antenne. Vos retours sont les bienvenus.

*Strong wind warning: AxeRotor reads the forecast gusts for your area and warns you with a banner and a beep. Park with one click; the antenna never moves on its own. Turn it on in Advanced options → Wind and weather. Local weather, optional, in the same tab: temperature, wind, gusts and direction, rain within 3 hours and thunderstorm risk within 6 hours, shown below the map in a large window, for the locator set in Settings. Forecasts come from Open-Meteo.com (CC BY 4.0); only a position rounded to about 10 km is sent, and only when the warning or the weather is on. These are forecasts for your area, not measurements on your tower. Not yet tested with real forecasts, only with made-up values: both are off by default, so do not rely on the warning alone to protect your antenna. Reports are welcome.*

## Version 0.41
- **Doppler : huit radios de plus**, dans **Radio et Doppler** → **Modèle** : Icom IC-9100, IC-910H, IC-7110, IC-7100, IC-7000 et IC-905, Yaesu FT-991A et FTX-1.
- Les IC-7000, IC-7100, IC-7110, FT-991A et FTX-1 passent en split : elles n'écoutent pas pendant que vous parlez, vous n'entendrez donc pas votre retour. Pour l'IC-905, seule la réception est corrigée.
- **Ces huit radios n'ont été essayées qu'avec des radios fictives.** Commencez par **Essayer la radio**, qui n'émet pas, et vérifiez la fréquence affichée avant d'émettre. Vos retours sont les bienvenus.
- **Menu du clic droit plus court** : les directions et Park n'y sont plus, puisqu'ils ont déjà leurs boutons. Ils restent dans le menu de la toute petite fenêtre, qui n'a pas ces boutons.

*Doppler: eight more radios, in Radio and Doppler → Model: Icom IC-9100, IC-910H, IC-7110, IC-7100, IC-7000 and IC-905, Yaesu FT-991A and FTX-1. The IC-7000, IC-7100, IC-7110, FT-991A and FTX-1 use split: they cannot listen while you talk, so you will not hear your own signal. On the IC-905, only reception is corrected. These eight radios were tested with simulated radios only: start with Test the radio, which does not transmit, and check the displayed frequency before transmitting. Reports are welcome. Shorter right-click menu: the directions and Park are gone, since they already have buttons; they stay in the menu of the very small window, which has no such buttons.*

## Version 0.40
- **Descente du mât**, sur la page du téléphone : tournez l'antenne au bon endroit, attendez l'arrêt, puis **Enregistrer cette position** et confirmez. Ensuite, un appui sur **Descente du mât** y ramène l'antenne. Une position par rotor, gardée à part du parking.
- Une fois l'antenne en place, la page rappelle de couper le boîtier avant de toucher au mât. Sur le PC : clic droit dans la fenêtre → **Descente du mât**.
- Essayé seulement en simulation : vos retours sont les bienvenus.

*Lower the mast, on the phone page: turn the antenna to the right place, wait until it stops, then tap Save this position and confirm. After that, one tap on Lower the mast brings the antenna back there. One position per rotator, separate from parking. Once in place, the page reminds you to switch off the controller before touching the mast. On the PC: right-click in the window → Lower the mast. Tested in simulation only: reports are welcome.*

## Version 0.39
- **Correction Doppler** pour les satellites, avec un **Icom IC-9700** ou un **Kenwood TS-2000** : clic droit dans la fenêtre → **Radio et Doppler**, choisissez la radio et son port, puis **Essayer la radio**. Pendant le passage, cliquez sur **DOPPLER OFF** pour le mettre sur **ON**.
- Tournez le bouton de réception : l'émission suit, même sur les bandes inversées. **−** et **+** décalent l'émission de 100 Hz pour retrouver votre voix. AxeRotor ne passe jamais la radio en émission.
- Fréquences de 9 satellites déjà remplies (listes de l'AMSAT) ; un clic pour les changer ou remplir celles d'un autre satellite.
- À la fin du passage, le Doppler se coupe seul. Si vous coupez le mode satellite sur la radio, AxeRotor n'y touche plus.
- **Pas encore essayé sur un vrai passage.** Les commandes ont été essayées sur un vrai IC-9700 ; le TS-2000 seulement avec une radio fictive. Commencez en réception seule, et vérifiez toujours la fréquence affichée par la radio avant d'émettre. Vos retours sont les bienvenus.

*Doppler correction for satellites with an Icom IC-9700 or a Kenwood TS-2000: right-click in the window → Radio and Doppler, choose the radio and its port, then Test the radio. During the pass, click DOPPLER OFF to turn it ON. Turn the receive dial and the transmit frequency follows, on inverting transponders too; − and + shift the transmit frequency by 100 Hz. AxeRotor never keys the transmitter. Frequencies of 9 satellites are included (AMSAT lists) and can be changed. Not yet tested on a real pass: commands were tested on a real IC-9700, the TS-2000 with a simulated radio only. Start with receive only, and always check the frequency on the radio before transmitting. Reports are welcome.*

## Version 0.38
- **Alarme** : si l'antenne se bloque ou si la liaison tombe, trois bips et une fenêtre rouge qui passe devant tout, même si AxeRotor est réduit. Les bips se répètent 2 minutes au plus, jusqu'à **J'ai vu** ou **STOP**. Antenne arrêtée, une coupure de moins de 10 secondes ne sonne pas. Le son se coupe et s'essaie dans **Options avancées → Général**.
- **Réglages protégés** : une coupure de courant ne peut plus les effacer. Une copie de secours est gardée à côté, et reprise toute seule si le fichier est abîmé.
- **Journal gardé 7 jours** dans le dossier `journaux`, à côté du programme : **Journal → Jours précédents**.

*Alarm: if the antenna gets stuck or the connection drops, three beeps and a red window in front of everything. Beeps repeat for up to 2 minutes, until "Got it" or STOP; the sound can be turned off in Advanced options → General. Settings survive a power cut: a backup copy is kept and restored automatically. The log is kept for 7 days in the "journaux" folder (Log → Previous days).*

## Version 0.37
- **Suivi de la Lune** pour l'EME : bouton **Lune**, puis **SUIVRE**. L'antenne attend le lever, suit la Lune degré par degré jusqu'au coucher, puis va au parking. Le radar montre la Lune et sa phase ; la carte montre les pays qui la voient en même temps que vous.
- Distance, perte due à la distance et lever suivant affichés. Pas besoin d'Internet.
- Suivi essayé seulement en simulation : vos retours sont les bienvenus.

*Moon tracking for EME: click Moon, then TRACK. The antenna waits for moonrise, follows the Moon in 1° steps until it sets, then parks. The map shows which countries see the Moon at the same time as you. Distance, loss due to distance and next rise are shown. No Internet needed. Tested in simulation only: reports are welcome.*

## Version 0.36
- **AxeRotor sur le téléphone** : azimut en direct, gros bouton **STOP**, 10° à gauche, 10° à droite et **Tourner**, sans rien installer. **Réglages → Téléphone**, choisissez **Oui**, puis scannez le QR code. Le téléphone doit être en Wi-Fi sur la même box que le PC ; le PC peut rester en Ethernet.
- Coupé par défaut et protégé par un code. La première fois, Windows demande d'autoriser AxeRotor sur le réseau : acceptez.
- STOP arrête tous les rotors. Si la liaison avec le PC est coupée, la page le dit en rouge : arrêtez alors au boîtier. Un ordre de rotation arrivé trop tard est refusé.
- Avant de tourner, vérifiez que personne n'est sur le pylône. L'arrêt du boîtier reste la vraie sécurité. Essayé seulement en simulation : vos retours sont les bienvenus.

*AxeRotor on your phone: live azimuth, a large STOP button, 10° left or right and Rotate, with nothing to install. Settings → Phone, choose Yes, then scan the QR code. The phone must be on the Wi-Fi of the same router as the PC. Off by default and protected by a code; Windows asks for network permission the first time. If the link to the PC is lost, the page says so in red: stop at the controller. Late rotation commands are refused. Make sure nobody is on the tower before rotating. Tested in simulation only: reports are welcome.*

## Version 0.35
- **Nouvelle vue du ciel en radar** pour les satellites : faisceau de l'antenne avec sa traînée, trajectoire en couleur, satellite dessiné. Heures du lever, du maximum et du coucher à droite, compte à rebours en grand. Elle prend les couleurs de votre style.
- Rotor azimut + élévation : l'élévation de l'antenne a sa propre case. Azimut seul : l'élévation du satellite s'affiche pendant le passage, et plus d'élévation négative avant le lever.

*New radar-style sky view for satellites: antenna beam with its sweep, coloured track, drawn satellite; rise, maximum and set times on the right and a large countdown. It follows your colour style. With an elevation rotator, the antenna elevation has its own box; with azimuth only, the satellite elevation is shown during the pass.*

## Version 0.34
- **Poursuite de satellites** : bouton **Satellites**. Une vue du ciel montre le passage, le satellite et l'antenne ; la carte montre le satellite, sa trace et la zone qu'il couvre. Un clic sur **SUIVRE** et l'antenne se place avant le lever, suit le satellite, puis va au parking.
- Fenêtre **Satellites** (« Tout voir ») : ISS, SO-50, RS-44, AO-7, FO-29, JO-97, AO-123, AO-73, AO-91, et tous ceux que vous ajoutez ; passages des 24 heures, élévation minimale, avance et position de fin au choix.
- Rotor azimut + élévation, ou azimut seul (surtout pour les passages bas). Avec une élévation de 0 à 180°, l'antenne passe par-dessus la tête quand cela évite un tour complet à la butée.
- STOP, un ordre à la main ou d'un autre logiciel, ou une alarme arrêtent le suivi pour de bon.
- Les orbites viennent de CelesTrak, une fois par jour ; sans Internet, les dernières reçues servent encore 30 jours. L'heure du PC et votre locator doivent être justes. AxeRotor ne règle pas la fréquence (Doppler).
- Suivi essayé seulement en simulation : vos retours sont les bienvenus.

*Satellite tracking: new Satellites button. A sky view shows the pass, the satellite and the antenna; the map shows the satellite, its track and footprint. Click TRACK: the antenna moves into place before the satellite rises, follows it, then parks. The Satellites window lists the passes of the next 24 hours and lets you add satellites. Works with azimuth + elevation or azimuth-only rotators; with 0 to 180° elevation the antenna flips over when that avoids a full turn at the stop. STOP, any manual command or an alarm ends tracking. Orbits come from CelesTrak once a day; your PC clock and locator must be right. No Doppler control. Tested in simulation only: reports are welcome.*

## Version 0.33
- **Forme des boutons** au choix : Arrondi (comme avant), Droit, Pastille, Pointu ou Rond. Clic droit dans la fenêtre ou sur un bouton → **Forme des boutons**.
- **Taille des directions** : Grand (comme avant), Moyen ou Petit. STOP reste toujours grand. Vos couleurs sont gardées.

*Button shape: rounded (as before), square, pill, pointed or round. Direction button size: large (as before), medium or small; STOP always stays large. Right-click in the window or on a button. Your colours are kept.*

## Version 0.32
- **Photo satellite** : la carte peut montrer la vraie Terre vue de l'espace, avec le relief, les fonds marins et les villes allumées du côté de la nuit. Clic droit dans la fenêtre → **Fond → Photo satellite**. Fonctionne avec tous les styles, sans Internet.

*Satellite photo: the map can show the real Earth from space, with relief, sea floor and city lights on the night side. Right-click in the window → Background → Satellite photo. Works with every style, no Internet needed.*

## Version 0.31
- Rotors azimut + élévation : un **grand écran d'élévation** à côté de la carte remplace le petit cadran. Cadran de 0 à 90° ou de 0 à 180° selon le réglage du rotor, valeur en grand, case **EL** avec **GO**, − 5° / + 5°, et 0°, 45°, 90° en un clic.
- La fenêtre s'élargit quand on choisit l'élévation dans les réglages. Rien ne change pour un rotor en azimut seul.

*Azimuth + elevation rotators: a large elevation display next to the map replaces the small dial. 0 to 90° or 0 to 180° dial, large value, EL box with GO, − 5° / + 5°, and 0°, 45°, 90° buttons. Nothing changes for azimuth-only rotators.*

## Version 0.30
- Rotors **azimut + élévation** (Yaesu G-5500, G-5500DC…), avec une interface GS-232A, GS-232B ou ERC réglée en GS-232. Dans **Réglages**, choisissez **Élévation : 0 à 90° ou 0 à 180°**, puis **Connecter**.
- Cadran d'élévation sous la carte : cliquez dessus, ou utilisez ▲ ▼ (5°). On peut aussi taper `290/45` (azimut et élévation) ou `/45` (élévation seule).
- STOP arrête les deux axes. Arrêt automatique si l'élévation ne bouge plus pendant 8 secondes ou n'est plus reçue.
- Limites et parking en élévation : **Options avancées → Élévation**. Les ordres d'élévation des autres logiciels sont acceptés, comme avec PstRotator.
- Essayé seulement avec un boîtier simulé : vos retours sont les bienvenus.

*Azimuth + elevation rotators (Yaesu G-5500, G-5500DC…) through a GS-232A, GS-232B or ERC interface set to GS-232. In Settings choose Elevation, then Connect. Elevation dial under the map, ▲ ▼ buttons, or type `290/45`. STOP and the automatic stop cover both axes. Tested with a simulated controller only: reports are welcome.*

## Version 0.29
- Huit ambiances **néon** : bleu, violet, vert, rouge, ambre, trio, festival et cyan. À choisir dans **Options avancées → Général → Style d'écran**, ou par un clic droit dans la fenêtre. Les réglages, le journal et les menus prennent aussi ces couleurs.

*Eight neon screen styles: blue, purple, green, red, amber, trio, festival and cyan (Advanced options → General → Screen style, or right-click in the window). Settings, log and menus follow the same colours.*

## Version 0.28
- Bouton « ♥ Faire un don » dans Réglages et au clic droit, pour ceux qui veulent soutenir AxeRotor. Le programme reste entièrement gratuit.

*"♥ Donate" button in Settings and in the right-click menu, for those who wish to support AxeRotor. The program stays completely free.*

## Version 0.27
- La case « locator » accepte aussi un **indicatif** : AxeRotor cherche la position de l'OM sur Internet et affiche l'azimut et la distance. L'antenne ne tourne que si vous cliquez sur **Tourner**.
- Sans compte : position du pays (marquée « ≈ »). Avec un compte gratuit HamQTH, ou un abonnement XML QRZ.com : position de l'OM. À régler dans **Options avancées → Annuaires**.

*The locator box also accepts a **callsign**: AxeRotor finds the station on the Internet and shows azimuth and distance. The antenna only turns when you click **Rotate**. Country position without an account; station position with a free HamQTH account or a QRZ.com XML subscription (Advanced options → Callbooks).*

## Version 0.26
- Nouveau logo AxeRotor : icône du programme, barre des tâches et fenêtre de bienvenue.

*New AxeRotor logo: program icon, taskbar and welcome window.*

## Version 0.25
- Windows 11 : la barre de titre prend la couleur du style choisi, pour une fenêtre d'une seule couleur. Sous Windows 10, elle devient sombre ou claire selon le style.

*Windows 11: the title bar takes the colour of the chosen style. On Windows 10 it turns dark or light with the style.*

## Version 0.24
- Rotors par le **réseau** : le protocole de Hamlib (« Hamlib NET rotctl ») est ajouté à GS-232 et Prosistel. Choisissez **Réseau**, donnez l'adresse IP et le port (4533 d'habitude), puis **Connecter** : le protocole est trouvé tout seul.
- Les mises à jour sont aussi cherchées toutes les 6 heures, quand le programme reste ouvert.
- Le journal écrit « arrivé » seulement quand l'antenne est arrêtée.
- Alerte si le boîtier refuse un STOP, ou si la liaison tombe à ce moment-là.

*New: rotators over the network with the Hamlib protocol (rotctl, usually port 4533), found automatically like GS-232 and Prosistel; updates are also checked every 6 hours; warning if a STOP is refused or lost.*

## Version 0.23
- Version **Linux** 64 bits (Ubuntu 22.04 et plus récents, Debian 12, Mint 21…).
- Version **Windows 7 / 8** 64 bits.
- Chaque version se met à jour avec son propre fichier.

*New: Linux 64-bit version (Ubuntu 22.04 or later, Debian 12, Mint 21…) and Windows 7 / 8 64-bit version. Each one updates itself with its own file.*

## Version 0.22
Première version publiée.
- Pilotage de deux rotors : Yaesu GS-232A / GS-232B et D Prosistel, trouvés tout seuls ; 13 autres modèles par Hamlib (non testés).
- Carte centrée sur votre locator, ligne grise, deuxième antenne décalée, 12 mémoires.
- Reçoit les ordres des logiciels prévus pour PstRotator, sur les mêmes ports UDP.
- 7 langues, 6 styles d'écran, fenêtre réductible jusqu'au bandeau.
- Mise à jour automatique : un bandeau prévient, un clic suffit. Jamais pendant une rotation.

*First public release: two rotators (Yaesu GS-232A/B, D Prosistel, 13 more models through Hamlib, untested), PstRotator-compatible UDP commands, 7 languages, automatic update.*
