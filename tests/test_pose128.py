# -*- coding: utf-8 -*-
"""§128 (terrain journal-15, run §126) :
- silhouettes en vue de face jamais appariées (« plus proche à 5-13 mm,
  seuil 2 ») : matcher par distance aux SEGMENTS de tessellation en
  espace feuille (les points de tessellation d'une droite sont ses
  extrémités — midi-ligne toujours loin).
- « M Ø6x1.0 prof. 3 » malgré le linéaire forcé §126 : forçage AVANT
  le texte + relecture/réparation du préfixe.
- « ØØ3,3 » : préfixe M4 sans Ø final (la valeur se rend Ø3,3).
- thread_length : variantes « coin » (portée = valeur) d'abord — les
  rentrées sur la même génératrice relisaient 7,20 au lieu de 3,00.
Assertions de source + comportement §85B (test_pose85 aligné)."""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_rac = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_src = open(os.path.join(_rac, "cotation_pose.py"), encoding="utf-8").read()

assert "def _match_segments_feuille85" in _src
assert '"segment feuille §85"' in _src
_i = _src.find('if str(kind or "") == "thread":  # §128 : linéaire AVANT le texte')
_j = _src.find("_texte_cote(cree, texte_prefix", _i)
assert _i > 0 and _j > _i, "linéaire forcé doit précéder le texte"
assert "Ø retiré du préfixe relu" in _src
assert '{_appel112} · ' not in _src  # §132 : préfixe « M4x0.7 · Ø3,3 » retiré (référence : « M4x0.7 » nu au nominal)
assert "_span128" in _src and 'kind == "thread_length" and len(variantes) > 1' in _src
print("garde-fous §128 OK")
print("OK")
