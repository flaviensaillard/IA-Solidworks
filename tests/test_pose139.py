# -*- coding: utf-8 -*-
"""§139 (retour V138 journal-22) : mort COM pendant le chanfrein natif
-> sauvegarde forcée avant l'outil natif + throttle intermédiaire
6 s ; profondeur de taraudage : paires multi-rayons (foret/face/
nominal) + budget frais 15 s ; étiquette budget = durée réelle."""
import math, os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import cotation_pose as cp

_rac = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_src = open(os.path.join(_rac, "cotation_pose.py"), encoding="utf-8").read()
assert ">= 6.0:" in _src  # throttle sauvegarde §139
_i_nat = _src.index("sauvegarde forcée AVANT l'outil natif")
_i_call = _src.index("_pose_chamfer_natif(", _i_nat)
assert _i_nat < _i_call  # la sauvegarde forcée précède l'essai natif
assert "_dl84 - _t0_84" in _src  # durée réelle journalisée
assert "_points_longueur_thread139(" in _src and "time.monotonic() + 15.0" in _src
print("A gardes sauvegarde/budget OK")

_face = {"axis": [1.0, 0.0, 0.0], "origin_mm": [0.0, 0.0, 0.0]}
_pts = [[(-20.0, 2.0, 0.0), (-20.0, -2.0, 0.0)]]
_out = cp._points_longueur_thread139(
    _face, _pts, 8.0, [-20.0, -10.0, -10.0], [0.0, 10.0, 10.0], None,
    {"drill_diameter_mm": 3.3, "nominal_mm": 4.0}, 1.65)
_rayons = sorted({round(math.hypot(p[0][1], p[0][2]), 3) for p in _out})
assert _rayons == [1.65, 2.0], (_rayons, _out)  # foret puis nominal (face 1,65 = foret, dédoublonné)
for _p in _out:  # paires axiales de longueur 8
    assert abs(math.dist(_p[0], _p[1]) - 8.0) < 0.01, _p
_out2 = cp._points_longueur_thread139(
    _face, _pts, 8.0, [-20.0, -10.0, -10.0], [0.0, 10.0, 10.0], None,
    {"nominal_mm": 4.0}, 3.0)
_rayons2 = sorted({round(math.hypot(p[0][1], p[0][2]), 3) for p in _out2})
assert _rayons2 == [2.0, 3.0], (_rayons2, _out2)  # face puis nominal sans foret arbre
print("B paires multi-rayons OK")
print("§139 : sauvegarde avant natif + profondeur multi-rayons OK")
print("OK")
