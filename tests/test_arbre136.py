# -*- coding: utf-8 -*-
"""§136 Phase B (workflow arbre de création) : le planner lit les
faits de l'arbre (feature_tree §134/§135) — désignation/profondeur
filetage prioritaires, filetage arbre-seul AJOUTÉ au plan (le M4 du
trou V133), intentions chanfrein/congé jointes, repli B-Rep intact
sans arbre. Données synthétiques minimales façon pièce test 2."""
import math, os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import arbre_modele as arb
import cotation_plan as cplan

_rac = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_src = open(os.path.join(_rac, "cotation_plan.py"), encoding="utf-8").read()
assert "arbre_modele" in _src and "arbre_faits" in _src and "source_arbre" in _src

# --- A) lecteur : parsing + faits ---
assert arb.parse_designation("M6x1.0") == {"kind": "M", "nominal_mm": 6.0, "pitch_mm": 1.0, "designation": "M6x1.0"}
_d = arb.parse_designation("Trou taraudé M4x0.7")
assert _d["designation"] == "M4x0.7" and _d["nominal_mm"] == 4.0 and _d["pitch_mm"] == 0.7, _d
assert arb.parse_designation("") == {} and arb.parse_designation("rib159") == {}


def _cyl(fid, diam, src, z0, src_type="Revolution"):
    return {"face_id": fid, "diameter_mm": diam, "radius_mm": diam / 2.0,
            "axis": [0.0, 0.0, 1.0], "origin_mm": [0.0, 0.0, z0],
            "source_feature_name": src, "source_feature_type": src_type,
            "face_box_size_mm": [diam, diam, 5.0]}


def _tree():
    return [
      {"name": "Révolution1", "type": "Revolution", "params": {}, "display_dimensions": [],
       "subfeatures": [{"name": "Représentation de filetage1", "type": "CosmeticThread",
          "params": {"ThreadCallout": "M6x1.0", "BlindDepth_mm": 3.0, "Diameter_mm": 4.891,
                     "EndCondition": 0, "DiameterType": 3},
          "display_dimensions": []}]},
      {"name": "Chanfrein1", "type": "Chamfer",
       "params": {"Distance_mm": 0.8, "Angle_deg": 45.0, "ChamferType": 1},
       "display_dimensions": [{"name": "D1", "full_name": "D1@Chanfrein1", "system_value": 0.0008, "type2": None},
                              {"name": "D2", "full_name": "D2@Chanfrein1", "system_value": 0.78539816339745, "type2": None}]},
      {"name": "Congé1", "type": "Fillet", "params": {},
       "display_dimensions": [{"name": "D1", "full_name": "D1@Congé1", "system_value": 0.001, "type2": None}]},
      {"name": "Trou taraudé M4x0.71", "type": "HoleWzd",
       "params": {"ThreadDepth_mm": 8.0, "EndCondition": 0}, "display_dimensions": [],
       "subfeatures": [
          {"name": "Esquisse3", "type": "ProfileFeature", "params": {},
           "display_dimensions": [
              {"name": "Diamètre du trou pour taraudage", "full_name": "Diamètre du trou pour taraudage@Esquisse3", "system_value": 0.0033, "type2": None},
              {"name": "Profondeur du trou pour taraudage", "full_name": "Profondeur du trou pour taraudage@Esquisse3", "system_value": 0.0115, "type2": None},
              {"name": "Angle de pointe", "full_name": "Angle de pointe@Esquisse3", "system_value": 2.059488517353309, "type2": None}]},
          {"name": "Filetage de perçage1", "type": "CosmeticThread",
           "params": {"ThreadCallout": "Trou taraudé M4x0.7", "BlindDepth_mm": 8.0, "Diameter_mm": 4.0},
           "display_dimensions": []}]},
      {"name": "Esquisse1", "type": "ProfileFeature", "params": {}, "display_dimensions": [],
       "sketch": {"dimensions": [{"name": "D6", "full_name": "D6@Esquisse1", "system_value": 0.015,
                                  "type2": 14, "driven_state": 0}], "dimension_source": "GetDimensions"}},
    ]


def _data(cosmetic_old, tree):
    return {"drawing_file_name": "synth.SLDDRW",
      "model_geometry_evidence": {
        "model_file_name": "synth.Part",
        "bounding_box": {"size_xyz_mm": [15.0, 15.0, 20.0],
                         "min_mm": [-7.5, -7.5, 0.0], "max_mm": [7.5, 7.5, 20.0]},
        "cylindrical_faces": [_cyl("f15", 15.0, "Révolution1", 2.5),
                              _cyl("f10", 10.0, "Révolution1", 7.5),
                              _cyl("f6", 6.0, "Révolution1", 12.0),
                              _cyl("f33", 3.3, "Trou taraudé M4x0.71", 16.0, "HoleWzd")],
        "planar_faces": [],
        "conical_faces": [{"face_id": "fc1", "axis": [0.0, 0.0, 1.0],
                           "half_angle_rad": math.pi / 4, "reference_radius_mm": 3.0,
                           "face_box_size_mm": [6.0, 6.0, 0.8],
                           "source_feature_type": "Chamfer", "source_feature_name": "Chanfrein1",
                           "origin_mm": [0, 0, 10]}],
        "toroidal_faces": [{"face_id": "ft1", "minor_radius_mm": 1.0,
                            "axis": [0.0, 0.0, 1.0], "origin_mm": [0, 0, 20]}],
        "model_cosmetic_threads": cosmetic_old,
        "feature_tree": tree,
        "is_weldment": False}}


_faits = arb.faits_arbre(_data([], _tree()))
assert _faits["present"] and _faits["feature_count"] == 5, _faits
_thr = {t["designation"]: t for t in _faits["threads"]}
assert _thr["M6x1.0"]["depth_mm"] == 3.0 and _thr["M6x1.0"]["interne"] is False, _thr
assert _thr["M6x1.0"]["pitch_mm"] == 1.0 and _thr["M6x1.0"]["nominal_mm"] == 6.0
assert _thr["M4x0.7"]["depth_mm"] == 8.0 and _thr["M4x0.7"]["interne"] is True, _thr
assert _thr["M4x0.7"]["drill_diameter_mm"] == 3.3 and _thr["M4x0.7"]["drill_depth_mm"] == 11.5, _thr
assert abs(_thr["M4x0.7"]["drill_point_deg"] - 118.0) < 0.01, _thr
assert _faits["chamfers"][0]["distance_mm"] == 0.8 and abs(_faits["chamfers"][0]["angle_deg"] - 45.0) < 0.01
assert _faits["fillets"][0]["radius_mm"] == 1.0
assert _faits["sketches"]["Esquisse1"][0]["value_mm"] == 15.0 and _faits["sketches"]["Esquisse1"][0]["type2"] == 14
print("A lecteur arbre OK")

# --- B) planner : arbre seul -> filetages ajoutés ; chanfrein/congé joints ---
_plan = cplan.build_cotation_plan(_data([], _tree()))
_thrds = [d for d in _plan["dimensions"] if d["kind"] == "thread"]
assert [d["designation"] for d in _thrds] == ["M6x1.0", "M4x0.7"], _thrds
assert _thrds[0]["depth_mm"] == 3.0 and _thrds[0]["interne"] is False and _thrds[0]["source_arbre"]
assert _thrds[1]["depth_mm"] == 8.0 and _thrds[1]["interne"] is True and _thrds[1]["profondeur_en_longueur"] is True
assert _thrds[1]["drill_diameter_mm"] == 3.3
_ch = [d for d in _plan["dimensions"] if d["kind"] == "chamfer"][0]
assert _ch["intention_distance_mm"] == 0.8 and abs(_ch["intention_angle_deg"] - 45.0) < 0.01, _ch
assert _ch["designation"] == "0.8 × 45°" and _ch["mouth_diameter_mm"] == 4.4, _ch  # §149 : jambe×angle (fini Ø<embouchure>)
_r = [d for d in _plan["dimensions"] if d["kind"] == "radius"][0]
assert _r["rayon_arbre_mm"] == 1.0 and _r["source_arbre"] == "Congé1", _r
assert _plan["arbre_faits"]["threads"] and len(_plan["arbre_faits"]["threads"]) == 2
print("B planner arbre-seul OK")

# --- C) planner : cosmetic B-Rep faux (2,5) corrigé par l'arbre (3,0) ---
_old = [{"designation_raw": "M6x1.0", "blind_depth_mm": 2.5, "end_condition": 0,
         "parent_feature_name": "Révolution1", "parent_feature_type": "Revolution",
         "diameter_mm": 4.891, "face_id": "f6"}]
_plan2 = cplan.build_cotation_plan(_data(_old, _tree()))
_m6 = [d for d in _plan2["dimensions"] if d["kind"] == "thread" and d["designation"] == "M6x1.0"][0]
assert _m6["depth_mm"] == 3.0 and _m6["source_arbre"], _m6       # l'arbre prime
assert any(d["designation"] == "M4x0.7" for d in _plan2["dimensions"] if d["kind"] == "thread")  # ajouté
print("C priorité arbre OK")

# --- D) sans arbre : repli B-Rep strictement inchangé ---
_plan3 = cplan.build_cotation_plan(_data(_old, []))
_m6b = [d for d in _plan3["dimensions"] if d["kind"] == "thread" and d["designation"] == "M6x1.0"][0]
assert _m6b["depth_mm"] == 2.5 and "source_arbre" not in _m6b, _m6b
assert not any(d["designation"] == "M4x0.7" for d in _plan3["dimensions"] if d["kind"] == "thread")
assert arb.faits_arbre({})["present"] is False
print("D repli sans arbre OK")
print("§136 Phase B : lecteur arbre + priorité planner + ajout filetage arbre + replis OK")
print("OK")
