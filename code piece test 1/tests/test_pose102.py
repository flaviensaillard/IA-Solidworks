# -*- coding: utf-8 -*-
"""§102 : les faces planes du profilé sont enfin marquées
(is_from_profile_feature) par l'extracteur — le planner enregistre les
positions des faces de section des deux extrêmes, et la suppression
retire les cumulées natives correspondantes (terrain test1 : 21, 119...)."""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import solidworks_model_geometry as mgmod
import cotation_plan as cplan
import cotation_pose as cp

cp._pause = lambda s=0.25: None
cp._clear = lambda m: None

# ---------- a) extracteur : une face plane WeldMemberFeat est marquée ----------
class _FeatProfil:
    Name = "IPE 1201"

    def GetTypeName2(self):
        return "WeldMemberFeat"


class _FeatAutre:
    Name = "Extru1"

    def GetTypeName2(self):
        return "Extrude"


class _SurfPlane:
    PlaneParams = [0.0, 1.0, 0.0, 0.01, 0.021, 0.0]  # mètres (normale +Y)

    def IsPlane(self):
        return True

    def IsCylinder(self):
        return False


class _FacePlane:
    _feat = _FeatProfil()

    def GetSurface(self):
        return _SurfPlane()

    def GetArea(self):
        return 0.001

    def GetFeature(self):
        return self._feat


class _Corps:
    def GetFaces(self):
        return [_FacePlane()]


class _Doc:
    def GetBodies2(self, *a):
        return [_Corps()]


_cyl, _pln, _con, _tor = mgmod._extract_brep_faces(_Doc(), [])
assert len(_pln) == 1, _pln
assert _pln[0]["is_from_profile_feature"] is True, _pln
assert _pln[0]["source_feature_type"] == "WeldMemberFeat", _pln
assert _pln[0]["source_feature_name"] == "IPE 1201", _pln
_FacePlane._feat = _FeatAutre()
_cyl, _pln, _con, _tor = mgmod._extract_brep_faces(_Doc(), [])
assert _pln[0]["is_from_profile_feature"] is False, _pln
print("extracteur planes profilé §102 OK")

# ---------- b) helper planner : positions des deux extrêmes + rayons ----------
_lo = {0: "X", 1: "Y", 2: "Z"}
_planes102 = [
    {"normal": [0, 1, 0], "origin_mm": [0, 21.0, 0], "is_from_profile_feature": True},
    {"normal": [0, 1, 0], "origin_mm": [0, 119.0, 0], "is_from_profile_feature": True},
    {"normal": [1, 0, 0], "origin_mm": [50.0, 0, 0], "is_from_profile_feature": True},
    {"normal": [0, 0, 1], "origin_mm": [0, 0, 9.0], "is_from_profile_feature": True},
    {"normal": [0, 1, 0], "origin_mm": [0, 33.0, 0], "is_from_profile_feature": False},
]
_cyl102 = [{"axis": [1, 0, 0], "radius_mm": 12.0, "is_from_profile_feature": True}]
_vals = cplan._valeurs_section102(_planes102, _cyl102, _lo,
                                  [0, 0, 0], [210.0, 140.0, 65.0], "X")
_pos_y = sorted(v["value_mm"] for v in _vals
                if v["kind"] == "position" and v["axis"] == "Y")
assert _pos_y == [21.0, 70.0, 119.0, 140.0], _vals  # §103 : + milieu de boîte (70) et max
assert all(v["axis"] != "X" for v in _vals if v["kind"] == "position"), _vals
assert any(v["kind"] == "position" and v["axis"] == "Z" and v["value_mm"] == 9.0
           for v in _vals), _vals
assert any(v["kind"] == "position" and v["axis"] == "Z" and v["value_mm"] == 56.0
           for v in _vals), _vals  # 65 - 9 depuis l'autre extrême
assert any(v["kind"] == "radius" and v["value_mm"] == 12.0 for v in _vals), _vals
assert all(v["value_mm"] != 33.0 for v in _vals), _vals  # face non profilé ignorée
print("helper planner §102 OK")

# ---------- c) suppression : les positions de section sont purgées ----------
_PLAN102 = {"dimensions": [
    {"kind": "overall", "axis": "X", "value_mm": 210.0},
], "profile_section_dims": [
    {"kind": "position", "axis": "Y", "value_mm": 119.0},
    {"kind": "position", "axis": "Y", "value_mm": 21.0},
]}
_c = cp._cibles_suppression92(_PLAN102, [["lin", 119.0, "V1"],
                                         ["lin", 21.0, "V1"],
                                         ["lin", 210.0, "V1"]])
assert _c == [0, 1], _c  # 210 (encombrement gardé, axe incomplet) conservé
print("suppression positions profilé §102 OK")

print("test_pose102 OK")
