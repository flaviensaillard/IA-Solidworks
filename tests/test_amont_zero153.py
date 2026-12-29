# -*- coding: utf-8 -*-
"""§153 : amont Cotation 1 réécrit de zéro (amont_zero153.py) —
fakes COM durs : extraction des faces (paramètres de surface, boîtes,
fonction source), arbre de création (listes blanches par interface,
parasites écartés), faits manufacturiers, schéma complet sur géométrie
synthétique façon pièce test2 (20 / Ø15 / M6 / M4 / 0,8×45° Ø4,4 /
R1 / tronçons / longueur filetée 3 / jamais la profondeur M4).
Garde structurelle : aucun import des anciens modules amont/pose."""
import ast
import math
import sys
import types

sys.path.insert(0, ".")
import amont_zero153 as az

_src = open("amont_zero153.py", encoding="utf-8").read()
for _interdit in ("cotation_extraction", "cotation_plan", "schema_dimxpert",
                  "arbre_modele", "solidworks_model_geometry", "cotation_pose",
                  "pose_dimxpert"):
    assert _interdit not in _src, f"réutilisation interdite : {_interdit}"
_arbre_ast = ast.parse(_src)
_mods = set()
for _n in ast.walk(_arbre_ast):
    if isinstance(_n, ast.Import):
        _mods.update(a.name.split(".")[0] for a in _n.names)
    elif isinstance(_n, ast.ImportFrom) and _n.module:
        _mods.add(_n.module.split(".")[0])
assert _mods <= {"json", "math", "re", "sys", "time", "pathlib",
                 "win32com", "pythoncom", "ctypes", "__future__"}, _mods
print("Z0 OK zéro import des anciens modules, stdlib+COM seulement :", sorted(_mods))


def _identite(obj, iface):
    return obj


# ---------------------------------------------------------------------------
# A) Extraction B-Rep factice
# ---------------------------------------------------------------------------

class _SurfCyl:
    def IsCylinder(self):
        return True

    def IsPlane(self):
        return False

    IsCone = False
    IsToroid = False
    CylinderParams = [0.0, 0.0, 0.0, -1.0, 0.0, 0.0, 0.003]


class _SurfPln:
    IsCylinder = False

    def IsPlane(self):
        return True

    IsCone = False
    IsToroid = False
    PlaneParams = [-1.0, 0.0, 0.0, -0.002, 0.0, 0.0]


class _SurfCone:
    IsCylinder = False
    IsPlane = False
    IsCone = True
    IsToroid = False
    ConeParams = [-0.0008, 0.0, 0.0, -1.0, 0.0, 0.0, 0.003, math.pi / 4]


class _SurfTor:
    IsCylinder = False
    IsPlane = False
    IsCone = False
    IsToroid = True
    TorusParams = [-0.02, 0.0, 0.0, -1.0, 0.0, 0.0, 0.0065, 0.001]


class _Face:
    def __init__(self, surf, box_m, feat_nom, feat_type):
        self._surf = surf
        self._box = box_m
        self._feat = types.SimpleNamespace(
            Name=feat_nom, GetTypeName2=lambda: feat_type)

    def GetSurface(self):
        return self._surf

    def GetBox(self):
        return list(self._box)

    def GetArea(self):
        return 0.0001

    def GetFeature(self):
        return self._feat


class _Corps:
    def __init__(self, faces):
        self._faces = faces

    def GetFaces(self):
        return list(self._faces)


class _Piece:
    def __init__(self, corps):
        self._corps = corps

    def GetBodies2(self, a, b):
        return list(self._corps)


_faces = [
    _Face(_SurfCyl(), (-0.002, -0.003, -0.003, -0.0008, 0.003, 0.003), "Révolution1", "Revolution"),
    _Face(_SurfPln(), (-0.002, -0.005, -0.005, -0.002, 0.005, 0.005), "Révolution1", "Revolution"),
    _Face(_SurfCone(), (-0.0008, -0.003, -0.003, 0.0, 0.003, 0.003), "Chanfrein1", "Chamfer"),
    _Face(_SurfTor(), (-0.020, -0.0075, -0.0075, -0.019, 0.0075, 0.0075), "Congé1", "Fillet"),
]
faces, bbox_min, bbox_max, avert = az.read_faces(_Piece([_Corps(_faces)]), _identite)
cyl = faces["cylindrical_faces"]
assert len(cyl) == 1 and cyl[0]["face_id"] == "cyl_0001", faces
assert cyl[0]["diameter_mm"] == 6.0 and cyl[0]["radius_mm"] == 3.0, cyl
assert cyl[0]["origin_mm"] == [0.0, 0.0, 0.0] and cyl[0]["axis"] == [-1.0, 0.0, 0.0], cyl
assert cyl[0]["face_box_size_mm"] == [1.2, 6.0, 6.0], cyl
assert cyl[0]["source_feature_name"] == "Révolution1", cyl
pln = faces["planar_faces"]
assert pln and pln[0]["signed_offset_mm"] == 2.0, pln
con = faces["conical_faces"]
assert con and con[0]["reference_radius_mm"] == 3.0 and abs(con[0]["half_angle_rad"] - math.pi / 4) < 1e-6, con
tor = faces["toroidal_faces"]
assert tor and tor[0]["minor_radius_mm"] == 1.0 and tor[0]["major_radius_mm"] == 6.5, tor
assert bbox_min == [-20.0, -7.5, -7.5] and bbox_max == [0.0, 7.5, 7.5], (bbox_min, bbox_max)
print("A OK extraction faces : cyl/pln/con/tor + bbox union")


# ---------------------------------------------------------------------------
# B) Arbre de création factice (parasites terrain inclus)
# ---------------------------------------------------------------------------

class _Dim:
    def __init__(self, nom, val):
        self.Name = nom
        self.FullName = f"{nom}@X"
        self.SystemValue = val
        self.Type2 = 1
        self.DrivenState = 0


class _Disp:
    def __init__(self, dim):
        self._dim = dim

    def GetDimension2(self, i):
        return self._dim


class _Esquisse:
    def __init__(self, dims):
        self._dims = dims

    def GetDimensions(self):
        return list(self._dims)


class _Feat:
    def __init__(self, nom, typ, defn=None, subs=(), disp=(), sketch_dims=None):
        self.Name = nom
        self._type = typ
        self._defn = defn
        self._subs = list(subs)
        self._disp = list(disp)
        self._sketch = _Esquisse(sketch_dims) if sketch_dims is not None else None
        self._next = None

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

    def GetFirstDisplayDimension(self):
        return _Disp(self._disp[0]) if self._disp else None

    def GetNextDisplayDimension(self, dd):
        i = self._disp.index(dd._dim)
        return _Disp(self._disp[i + 1]) if i + 1 < len(self._disp) else None

    def GetNextFeature(self):
        return self._next


_rev_defn = types.SimpleNamespace(Angle=1.5707963, Diameter=3.0)  # Diameter parasite
_cos_defn = types.SimpleNamespace(ThreadCallout="M6x1.0", BlindDepth=0.003,
                                  Diameter=0.004891, EndCondition=0, DiameterType=3)
_cham_defn = types.SimpleNamespace(Distance=0.0008, Angle=0.7853981633974483,
                                   ChamferType=1, Diameter=1.0, BlindDepth=1.0)  # parasites
_cos = _Feat("Représentation de filetage1", "CosmeticThread", _cos_defn)
_rev = _Feat("Révolution1", "Revolution", _rev_defn, subs=[_cos],
             disp=[_Dim("D1", 6.2831853071796)])
_cham = _Feat("Chanfrein1", "Chamfer", _cham_defn,
              disp=[_Dim("D1", 0.0008), _Dim("D2", 0.7853981633974483)])
_rev._next = _cham

_doc_fake = types.SimpleNamespace(FirstFeature=_rev)
_arbre = az.read_feature_tree(_doc_fake, _identite)
assert [f["name"] for f in _arbre] == ["Révolution1", "Chanfrein1"], _arbre
_sub = _arbre[0]["subfeatures"][0]
assert _sub["type"] == "CosmeticThread" and _sub["params"]["BlindDepth_mm"] == 3.0, _sub
assert _sub["params"]["ThreadCallout"] == "M6x1.0", _sub
assert "Diameter_mm" not in _arbre[0]["params"], _arbre[0]["params"]  # parasite Révolution écarté
assert _arbre[1]["params"]["Distance_mm"] == 0.8, _arbre[1]["params"]
assert "Diameter_mm" not in _arbre[1]["params"] and "BlindDepth_mm" not in _arbre[1]["params"], _arbre[1]["params"]
assert _arbre[1]["display_dimensions"][0]["system_value"] == 0.0008, _arbre[1]
print("B OK arbre : listes blanches, parasites Diameter/BlindDepth écartés")


def _cyl(fid, dia, bmin, bmax, src, styp, aire):
    return {"face_id": fid, "diameter_mm": dia, "radius_mm": dia / 2.0,
            "axis": [-1.0, 0.0, 0.0], "origin_mm": [bmax[0], 0.0, 0.0],
            "face_box_size_mm": [round(bmax[k] - bmin[k], 6) for k in range(3)],
            "box_min_mm": bmin, "box_max_mm": bmax, "area_m2": aire,
            "source_feature_name": src, "source_feature_type": styp}


def _extraction_test2():
    arbre = [
        {"name": "Révolution1", "type": "Revolution", "params": {},
         "display_dimensions": [], "sketch_dimensions": [],
         "subfeatures": [{"name": "Représentation de filetage1", "type": "CosmeticThread",
                          "params": {"ThreadCallout": "M6x1.0", "BlindDepth_mm": 3.0,
                                     "EndCondition": 0},
                          "display_dimensions": [], "sketch_dimensions": [], "subfeatures": []}]},
        {"name": "Chanfrein1", "type": "Chamfer",
         "params": {"Distance_mm": 0.8, "Angle": math.pi / 4, "ChamferType": 1},
         "display_dimensions": [{"name": "D1", "system_value": 0.0008}],
         "sketch_dimensions": [], "subfeatures": []},
        {"name": "Congé1", "type": "Fillet", "params": {},
         "display_dimensions": [{"name": "D1", "system_value": 0.001}],
         "sketch_dimensions": [], "subfeatures": []},
        {"name": "Trou taraudé M4x0.71", "type": "HoleWzd",
         "params": {"ThreadDepth_mm": 8.0, "HoleDepth_mm": 11.5, "Diameter_mm": 3.3,
                    "EndCondition": 0},
         "display_dimensions": [], "sketch_dimensions": [],
         "subfeatures": [{"name": "Filetage de perçage1", "type": "CosmeticThread",
                          "params": {"ThreadCallout": "Trou taraudé M4x0.7", "BlindDepth_mm": 8.0},
                          "display_dimensions": [], "sketch_dimensions": [], "subfeatures": []},
                         {"name": "Esquisse3", "type": "ProfileFeature", "params": {},
                          "display_dimensions": [],
                          "sketch_dimensions": [
                              {"name": "Diamètre du trou pour taraudage", "system_value": 0.0033},
                              {"name": "Profondeur du trou pour taraudage", "system_value": 0.0115}],
                          "subfeatures": []}]},
    ]
    return {
        "drawing_file_name": "test2.SLDDRW",
        "bbox_min_mm": [-20.0, -7.5, -7.5],
        "bbox_max_mm": [0.0, 7.5, 7.5],
        "cylindrical_faces": [
            _cyl("cyl_0001", 6.0, [-2.0, -3.0, -3.0], [-0.8, 3.0, 3.0], "Révolution1", "Revolution", 1e-4),
            _cyl("cyl_0002", 10.0, [-8.0, -5.0, -5.0], [-2.0, 5.0, 5.0], "Révolution1", "Revolution", 2e-4),
            _cyl("cyl_0003", 15.0, [-20.0, -7.5, -7.5], [-8.0, 7.5, 7.5], "Révolution1", "Revolution", 5e-4),
            _cyl("cyl_0004", 3.3, [-9.49, -1.65, -1.65], [-8.0, 1.65, 1.65],
                 "Trou taraudé M4x0.71", "HoleWzd", 3e-5),
        ],
        "conical_faces": [{
            "face_id": "con_0001", "origin_mm": [-0.8, 0.0, 0.0], "axis": [-1.0, 0.0, 0.0],
            "half_angle_rad": math.pi / 4, "reference_radius_mm": 3.0,
            "face_box_size_mm": [0.8, 6.0, 6.0],
            "box_min_mm": [-0.8, -3.0, -3.0], "box_max_mm": [0.0, 3.0, 3.0],
            "source_feature_name": "Chanfrein1", "source_feature_type": "Chamfer"}],
        "toroidal_faces": [{
            "face_id": "tor_0001", "origin_mm": [-20.0, 0.0, 0.0], "axis": [-1.0, 0.0, 0.0],
            "minor_radius_mm": 1.0, "major_radius_mm": 6.5,
            "face_box_size_mm": [1.0, 15.0, 15.0],
            "box_min_mm": [-20.0, -7.5, -7.5], "box_max_mm": [-19.0, 7.5, 7.5],
            "source_feature_name": "Congé1", "source_feature_type": "Fillet"}],
        "planar_faces": [
            {"face_id": f"pln_{i+1:04d}", "normal": [-1.0, 0.0, 0.0],
             "origin_mm": [x, 0.0, 0.0], "signed_offset_mm": -x}
            for i, x in enumerate((0.0, -2.0, -8.0, -20.0))],
        "feature_tree": arbre,
    }


# C) Faits d'arbre
_faits = az.faits_arbre_zero(_extraction_test2()["feature_tree"])
_thr = {t["designation"]: t for t in _faits["threads"]}
assert _thr["M6x1.0"]["depth_mm"] == 3.0 and _thr["M6x1.0"]["interne"] is False, _thr
assert _thr["M6x1.0"]["pitch_mm"] == 1.0 and _thr["M6x1.0"]["nominal_mm"] == 6.0, _thr
assert _thr["M4x0.7"]["depth_mm"] == 8.0 and _thr["M4x0.7"]["interne"] is True, _thr
assert _thr["M4x0.7"]["drill_diameter_mm"] == 3.3 and _thr["M4x0.7"]["drill_depth_mm"] == 11.5, _thr
assert _faits["chamfers"][0]["distance_mm"] == 0.8 and abs(_faits["chamfers"][0]["angle_deg"] - 45.0) < 0.01, _faits
assert _faits["fillets"][0]["radius_mm"] == 1.0, _faits
print("C OK faits : M6x1.0 p3 externe, M4x0.7 foret Ø3,3, chanfrein 0,8/45°, R1")


# D) Schéma complet façon test2
_plan = az.build_plan_zero(_extraction_test2())
_dims = _plan["dimensions"]
assert len(_dims) == 12, [(d["kind"], d.get("value_mm"), d.get("label")) for d in _dims]

_ov = [d for d in _dims if d["kind"] == "overall"]
assert len(_ov) == 1 and _ov[0]["value_mm"] == 20.0, _ov

_seg = sorted(d["value_mm"] for d in _dims if d["kind"] == "turned_segment")
assert _seg == [2.0, 6.0, 12.0], _seg

_dia = sorted(d["value_mm"] for d in _dims if d["kind"] == "diameter_profil")
assert _dia == [4.4, 10.0, 15.0], _dia  # pas de Ø6 : la désignation M6 en tient lieu

_m6 = [d for d in _dims if d["kind"] == "thread" and d["designation"] == "M6x1.0"][0]
assert _m6["interne"] is False and _m6["nominal_mm"] == 6.0 and _m6["pitch_mm"] == 1.0, _m6
_tl = [d for d in _dims if d["kind"] == "thread_length"]
assert len(_tl) == 1 and _tl[0]["value_mm"] == 3.0 and _tl[0]["nominal_mm"] == 6.0, _tl

_m4 = [d for d in _dims if d["kind"] == "thread" and d["designation"] == "M4x0.7"][0]
assert _m4["interne"] is True and _m4["drill_diameter_mm"] == 3.3, _m4
assert not any(d["kind"] == "thread_length" and d.get("nominal_mm") == 4.0 for d in _dims)
assert not any(d["kind"] in ("turned_segment", "overall", "thread_length") and d["value_mm"] == 8.0 for d in _dims), "profondeur M4 reposée !"

_ch = [d for d in _dims if d["kind"] == "chamfer"][0]
assert _ch["leg_mm"] == 0.8 and abs(_ch["angle_deg"] - 45.0) < 0.01 and _ch["mouth_diameter_mm"] == 4.4, _ch
assert "con_0001" in _ch["entities"], _ch

_r = [d for d in _dims if d["kind"] == "radius"][0]
assert _r["value_mm"] == 1.0, _r
print("D OK schéma 12 cotes : overall 20, tronçons 2/6/12, Ø15/Ø10/Ø4,4, M6+long.3, M4 foret, chanfrein, R1")

# E) Sans géométrie : plan vide honnête, aucune cote inventée
_plan_vide = az.build_plan_zero({"cylindrical_faces": [], "feature_tree": []})
assert _plan_vide["dimensions"] == [] and _plan_vide["notes"], _plan_vide
print("E OK repli honnête : plan vide + note, zéro invention")

print("OK amont zero153")
