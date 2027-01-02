# -*- coding: utf-8 -*-
"""§134 Phase A (workflow arbre de création) + correctifs §135 terrain
test2 : dump lecture seule de l'arbre — listes BLANCHES par interface
(plus de Diameter_mm=3000 parasite sur Révolution), esquisses
'ProfileFeature' détectées (Type2/driven présents), cotes affichées,
sous-features filetage. Faux arbre COM, aucun SolidWorks requis."""
import copy, sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import solidworks_model_geometry as mg

_rac = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_src = open(os.path.join(_rac, "solidworks_model_geometry.py"), encoding="utf-8").read()
assert '"feature_tree": feature_tree' in _src and '"1.6.0"' in _src
assert "def _extract_feature_tree" in _src and "_IFACE_PROPS134" in _src
assert "_params_definition134" not in _src  # §135 : sac générique supprimé


def _typed(obj, iface=None):
    """Fausse fabrique typée : copie distincte si l'interface est
    déclarée sur l'objet, None sinon (comme un QI raté)."""
    if obj is None:
        return None
    if iface in getattr(obj, "_ifaces", set()):
        return copy.copy(obj)
    return None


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
    _ifaces = {"ISketch"}
    def __init__(self, dims):
        self._dims = dims
    def GetDimensions(self):
        return list(self._dims)
    def GetSketchPointsCount2(self):
        return 7
    def GetSegmentCount2(self):
        return 5


class _FakeDefn:
    def __init__(self, ifaces=(), **props):
        self._ifaces = set(ifaces)
        for _k, _v in props.items():
            setattr(self, _k, _v)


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


# Esquisse1 (type COM FR 'ProfileFeature' — le cas raté au §134 terrain)
_sketch_dims = [_FakeDim("D1", "D1@Esquisse1", 0.015, type2=14),
                _FakeDim("D8", "D8@Esquisse1", 0.020, type2=1)]
_f1 = _FakeFeat("Esquisse1", "ProfileFeature", sketch=_FakeSketch(_sketch_dims))
# Révolution : appâts Diameter/BlindDepth hors liste blanche
_rev_defn = _FakeDefn(("IRevolveFeatureData",), Angle=1.5707963, Diameter=3.0, BlindDepth=3.0)
_cos_defn = _FakeDefn(("ICosmeticThreadFeatureData",), ThreadCallout="M6x1.0",
                      BlindDepth=0.003, Diameter=0.004891, EndCondition=0, DiameterType=3)
_f2 = _FakeFeat("Révolution1", "Revolution", defn=_rev_defn,
                subs=[_FakeFeat("Représentation de filetage1", "CosmeticThread", defn=_cos_defn)],
                disp=_FakeDisplay(_FakeDim("D1", "D1@Révolution1", 6.2831853071796)))
# Chanfrein : appâts Diameter/BlindDepth (terrain §134 : 1000 mm !)
_cham_defn = _FakeDefn(("IChamferFeatureData",), Distance=0.0008, Angle=0.78539816339745,
                       Diameter=1.0, BlindDepth=1.0, ChamferType=1)
_f3 = _FakeFeat("Chanfrein1", "Chamfer", defn=_cham_defn)
# HoleWzd : ThreadCallout numérique parasite à filtrer
_hole_defn = _FakeDefn(("IWizardHoleFeatureData2",), ThreadDepth=0.008, HoleDepth=0.0115,
                       Diameter=0.0033, EndCondition=0, ThreadCallout=0.0)
_f4 = _FakeFeat("Trou taraudé M4x0.7", "HoleWzd", defn=_hole_defn)
_f1._next = _f2; _f2._next = _f3; _f3._next = _f4

_arbre = mg._extract_feature_tree(_FakeDoc(_f1), [], typed=_typed)
assert [f["name"] for f in _arbre] == ["Esquisse1", "Révolution1", "Chanfrein1", "Trou taraudé M4x0.7"], _arbre

_esk = _arbre[0]["sketch"]  # §135 : ProfileFeature maintenant détectée
assert _esk["dimension_source"] == "GetDimensions", _esk
assert [d["system_value"] for d in _esk["dimensions"]] == [0.015, 0.020], _esk
assert _esk["dimensions"][0]["type2"] == 14  # type2 préservé (Ø vs linéaire)
assert _esk["point_count"] == 7 and _esk["segment_count"] == 5

_params = _arbre[1]["params"]  # §135 : liste blanche Révolution
assert abs(_params["Angle_deg"] - 90.0) < 0.01, _params
assert "Diameter_mm" not in _params and "BlindDepth_mm" not in _params, _params

_dd = _arbre[1]["display_dimensions"]
assert len(_dd) == 1 and _dd[0]["system_value"] == 6.2831853071796, _dd

_subs = _arbre[1]["subfeatures"]
assert len(_subs) == 1 and _subs[0]["type"] == "CosmeticThread", _subs
assert _subs[0]["params"]["ThreadCallout"] == "M6x1.0", _subs
assert _subs[0]["params"]["BlindDepth_mm"] == 3.0 and _subs[0]["params"]["Diameter_mm"] == 4.891, _subs

_params_ch = _arbre[2]["params"]  # §135 : Chanfrein sans parasites
assert _params_ch["Distance_mm"] == 0.8 and abs(_params_ch["Angle_deg"] - 45.0) < 0.01, _params_ch
assert "Diameter_mm" not in _params_ch and "BlindDepth_mm" not in _params_ch, _params_ch

_params_h = _arbre[3]["params"]  # §135 : HoleWzd propre
assert _params_h["ThreadDepth_mm"] == 8.0 and _params_h["Diameter_mm"] == 3.3, _params_h
assert "ThreadCallout" not in _params_h, _params_h

print("§134/§135 Phase A : arbre (listes blanches, ProfileFeature+Type2, cotes affichées, sous-features) OK")
print("OK")
