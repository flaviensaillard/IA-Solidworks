# -*- coding: utf-8 -*-
"""§111 : terrain test2 post-§110 — Cotation 1 propre mais :
- Ø3,3 coté : c'est le FORET avant taraudage du M4x0,7, jamais coté
  en fabrication (défini par la désignation) ;
- Ø6 coté sans désignation : le filetage M6 n'est pas coté
  (ni appel, ni longueur) ;
- profondeur du M4 absente.
Exception bornée filetages dans le natif-seul (modèle rainure §105) :
suppression foret + nominal extérieur, pose des appels planner
(M4 + profondeur par la branche thread existante, M6 + longueur
recalée depuis la face d'entrée du cylindre fileté — les points
planner §57 tombent sur l'alésage intérieur homonyme)."""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import cotation_pose as cp

cp._pause = lambda s=0.25: None
cp._clear = lambda m: None

# ---------- a) lecture du pas ----------
assert cp._pas_filet111({"designation": "M4x0.7"}) == 0.7
assert cp._pas_filet111({"designation": "M6x1.0"}) == 1.0
assert cp._pas_filet111({"designation": "M8 x 1,25"}) == 1.25
assert cp._pas_filet111({"pitch_mm": 1.5, "designation": "M10x9"}) == 1.5
assert cp._pas_filet111({"designation": "G1/8"}) is None
assert cp._pas_filet111({}) is None
print("pas filetage §111 OK")

# ---------- b) suppression foret + nominal extérieur ----------
_PLAN111 = {
    "type_piece": "tournage",
    "frame": {"sizes_local_mm": {"X": 20.0, "Y": 15.0, "Z": 15.0},
              "model_axes_for_local": {"X": 0, "Y": 1, "Z": 2}},
    "dimensions": [
        {"kind": "overall", "axis": "X", "value_mm": 20.0},
        {"kind": "overall", "axis": "Y", "value_mm": 15.0, "texte_all": "Ø15"},
        {"kind": "diameter_profil", "axis": "X", "value_mm": 10.0},
        {"kind": "diameter_profil", "axis": "X", "value_mm": 4.4},
        {"kind": "thread", "axis": "X", "designation": "M6x1.0",
         "nominal_mm": 6.0, "depth_mm": 3.0, "interne": False},
        {"kind": "thread", "axis": "X", "designation": "M4x0.7",
         "nominal_mm": 4.0, "depth_mm": 8.0, "interne": True},
        {"kind": "turned_segment", "axis": "X", "value_mm": 5.0,
         "points_mm": [[-20.0, 5.0, 0.0], [-15.0, 5.0, 0.0]]},
    ],
}
_ex111 = [
    ["diam", 4.4, "face"],       # 0 Ø4.4 planner : gardé
    ["diam", 6.0, "face"],       # 1 nominal M6 -> supprimé (appel à la place)
    ["diam", 10.0, "face"],      # 2 gardé
    ["diam", 15.0, "face"],      # 3 gardé
    ["diam", 3.3, "coupe"],      # 4 foret M4 -> supprimé (jamais coté)
    ["lin", 5.0, "coupe", "X"],  # 5 segment : gardé
]
assert cp._cibles_suppression92(_PLAN111, _ex111) == [1, 4]

# Garde : un Ø5 attendu par le planner (contre-alésage) n'est pas le foret
_PLAN111b = dict(_PLAN111)
_PLAN111b["dimensions"] = list(_PLAN111["dimensions"]) + [
    {"kind": "diameter_profil", "axis": "X", "value_mm": 3.3}]
assert cp._cibles_suppression92(_PLAN111b, _ex111) == [1]
print("suppression foret/nominal §111 OK")

# ---------- c) mini-plan filetages : longueur M6 recalée ----------
_faces111 = {
    "cyl_0001": {"diameter_mm": 6.0, "radius_mm": 3.0,
                 "origin_mm": [0.0, 0.0, 0.0], "axis": [-1.0, 0.0, 0.0]},
    "cyl_0005": {"diameter_mm": 3.3, "radius_mm": 1.65,
                 "origin_mm": [-20.0, 0.0, 0.0], "axis": [-1.0, 0.0, 0.0]},
}
_mini111 = cp._plan_filetages111(_PLAN111, _faces111,
                                 [-20.0, -7.5, -7.5], [0.0, 7.5, 7.5])
assert _mini111 is not None
_kinds111 = [d["kind"] for d in _mini111["dimensions"]]
assert _kinds111 == ["thread", "thread", "thread_length"], _kinds111
_long111 = _mini111["dimensions"][-1]
assert _long111["value_mm"] == 3.0 and _long111["entities"] == ["cyl_0001"]
_pts111 = _long111["points_mm"]
# entrée = face d'extrémité du cylindre (x=0), longueur vers l'intérieur (x=-3)
assert _pts111[0][0] == 0.0 and _pts111[1][0] == -3.0, _pts111
assert abs(abs(_pts111[0][1]) + abs(_pts111[0][2])) == 3.0, _pts111  # sur la génératrice Ø6
assert cp._plan_filetages111({"dimensions": []}, _faces111, [0, 0, 0], [1, 1, 1]) is None
print("mini-plan filetages §111 OK")

# ---------- d) branchement natif-seul ----------
_appels111 = []
_orig111 = (cp._spike_autodim88, cp._supprime_redondantes92, cp.poser_cotes)
cp._spike_autodim88 = lambda m, v, j: j.append("spike")
cp._supprime_redondantes92 = lambda m, v, p, j, phase: (j.append("suppr"), 2)[1]
cp.poser_cotes = lambda *a, **k: _appels111.append((a, k))
try:
    _j111 = []
    _n111 = cp._natif_seul99(object(), [], _PLAN111, _j111, faces=_faces111,
                             bbox_min=[-20.0, -7.5, -7.5], bbox_max=[0.0, 7.5, 7.5],
                             sauvegarde=lambda: True)
    assert _n111 == 2 and _j111[0] == "spike" and _j111[1] == "suppr", _j111
    assert any(l.startswith("[filetages §111]") for l in _j111), _j111
    assert any(l.startswith("[extérieurs §113]") for l in _j111), _j111  # §113 : repose extérieurs
    assert any(l.startswith("[encombrements §113]") for l in _j111), _j111  # §113 : (20)/(Ø15) fictifs non cotés
    assert len(_appels111) == 3  # §111 filetages, §113 extérieurs, §113 parenthèses
    _a111, _k111 = _appels111[0]
    assert _k111.get("spike_autodim") is False and _k111.get("importer_model_items") is False
    assert [d["kind"] for d in _a111[2]["dimensions"]] == ["thread", "thread", "thread_length"]
    # faces absentes -> pas de repose (et la suppression reste sans douleur)
    _appels111.clear()
    _j111b = []
    cp._natif_seul99(object(), [], _PLAN111, _j111b, faces=None,
                     bbox_min=None, bbox_max=None, sauvegarde=lambda: True)
    assert _j111b == ["spike", "suppr"] and _appels111 == [], _j111b
finally:
    cp._spike_autodim88, cp._supprime_redondantes92, cp.poser_cotes = _orig111
print("branchement natif-seul §111 OK")

print("test_pose111 OK")
