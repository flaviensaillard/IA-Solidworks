# -*- coding: utf-8 -*-
"""§137 Phase C (workflow arbre, étapes 6-7 + chanfrein) :
- chanfrein interne détecté géométriquement (adjacent petit rayon
  sous enveloppe extérieure) -> pose coupe d'abord (§113) ;
- repli Ø chanfrein essayé PAR VUE à la pose (avant : vue[0] seule) ;
- clôture de chaînes planner : encombrement absent -> parenthèses,
  audits de couverture sans invention ; overall « (Ø15) » classé diam. """
import math, os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import cotation_plan as cplan
import cotation_pose as cpose

_rac = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_src = open(os.path.join(_rac, "cotation_pose.py"), encoding="utf-8").read()
assert '_doctrine_vues(_vues_contenant(face.get("axis")), bool(cote.get("interne"))' in _src, "doctrine chanfrein interne (§137)"
assert "for _vue_fb137 in _vues_ch113" in _src and "_fb_ok137" in _src, "repli chanfrein par vue (§137)"
assert cpose._classe_cote85({"kind": "overall", "texte_all": "(Ø15)"}) == "diam"
assert cpose._classe_cote85({"kind": "overall", "texte_all": "(20)"}) == "lin"
print("A gardes pose chanfrein/parenthèses OK")

# --- B) détecteur interne chanfrein (géométrie façon test2, axe X) ---
_cone = {"origin_mm": [-0.8, 0.0, 0.0], "face_box_size_mm": [0.8, 6.0, 6.0],
         "reference_radius_mm": 3.0, "half_angle_rad": math.pi / 4}
_cyl44 = {"radius_mm": 2.2, "diameter_mm": 4.4, "origin_mm": [0.0, 0.0, 0.0],
          "face_box_size_mm": [2.0, 4.4, 4.4]}
_cyl6 = {"radius_mm": 3.0, "diameter_mm": 6.0, "origin_mm": [0.0, 0.0, 0.0],
         "face_box_size_mm": [7.2, 6.0, 6.0]}
_bornes = [-20.0, -15.0, -10.0, -8.0, 0.0]
_Ro = [1.65, 3.0, 2.2, 3.0]
assert cplan._chamfer_interne137(_cone, [_cyl6, _cyl44], _Ro, _bornes, (1.0, 0.0, 0.0), 0, -20.0, 0.0) is True
# sans le cylindre d'alésage adjacent : pas d'interne
assert cplan._chamfer_interne137(_cone, [_cyl6], _Ro, _bornes, (1.0, 0.0, 0.0), 0, -20.0, 0.0) is False
# chanfrein externe d'épaulement : petit rayon = le cylindre extérieur (== Ro)
_cone_ext = {"origin_mm": [5.0, 0.0, 0.0], "face_box_size_mm": [0.8, 15.0, 15.0],
             "reference_radius_mm": 7.5, "half_angle_rad": math.pi / 4}
_cyl10 = {"radius_mm": 5.0, "diameter_mm": 10.0, "origin_mm": [0.0, 0.0, 0.0],
          "face_box_size_mm": [5.8, 10.0, 10.0]}
_Ro_ext = [5.0, 7.5]
assert cplan._chamfer_interne137(_cone_ext, [_cyl10], _Ro_ext, [0.0, 5.0, 10.0],
                                 (1.0, 0.0, 0.0), 0, 0.0, 10.0) is False
print("B détecteur interne chanfrein OK")

# --- C) clôture de chaînes : parenthèses + audits ---
_dims = [{"kind": "overall", "axis": "X", "value_mm": 20.0, "label": "20"},
         {"kind": "overall", "axis": "Y", "value_mm": 15.0, "label": "Ø15", "texte_all": "Ø15"}]
_out, _notes = cplan._cloture_chaines137(_dims, {"X": 20.0, "Y": 15.0, "Z": 15.0}, "Y")
assert not any(d.get("parentheses") for d in _out), _out  # Z=15 déjà couvert par Y (pièce ronde)
_out, _notes = cplan._cloture_chaines137(_dims, {"X": 20.0, "Y": 15.0, "Z": 9.0}, "Y")
_z = [d for d in _out if d.get("axis") == "Z"][0]
assert _z["parentheses"] is True and _z["label"] == "(9)" and _z["texte_all"] == "(9)", _z
assert any("parenthèses" in n for n in _notes)
_out, _notes = cplan._cloture_chaines137([], {"X": 20.0, "Y": 15.0, "Z": 9.0}, "Y")
assert [d["label"] for d in _out] == ["(20)", "(Ø15)", "(9)"], _out  # tout synthétisé = parenthésé ; Ø sur l'axe diamétral seul

_seg = {"kind": "turned_segment", "axis": "X", "value_mm": 5.0, "label": "Tronçon Ø10 L5"}
_out, _notes = cplan._cloture_chaines137([dict(_seg)], {"X": 20.0})
assert any("Ø10" in n for n in _notes), _notes  # audit honnête, rien d'inventé
_out, _notes = cplan._cloture_chaines137(
    [dict(_seg), {"kind": "diameter_profil", "axis": "X", "value_mm": 10.0, "label": "Ø10"}],
    {"X": 20.0})
assert not any("Chaîne tournée" in n for n in _notes), _notes

_out, _notes = cplan._cloture_chaines137(
    [{"kind": "thread", "designation": "M6x1.0", "nominal_mm": 6.0, "depth_mm": 3.0,
      "interne": False, "traversant": False}], {"X": 20.0})
assert any("Longueur du filetage extérieur M6x1.0" in n for n in _notes), _notes
_out, _notes = cplan._cloture_chaines137(
    [{"kind": "thread", "designation": "M6x1.0", "nominal_mm": 6.0, "depth_mm": 3.0,
      "interne": False, "traversant": False},
     {"kind": "thread_length", "value_mm": 3.0, "label": "Longueur filetage M6x1.0 3"}], {"X": 20.0})
assert not any("Longueur du filetage" in n for n in _notes), _notes
_out, _notes = cplan._cloture_chaines137(
    [{"kind": "thread", "designation": "M4x0.7", "nominal_mm": 4.0, "depth_mm": 8.0,
      "interne": True, "traversant": False}], {"X": 20.0})
assert not any("Longueur du filetage" in n for n in _notes), _notes  # interne : axiale de pose §132
print("C clôture de chaînes OK")
print("§137 Phase C : chanfrein interne + repli par vue + clôture/parenthèses OK")
print("OK")
