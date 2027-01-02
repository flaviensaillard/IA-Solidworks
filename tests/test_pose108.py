# -*- coding: utf-8 -*-
"""§108 (décision utilisateur) : l'épaisseur/largeur de section d'un
profilé standard (65 d'un UPE 140) n'est PAS cotée (la désignation
définit la section, §72) et l'analyseur ne réclame plus les
encombrements des axes de SECTION dès qu'un profilé standard est
détecté — même sans bulle sur le plan (natif-seul §99). L'axe du
profilé (longueur de coupe, 210) reste exigé."""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import analyze_drawing as az


def _donnees108(avec_profil_cyl=True, cotes=None):
    _cyl = ([{"axis": [-1.0, 0.0, 0.0], "radius_mm": 12.0, "diameter_mm": 24.0,
              "is_from_profile_feature": True, "source_feature_type": "WeldMemberFeat"}]
            if avec_profil_cyl else [])
    return {
        "dimensions": cotes or [],
        "notes": [],
        "annotation_view_evidence": [{"annotations": []}],
        "model_geometry_evidence": {
            "is_weldment": True,
            "profile_names": ["Poutrelle upe 140(1)"],
            "bounding_box": {"size_xyz_mm": [210.0, 65.0, 140.0],
                             "size_sorted_desc_mm": [210.0, 140.0, 65.0],
                             "min_mm": [-105.0, 0.0, -70.0],
                             "max_mm": [105.0, 65.0, 70.0]},
            "cylindrical_faces": _cyl,
            "planar_faces": [],
        },
    }


_rep = az.analyze_drawing(_donnees108())
_regles = [(f.get("rule"), str(f.get("message") or "")) for f in _rep["findings"]]
_bbox = [m for (r, m) in _regles if r in ("BBOX_DIM_MISSING", "BBOX_POSSIBLE_SUM")]
assert any("210.00" in m for m in _bbox), _rep["findings"]          # longueur exigée
assert not any("65.00" in m for m in _bbox), _rep["findings"]       # section : silence
assert not any("140.00" in m for m in _bbox), _rep["findings"]      # section : silence
assert any(r == "PROFILE_NAME_MISSING" for (r, _m) in _regles), _regles  # bulle : toujours réclamée
print("section silencieuse §108 OK")

# sans cylindre de profilé marqué : axe indéterminable -> comportement §86 inchangé
_rep2 = az.analyze_drawing(_donnees108(avec_profil_cyl=False))
_bbox2 = [str(f.get("message") or "") for f in _rep2["findings"]
          if f.get("rule") == "BBOX_DIM_MISSING"]
assert any("65.00" in m for m in _bbox2), _rep2["findings"]
print("repli §86 sans axe profilé OK")

print("test_pose108 OK")
