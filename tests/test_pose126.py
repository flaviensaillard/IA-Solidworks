# -*- coding: utf-8 -*-
"""§126 (terrain journal-14) :
- « M Ø6x1.0 » : cote de filetage rendue en linéaire forcé (pas de Ø
  parasite) + profondeur dans le texte de la cote.
- M4 interne : note impossible -> appel porté par la cote du perçage
  (repli texte §126) au lieu de ne rien laisser sur le plan.
- chanfrein : plafond natif 6 s/vue (le repli survit au budget).
- Ø en profil : paire de génératrices d'abord, leader 1pt en recours.
- [essai §126] : refus par vue journalisés (diagnostic face).
Assertions de source (COM non rejouable hors SolidWorks) + comportement
couvert par test_pose59 (journal fake : [appel filetage §126])."""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_rac = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_src = open(os.path.join(_rac, "cotation_pose.py"), encoding="utf-8").read()

assert "filetage en linéaire forcé (DisplayAsLinear relu)" in _src  # §131 : claim vérifié en relecture (journal-17 : l'ancien claim était faux)
assert "[note taraudage §132]" in _src  # §132 : repli §126 « · Ø3,3 » retiré (inscription hors référence) ; assert "[appel filetage §126]" not in _src
assert "time.monotonic() + 6.0" in _src
assert "[essai §126]" in _src
_i = _src.find("# §126 (terrain journal-14 : « Ø10 qui ne fait rien »")
_i3 = _src.find("_methode_depuis_mesure", _i)
_i2 = _src.find('methode_forcee="AddDiameterDimension2"', _i3)
assert _i > 0 and _i3 > _i and _i2 > _i3, "paire de génératrices doit précéder le 1pt"
print("garde-fous §126 OK")
print("OK")
