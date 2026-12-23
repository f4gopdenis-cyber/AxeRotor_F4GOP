# <img src="docs/icone.png" width="56" align="center"> AxeRotor F4GOP

**Programme Windows pour piloter un ou deux rotors d'antenne.** — [English below](#english)

![Fenêtre principale](docs/fenetre.png)

## Téléchargement

👉 **[AxeRotor_F4GOP_Windows.zip](https://github.com/f4gopdenis-cyber/AxeRotor_F4GOP/releases/latest)** (Windows 10 / 11, 64 bits)

1. Décompressez le dossier `AxeRotor_F4GOP` où vous voulez (Documents, Bureau…), mais pas dans « Program Files ».
2. Lancez `AxeRotor_F4GOP.exe`. Si Windows affiche un avertissement : « Informations complémentaires », puis « Exécuter quand même ».
3. Indiquez votre indicatif et votre locator, choisissez le port, cliquez sur **Connecter**.

Ensuite, le programme se met à jour par un bandeau, en un clic. Vos réglages et votre logo sont gardés.

## Boîtiers

| Boîtier | État |
|---|---|
| D Prosistel (Visual Rotor), port COM | Essayé en vrai avec un Yaesu G-1000DXC |
| Yaesu GS-232A / GS-232B, port COM ou réseau | Essayé seulement avec un boîtier simulé |
| HyGain DCU-1, DCU-2 / DCU-3, Green Heron RT-21, Rotor-EZ, ERC DF9GR, SPID RAK / RAU, SPID RAS / BIG-RAS, M2 RC2800, Easycom 1 et 2, Radant AZ-1, SARtek (par Hamlib) | **Non testé** : vos retours sont les bienvenus |

## Autres logiciels

AxeRotor écoute sur les mêmes ports UDP que PstRotator : 12000 et 12040 pour le rotor 1, 12002 et 12041 pour le rotor 2. Réglez votre logiciel (OpsLog, Log4OM, N1MM+, DXLog.net…) comme pour PstRotator, et fermez PstRotator.

## Ce qu'il fait

- Clic sur la carte, locator, azimut ou mémoire pour tourner ; chemin court ou long.
- Ligne grise en temps réel, ou votre logo à la place de la carte.
- Deuxième antenne décalée sur le même mât.
- Fenêtre réductible jusqu'à un bandeau avec toutes les commandes.
- 6 styles, 7 aiguilles, boutons et polices au choix.
- Français, anglais, allemand, espagnol, italien, russe, chinois. Les traductions sont automatiques : corrections bienvenues.

![Bandeau](docs/bandeau.png)
![Styles](docs/styles.jpg)

## Sécurité

- Le STOP est envoyé au boîtier dès le clic, ou avec la touche Échap.
- Arrêt automatique si l'antenne ne bouge plus pendant 8 secondes, ou si sa position est perdue pendant la rotation.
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

**Windows program to control one or two antenna rotators.**

![Main window](docs/window.png)

### Download

👉 **[AxeRotor_F4GOP_Windows.zip](https://github.com/f4gopdenis-cyber/AxeRotor_F4GOP/releases/latest)** (Windows 10 / 11, 64-bit)

1. Unzip the `AxeRotor_F4GOP` folder anywhere (Documents, Desktop…), but not in "Program Files".
2. Start `AxeRotor_F4GOP.exe`. If Windows shows a warning: "More info", then "Run anyway".
3. Enter your callsign and locator, choose the port, click **Connect**.

After that, a banner offers each update: one click installs it. Your settings and logo are kept.

### Controllers

| Controller | Status |
|---|---|
| D Prosistel (Visual Rotor), COM port | Tested on real hardware with a Yaesu G-1000DXC |
| Yaesu GS-232A / GS-232B, COM port or network | Tested with a simulated controller only |
| HyGain DCU-1, DCU-2 / DCU-3, Green Heron RT-21, Rotor-EZ, ERC DF9GR, SPID RAK / RAU, SPID RAS / BIG-RAS, M2 RC2800, Easycom 1 and 2, Radant AZ-1, SARtek (through Hamlib) | **Untested**: reports are welcome |

### Other software

AxeRotor listens on the same UDP ports as PstRotator: 12000 and 12040 for rotator 1, 12002 and 12041 for rotator 2. Set up your software (OpsLog, Log4OM, N1MM+, DXLog.net…) as you would for PstRotator, and close PstRotator.

### Safety

- STOP is sent to the controller as soon as you click it, or with the Esc key.
- Automatic stop if the antenna has not moved for 8 seconds, or if its position is lost while turning.
- **Always watch your antenna** and stay within reach of the controller. This program comes without any warranty.

### Support AxeRotor

AxeRotor is **free** and will stay free. If you wish to support its development, you can make a donation with PayPal:
👉 **[paypal.me/F4GOP](https://www.paypal.com/paypalme/F4GOP)**

Thank you! — 73, Denis F4GOP

### Contact

Denis, F4GOP (IN98QR) — f4gop.denis@gmail.com. If something goes wrong: **Log → Copy all**, and send me the text.

The translations are automatic: corrections are welcome. Licence: [GNU GPL v3](LICENSE).
