#!/usr/bin/env python3
"""Met à jour, dans notice_en.html, les noms de boutons, menus et messages cités.

Chaque nom porte son texte français (data-fr). Le texte anglais vient de
src/axerotor_langues.py, pour que la notice dise toujours la même chose que l'écran.
data-fin="x" garde seulement le début du texte anglais, avant le caractère x ("A" : les mots en capitales).

    python3 textes_en.py          (erreur si un texte a disparu du programme)
"""
import html
import os
import re
import sys

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(ICI, "..", "..", "src"))
from axerotor_langues import TRADUCTIONS  # noqa: E402

FICHIER = os.path.join(ICI, "notice_en.html")


def anglais(m):
    balise, cle, fin = m[1], html.unescape(m[2]), m[3]
    if cle not in TRADUCTIONS:
        inconnus.append(cle)
        return m[0]
    texte = TRADUCTIONS[cle]["en"]
    if fin == "A":
        texte = re.match(r"[A-Z ]+(?= )", texte)[0]
    elif fin:
        texte = texte.split(fin)[0]
    texte = html.escape(texte.replace("%d", "…").strip(), quote=False)
    if texte != m[4]:
        changes.append("%s -> %s" % (m[4], texte))
    return '<%s data-fr="%s"%s>%s</%s>' % (balise, m[2], ' data-fin="%s"' % fin if fin else "", texte, balise)


inconnus, changes = [], []
with open(FICHIER, encoding="utf-8") as f:
    page = f.read()
page = re.sub(r'<(b|span) data-fr="([^"]*)"(?: data-fin="([^"]*)")?>(.*?)</\1>', anglais, page)
with open(FICHIER, "w", encoding="utf-8") as f:
    f.write(page)
print("\n".join(changes) or "Rien à changer.")
if inconnus:
    sys.exit("Absents du programme : " + " | ".join(inconnus))
