# -*- coding: utf-8 -*-
"""§113 : doctrine coupe/extérieur (demande utilisateur) + retour
terrain test2 post-§112 et encombrements entre parenthèses.
- vue en coupe présente : intérieur (M4, alésages, tronçons
  intérieurs) en coupe uniquement ; extérieur hors coupe ;
  coupe seule vue -> tout en coupe ;
- terrain post-§112 : Ø3,3 reposé car sa suppression après création
  échouait (sélection vidée) -> le Ø de perçage n'est plus créé du
  tout quand le texte ne se décompose pas ; notes filetage en mode
  strict borné dans la vue (plus de note sous le cadre) ;
- en natif-seul : cotes extérieures natives en coupe supprimées si
  couvertes par le planner (reposées hors coupe), dimensions
  maximales extérieures non cotées ajoutées entre parenthèses."""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import cotation_pose as cp

cp._pause = lambda s=0.25: None
cp._clear = lambda m: None

_PLAN113 = {
    "type_piece": "tournage",
    "frame": {"sizes_local_mm": {"X": 20.0, "Y": 15.0, "Z": 15.0},
              "model_axes_for_local": {"X": 0, "Y": 1, "Z": 2}},
    "dimensions": [
        {"kind": "overall", "axis": "X", "value_mm": 20.0},
        {"kind": "overall", "axis": "Y", "value_mm": 15.0, "texte_all": "Ø15"},
        {"kind": "diameter_profil", "axis": "X", "value_mm": 10.0},
        {"kind": "diameter_profil", "axis": "X", "value_mm": 4.4,
         "entities": ["cyl_0002"]},
        {"kind": "chamfer", "axis": "X", "value_mm": 4.4, "angle_deg": 45.0,
         "entities": ["con_0001"]},
        {"kind": "radius", "axis": "X", "value_mm": 1.0},
        {"kind": "thread", "axis": "X", "designation": "M6x1.0",
         "nominal_mm": 6.0, "depth_mm": 3.0, "interne": False},
        {"kind": "thread", "axis": "X", "designation": "M4x0.7",
         "nominal_mm": 4.0, "depth_mm": 8.0, "interne": True},
        {"kind": "turned_segment", "axis": "X", "value_mm": 5.0,
         "label": "Tronçon Ø15 L5",
         "points_mm": [[0.0, 7.5, 0.0], [-5.0, 7.5, 0.0]]},
        {"kind": "turned_segment", "axis": "X", "value_mm": 2.0,
         "label": "Tronçon Ø6 L2",
         "points_mm": [[-10.0, 3.0, 0.0], [-12.0, 3.0, 0.0]]},
        {"kind": "turned_segment", "axis": "X", "value_mm": 5.0,
         "section_only": True, "label": "Tronçon intérieur Ø6 L5",
         "points_mm": [[-15.0, 3.0, 0.0], [-20.0, 3.0, 0.0]]},
        {"kind": "turned_segment", "axis": "X", "value_mm": 2.0,
         "section_only": True, "label": "Tronçon intérieur Ø4.4 L2",
         "points_mm": [[-12.0, 2.2, 0.0], [-14.0, 2.2, 0.0]]},
    ],
}
_COUPE113 = {"Vue en coupe A-A"}
_ex113 = [
    ["diam", 10.0, "Vue de mise en plan2"],   # 0 face : gardé
    ["diam", 10.0, "Vue en coupe A-A"],       # 1 extérieur en coupe -> supprimé
    ["radius", 1.0, "Vue en coupe A-A"],      # 2 extérieur en coupe -> supprimé
    ["radius", 1.0, "Vue de mise en plan2"],  # 3 face : gardé
    ["chamfer", 2356.19, "Vue en coupe A-A"], # 4 extérieur en coupe -> supprimé
    ["lin", 15.0, "Vue en coupe A-A", "X"],   # 5 locateur axial ext -> supprimé
    ["lin", 5.0, "Vue en coupe A-A", "X"],    # 6 valeur int+ext : gardé
    ["lin", 5.0, "Vue de mise en plan2", "X"],# 7 face : gardé
    ["diam", 6.0, "Vue en coupe A-A"],        # 8 nominal M6 (§111) -> supprimé
]

# ---------- a) doctrine en suppression (natif-seul seulement) ----------
_cib113 = cp._cibles_suppression92(_PLAN113, _ex113, natif_seul=True,
                                 coupe_noms=_COUPE113, hors_coupe=True)
assert _cib113 == [1, 5, 8], _cib113  # §114 : sans vue axiale, R/chanfrein en coupe gardés (doublon Ø §109 + lin doctrine + nominal §111)
_cib113f = cp._cibles_suppression92(_PLAN113, _ex113, natif_seul=True,
                                   coupe_noms=_COUPE113, hors_coupe=True, face_axiale=True)
assert _cib113f == [1, 2, 4, 5, 8], _cib113f  # §114 : vue axiale -> doctrine Ø complète
_cib113b = cp._cibles_suppression92(_PLAN113, _ex113)  # défaut : rien de la doctrine
# (1 doublon Ø10 §109 et 8 nominal M6 §111 sont déjà ciblés par défaut.)
assert 2 not in _cib113b and 4 not in _cib113b, _cib113b  # doctrine rayon/chanfrein : natif-seul seulement
print("suppression doctrine coupe §113 OK")

# ---------- b) mini-plan extérieurs ----------
_mini113 = cp._plan_exterieurs113(_PLAN113)
assert _mini113 is not None
_kinds113 = [c["kind"] for c in _mini113["dimensions"]]
assert "overall" not in _kinds113, _kinds113
assert _kinds113.count("turned_segment") == 2, _kinds113  # extérieurs seuls
assert "diameter_profil" in _kinds113 and "radius" in _kinds113 and "chamfer" in _kinds113
print("mini-plan extérieurs §113 OK")

# ---------- c) encombrements manquants -> parenthèses ----------
_orig113 = cp._dims_existantes85
try:
    cp._dims_existantes85 = lambda vues: [["diam", 15.0, "face"], ["lin", 5.0, "coupe"]]
    _ov113 = cp._plan_overalls113(_PLAN113, [])
finally:
    cp._dims_existantes85 = _orig113
assert _ov113 is not None and len(_ov113["dimensions"]) == 1, _ov113
assert _ov113["dimensions"][0]["value_mm"] == 20.0
assert _ov113["dimensions"][0]["texte_all"] == "(20)", _ov113
# Ø15 déjà coté -> pas de (Ø15) ; X20 absent -> (« (20) ») seul. Rien si tout est coté :
try:
    cp._dims_existantes85 = lambda vues: [["diam", 15.0, "face"], ["lin", 20.0, "face"]]
    assert cp._plan_overalls113(_PLAN113, []) is None
finally:
    cp._dims_existantes85 = _orig113
print("encombrements entre parenthèses §113 OK")

# ---------- d) branchement natif-seul : extérieurs puis parenthèses ----------
_orig113b = (cp._spike_autodim88, cp._supprime_redondantes92,
               cp.poser_cotes, cp._dims_existantes85)
_capt113 = []
try:
    cp._spike_autodim88 = lambda m, v, j: 0
    cp._supprime_redondantes92 = lambda m, v, p, j, phase: 0
    cp.poser_cotes = lambda m, v, p, f, b0, b1, j, **k: _capt113.append(p)
    cp._dims_existantes85 = lambda vues: [["diam", 15.0, "face"]]
    _j113 = []
    cp._natif_seul99(object(), [], _PLAN113, _j113,
                     faces={"cyl_0002": {"diameter_mm": 4.4, "axis": [1, 0, 0],
                                          "origin_mm": [-10, 0, 0]}},
                     bbox_min=[-20.0, -7.5, -7.5], bbox_max=[0.0, 7.5, 7.5])
finally:
    cp._spike_autodim88, cp._supprime_redondantes92, cp.poser_cotes, cp._dims_existantes85 = _orig113b
assert any("[extérieurs §113]" in _l for _l in _j113), _j113
assert any("[encombrements §113]" in _l for _l in _j113), _j113
_txt113 = [c.get("texte_all") for p in _capt113 for c in p["dimensions"]]
assert "(20)" in _txt113, _txt113
print("branchements natif-seul §113 OK")

# ---------- e) pré-check texte M4 : aucun Ø créé ----------
assert cp._decompose_texte83("M4x0.7", 3.3) == (None, None)
assert cp._decompose_texte83("M6x1.0", 6.0) == ("M", "x1.0")
assert cp._decompose_texte83("(20)", 20.0) == ("(", ")")
assert cp._decompose_texte83("(Ø15)", 15.0) == ("(Ø", ")")
print("décompositions §113 OK")
print("OK")
