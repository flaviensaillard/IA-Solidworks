# -*- coding: utf-8 -*-
"""§124 (terrain journal-13, run §123) :
- fantôme chanfrein 2356,19 RECRÉÉ (RD3 coupe, empreinte angle 135°) :
  la suppression d'échec par la DisplayDimension échoue sur
  AddSpecificDimension — tentative supplémentaire par l'annotation
  (GetAnnotation + _supprime_annotation §121).
- notes « non ajoutées » présentes deux fois en bas de feuille :
  _note_texte refuse (hors contour) mais sa suppression d'orpheline
  échoue ; le registre §122 ne mémorisait que les succès → second
  essai = seconde orpheline. Garde §124 : pré-scan des notes réelles
  des vues, nettoyage §83 post-fuite, tentative mémorisée quoi qu'il
  arrive.
Assertions de source (COM non rejouable hors SolidWorks)."""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_rac = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_src = open(os.path.join(_rac, "cotation_pose.py"), encoding="utf-8").read()

_i = _src.find("def _pose_chamfer_natif")
_seg = _src[_i:_i + 9500]
assert "_supprime_annotation(model, _an79" in _seg, "suppression par annotation §124 absente"
assert "GetAnnotation()" in _seg
print("suppression chanfrein par annotation §124 OK")

_j = _src.find("def _note_txt122")
_seg2 = _src[_j:_j + 3200]
assert "_present124" in _seg2 and "_nettoie_notes_doublons(model_, texte_, journal)" in _seg2, \
    "garde notes §124 absente"
assert "_notes_posees122.add(_norm122)  # §124 : tentative mémorisée" in _seg2
print("garde notes §124 OK")
print("OK")
