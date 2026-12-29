# -*- coding: utf-8 -*-
"""§132 (retour utilisateur sur la référence test2) : sur le plan de
référence, le filetage et le taraudage ne sont JAMAIS inscrits
« M Ø6x1.0 prof. 3 » / « M4x0.7 prof. 8 · Ø3,3 » :
- extérieur : « M6x1.0 » nu (valeur linéaire, sans Ø ni « prof. »),
  longueur filetée en cote axiale « 3 » séparée ;
- intérieur : « M4x0.7 » nu en coupe (paire au diamètre NOMINAL,
  inscription décomposable autour de 4,0), profondeur en cote
  axiale « 8 » séparée sur les génératrices du foret.
Les replis §§112/126 (note « M4x0.7, prof. 8 », préfixe sur le Ø du
foret) sont retirés ; repli = note exacte de la désignation.
"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import cotation_pose as cp

_rac = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_src = open(os.path.join(_rac, "cotation_pose.py"), encoding="utf-8").read()
_plan = open(os.path.join(_rac, "cotation_plan.py"), encoding="utf-8").read()

# --- comportement pur : décomposition des inscriptions nues ---
assert cp._decompose_texte83("M4x0.7", 4.0) == ("M", "x0.7")
assert cp._decompose_texte83("M6x1.0", 6.0) == ("M", "x1.0")
assert cp._decompose_texte83("M4x0.7", 3.3) == (None, None)  # l'ancien échec

# --- planner : taraudage au nominal + libellés nus + drapeaux ---
assert "_rr57 = float(_nom57) / 2.0" in _plan
assert '_dim_f["profondeur_en_longueur"] = True' in _plan
assert '_dim["profondeur_en_longueur"] = True' in _plan

# --- pose : suffixe conditionné, attendu nominal, repli exact ---
assert 'not cote.get("profondeur_en_longueur")' in _src
assert "_att138 = float(nominal) if nominal else rayon * 2.0" in _src  # §138 : nominal seulement sans foret arbre
assert "_att138 = float(_dr138)" in _src and "litteral=_lit138" in _src  # §138 : ancrage foret + inscription littérale
assert "[note taraudage §132]" in _src and "_points_longueur_thread139(" in _src  # §139 : profondeur multi-rayons
# anciens replis hors référence : disparus
assert '{_appel112} · ' not in _src
assert "[appel filetage §126]" not in _src

print("§132 inscriptions « M6x1.0 »/« M4x0.7 » nues + profondeurs axiales OK")
print("OK")
