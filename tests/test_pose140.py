# -*- coding: utf-8 -*-
"""§140 (retour V139 journal-23) : profondeur M4 et longueur M6 en
échec budget de sélection — stations §57 assignées hors face réelle.
Correctifs : entrées de profondeur aux extrémités réelles de la face,
paires de génératrices « face » en tête des variantes Ø/filetage,
diagnostic points dans le retour budget."""
import math, os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import cotation_pose as cp

_rac = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_src = open(os.path.join(_rac, "cotation_pose.py"), encoding="utf-8").read()
assert "_paires_generatrices_face140" in _src and "_entrees140" in _src
assert "points modèle essai courant" in _src
assert _src.count("_paires_generatrices_face140(") >= 3  # définition + 2 branches

# --- A) profondeur : entrées aux extrémités réelles de la face ---
_face = {"axis": [1.0, 0.0, 0.0], "origin_mm": [0.0, 0.0, 0.0],
         "face_box_size_mm": [11.5, 3.3, 3.3]}
_pts = [[(-20.0, 1.65, 0.0), (-20.0, -1.65, 0.0)],
        [(-15.0, 1.65, 0.0), (-15.0, -1.65, 0.0)]]
_out = cp._points_longueur_thread(
    _face, _pts, 8.0, [-20.0, -10.0, -10.0], [0.0, 10.0, 10.0], None, rayon_cible=1.65)
_xs = sorted({round(p[0][0], 2) for p in _out})
assert -20.0 in _xs and -11.5 in _xs, (_xs, _out)  # entrée §57 (-20) + extrémité réelle (-11.5)
assert 11.5 not in _xs  # hors bbox : filtrée
for _p in _out:
    assert abs(math.dist(_p[0], _p[1]) - 8.0) < 0.01, _p
print("A entrées profondeur multi-stations OK")

# --- B) paires de génératrices depuis la face ---
_face10 = {"axis": [1.0, 0.0, 0.0], "origin_mm": [0.0, 0.0, 0.0],
           "face_box_size_mm": [5.0, 10.0, 10.0]}
_vue = {"mtv": [1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 1.0]}
_pairs = cp._paires_generatrices_face140(_face10, 5.0, _vue)
assert len(_pairs) >= 4, _pairs
_p0 = _pairs[0]
assert abs(abs(_p0[0][1]) - 5.0) < 0.01 and abs(_p0[0][0]) < 0.01, _p0  # station origine, ±5 en Y
assert any(abs(p[0][0] - 5.0) < 0.01 for p in _pairs)  # extrémité +boîte axiale présente
print("B paires génératrices face OK")
print("§140 : stations réelles de face (profondeur + Ø/filetage) OK")
print("OK")
