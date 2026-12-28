# -*- coding: utf-8 -*-
"""§110 : retour terrain test2 post-§109 (journal-2 : axes locaux lus
8/26 seulement, suppressions 10,5/12,5/14/Ø15 OK mais radiales
1/2,5/4,5/5,3/9,7 conservées faute d'axe lu ; axiales 6,5 / 7,491 /
14,2 sans station réelle ; Ø13 = tangente du congé R1).
Verrouille :
- stations axiales des tronçons tournés + leurs diffs (garde) ;
- radiale de valeur hors garde axiale supprimée même axe illisible ;
- axiale hors stations supprimée (centre de congé, pointe de forêt,
  tangente) ; diffs de stations (7, 15) et segments (5) gardés ;
- Ø dérivé (O-2r) non attendu par le planner supprimé ; vrais Ø gardés.
"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import cotation_pose as cp

cp._pause = lambda s=0.25: None
cp._clear = lambda m: None

_PLAN110 = {
    "type_piece": "tournage",
    "frame": {"sizes_local_mm": {"X": 20.0, "Y": 15.0, "Z": 15.0},
              "model_axes_for_local": {"X": 0, "Y": 1, "Z": 2}},
    "dimensions": [
        {"kind": "overall", "axis": "X", "value_mm": 20.0},
        {"kind": "overall", "axis": "Y", "value_mm": 15.0, "texte_all": "Ø15"},
        {"kind": "diameter_profil", "axis": "X", "value_mm": 10.0},
        {"kind": "diameter_profil", "axis": "X", "value_mm": 4.4},
        {"kind": "radius", "axis": "X", "value_mm": 1.0},
        {"kind": "turned_segment", "axis": "X", "value_mm": 5.0,
         "points_mm": [[-20.0, 5.0, 0.0], [-15.0, 5.0, 0.0]]},
        {"kind": "turned_segment", "axis": "X", "value_mm": 5.0,
         "points_mm": [[-15.0, 7.5, 0.0], [-10.0, 7.5, 0.0]]},
        {"kind": "turned_segment", "axis": "X", "value_mm": 2.0,
         "points_mm": [[-10.0, 3.0, 0.0], [-8.0, 3.0, 0.0]]},
    ],
}
_ch110, _pr110, _pf110, _ra110 = cp._chaines_plan92(_PLAN110)
assert _pf110["stations"]["X"] == [0.0, 5.0, 10.0, 12.0, 20.0], _pf110["stations"]
assert sorted(_ch110["X"]["positions"]) == [5.0, 10.0, 12.0], _ch110

_ex110 = [
    ["diam", 4.4, "face"],            # 0 gardé
    ["diam", 10.0, "face"],           # 1 gardé (Ø planner)
    ["diam", 13.0, "face"],           # 2 dérivé Ø15-2xR1 -> supprimé
    ["diam", 15.0, "face"],           # 3 gardé
    ["lin", 2.5, "coupe", None],      # 4 radiale axe illisible -> supprimée
    ["lin", 9.7, "coupe", None],      # 5 radiale axe illisible -> supprimée
    ["lin", 6.5, "coupe", "X"],       # 6 axiale hors stations -> supprimée
    ["lin", 7.491, "coupe", "X"],     # 7 axiale hors stations -> supprimée
    ["lin", 14.2, "coupe", None],     # 8 axiale hors stations -> supprimée
    ["lin", 7.0, "coupe", "X"],       # 9 diff de stations (12-5) -> gardée
    ["lin", 15.0, "coupe", None],     # 10 diff de stations (20-5) -> gardée
    ["lin", 5.0, "coupe", "X"],       # 11 segment -> gardé
    ["diam", 3.3, "coupe"],           # 12 gardé (pas de formule O-2r)
    ["diam", 15.0, "coupe"],          # 13 doublon Ø15 -> supprimé
]
_c110 = cp._cibles_suppression92(_PLAN110, _ex110)
assert _c110 == [2, 4, 5, 6, 7, 8, 13], _c110

# Un vrai cylindre Ø13 attendu par le planner reste (pas dérivé pour Alice)
_PLAN110b = dict(_PLAN110)
_PLAN110b["dimensions"] = list(_PLAN110["dimensions"]) + [
    {"kind": "diameter_profil", "axis": "X", "value_mm": 13.0}]
assert cp._cibles_suppression92(_PLAN110b, [["diam", 13.0, "face"]]) == []

# Hors tournage : aucune règle §110 (stations vides -> rien ne part)
_PLAN110c = {"dimensions": [
    {"kind": "position", "axis": "X", "value_mm": 30.0},
    {"kind": "spacing", "axis": "X", "value_mm": 39.0},
    {"kind": "spacing", "axis": "X", "value_mm": 31.0},
    {"kind": "overall", "axis": "X", "value_mm": 100.0},
]}
assert cp._cibles_suppression92(
    _PLAN110c, [["lin", 6.5, "V", "X"], ["lin", 30.0, "V", "X"],
                ["lin", 39.0, "V", "X"], ["lin", 31.0, "V", "X"]]) == []
print("règles §110 OK")

print("test_pose110 OK")
