#!/bin/sh
# AxeRotor F4GOP (Linux) : ajoute AxeRotor au menu des applications.
# A lancer une fois depuis le dossier du programme :  sh installer_menu.sh
D="$(cd "$(dirname "$0")" && pwd)"
F="$HOME/.local/share/applications/axerotor-f4gop.desktop"
mkdir -p "$HOME/.local/share/applications"
cat > "$F" <<FIN
[Desktop Entry]
Type=Application
Name=AxeRotor F4GOP
Comment=Pilotage de rotors d'antenne / Antenna rotator control
Exec="$D/AxeRotor_F4GOP"
Path=$D
Icon=$D/axerotor.png
Terminal=false
Categories=HamRadio;Network;
FIN
echo "AxeRotor F4GOP est dans le menu des applications / is in the applications menu."
