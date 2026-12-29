# -*- coding: utf-8 -*-
"""§134 Phase A (workflow arbre de création, validé utilisateur) :
l'extraction dump l'arbre de features du modèle en lecture seule —
définitions (Depth/Diameter -> mm, angles -> degrés), cotes affichées
des features, cotes des esquisses (GetDimensions), sous-features.
Test sur faux arbre COM (aucun SolidWorks)."""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import solidworks_model_geometry as mg

_rac = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_src = open(os.path.join(_rac, "solidworks_model_geometry.py"), encoding="utf-8").read()
assert '"feature_tree": feature_tree' in _src and '"1.6.0"' in _src
assert "def _extract_feature_tree" in _src


class _FakeDim:
    def __init__(self, name, full, value, type2=1, driven=0):
        self.Name = name
        self.FullName = full
        self.SystemValue = value
        self.Type2 = type2
        self.DrivenState = driven


class _FakeDisplay:
    def __init__(self, dim):
        self._dim = dim
    def GetDimension2(self, idx):
        return self._dim


class _FakeSketch:
    def __init__(self, dims):
        self._dims = dims
    def GetDimensions(self):
        return list(self._dims)
    def GetSketchPointsCount2(self):
        return 7
    def GetSegmentCount2(self):
        return 5


class _FakeDefn:
    Depth = 0.005
    Diameter = 0.006
    EndCondition = 1
    Angle = 1.5707963


class _FakeFeat:
    def __init__(self, name, type_name, defn=None, sketch=None, subs=(), nxt=None, disp=None):
        self.Name = name
        self._type = type_name
        self._defn = defn
        self._sketch = sketch
        self._subs = list(subs)
        self._next = nxt
        self._disp = disp
        self.IsSuppressed = False
    def GetTypeName2(self):
        return self._type
    def GetDefinition(self):
        return self._defn
    def GetSpecificFeature2(self):
        return self._sketch
    def GetFirstSubFeature(self):
        return self._subs[0] if self._subs else None
    def GetNextSubFeature(self, sub):
        i = self._subs.index(sub)
        return self._subs[i + 1] if i + 1 < len(self._subs) else None
    def GetNextFeature(self):
        return self._next
    def GetFirstDisplayDimension(self):
        return self._disp
    def GetNextDisplayDimension(self, dd):
        return None


class _FakeDoc:
    def __init__(self, first):
        self.FirstFeature = first


_sub = _FakeFeat("Filetage cosmétique M6", "CosmeticThread", defn=_FakeDefn())
_sketch_dims = [_FakeDim("D1", "D1@Esquisse1", 0.010), _FakeDim("D2", "D2@Esquisse1", 0.005, type2=2)]
_f2 = _FakeFeat("Révolution1", "Revolution", defn=_FakeDefn(),
                disp=_FakeDisplay(_FakeDim("D1", "D1@Révolution1", 0.020)))
_f1 = _FakeFeat("Esquisse1", "Sketch", sketch=_FakeSketch(_sketch_dims), nxt=_f2)
_f3 = _FakeFeat("Boss-Extrude1", "Extrude", defn=_FakeDefn(), subs=[_sub])
_f2._next = _f3

_arbre = mg._extract_feature_tree(_FakeDoc(_f1), [], typed=lambda obj, iface=None: obj)
assert [f["name"] for f in _arbre] == ["Esquisse1", "Révolution1", "Boss-Extrude1"], _arbre

_esk = _arbre[0]["sketch"]
assert _esk["dimension_source"] == "GetDimensions", _esk
assert [d["system_value"] for d in _esk["dimensions"]] == [0.010, 0.005], _esk
assert _esk["dimensions"][0]["name"] == "D1" and _esk["dimensions"][1]["type2"] == 2
assert _esk["point_count"] == 7 and _esk["segment_count"] == 5

_params = _arbre[1]["params"]
assert _params["Depth_mm"] == 5.0 and _params["Diameter_mm"] == 6.0, _params
assert abs(_params["Angle_deg"] - 90.0) < 0.01, _params
assert _params["EndCondition"] == 1

_dd = _arbre[1]["display_dimensions"]
assert len(_dd) == 1 and _dd[0]["full_name"] == "D1@Révolution1" and _dd[0]["system_value"] == 0.020, _dd

_subs = _arbre[2]["subfeatures"]
assert len(_subs) == 1 and _subs[0]["type"] == "CosmeticThread", _subs
assert _subs[0]["params"]["Depth_mm"] == 5.0

print("§134 Phase A : arbre de features (définitions, cotes affichées, esquisses, sous-features) OK")
print("OK")
