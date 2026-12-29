# -*- coding: utf-8 -*-
"""§114 : terrain test2 post-§113 — la doctrine extérieure se heurte
à la vue extérieure de profil : les Ø/R/chanfrein y sont des
silhouettes (Ø8,80 lu pour le chanfrein Ø4,4, journal-6), les
linéaires y passent (tronçon 2, (20)). Sans VUE AXIALE regardant
le long de l'axe, les cotes Ø extérieures ont leur place en coupe
(standard tournage : Ø entre génératrices en coupe longitudinale) ;
la suppression doctrine ne vise les Ø/R/chanfrein en coupe que si
une vue axiale permet de les reposer hors coupe. Les linéaires
restent hors coupe sans condition.
Notes : le mode strict laissait des orphelines hors feuille
(relecture hors contour + suppression inefficace) -> centre_vue
SANS SetPosition (note née au centre de la vue zoomée, visible).
Analyseur : un hors-tout entre parenthèses couvre en référence."""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import cotation_pose as cp
import analyze_drawing as az

cp._pause = lambda s=0.25: None
cp._clear = lambda m: None

_PLAN114 = {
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
        {"kind": "turned_segment", "axis": "X", "value_mm": 5.0,
         "section_only": True, "label": "Tronçon intérieur Ø6 L5",
         "points_mm": [[-15.0, 3.0, 0.0], [-20.0, 3.0, 0.0]]},
    ],
}
_COUPE114 = {"Vue en coupe A-A"}
_ex114 = [
    ["diam", 10.0, "Vue en coupe A-A"],    # 0 Ø extérieur en coupe
    ["radius", 1.0, "Vue en coupe A-A"],   # 1 R extérieur en coupe
    ["chamfer", 2356.19, "Vue en coupe A-A"],  # 2 chanfrein en coupe
    ["lin", 15.0, "Vue en coupe A-A", "X"],    # 3 linéaire extérieure en coupe
]

# ---------- a) suppression doctrine Ø : conditionnée à la vue axiale ----------
_sans114 = cp._cibles_suppression92(
    _PLAN114, _ex114, natif_seul=True, coupe_noms=_COUPE114,
    hors_coupe=True, face_axiale=False)
assert _sans114 == [3], _sans114  # seul le linéaire sort de la coupe
_avec114 = cp._cibles_suppression92(
    _PLAN114, _ex114, natif_seul=True, coupe_noms=_COUPE114,
    hors_coupe=True, face_axiale=True)
assert _avec114 == [0, 1, 2, 3], _avec114
print("doctrine Ø conditionnée vue axiale §114 OK")

# ---------- b) note centre_vue : aucun SetPosition ----------
class _FakeAnn114:
    def __init__(self): self.setpos = []
    def SetPosition(self, x, y, z): self.setpos.append((x, y, z))
    def GetPosition(self): return (0.1, 0.1, 0.0)  # dans le contour 0..500 mm

class _FakeNote114:
    def __init__(self, ann): self.ann = ann
    def GetAnnotation(self): return self.ann

class _FakeModel114:
    def __init__(self):
        self.ann = _FakeAnn114(); self.notes = []
    def InsertNote(self, txt):
        self.notes.append(txt)
        return _FakeNote114(self.ann)
    def ClearSelection2(self, a): pass
    def ActivateView(self, nom): pass
    def ViewZoomTo2(self, *a): pass

_VUE114 = {"nom": "Vue en coupe A-A",
           "mtv": [1, 0, 0, 0, 1, 0, 0, 0, 1, 0.2, 0.2, 0.0, 1.0],
           "mtv_directe": True, "dir": (0.0, 0.0, 1.0),
           "outline_mm": (0.0, 0.0, 500.0, 500.0), "vue_xform": [0, 0, 1]}
_m114 = _FakeModel114()
_ok114 = cp._note_texte(_m114, _VUE114, (0, 0, 0), "M4x0,7, prof. 8", centre_vue=True)
assert _ok114 is True, _ok114
# §118 : le centre_vue place EXPLICITEMENT (cible bornée dans le
# contour) puis relit — l'hypothèse §114 « née au centre écran » a
# produit des notes empilées hors vues au terrain journal-8.
assert _m114.notes == ["M4x0,7, prof. 8"] and len(_m114.ann.setpos) == 1, (
    _m114.notes, _m114.ann.setpos)
_sx114, _sy114, _sz114 = _m114.ann.setpos[0]
assert 0.01 <= _sx114 <= 0.49 and 0.01 <= _sy114 <= 0.49 and _sz114 == 0.0, _m114.ann.setpos
print("note centre_vue placée et relue §118 OK")

# ---------- c) analyseur : (20) couvre en référence ----------
def _donnees114(avec_paren=True):
    _dims = [{"system_value": 0.005}, {"system_value": 0.015}]
    if avec_paren:
        _dims.append({"system_value": 0.020,
                      "display_text_parts": {"prefix": "(", "suffix": ")"}})
    return {
        "dimensions": _dims,
        "notes": [],
        "annotation_view_evidence": [{"annotations": []}],
        "model_geometry_evidence": {
            "bounding_box": {"size_xyz_mm": [20.0, 15.0, 15.0],
                             "size_sorted_desc_mm": [20.0, 15.0, 15.0],
                             "min_mm": [0.0, 0.0, 0.0],
                             "max_mm": [20.0, 15.0, 15.0]},
            "cylindrical_faces": [],
            "planar_faces": [],
        },
    }

_rep114 = az.analyze_drawing(_donnees114(True))
_regles114 = [(f.get("rule"), str(f.get("message") or "")) for f in _rep114["findings"]]
assert any(r == "BBOX_COVERED_BY_REFERENCE" and "20.00" in m for r, m in _regles114), _regles114
assert not any(r == "BBOX_DIM_MISSING" and "20.00" in m for r, m in _regles114), _regles114
_rep114b = az.analyze_drawing(_donnees114(False))
_regles114b = [(f.get("rule"), str(f.get("message") or "")) for f in _rep114b["findings"]]
assert not any(r == "BBOX_COVERED_BY_REFERENCE" for r, _m in _regles114b), _regles114b
print("analyseur hors-tout parenthésé §114 OK")
print("OK")
