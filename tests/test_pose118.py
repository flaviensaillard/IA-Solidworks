# -*- coding: utf-8 -*-
"""§118 : run terrain test2 journal-8 / extraction-16 / PNG-12
(encore l'ancien pipeline natif-seul §116 — l'exe §117 n'était pas
encore reconstruit côté poste). Trois défauts survivraient au
§117 et sont corrigés ici :

- notes filetage « centre_vue » (§79/§114) nées empilées hors des
  vues en bas à gauche de la feuille : l'hypothèse « la note naît
  au centre écran de la vue zoomée » est fausse sur ce poste ->
  placement explicite à la cible bornée dans le contour (§113)
  avec RELECTURE ; hors contour après 2 essais = suppression de
  la note et False (jamais d'orpheline).
- analyseur : les notes d'appel (« M4x0.7, prof. 8 »,
  « Longueur filetage M6x1.0 3 ») n'étaient lues nulle part ->
  faux « M4 manquant », « profondeur Z », « longueur M6 ».
  Vérifié sur l'extraction réelle du run : ces 3 erreurs
  disparaissent, ne reste que le trait d'axe (chantier séparé).
- registre §89 : chanfrein jamais consommé dans la boucle
  (_classe_cote85=None -> garde-fou sauté, le §115 par-classe
  était inatteignable) et R1 externe refusé en coupe (§115)
  alors que le poseur vise la coupe sans vue axiale (§114) ->
  doublons RD20+RD5 (chanfrein) et RD17+RD6 (R1) du run.
"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_rac118 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _rac118)
import cotation_pose as cp
import analyze_drawing as az

cp._pause = lambda s=0.25: None

# ---------- a) note centre_vue : placée + relue, jamais orpheline ----------
class _Ann118:
    def __init__(self, apres):
        self.setpos = []; self.apres = apres
    def SetPosition(self, x, y, z):
        self.setpos.append((x, y, z))
    def GetPosition(self):
        return self.apres(self.setpos) if callable(self.apres) else self.apres


class _Note118:
    def __init__(self, ann): self.ann = ann
    def GetAnnotation(self): return self.ann


class _Model118:
    def __init__(self, ann):
        self.ann = ann; self.notes = []
    def InsertNote(self, txt):
        self.notes.append(txt)
        return _Note118(self.ann)
    def ClearSelection2(self, a): pass
    def ActivateView(self, nom): pass
    def ViewZoomTo2(self, *a): pass


_VUE118 = {"nom": "Vue en coupe A-A",
           "mtv": [1, 0, 0, 0, 1, 0, 0, 0, 1, 0.27, 0.18, 0.0, 5.0],
           "mtv_directe": True, "dir": (0.0, 0.0, -1.0),
           "outline_mm": (225.0, 127.0, 313.0, 239.0), "vue_xform": [0, 0, 5]}
_suppr118 = []
_orig_suppr118 = cp._supprime_annotation
cp._supprime_annotation = lambda m, an, *a: (_suppr118.append(an), True)[1]  # §121 : vue_nom optionnel
try:
    # naissance hors contour, SetPosition la ramène dans la vue
    _ann118 = _Ann118(lambda sp: sp[-1][:2] + (0.0,) if sp else (0.05, 0.03, 0.0))
    _m118 = _Model118(_ann118)
    assert cp._note_texte(_m118, _VUE118, (0, 0, 0), "M4x0.7, prof. 8",
                          centre_vue=True) is True
    assert len(_ann118.setpos) == 1 and _suppr118 == []
    _sx118, _sy118, _sz118 = _ann118.setpos[0]
    assert 225.0 <= _sx118 * 1000 <= 313.0 and 127.0 <= _sy118 * 1000 <= 239.0, ( _sx118, _sy118)
    # toujours hors contour -> supprimée, False (pas d'orpheline)
    _ann118b = _Ann118((0.05, 0.03, 0.0))
    _m118b = _Model118(_ann118b)
    assert cp._note_texte(_m118b, _VUE118, (0, 0, 0), "M4x0.7, prof. 8",
                          centre_vue=True) is False
    assert len(_ann118b.setpos) == 4 and _suppr118 == [_ann118b]  # §120 : 2 repères × 2 essais
finally:
    cp._supprime_annotation = _orig_suppr118
print("note centre_vue placée/relue/supprimée §118 OK")

# ---------- b) registre §89 : R consommé en coupe, tronçon non ----------
_reg118 = [["radius", 1.0, "Vue en coupe A-A"]]
_pris118 = cp._consomme_existant89(
    _reg118, {"kind": "radius", "value_mm": 1.0}, vues_coupe={"Vue en coupe A-A"})
assert _pris118 is not None and _pris118[0] == "radius", _reg118  # §118 : repli Ø/R toute vue
_reg118b = [["lin", 5.0, "Vue en coupe A-A"], ["lin", 5.0, "Vue de mise en plan2"]]
_pris118b = cp._consomme_existant89(
    _reg118b, {"kind": "turned_segment", "value_mm": 5.0},
    vues_coupe={"Vue en coupe A-A"})
assert _pris118b is not None and _pris118b[2] == "Vue de mise en plan2", _reg118b  # linéaire : hors coupe d'abord (§115)
_src118 = open(os.path.join(_rac118, "cotation_pose.py"), encoding="utf-8").read()
_i118 = _src118.find('if kind == "chamfer":  # §118')
assert _i118 > 0 and "_consomme_existant89(_pool_existant89, cote" in _src118[_i118:_i118 + 700]
print("registre chanfrein/Ø/R §118 OK")

# ---------- c) analyseur : notes d'appel reconnues ----------
assert az._note_thread_profs118(["M4x0.7, prof. 8"]) == {"M4": [8.0]}
assert az._plan_has_thread_cote("M4x0.7", 4.0, [], ["M4x0.7, prof. 8"]) is True
assert az._plan_has_thread_cote("M6x1.0", 6.0, [], ["M4x0.7, prof. 8"]) is False
assert az._note_longueurs118("M6", ["Longueur filetage M6x1.0 3"]) == [3.0]
assert az._note_longueurs118("M6x1.0", ["Longueur filetage M6x1.0 3"]) == [3.0]
assert az._note_longueurs118("M4", ["Longueur filetage M6x1.0 3"]) == []
print("analyseur notes filetage §118 OK")
print("OK")
