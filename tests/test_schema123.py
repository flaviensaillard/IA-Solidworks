# -*- coding: utf-8 -*-
"""§123 : schéma DimXpert maison (schema_dimxpert.reconcilie).
Plan synthétique type test2 : tronçons Ø10 (s 0..5) et Ø15 (s 5..10),
Ø10 présent, Ø15 manquant, tronçon Ø10 en double, chanfrein et
filetage doublés. Attendu : doublons retirés, Ø15 synthétisé depuis
les génératrices opposées des variantes, rapport honnête.
Ordre des variantes §57 : rentré avant coin (source)."""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import schema_dimxpert as sd

_CYLS = {"cyl_0001": {"diameter_mm": 10.0}, "cyl_0002": {"diameter_mm": 15.0}}
_SEG_A = {"kind": "turned_segment", "axis": "X", "value_mm": 5.0,
          "label": "Tronçon Ø10 L5", "entities": ["cyl_0001"],
          "points_mm": [[0.0, 5.0, 0.0], [5.0, 5.0, 0.0]],
          "points_variantes_mm": [[[0.6, 5.0, 0.0], [4.4, 5.0, 0.0]],
                                  [[0.6, -5.0, 0.0], [4.4, -5.0, 0.0]],
                                  [[0.0, 5.0, 0.0], [5.0, 5.0, 0.0]],
                                  [[0.0, -5.0, 0.0], [5.0, -5.0, 0.0]]],
          "measure_dir_mm": [1.0, 0.0, 0.0]}
_SEG_B = {"kind": "turned_segment", "axis": "X", "value_mm": 5.0,
          "label": "Tronçon Ø15 L5", "entities": ["cyl_0002"],
          "points_mm": [[5.0, 7.5, 0.0], [10.0, 7.5, 0.0]],
          "points_variantes_mm": [[[5.6, 7.5, 0.0], [9.4, 7.5, 0.0]],
                                  [[5.6, -7.5, 0.0], [9.4, -7.5, 0.0]],
                                  [[5.0, 7.5, 0.0], [10.0, 7.5, 0.0]],
                                  [[5.0, -7.5, 0.0], [10.0, -7.5, 0.0]]],
          "measure_dir_mm": [1.0, 0.0, 0.0]}
_D10 = {"kind": "diameter_profil", "axis": "X", "value_mm": 10.0,
        "label": "Ø10", "entities": ["cyl_0001"],
        "points_mm": [[0.0, -5.0, 0.0], [0.0, 5.0, 0.0]],
        "measure_dir_mm": [1.0, 0.0, 0.0]}
_CH = {"kind": "chamfer", "value_mm": 4.4, "label": "Chanfrein Ø4,4x45",
       "entities": ["cone_1"]}
_TH = {"kind": "thread", "value_mm": 6.0, "label": "M6x1.0", "designation": "M6x1.0",
       "entities": ["cyl_0009"]}
_OV = {"kind": "overall", "axis": "Y", "value_mm": 33.0, "label": "33",  # ≠ Ø15 : ne couvre pas le tronçon B (§64)
       "entities": []}

_dims = [dict(_SEG_A), dict(_SEG_B), dict(_SEG_A, label="Tronçon Ø10 L5 (copie)"),
         dict(_D10), dict(_CH), dict(_CH), dict(_TH), dict(_TH), dict(_OV)]
_res = sd.reconcilie(_dims, _CYLS)
_out = _res["dimensions"]
_rap = _res["rapport"]

_segs = [d for d in _out if d["kind"] == "turned_segment"]
assert len(_segs) == 2, [d["label"] for d in _segs]  # doublon A retiré, B conservé
_diams = sorted(d["value_mm"] for d in _out if d["kind"] == "diameter_profil")
assert _diams == [10.0, 15.0], _diams  # Ø15 synthétisé
_d15 = [d for d in _out if d["kind"] == "diameter_profil" and d["value_mm"] == 15.0][0]
assert _d15["entities"] == ["cyl_0002"], _d15
assert len(_d15["points_mm"]) == 2 and "schéma §123" in _d15["label"], _d15
assert len([d for d in _out if d["kind"] == "chamfer"]) == 1
assert len([d for d in _out if d["kind"] == "thread"]) == 1
assert len([d for d in _out if d["kind"] == "overall"]) == 1  # hors schéma : intouché
assert len(_rap["doublons_retires"]) == 3, _rap  # segment A, chanfrein, filetage
assert _rap["cotes_ajoutees"], _rap
assert any("Schéma §123" in n for n in _res["notes"]), _res["notes"]
print("réconciliation schéma §123 OK")

# Manque sans géométrie synthétisable : signalé, jamais inventé.
_SEG_C = {"kind": "turned_segment", "axis": "X", "value_mm": 2.0,
          "label": "Tronçon Ø6 L2", "entities": ["cyl_0003"],
          "points_mm": [[10.0, 3.0, 0.0], [12.0, 3.0, 0.0]],
          "points_variantes_mm": [[[10.0, 3.0, 0.0], [12.0, 3.0, 0.0]]],
          "measure_dir_mm": [1.0, 0.0, 0.0]}
_res2 = sd.reconcilie([dict(_SEG_C)], {"cyl_0003": {"diameter_mm": 6.0}})
assert [d["kind"] for d in _res2["dimensions"]] == ["turned_segment"], _res2
assert _res2["rapport"]["features_sans_geometrie"], _res2["rapport"]
print("manque non synthétisable signalé OK")

# Ordre des variantes §57 : rentré avant le coin exact.
_src = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                         "cotation_plan.py"), encoding="utf-8").read()
_i = _src.find("def _variantes_axe57")
_seg = _src[_i:_i + 2200]
assert _seg.find("_ins57") < _seg.find("_pt_ax57(_s0, _r, _u)"), "rentré doit précéder le coin"
print("ordre variantes §123 OK")
print("OK")

# ---------- §124 : couverture filetage (pas de Ø synthétisé en double) ----------
_SEG_M6 = dict(_SEG_B, label="Tronçon Ø6 L2", value_mm=2.0, entities=["cyl_boss"],
               points_mm=[[5.0, 3.0, 0.0], [7.0, 3.0, 0.0]],
               points_variantes_mm=[[[5.0, 3.0, 0.0], [7.0, 3.0, 0.0]],
                                    [[5.0, -3.0, 0.0], [7.0, -3.0, 0.0]]])
_TH_M6 = {"kind": "thread", "value_mm": 6.0, "label": "M6x1.0 (prof. 3)",
          "designation": "M6x1.0", "nominal_mm": 6.0, "entities": ["cyl_boss"]}
_SEG_D33 = dict(_SEG_A, label="Tronçon intérieur Ø3.3 L5", entities=["cyl_drill"],
                section_only=True,
                points_mm=[[0.0, 1.65, 0.0], [5.0, 1.65, 0.0]],
                points_variantes_mm=[[[0.0, 1.65, 0.0], [5.0, 1.65, 0.0]],
                                     [[0.0, -1.65, 0.0], [5.0, -1.65, 0.0]]])
_TH_M4 = {"kind": "thread", "value_mm": 4.0, "label": "M4x0.7 prof. 8",
          "designation": "M4x0.7", "nominal_mm": 4.0, "entities": ["cyl_drill"]}
_res124 = sd.reconcilie([dict(_SEG_M6), dict(_TH_M6), dict(_SEG_D33), dict(_TH_M4)],
                       {"cyl_boss": {"diameter_mm": 6.0}, "cyl_drill": {"diameter_mm": 3.3}})
assert not [d for d in _res124["dimensions"] if d["kind"] == "diameter_profil"], _res124["dimensions"]
assert not _res124["rapport"]["cotes_ajoutees"], _res124["rapport"]
print("couverture filetage §124 OK")

# ---------- §127 : tronçon intérieur couvert par le taraudage ----------
_res127 = sd.reconcilie([dict(_SEG_D33), dict(_TH_M4)],
                        {"cyl_drill": {"diameter_mm": 3.3}})
assert not [d for d in _res127["dimensions"] if d["kind"] == "turned_segment"], _res127["dimensions"]
assert any("couverte par l'appel de taraudage" in x for x in _res127["rapport"]["doublons_retires"]), _res127["rapport"]
# Sans recoupement d'entités, le tronçon intérieur est conservé.
_res127b = sd.reconcilie([dict(_SEG_D33), dict(_TH_M4, entities=["autre_face"])],
                         {"cyl_drill": {"diameter_mm": 3.3}})
assert [d["kind"] for d in _res127b["dimensions"]].count("turned_segment") == 1, _res127b["dimensions"]
print("tronçon intérieur couvert §127 OK")
