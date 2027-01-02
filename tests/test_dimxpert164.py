# -*- coding: utf-8 -*-
"""§164 : procédure DimXpert réimplémentée (dimxpert.py, plus d'add-in
DimXpert requis) — schéma par fonction sur géométrie synthétique
façon pièce test2, pose par sélection d'entités à fakes durs
(diamètre, filetage radial+littéral, rejet supprimé revérifié,
chanfrein natif sur entités), lecture faces/arbre factice, gardes
UI et documents. Zéro ancien moteur, zéro API DimXpert officielle."""
import ast
import math
import sys
import types

sys.path.insert(0, ".")
import dimxpert as dx

_src = open("dimxpert.py", encoding="utf-8").read()
# §226 : les appels DimXpert officiels n'existent QUE dans le bloc
# EXP exploration_auto (déclenché uniquement en POSE_TOUT, demande
# utilisateur « absolument tout ») — on l'exclut du scan ; le moteur
# normal reste vérifié zéro ancien moteur / zéro API add-in.
_deb226 = _src.find("def exploration_auto(")
_fin226 = _src.find("\ndef _main_run", _deb226)
assert 0 < _deb226 < _fin226, "bloc EXP §226 introuvable"
assert _src.count("DimXpertManager") >= 1, "bloc EXP §226 vide ?"
_src_scan = _src[:_deb226] + _src[_fin226:]
for _interdit in ("cotation_extraction", "cotation_plan", "schema_dimxpert",
                  "arbre_modele", "solidworks_model_geometry", "cotation_pose",
                  "pose_dimxpert", "pose_zero152", "amont_zero153", "export_png",
                  "DimXpertManager", "AutoDimensionScheme"):
    assert _interdit not in _src_scan, f"réutilisation/voie officielle interdite : {_interdit}"
_mods = set()
for _n in ast.walk(ast.parse(_src)):
    if isinstance(_n, ast.Import):
        _mods.update(a.name.split(".")[0] for a in _n.names)
    elif isinstance(_n, ast.ImportFrom) and _n.module:
        _mods.add(_n.module.split(".")[0])
assert _mods <= {"math", "re", "sys", "time", "pathlib", "ctypes",
                 "win32com", "pythoncom", "__future__"}, _mods
print("Z0 OK procédure maison : zéro ancien moteur, zéro API DimXpert :", sorted(_mods))


class JournalCap:
    def __init__(self):
        self.lignes = []

    def append(self, t):
        self.lignes.append(t)


# ---------------------------------------------------------------------------
# A) Schéma par fonction (synthèse façon pièce test2)
# ---------------------------------------------------------------------------

def _cyl(fid, dia, bmin, bmax, src, styp, aire):
    return {"face_id": fid, "diameter_mm": dia, "radius_mm": dia / 2.0,
            "axis": [-1.0, 0.0, 0.0], "origin_mm": [bmax[0], 0.0, 0.0],
            "face_box_size_mm": [round(bmax[k] - bmin[k], 6) for k in range(3)],
            "box_min_mm": bmin, "box_max_mm": bmax, "area_m2": aire,
            "source_feature_name": src, "source_feature_type": styp}


def _data_test2():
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
        "bbox_min_mm": [-20.0, -7.5, -7.5], "bbox_max_mm": [0.0, 7.5, 7.5],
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


_schema = dx.build_schema(_data_test2())
_dims = _schema["dimensions"]
assert len(_dims) == 12, [(d["kind"], d.get("value_mm"), d.get("label")) for d in _dims]  # §232 embouchure retirée ; §245 double chanfrein (référence RD10+RD30)
assert [d["value_mm"] for d in _dims if d["kind"] == "overall"] == []  # §208
assert sorted(d["value_mm"] for d in _dims if d["kind"] == "turned_segment") == [2.0, 6.0, 12.0]
assert sorted(d["value_mm"] for d in _dims if d["kind"] == "diameter_profil") == [10.0, 15.0]  # §232 : jamais d'Ø en bout de chanfrein
assert not any("con_0001" in (d.get("entities") or []) and d["kind"] == "diameter_profil" for d in _dims), "Ø d'embouchure encore émis (§232)"
_m6 = [d for d in _dims if d["kind"] == "thread" and d["designation"] == "M6x1.0"][0]
assert _m6["interne"] is False and _m6["nominal_mm"] == 6.0, _m6
_tl = [d for d in _dims if d["kind"] == "thread_length"]
assert len(_tl) == 1 and _tl[0]["value_mm"] == 3.0 and _tl[0]["nominal_mm"] == 6.0, _tl
_m4 = [d for d in _dims if d["kind"] == "thread" and d["designation"] == "M4x0.7"][0]
assert _m4["interne"] is True and _m4["drill_diameter_mm"] == 3.3, _m4
assert not any(d["kind"] in ("turned_segment", "overall", "thread_length") and d["value_mm"] == 8.0 for d in _dims)
_td = [d for d in _dims if d["kind"] == "thread_depth"]
assert len(_td) == 1 and _td[0]["value_mm"] == 8.0 and _td[0]["designation"] == "M4x0.7", _td
assert _td[0]["cosmetic_diameter_mm"] == 4.0 and _td[0]["station_b_mm"] - _td[0]["station_a_mm"] == 8.0, _td
_ch = [d for d in _dims if d["kind"] == "chamfer"][0]
assert _ch["leg_mm"] == 0.8 and abs(_ch["angle_deg"] - 45.0) < 0.01 and _ch["mouth_diameter_mm"] == 4.4, _ch
assert [d["value_mm"] for d in _dims if d["kind"] == "radius"] == [1.0]
print("A OK schéma 12 cotes : tronçons 2/6/12 (overall écarté §208), Ø15/Ø10 (embouchure supprimée §232), M6+3, M4 foret+prof. 8 (§202), double chanfrein (§245), R1")


# ---------------------------------------------------------------------------
# Fakes COM pour la pose
# ---------------------------------------------------------------------------

class FakeAnn:
    def __init__(self, dim):
        self.dim = dim
        self.model = None

    def Select2(self, *a):
        if self.model is not None and getattr(self.model, "ann_ok", True):
            self.model.selected_dim = self.dim
            self.model.nb = 1
            return True
        return False

    def Select3(self, append=False, data=None):
        if self.model is not None and getattr(self.model, "ann_ok", True):
            self.model.selected_dim = self.dim
            self.model.nb = 1
            return True
        return False


class FakeDim:
    def __init__(self, val_m, textes=None, name="D1"):
        self._v = val_m
        self.ann_ok = True
        self.textes = dict(textes or {})
        self._name = name
        self.model = None

    def GetDimension2(self, i):
        return types.SimpleNamespace(SystemValue=self._v)

    def GetText(self, i):
        return self.textes.get(i, "")

    def SetText(self, i, t):
        self.textes[i] = t

    def GetNameForSelection(self):
        return self._name

    def GetAnnotation(self):
        a = FakeAnn(self)
        a.model = self.model
        if self.model is not None:
            a.model.ann_ok = self.ann_ok
        return a


class _SM:
    def __init__(self, parent):
        self.parent = parent

    def GetSelectedObjectCount2(self, m=-1):
        return self.parent.nb


class FakeExt:
    def __init__(self, model):
        self.model = model
        self.specific_calls = []
        self.sel_dim_ok = True

    def SelectByID2(self, *a):
        if not self.sel_dim_ok:
            return False
        nom = a[0] if a else ""
        for v in self.model.views.values():
            for d in v.dims:
                if d.GetNameForSelection() == nom:
                    self.model.selected_dim = d
                    self.model.nb = 1
                    return True
        return False

    def DeleteSelection2(self, opt):
        m = self.model
        dim = getattr(m, "selected_dim", None)
        if dim is not None and m.current is not None and dim in m.current.dims:
            m.current.dims.remove(dim)
            m.selected_dim = None
            m.nb = 0
            return True
        return False

    def AddSpecificDimension(self, x, y, typ, err):
        self.specific_calls.append((x, y, typ))
        self.model.specific_calls.append((x, y, typ))
        d = self.model.specific_dim
        if d is not None and self.model.current is not None:
            self.model.current.dims.append(d)
            self.model.selected_dim = d
            self.model.nb = 1
        return d


class FakeView:
    def __init__(self, nom):
        self._nom = nom
        self.dims = []
        self.sel = []
        self.model = None

    def GetName2(self):
        return self._nom

    def GetOutline(self):
        return [-0.02, -0.0075, 0.0, 0.0075]

    def GetXform(self):
        return [0.0, 0.0, 1.0]

    @property
    def ModelToViewTransform(self):
        return types.SimpleNamespace(
            ArrayData=[1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0])

    def GetVisibleEntities2(self, comp, typ):
        return []

    def SelectEntity(self, ent, append):
        self.sel.append((ent, append))
        if self.model is not None:
            self.model.nb += 1
        return True

    def GetDisplayDimensions(self):
        return list(self.dims)


class FakeModel:
    def __init__(self):
        self.nb = 0
        self.views = {}
        self.current = None
        self.created = []
        self.val_m = 0.0
        self.specific_dim = None
        self.selected_dim = None
        self.ann_ok = True
        self.specific_calls = []
        self.SelectionManager = _SM(self)
        self.Extension = FakeExt(self)

    def ClearSelection2(self, *a):
        self.nb = 0
        self.selected_dim = None

    def ActivateView(self, nom):
        self.current = self.views.get(nom)
        return True

    def Save3(self, *a):
        return True

    def _mk(self, nom):
        self.created.append(nom)
        d = FakeDim(self.val_m, name=f"D{len(self.created)}")
        d.model = self
        d.ann_ok = getattr(self, "ann_ok", True)
        if self.current is not None:
            self.current.dims.append(d)
        return d

    def AddDiameterDimension2(self, x, y, z):
        return self._mk("AddDiameterDimension2")

    def AddRadialDimension2(self, x, y, z):
        return self._mk("AddRadialDimension2")

    def AddHorizontalDimension2(self, x, y, z):
        return self._mk("AddHorizontalDimension2")

    def AddVerticalDimension2(self, x, y, z):
        return self._mk("AddVerticalDimension2")

    def AddDimension2(self, x, y, z):
        return self._mk("AddDimension2")

    def AddSpecificDimension(self, x, y, z, typ, err):
        self.specific_calls.append((x, y, typ))
        d = self.specific_dim
        if d is not None and self.current is not None:
            self.current.dims.append(d)
            self.selected_dim = d
            self.nb = 1
        return d


def _mkvue(model, nom):
    vo = FakeView(nom)
    vo.model = model
    model.views[nom] = vo
    v = {"obj": vo, "nom": nom, "rang": 0}
    ok, det = dx.build_projection(v, (-20.0, -7.5, -7.5), (0.0, 7.5, 7.5))
    assert ok, det
    return v


def _ligne(ent, point, direc, ends=None, silh=True):
    return {"ent": ent, "point": point, "dir": direc, "ends": ends, "silh": silh}


_FACE6 = {"face_id": "cyl_0001", "diameter_mm": 6.0, "axis": [-1.0, 0.0, 0.0],
          "origin_mm": [0.0, 0.0, 0.0]}

# B) Diamètre en profil : paire de génératrices sélectionnées.
_m = FakeModel()
_m.val_m = 0.006
_e1, _e2 = object(), object()
_vue = _mkvue(_m, "Vue de mise en plan2")
_geoms = {id(_vue): {"cercles": [], "sommets": [], "_brut": {}, "_silh_sans": 0,
                     "lignes": [_ligne(_e1, (-4.0, 0.0, -3.0), (1.0, 0.0, 0.0)),
                                _ligne(_e2, (-4.0, 0.0, 3.0), (1.0, 0.0, 0.0))]}}
_spec = {"kind": "diameter_profil", "value_mm": 6.0, "axis": "X", "label": "Ø6",
         "entities": ["cyl_0001"]}
_j = JournalCap()
_ok, _vo = dx.pose_spec(_m, _spec, _FACE6, [_vue], _geoms, _j)
assert _ok and _vo is _vue, _j.lignes
assert len(_m.created) == 1 and _m.created[0] in ("AddHorizontalDimension2",
                                                  "AddVerticalDimension2"), _m.created
assert _vue["obj"].sel == [(_e1, False), (_e2, True)], _vue["obj"].sel
assert _vue["obj"].dims[-1].textes.get(1) == "<MOD-DIAM>", _vue["obj"].dims[-1].textes  # §245 référence RD4/RD6
print("B OK diamètre : SelectEntity x2 -> AddDiameter, Ø relu :", _j.lignes[-1][:80])

# C) Taraudage interne : linéaire radial, désignation en préfixe piloté (§245 référence M4).
_m = FakeModel()
_m.val_m = 0.0033
_e3, _e4 = object(), object()
_vue = _mkvue(_m, "Vue en coupe A-A")
_geoms = {id(_vue): {"cercles": [], "sommets": [], "_brut": {}, "_silh_sans": 0,
                     "lignes": [_ligne(_e3, (-16.0, -1.65, 0.0), (1.0, 0.0, 0.0)),
                                _ligne(_e4, (-16.0, 1.65, 0.0), (1.0, 0.0, 0.0))]}}
_spec = {"kind": "thread", "value_mm": 3.3, "nominal_mm": 4.0, "drill_diameter_mm": 3.3,
         "designation": "M4x0.7", "label": "M4x0.7", "interne": True, "axis": "X",
         "entities": ["cyl_0004"]}
_j = JournalCap()
_ok, _vo = dx.pose_spec(_m, _spec, _FACE6, [_vue], _geoms, _j)
assert _ok, _j.lignes
assert _m.current.dims[-1].textes.get(1) == "M4x0.7" and _m.current.dims[-1].textes.get(0) is None, _m.current.dims[-1].textes
assert any("§245 référence M4" in l for l in _j.lignes), _j.lignes
print("C OK taraudage : radial + préfixe piloté relu (§245) :", _j.lignes[-1][:80])

# D) Valeur fausse (7,2) : suppression revérifiée, rien ne reste.
_m = FakeModel()
_m.val_m = 0.0072
_vue = _mkvue(_m, "Vue de mise en plan2")
_geoms = {id(_vue): {"cercles": [], "sommets": [], "_brut": {}, "_silh_sans": 0,
                     "lignes": [_ligne(_e1, (-4.0, 0.0, -3.0), (1.0, 0.0, 0.0)),
                                _ligne(_e2, (-4.0, 0.0, 3.0), (1.0, 0.0, 0.0))]}}
_j = JournalCap()
_ok, _vo = dx.pose_spec(_m, {"kind": "diameter_profil", "value_mm": 6.0, "axis": "X",
                             "label": "Ø6", "entities": ["cyl_0001"]}, _FACE6, [_vue], _geoms, _j)
assert not _ok and _vue["obj"].dims == [], (_j.lignes, _vue["obj"].dims)
assert any("supprimée=True" in l for l in _j.lignes), _j.lignes
print("D OK valeur fausse supprimée et revérifiée au re-scan")

# E) Chanfrein natif sur entités sélectionnées (génératrice + arête).
_m = FakeModel()
_eg, _el = object(), object()
_vue = _mkvue(_m, "Vue de mise en plan2")
_geoms = {id(_vue): {"cercles": [], "sommets": [], "_brut": {}, "_silh_sans": 0,
                     "lignes": [
                         _ligne(_eg, (0.0, 2.2, 0.0), (-0.7071, 0.7071, 0.0),
                                ends=((0.0, 2.2, 0.0), (-0.8, 3.0, 0.0)), silh=False),
                         _ligne(_el, (-4.0, 3.0, 0.0), (-1.0, 0.0, 0.0),
                                ends=((-0.8, 3.0, 0.0), (-8.0, 3.0, 0.0)), silh=False)]}}
_face_cone = {"face_id": "con_0001", "axis": [-1.0, 0.0, 0.0], "origin_mm": [-0.8, 0.0, 0.0],
              "face_box_size_mm": [0.8, 6.0, 6.0], "half_angle_rad": math.pi / 4,
              "reference_radius_mm": 3.0}
_m.specific_dim = FakeDim(0.0008, textes={0: "0,8 × 45°"}, name="DNAT")
_m.specific_dim.model = _m
_spec = {"kind": "chamfer", "value_mm": 4.4, "mouth_diameter_mm": 4.4, "leg_mm": 0.8,
         "axial_mm": 0.8, "angle_deg": 45.0, "label": "0,8 × 45°", "axis": "X",
         "entities": ["con_0001", "cyl_0001"], "interne": False}
_j = JournalCap()
_ok, _vo = dx.pose_spec(_m, _spec, _face_cone, [_vue], _geoms, _j)
assert _ok and _vo is _vue, _j.lignes
assert _m.specific_calls and _m.specific_calls[0][2] == 10, _m.specific_calls
assert _vue["obj"].sel == [(_eg, False)], _vue["obj"].sel
print("E OK chanfrein natif : génératrice seule -> AddSpecificDimension(10)")

# F) Enregistrement du plan via Save3.
class _DocSave:
    def Save3(self, *a):
        return True


_j = JournalCap()
assert dx._enregistrer(_DocSave(), "x.SLDDRW", _j) is True
print("F OK enregistrement Save3")

# G) UI §154/§164 : Cotation par Alice (procédure maison §283),
# Analyse de cotation, MAJ, IA conservés.
_gui = open("alice_app.py", encoding="utf-8").read()
for _mort in ("Cotation 1", "Cotation 2", "Cotation 3", "PNG des plans",
              "Exporter le rapport", "alice-cotation", "Repartir propre",
              "cotation_pose", "cotation_plan", "pose_zero152", "amont_zero153",
              "pose_dimxpert", "cotation_extraction", "export_png",
              "Alice SolidWorks Assistante", "Cotation DimXpert", '"Analyser"'):
    assert _mort not in _gui, f"reste de l'ancien monde dans l'UI : {_mort}"
for _vivant in ("Cotation par Alice", "Alice: Assistante IA Solidworks",
                "Analyse de cotation", "--alice-dimxpert", "Mettre à jour Alice",
                "Modèle IA (Ollama local)", "def _run_pipeline", "Vérification MAJ"):
    assert _vivant in _gui, f"élément conservé manquant dans l'UI : {_vivant}"
assert "import time\n" in _gui
print("G OK UI conservée ; bouton unique Cotation par Alice ; "
      "titre Alice: Assistante IA Solidworks ; Analyse de cotation")

# H) Document ouvert retrouvé par titre malgré un chemin différent (§156).
class _DocFake:
    def __init__(self, titre, chemin):
        self._titre, self._chemin = titre, chemin

    def GetTitle(self):
        return self._titre

    def GetPathName(self):
        return self._chemin


_doc_ouvert = _DocFake("pièce test 2.SLDDRW", "D:\\ailleurs\\pièce test 2.SLDDRW")
_sw_fake = types.SimpleNamespace(
    GetDocuments=lambda: [_doc_ouvert],
    GetOpenDocumentByName=lambda p: None,
    ActiveDoc=None,
)
assert dx._trouver_doc(_sw_fake, "C:\\plans\\pièce test 2.SLDDRW") is _doc_ouvert
print("H OK doc ouvert retrouvé par titre")

# I) Ouverture typée d'abord, échec détaillé sinon (§158).
class _SWOpen:
    def __init__(self, ok=True):
        self.ok = ok
        self.appels = []

    def OpenDoc6(self, chemin, typ, opt, cfg, e1, e2):
        self.appels.append((chemin, typ, e1, e2))
        if not self.ok:
            raise RuntimeError("refus simulé")
        return _DocFake("x.SLDDRW", chemin)


_sw2 = _SWOpen(True)
assert dx._ouvrir_doc(_sw2, "C:\\plans\\x.SLDDRW", 3) is not None
assert "from win32com.client import VARIANT" in _src
assert "ISldWorks" in _src and "EnsureModule" in _src
assert "_ouvrir_doc(sw, chemin_plan, 3" in _src
_j = JournalCap()
assert dx._ouvrir_doc(_SWOpen(False), "C:\\plans\\x.SLDDRW", 3, _j) is None
assert any("OpenDoc6 refusé" in l for l in _j.lignes), _j.lignes
print("I OK ouverture typée + échec détaillé")

# J) Vues : feuille écartée, repli GetViews (§160/§161).
class _VueFake:
    def __init__(self, nom, ref):
        self._nom, self.ReferencedDocument = nom, ref
        self._next = None

    def GetName2(self):
        return self._nom

    def GetNextView(self):
        return self._next


class _PlanFake:
    def __init__(self, premiere):
        self._premiere = premiere

    def GetFirstView(self):
        return self._premiere


_ref_modele = object()
_vf = _VueFake("Feuille1", None)
_v1 = _VueFake("Vue de mise en plan2", _ref_modele)
_v2 = _VueFake("Vue en coupe A-A", _ref_modele)
_vf._next, _v1._next = _v1, _v2
assert [v["nom"] for v in dx._vues_du_plan(_PlanFake(_vf))] == ["Vue de mise en plan2", "Vue en coupe A-A"]


class _PlanGetViews:
    def __init__(self, feuille, vm):
        self._f, self._vm = feuille, vm

    def GetFirstView(self):
        return self._f

    def GetViews(self):
        return [[self._f, self._vm[0]], [self._vm[1]]]


_j = JournalCap()
_vues_j = dx._vues_du_plan(_PlanGetViews(_VueFake("Feuille1", None),
                                         [_VueFake("VueA", _ref_modele), _VueFake("VueB", _ref_modele)]), _j)
assert [v["nom"] for v in _vues_j] == ["VueA", "VueB"], (_vues_j, _j.lignes)
print("J OK vues : chaîne GetFirstView + repli GetViews journalisé")

# K) Lecture des faces factice (paramètres de surface).
class _SurfCyl:
    def IsCylinder(self):
        return True

    IsPlane = False
    IsCone = False
    IsToroid = False
    CylinderParams = [0.0, 0.0, 0.0, -1.0, 0.0, 0.0, 0.003]


class _SurfCone:
    IsCylinder = False
    IsPlane = False
    IsCone = True
    IsToroid = False
    ConeParams = [-0.0008, 0.0, 0.0, -1.0, 0.0, 0.0, 0.003, math.pi / 4]
    # Aide officielle 2024 : ConeParams2 = 11 doubles (origine, axe,
    # rayon, demi-angle, direction de référence) ; ConeParams obsolète.
    ConeParams2 = [-0.0008, 0.0, 0.0, -1.0, 0.0, 0.0, 0.003, math.pi / 4, 0.0, 1.0, 0.0]


class _FaceF:
    def __init__(self, surf, box_m, nom, typ):
        self._surf = surf
        self._box = box_m
        self._feat = types.SimpleNamespace(Name=nom, GetTypeName2=lambda: typ)

    def GetSurface(self):
        return self._surf

    def GetBox(self):
        return list(self._box)

    def GetArea(self):
        return 0.0001

    def GetFeature(self):
        return self._feat


class _CorpsF:
    def __init__(self, faces):
        self._faces = faces

    def GetFaces(self):
        return list(self._faces)


class _PieceF:
    def __init__(self, corps):
        self._corps = corps

    def GetBodies2(self, a, b):
        return list(self._corps)


_faces, _bmin, _bmax, _avert = dx.read_faces(_PieceF([_CorpsF([
    _FaceF(_SurfCyl(), (-0.002, -0.003, -0.003, -0.0008, 0.003, 0.003), "Révolution1", "Revolution"),
    _FaceF(_SurfCone(), (-0.0008, -0.003, -0.003, 0.0, 0.003, 0.003), "Chanfrein1", "Chamfer"),
])]))
assert _faces["cylindrical_faces"][0]["diameter_mm"] == 6.0, _faces
assert _faces["conical_faces"][0]["reference_radius_mm"] == 3.0, _faces
assert _bmin == [-2.0, -3.0, -3.0] and _bmax == [0.0, 3.0, 3.0], (_bmin, _bmax)
print("K OK lecture faces : cylindre Ø6 + cône lus, boîte union")

# L) Arbre factice : parasites écartés par les listes blanches.
class _DimF:
    def __init__(self, nom, val):
        self.Name = nom
        self.FullName = f"{nom}@X"
        self.SystemValue = val
        self.Type2 = 1
        self.DrivenState = 0


class _DispF:
    def __init__(self, dim):
        self._dim = dim

    def GetDimension2(self, i):
        return self._dim


class _FeatF:
    def __init__(self, nom, typ, defn=None, subs=(), disp=()):
        self.Name = nom
        self._type = typ
        self._defn = defn
        self._subs = list(subs)
        self._disp = list(disp)
        self._next = None

    def GetTypeName2(self):
        return self._type

    def GetDefinition(self):
        return self._defn

    def GetSpecificFeature2(self):
        return None

    def GetFirstSubFeature(self):
        return self._subs[0] if self._subs else None

    def GetNextSubFeature(self, sub):
        i = self._subs.index(sub)
        return self._subs[i + 1] if i + 1 < len(self._subs) else None

    def GetFirstDisplayDimension(self):
        return _DispF(self._disp[0]) if self._disp else None

    def GetNextDisplayDimension(self, dd):
        i = self._disp.index(dd._dim)
        return _DispF(self._disp[i + 1]) if i + 1 < len(self._disp) else None

    def GetNextFeature(self):
        return self._next


_cos_defn = types.SimpleNamespace(ThreadCallout="M6x1.0", BlindDepth=0.003,
                                  Diameter=0.004891, EndCondition=0, DiameterType=3)
_cham_defn = types.SimpleNamespace(Distance=0.0008, Angle=0.7853981633974483,
                                   ChamferType=1, Diameter=1.0, BlindDepth=1.0)
_rev = _FeatF("Révolution1", "Revolution",
              types.SimpleNamespace(Angle=1.5707963, Diameter=3.0),
              subs=[_FeatF("Représentation de filetage1", "CosmeticThread", _cos_defn)],
              disp=[_DimF("D1", 6.2831853071796)])
_cham = _FeatF("Chanfrein1", "Chamfer", _cham_defn,
               disp=[_DimF("D1", 0.0008), _DimF("D2", 0.7853981633974483)])
_rev._next = _cham
_arbre = dx.read_feature_tree(types.SimpleNamespace(FirstFeature=_rev))
assert [f["name"] for f in _arbre] == ["Révolution1", "Chanfrein1"], _arbre
assert _arbre[0]["subfeatures"][0]["params"]["BlindDepth_mm"] == 3.0, _arbre
assert "Diameter_mm" not in _arbre[1]["params"], _arbre[1]["params"]
_faits = dx.faits_arbre(_arbre)
assert _faits["threads"][0]["designation"] == "M6x1.0" and _faits["threads"][0]["depth_mm"] == 3.0, _faits
assert _faits["chamfers"][0]["distance_mm"] == 0.8, _faits
print("L OK arbre : parasites écartés, faits M6x1.0 + chanfrein 0,8 lus")


# ---------------------------------------------------------------------------
# M) §165 Enfants COM bruts (dispatch sans attributs métier) : sans cast
# IBody2/IFace2/IFeature, GetFaces/GetSurface/GetNextFeature sont
# illisibles (terrain V164 : 0 face, arbre tronqué à 1) ; avec le
# module makepy factice, les casts délégués rendent la lecture.
# ---------------------------------------------------------------------------

class _Deleg:
    """Wrapper factice d'interface makepy : délègue à l'objet COM interne."""
    def __init__(self, ole):
        self._oleobj_ = ole

    def __getattr__(self, nom):
        return getattr(self._oleobj_, nom)


class _RawCom:
    """Objet dispatch brut : aucun attribut métier, seul _oleobj_ parle."""
    def __init__(self, interne):
        self._oleobj_ = interne


class _InnerBody:
    def __init__(self, faces):
        self._faces = faces

    def GetFaces(self):
        return list(self._faces)


class _InnerFace:
    def __init__(self, surf, box_m, nom, typ):
        self._surf = surf
        self._box = box_m
        self._feat = types.SimpleNamespace(Name=nom, GetTypeName2=lambda: typ)

    def GetSurface(self):
        return self._surf

    def GetBox(self):
        return list(self._box)

    def GetArea(self):
        return 0.0001

    def GetFeature(self):
        return self._feat


class _InnerPart:
    def __init__(self, corps):
        self._corps = corps

    def GetBodies2(self, a, b):
        return list(self._corps)


class _InnerFeat:
    def __init__(self, nom, typ, suiv=None):
        self.Name = nom
        self._type = typ
        self._suiv = suiv

    def GetTypeName2(self):
        return self._type

    def GetDefinition(self):
        return None

    def GetSpecificFeature2(self):
        return None

    def GetFirstSubFeature(self):
        return None

    def GetFirstDisplayDimension(self):
        return None

    def GetNextFeature(self):
        return self._suiv


_face_brute = _RawCom(_InnerFace(_SurfCyl(), (-0.002, -0.003, -0.003, -0.0008, 0.003, 0.003),
                                 "Révolution1", "Revolution"))
_corps_brut = _RawCom(_InnerBody([_face_brute]))
_part_brute = _RawCom(_InnerPart([_corps_brut]))
_f2 = _InnerFeat("Chanfrein1", "Chamfer")
_f1 = _InnerFeat("Révolution1", "Revolution", suiv=_RawCom(_f2))
_doc_brut = types.SimpleNamespace(FirstFeature=_RawCom(_f1))

_sauve_module = (dx._MODULE_SW, dx._MODULE_SW_TENTE)
dx._MODULE_SW = None
dx._MODULE_SW_TENTE = True
_faces0, _b0min, _b0max, _av0 = dx.read_faces(_part_brute)
assert _faces0["cylindrical_faces"] == [] and _b0min is None, _faces0
assert len(dx.read_feature_tree(_doc_brut)) == 1
dx._MODULE_SW = types.SimpleNamespace(
    IPartDoc=_Deleg, IBody2=_Deleg, IFace2=_Deleg, ISurface=_Deleg, IFeature=_Deleg)
_faces1, _b1min, _b1max, _av1 = dx.read_faces(_part_brute)
assert _faces1["cylindrical_faces"][0]["diameter_mm"] == 6.0, _faces1
assert _b1min == [-2.0, -3.0, -3.0], (_b1min, _av1)
_arbre1 = dx.read_feature_tree(_doc_brut)
assert [f["name"] for f in _arbre1] == ["Révolution1", "Chanfrein1"], _arbre1
dx._MODULE_SW, dx._MODULE_SW_TENTE = _sauve_module
print("M OK §165 enfants dispatch bruts : illisibles sans cast, lus avec (IBody2/IFace2/IFeature)")


# ---------------------------------------------------------------------------
# N) §167 Transform de vue brut (enfant IMathTransform sans attributs) :
# sans cast, ArrayData illisible et le détail distingue transform vs
# contour ; avec le module factice, la projection se vérifie.
# ---------------------------------------------------------------------------

class _InnerMT:
    def __init__(self, arr):
        self.ArrayData = arr


class _ViewMT:
    def __init__(self, mt, outline=(-0.02, -0.0075, 0.0, 0.0075), position=(-0.01, 0.0), xform=None):
        self._mt = mt
        self._outline = outline
        self._position = position
        self._xform = xform

    def GetOutline(self):
        return list(self._outline) if self._outline is not None else None

    def GetName2(self):
        return "VueX"

    @property
    def ModelToViewTransform(self):
        return self._mt

    @property
    def Position(self):
        return list(self._position) if self._position is not None else None

    def GetXform(self):
        return list(self._xform) if self._xform is not None else [0.0, 0.0, 1.0]


_ARR_MT = [1, 0, 0, 0, 1, 0, 0, 0, 1, 0.01, 0, 0, 1, 0, 0, 0]
_vue_mt = {"obj": _ViewMT(_RawCom(_InnerMT(_ARR_MT))), "nom": "VueX", "rang": 0}
_sauve2 = (dx._MODULE_SW, dx._MODULE_SW_TENTE)
dx._MODULE_SW = None
dx._MODULE_SW_TENTE = True
_ok_n, _det_n = dx.build_projection(_vue_mt, (-20.0, -7.5, -7.5), (0.0, 7.5, 7.5))
assert not _ok_n and "transform illisible" in _det_n, _det_n
_ok_c, _det_c = dx.build_projection(
    {"obj": _ViewMT(_InnerMT(_ARR_MT), outline=None, position=None), "nom": "VueX", "rang": 0},
    (-20.0, -7.5, -7.5), (0.0, 7.5, 7.5))
assert not _ok_c and "contour illisible" in _det_c, _det_c
dx._MODULE_SW = types.SimpleNamespace(IMathTransform=_Deleg)
_ok_m, _det_m = dx.build_projection(_vue_mt, (-20.0, -7.5, -7.5), (0.0, 7.5, 7.5))
assert _ok_m, _det_m
_ok_p, _det_p = dx.build_projection(
    {"obj": _ViewMT(_RawCom(_InnerMT(_ARR_MT)), outline=None), "nom": "VueX", "rang": 0},
    (-20.0, -7.5, -7.5), (0.0, 7.5, 7.5))
assert _ok_p and "centre" in _det_p, _det_p
_ARR_MAU_T = [1, 0, 0, 0, 1, 0, 0, 0, 1, 0.05, 0, 0, 1, 0, 0, 0]
_ok_x, _det_x = dx.build_projection(
    {"obj": _ViewMT(_RawCom(_InnerMT(_ARR_MAU_T)), outline=None),
     "nom": "VueX", "rang": 0},
    (-20.0, -7.5, -7.5), (0.0, 7.5, 7.5))
assert _ok_x and "GetXformPos" in _det_x and "centre" in _det_x, _det_x
dx._MODULE_SW, dx._MODULE_SW_TENTE = _sauve2
print("N OK §167 transform brut : diagnostic séparé, cast IMathTransform vérifié")


# ---------------------------------------------------------------------------
# O) §171 Récolte : composants illisibles -> repli comp=None, activation
# de vue tentée, diagnostics journalisés dans _diag.
# ---------------------------------------------------------------------------

class _EntRecolte:
    def GetCurve(self):
        return None

    def GetCurve2(self):
        return None


class _VueRecolte:
    def __init__(self):
        self.appels = []

    def GetName2(self):
        return "VueRec"

    def GetVisibleComponents(self):
        raise RuntimeError("composants illisibles simulé")

    def GetVisibleEntities2(self, comp, typ):
        self.appels.append((comp, typ))
        if comp is None and typ == 1:
            return [_EntRecolte()]
        return []

    def GetVisibleEntities(self, comp, typ):
        return []


class _ModeleRecolte:
    def __init__(self):
        self.active = []

    def ActivateView(self, nom):
        self.active.append(nom)
        return True


_modele_rec = _ModeleRecolte()
_g_rec = dx.harvest({"obj": _VueRecolte(), "nom": "VueRec"}, _modele_rec)
assert _modele_rec.active == ["VueRec"], _modele_rec.active
assert _g_rec["_brut"]["aretes"] == 1, _g_rec["_brut"]
assert any("GetVisibleComponents" in d and "exception" in d for d in _g_rec["_diag"]), _g_rec["_diag"]
assert any("ActivateView" in d for d in _g_rec["_diag"]), _g_rec["_diag"]
print("O OK §171 récolte : activation + repli comp=None + diagnostics")

# ---------------------------------------------------------------------------
# P) §175 Terrain : récolte OK mais Ø faux NON supprimable (ancien
# delete_dim Select2(sm,0)) + paire en AddDiameterDimension2.
# ---------------------------------------------------------------------------

# P1) Paliers : cercle face-on > paire > profil > silh1 ; modes corrects.
_vuep = {"obj": FakeView("VueP"), "nom": "VueP", "dir": (0.0, 0.0, -1.0), "rang": 0}
_gp = {"cercles": [
           {"ent": object(), "centre": (0.0, 0.0, 0.0), "axe": (0.0, 0.0, 1.0),
            "rayon": 3.0, "silh": False},
           {"ent": object(), "centre": (-4.0, 0.0, 0.0), "axe": (1.0, 0.0, 0.0),
            "rayon": 3.0, "silh": False}],
       "sommets": [],
       "lignes": [_ligne(object(), (-4.0, 0.0, -3.0), (1.0, 0.0, 0.0)),
                  _ligne(object(), (-4.0, 0.0, 3.0), (1.0, 0.0, 0.0))]}
_cands = list(dx._cands_diametre({"axis": "X"}, _FACE6, [_vuep], {id(_vuep): _gp},
                                 6.0, "diametre"))
_tags = [c["tag"] for c in _cands]
assert _tags[0] == "cercle" and _cands[0]["mode"] == "diametre", _tags
assert "paire" in _tags and _tags.index("paire") < _tags.index("profil"), _tags
assert _tags.index("profil") < _tags.index("silh1"), _tags
_prof = _cands[_tags.index("profil")]
assert _prof["mode"] == "lineaire_radial", _prof
assert abs(math.dist(_prof["reps"][0], _prof["reps"][1]) - 6.0) <= 1e-9, _prof["reps"]
_paire = _cands[_tags.index("paire")]
assert _paire["mode"] == "lineaire_radial", _paire
print("P1 OK paliers diamètre : cercle>paire>profil>silh1, modes et reps du profil")

# P2) delete_dim : Select3 muet -> repli SelectByID2 par nom, re-scan fait foi.
_m = FakeModel()
_vue = _mkvue(_m, "Vue de mise en plan2")
_dim = FakeDim(0.0072, name="D9")
_dim.model = _m
_dim.ann_ok = False
_vue["obj"].dims.append(_dim)
_ok_del, _det_del = dx.delete_dim(_m, _vue, _dim)
assert _ok_del and _vue["obj"].dims == [], (_det_del, _vue["obj"].dims)
assert "Select3" in _det_del and "SelectByID2 DIMENSION 'D9'" in _det_del, _det_del
print("P2 OK delete_dim : repli SelectByID2 après Select3 muet, suppression revérifiée")

# P3) delete_dim : toutes voies muettes -> False diagnostiqué, rien n'est caché.
_m = FakeModel()
_m.Extension.sel_dim_ok = False
_vue = _mkvue(_m, "Vue de mise en plan2")
_dim = FakeDim(0.0072, name="D9")
_dim.model = _m
_dim.ann_ok = False
_vue["obj"].dims.append(_dim)
_ok_del, _det_del = dx.delete_dim(_m, _vue, _dim)
assert not _ok_del and _vue["obj"].dims == [_dim], (_det_del, _vue["obj"].dims)
assert "re-scan" in _det_del, _det_del
print("P3 OK delete_dim : échec total diagnostiqué (voies + re-scan)")

# P4) PoseAbort : valeur fausse + suppression impossible -> exception,
# détail (valeur relue, voies) au journal, plus de retour silencieux.
_m = FakeModel()
_m.val_m = 0.0072
_m.ann_ok = False
_m.Extension.sel_dim_ok = False
_vue = _mkvue(_m, "Vue de mise en plan2")
_geoms = {id(_vue): {"cercles": [], "sommets": [], "_brut": {}, "_silh_sans": 0,
                     "lignes": [_ligne(_e1, (-4.0, 0.0, -3.0), (1.0, 0.0, 0.0)),
                                _ligne(_e2, (-4.0, 0.0, 3.0), (1.0, 0.0, 0.0))]}}
_j = JournalCap()
_abort = False
try:
    dx.pose_spec(_m, {"kind": "diameter_profil", "value_mm": 6.0, "axis": "X",
                      "label": "Ø6", "entities": ["cyl_0001"]}, _FACE6, [_vue], _geoms, _j)
except dx.PoseAbort:
    _abort = True
assert _abort, _j.lignes
assert any("NON supprimable" in l and "supprimée=False" in l for l in _j.lignes), _j.lignes
assert _vue["obj"].dims, "la fausse cote reste visible : le run doit s'arrêter sans sauver"
print("P4 OK PoseAbort : fausse cote non supprimable -> arrêt global diagnostiqué")

# P5) Silhouette sans courbe : extrémités GetStartPoint/GetEndPoint (IMathPoint).
class _SilhEnt:
    def GetCurve(self):
        return None

    def GetCurve2(self):
        return None

    def GetStartPoint(self):
        return types.SimpleNamespace(X=-0.004, Y=0.0, Z=0.003)

    def GetEndPoint(self):
        return types.SimpleNamespace(X=0.0, Y=0.0, Z=0.003)


class _VueSilh:
    def GetName2(self):
        return "VueSilh"

    def GetVisibleComponents(self):
        raise RuntimeError("composants illisibles simulé")

    def GetVisibleEntities2(self, comp, typ):
        if typ == 4:
            return [_SilhEnt()]
        return []

    def GetVisibleEntities(self, comp, typ):
        return []


_g_silh = dx.harvest({"obj": _VueSilh(), "nom": "VueSilh"}, _ModeleRecolte())
assert len(_g_silh["lignes"]) == 1 and _g_silh["lignes"][0]["silh"] is True, _g_silh
assert _g_silh["lignes"][0]["ends"] is not None, _g_silh["lignes"]
assert abs(_g_silh["lignes"][0]["point"][0] + 4.0) <= 1e-9, _g_silh["lignes"][0]["point"]
assert _g_silh["_silh_sans"] == 0, _g_silh
print("P5 OK silhouette : génératrice relue via GetStartPoint/GetEndPoint")

# ---------------------------------------------------------------------------
# Q) §176 Terrain : Ø en coupe OK (9/13) mais récolte principale
# partielle, silhouettes non sélectionnables, re-scan vide sur
# enveloppe typée, littéral chanfrein muet, filetage sans candidat.
# ---------------------------------------------------------------------------

# Q1) Récolte : fusion par type entre plans (silhouettes du plan
# comp=None + arêtes du plan composant), plus d'arrêt au 1er non-vide.
class _VueMerge:
    def GetName2(self):
        return "VueMerge"

    def GetVisibleComponents(self):
        return ["COMP"]

    def GetVisibleEntities2(self, comp, typ):
        if comp is None and typ == 4:
            return [_SilhEnt()]
        if comp is not None and typ == 1:
            return [_EntRecolte()]
        return []

    def GetVisibleEntities(self, comp, typ):
        return []


_g_merge = dx.harvest({"obj": _VueMerge(), "nom": "VueMerge"}, _ModeleRecolte())
assert _g_merge["_brut"]["aretes"] == 1 and _g_merge["_brut"]["silhouettes"] == 1, _g_merge["_brut"]
print("Q1 OK §176 récolte fusionnée par type entre plans")

# Q2) Sélection silhouette : SelectEntity muet -> Select4 avec SelectData.View.
_seldata_vu = {}


class _EntSilhSel:
    def Select4(self, append, data):
        _seldata_vu["data"] = data
        return data is not None


_vue_sel = {"obj": types.SimpleNamespace(SelectEntity=lambda e, a: False)}
_sm_sel = types.SimpleNamespace(
    CreateSelectData=lambda: types.SimpleNamespace(View=None))
_ok_sel = dx._select_ent(_vue_sel, _EntSilhSel(), False,
                         types.SimpleNamespace(SelectionManager=_sm_sel))
assert _ok_sel and _seldata_vu["data"].View is _vue_sel["obj"], _seldata_vu
print("Q2 OK §176 sélection : Select4(append, SelectData.View=vue)")

# Q3) delete_dim sans nom lisible : preuve par baisse du compteur total.
_m = FakeModel()
_vue = _mkvue(_m, "Vue de mise en plan2")
_dim = FakeDim(0.0044, name="")
_dim.model = _m
_vue["obj"].dims.append(_dim)
_ok_del, _det_del = dx.delete_dim(_m, _vue, _dim)
assert _ok_del and _vue["obj"].dims == [], (_det_del, _vue["obj"].dims)
assert "re-scan sources" in _det_del, _det_del
print("Q3 OK §176 delete_dim : nom illisible -> baisse du compteur revérifiée")

# Q4) Littéral : SetText muet sur la cote, actif sur son Dimension2.
class _InnerLit:
    def __init__(self, dim):
        self.dim = dim

    def SetText(self, i, t):
        self.dim.textes[i] = t


class _DimLit(FakeDim):
    def SetText(self, i, t):
        pass

    def GetDimension2(self, i):
        return _InnerLit(self)


_ok_lit, _det_lit = dx.set_literal_verified(_DimLit(0.0044), "0,8 × 45°")
assert _ok_lit, _det_lit
print("Q4 OK §176 littéral : cible Dimension2 vérifiée et relue")

# Q5) Filetage sans candidat : rayons axiaux journalisés (diagnostic).
_m = FakeModel()
_vue = _mkvue(_m, "Vue en coupe A-A")
_geoms = {id(_vue): {"cercles": [], "sommets": [], "_brut": {}, "_silh_sans": 0,
                     "lignes": [_ligne(_e1, (-4.0, -7.5, 0.0), (1.0, 0.0, 0.0), silh=False),
                                _ligne(_e2, (-4.0, 7.5, 0.0), (1.0, 0.0, 0.0), silh=False)]}}
_j = JournalCap()
_ok, _vo = dx.pose_spec(_m, {"kind": "thread", "value_mm": 4.0, "nominal_mm": 4.0,
                             "drill_diameter_mm": 3.3, "designation": "M4x0.7",
                             "label": "M4x0.7", "interne": True, "axis": "X",
                             "entities": ["cyl_0004"]}, _FACE6, [_vue], _geoms, _j)
assert not _ok, _j.lignes
assert any("candidats M4x0.7 (aucun retenu)" in l and "axiales=2" in l
           and "offsets=[-7.5, 7.5]" in l
           for l in _j.lignes), _j.lignes
print("Q5 OK §176 diagnostic candidats : rayons axiaux au journal")

# ---------------------------------------------------------------------------
# R) §177 Terrain : jambe chanfrein mesurée 0,8 juste mais attendue
# 4,4 (attendu par défaut = embouchure) ; identification de cote
# muette sur toutes les enveloppes ; diagnostic candidats trop discret.
# ---------------------------------------------------------------------------

# R1) Candidats chanfrein : attendu explicite par candidat.
_spec_ch = {"kind": "chamfer", "value_mm": 4.4, "mouth_diameter_mm": 4.4,
            "leg_mm": 0.8, "axial_mm": 0.8, "angle_deg": 45.0,
            "label": "0,8 × 45°", "axis": "X", "interne": False}
_vuech = {"obj": FakeView("VueCh"), "nom": "VueCh", "dir": (0.0, 0.0, 1.0), "rang": 0}
_gch = {"cercles": [
            {"ent": object(), "centre": (0.0, 0.0, 0.0), "axe": (1.0, 0.0, 0.0),
             "rayon": 2.2, "silh": False},
            {"ent": object(), "centre": (-0.8, 0.0, 0.0), "axe": (1.0, 0.0, 0.0),
             "rayon": 3.0, "silh": False}],
        "sommets": [], "lignes": []}
_cands_ch = dx._cands_chanfrein_fallback(_spec_ch, _face_cone, [_vuech],
                                         {id(_vuech): _gch})
_jambe = [c for c in _cands_ch if c["tag"] == "chanfrein-jambe"]
assert _jambe and abs(_jambe[0]["attendu"] - 0.8) <= 1e-9, _cands_ch
print("R1 OK §177 chanfrein : attendu jambe = 0,8 explicite par candidat")

# R2) Pose jambe de repli : valeur 0,8 relue conforme, angle au texte.
_m = FakeModel()
_m.val_m = 0.0008
_vue = _mkvue(_m, "Vue de mise en plan2")
_vo = _vue["obj"]
_g2 = {"cercles": _gch["cercles"], "sommets": [], "lignes": [],
       "_brut": {}, "_silh_sans": 0}
_j = JournalCap()
_ok, _vo_ok = dx.pose_spec(_m, _spec_ch, _face_cone, [_vue], {id(_vue): _g2}, _j)
assert _ok and _vo_ok is _vue, _j.lignes
assert "45°" in _vue["obj"].dims[-1].textes.get(2, ""), _vue["obj"].dims[-1].textes
print("R2 OK §177 jambe posée : 0,8 relue + « × 45° » au texte")

# R3) delete_dim : annotation absente mais la cote elle-même sélectionnable.
class _DimAnn(FakeDim):
    def GetAnnotation(self):
        return None

    def Select3(self, append=False, data=None):
        if self.model is not None:
            self.model.selected_dim = self
            self.model.nb = 1
            return True
        return False


_m = FakeModel()
_vue = _mkvue(_m, "Vue de mise en plan2")
_dim = _DimAnn(0.0044, name="D7")
_dim.model = _m
_vue["obj"].dims.append(_dim)
_ok_del, _det_del = dx.delete_dim(_m, _vue, _dim)
assert _ok_del and _vue["obj"].dims == [], (_det_del, _vue["obj"].dims)
assert _det_del.startswith("res="), _det_del
print("R3 OK §177 delete_dim : Select3 sur la cote elle-même, en-tête diagnostique")

# R4) Diagnostic candidats aussi quand des essais ont échoué (filetage).
_m = FakeModel()
_vue = _mkvue(_m, "Vue en coupe A-A")
_vue["obj"].SelectEntity = lambda e, a: False
_geoms = {id(_vue): {"cercles": [], "sommets": [], "_brut": {}, "_silh_sans": 0,
                     "lignes": [_ligne(_e1, (-4.0, -1.65, 0.0), (1.0, 0.0, 0.0), silh=False),
                                _ligne(_e2, (-4.0, 1.65, 0.0), (1.0, 0.0, 0.0), silh=False)]}}
_j = JournalCap()
_ok, _vo = dx.pose_spec(_m, {"kind": "thread", "value_mm": 4.0, "nominal_mm": 4.0,
                             "drill_diameter_mm": 3.3, "designation": "M4x0.7",
                             "label": "M4x0.7", "interne": True, "axis": "X",
                             "entities": ["cyl_0004"]}, _FACE6, [_vue], _geoms, _j)
assert not _ok, _j.lignes
assert any("candidats M4x0.7 (aucun retenu)" in l and "diam=3.3" in l
           and "offsets=[-1.65, 1.65]" in l
           for l in _j.lignes), _j.lignes
print("R4 OK §177 diagnostic candidats journalisé même après essais")

# ---------------------------------------------------------------------------
# S) §178 Terrain 12/13 : activation de vue typée muette (silhouettes
# refusées), désignation « M4x0.71 » à recaler sur le pas standard.
# ---------------------------------------------------------------------------
_des, _nom, _pas = dx._designation("M4x0.71")
assert _des == "M4x0.7" and _pas == 0.7, (_des, _pas)
_des, _nom, _pas = dx._designation("M6x1.0")
assert _des == "M6x1.0" and _pas == 1.0, (_des, _pas)
_des, _nom, _pas = dx._designation("M4x0.5")
assert _des == "M4x0.5" and _pas == 0.5, (_des, _pas)
print("S1 OK §178 désignation : pas standard recalé, pas fin préservé")

_m = FakeModel()
_vue = _mkvue(_m, "Vue de mise en plan2")
assert dx._activate_view(_m, "Vue de mise en plan2") is True
assert _m.current is _vue["obj"]
print("S2 OK §178 activation de vue multi-enveloppes")

# ---------------------------------------------------------------------------
# T) §179 Terrain : diam=0.0 — foret HoleWzd lu 0,0 qui bloquait le
# repli sketch ; offsets de diagnostic hors plan de vue.
# ---------------------------------------------------------------------------
_arbre_t = [{"type": "HoleWzd", "name": "TrouM4",
             "params": {"Diameter_mm": 0.0, "HoleDepth_mm": 0.0,
                        "ThreadCallout": "M4x0.7"},
             "subfeatures": [
                 {"type": "CosmeticThread", "name": "cos", "params": {},
                  "subfeatures": []},
                 {"type": "Sketch", "name": "esquisse", "params": {},
                  "subfeatures": [], "sketch_dimensions": [
                      {"name": "diam_taraudage", "system_value": 0.0033}]},
             ]}]
_faits_t = dx.faits_arbre(_arbre_t)
assert _faits_t["threads"] and abs(_faits_t["threads"][0]["drill_diameter_mm"] - 3.3) <= 1e-9, _faits_t
print("T1 OK §179 foret : Diameter 0,0 écarté, Ø3,3 relu dans le sketch")

_m = FakeModel()
_m.val_m = 0.004
_vue = _mkvue(_m, "Vue en coupe A-A")
_geoms = {id(_vue): {"cercles": [], "sommets": [], "_brut": {}, "_silh_sans": 0,
                     "lignes": [_ligne(_e1, (-4.0, -2.0, 0.0), (1.0, 0.0, 0.0), silh=False),
                                _ligne(_e2, (-4.0, 2.0, 0.0), (1.0, 0.0, 0.0), silh=False)]}}
_j = JournalCap()
_ok, _vo = dx.pose_spec(_m, {"kind": "thread", "value_mm": 4.0, "nominal_mm": 4.0,
                             "drill_diameter_mm": 0.0, "designation": "M4x0.7",
                             "label": "M4x0.7", "interne": True, "axis": "X",
                             "entities": ["cyl_0004"]},
                        dict(_FACE6, diameter_mm=4.0), [_vue], _geoms, _j)
assert _ok, _j.lignes
print("T2 OK §179 pose : foret 0,0 ignoré, nominal utilisé et relu")

_vuet = {"obj": FakeView("VueT"), "nom": "VueT", "dir": (0.0, 0.0, -1.0), "rang": 0}
_gt = {"cercles": [], "sommets": [],
       "lignes": [_ligne(object(), (-4.0, -1.65, 0.0), (1.0, 0.0, 0.0), silh=False),
                  _ligne(object(), (-4.0, 1.65, 0.0), (1.0, 0.0, 0.0), silh=False)]}
_diag_t = []
list(dx._cands_diametre({"axis": "X"}, _FACE6, [_vuet], {id(_vuet): _gt}, 3.3,
                        "lineaire_radial", diag=_diag_t))
assert any("offsets=[-1.65, 1.65]" in d for d in _diag_t), _diag_t
print("T3 OK §179 diagnostic : offsets signés dans le plan de la vue")

# ---------------------------------------------------------------------------
# U) §180 Terrain : foret toujours absent après §179 (diam=4,0 nominal
# cherché) ; AddSpecificDimension rend None (méthode Extension) ;
# rayon de génératrice de section lu à l'apex (0,0).
# ---------------------------------------------------------------------------
_m = FakeModel()
_m.val_m = 0.0033
_vue = _mkvue(_m, "Vue en coupe A-A")
_geoms = {id(_vue): {"cercles": [], "sommets": [], "_brut": {}, "_silh_sans": 0,
                     "lignes": [_ligne(_e1, (-4.0, -1.65, 0.0), (1.0, 0.0, 0.0), silh=False),
                                _ligne(_e2, (-4.0, 1.65, 0.0), (1.0, 0.0, 0.0), silh=False)]}}
_j = JournalCap()
_ok, _vo = dx.pose_spec(_m, {"kind": "thread", "value_mm": 4.0, "nominal_mm": 4.0,
                             "drill_diameter_mm": None, "designation": "M4x0.7",
                             "label": "M4x0.7", "interne": True, "axis": "X",
                             "entities": ["cyl_drill"]},
                        dict(_FACE6, diameter_mm=3.3, face_id="cyl_drill"),
                        [_vue], _geoms, _j)
assert _ok, _j.lignes
assert _vue["obj"].dims[-1].textes.get(1) == "M4x0.7", _vue["obj"].dims[-1].textes  # §245 préfixe piloté (référence M4)
print("U1 OK §180/§245 filetage : foret relu sur la face cylindrique du trou, préfixe piloté")

# ---------------------------------------------------------------------------
# V) §181 Terrain : littéral « NON vérifié ('') » — GetText(0) TextAll
# est réservé à l'écriture, le littéral se relit au préfixe (1) ;
# SelectByID2 callout VARIANT -> exception (None).
# ---------------------------------------------------------------------------
class _DimPrefixe(FakeDim):
    """Sémantique officielle : SetText(0) range dans le préfixe,
    GetText(0) rend toujours "" (TextAll réservé à l'écriture)."""

    def SetText(self, i, t):
        if i == 0:
            self.textes[1] = t
        else:
            self.textes[i] = t

    def GetText(self, i):
        if i == 0:
            return ""
        return self.textes.get(i, "")


_ok_lit, _det_lit = dx.set_literal_verified(_DimPrefixe(0.0033), "M4x0.7")
assert _ok_lit, _det_lit
print("V1 OK §181 littéral : relu au préfixe après SetText(0)")


class _AnnNone:
    def __init__(self, dim):
        self.dim = dim
        self.model = None

    def Select3(self, append=False, data=None):
        if data is None and self.model is not None:
            self.model.selected_dim = self.dim
            self.model.nb = 1
            return True
        return False


class _DimNone(FakeDim):
    def GetAnnotation(self):
        a = _AnnNone(self)
        a.model = self.model
        return a


_m = FakeModel()
_vue = _mkvue(_m, "Vue en coupe A-A")
_dim = _DimNone(0.0033, name="RD2")
_dim.model = _m
_vue["obj"].dims.append(_dim)
_ok_del, _det_del = dx.delete_dim(_m, _vue, _dim)
assert _ok_del and _vue["obj"].dims == [], (_det_del, _vue["obj"].dims)
assert "Select3(None)" in _det_del, _det_del
print("V2 OK §181 delete : Select3 sans SelectData sélectionne l'annotation")

# ---------------------------------------------------------------------------
# W) §182 Terrain : M4x0.7 posée (littéral relu au préfixe) ; chanfrein
# natif via Extension rend tuple[2] (sorties byref pywin32).
# ---------------------------------------------------------------------------
_dim_w = FakeDim(0.0008)
assert dx._flex_dim((_dim_w, 0)) is _dim_w
assert dx._flex_dim((0, _dim_w)) is _dim_w
assert dx._flex_dim(_dim_w) is _dim_w
assert dx._flex_dim(None) is None
print("W1 OK §182 _flex_dim : tuple typé dépaqueté sur la cote")

_m = FakeModel()
_eg, _el = object(), object()
_vue = _mkvue(_m, "Vue de mise en plan2")
_geoms = {id(_vue): {"cercles": [], "sommets": [], "_brut": {}, "_silh_sans": 0,
                     "lignes": [
                         _ligne(_eg, (0.0, 2.2, 0.0), (-0.7071, 0.7071, 0.0),
                                ends=((0.0, 2.2, 0.0), (-0.8, 3.0, 0.0)), silh=False),
                         _ligne(_el, (-4.0, 3.0, 0.0), (-1.0, 0.0, 0.0),
                                ends=((-0.8, 3.0, 0.0), (-8.0, 3.0, 0.0)), silh=False)]}}
_m.specific_dim = FakeDim(0.0008, textes={0: "0,8 × 45°"}, name="DNAT2")
_m.specific_dim.model = _m


def _specific_tuple(x, y, z, typ, err):
    _m.specific_calls.append((x, y, typ))
    d = _m.specific_dim
    if d is not None and _m.current is not None:
        _m.current.dims.append(d)
        _m.selected_dim = d
        _m.nb = 1
    return (d, 0)


_m.Extension.AddSpecificDimension = _specific_tuple
_j = JournalCap()
_ok, _vo = dx.pose_spec(_m, _spec_ch, _face_cone, [_vue], _geoms, _j)
assert _ok and _vo is _vue, _j.lignes
assert any("chanfrein natif posé" in l for l in _j.lignes), _j.lignes
print("W2 OK §182 chanfrein natif : réponse tuple de l'Extension dépaquetée, cote posée")

# ---------------------------------------------------------------------------
# X) §183 Terrain 13/13 : natif = arête chanfrein seule (type 10) ;
# diagnostic arbre des filetages cosmétiques (M6 externe absent).
# ---------------------------------------------------------------------------
_arbre_x = [{"type": "Revolution", "name": "Revolve1", "params": {},
             "subfeatures": [{"type": "CosmeticThread", "name": "cosM6",
                              "params": {"ThreadCallout": "M6x1.0",
                                         "Diameter_mm": 3.0},
                              "subfeatures": []}]}]
_diag_x = dx._diag_threads(_arbre_x)
assert len(_diag_x) == 1 and "cosM6" in _diag_x[0] and "M6x1.0" in _diag_x[0], _diag_x
print("X1 OK §183 diagnostic arbre : filetages cosmétiques listés au journal")

# ---------------------------------------------------------------------------
# Y) §184 Terrain : M4 posée ENTRE le foret Ø3,3 et le Ø10 en coupe,
# mesurée 3,35 = (Ø10-Ø3,3)/2 à 0,05 près du Ø3,3 visé. La paire
# diamétrale exige chaque génératrice à Ø/2 de l'axe, côtés opposés,
# en recouvrement axial (même tronçon).
# ---------------------------------------------------------------------------
_e_out_h, _e_drill_h, _e_drill_b, _e_out_b = object(), object(), object(), object()
_vuey = {"obj": FakeView("VueY"), "nom": "VueY", "dir": (0.0, 0.0, -1.0), "rang": 0}
_gy = {"cercles": [], "sommets": [],
       "lignes": [_ligne(_e_out_h, (-4.0, 5.0, 0.0), (1.0, 0.0, 0.0), silh=False),
                  _ligne(_e_drill_h, (-4.0, 1.65, 0.0), (1.0, 0.0, 0.0), silh=False),
                  _ligne(_e_drill_b, (-4.0, -1.65, 0.0), (1.0, 0.0, 0.0), silh=False),
                  _ligne(_e_out_b, (-4.0, -5.0, 0.0), (1.0, 0.0, 0.0), silh=False)]}
_paires_y = [c for c in dx._cands_diametre({"axis": "X"}, _FACE6, [_vuey],
                                           {id(_vuey): _gy}, 3.3, "lineaire_radial")
             if c["tag"] == "paire"]
assert len(_paires_y) == 1 and _paires_y[0]["ents"] == [_e_drill_h, _e_drill_b], _paires_y
print("Y1 OK §184 paire diamétrale : (Ø10-Ø3,3)/2=3,35 rejetée, paire du foret seule retenue")

_m = FakeModel()
_m.val_m = 0.0033
_vue = _mkvue(_m, "Vue en coupe A-A")
_geoms = {id(_vue): {"cercles": [], "sommets": [], "_brut": {}, "_silh_sans": 0,
                     "lignes": [_ligne(_e_out_h, (-4.0, 5.0, 0.0), (1.0, 0.0, 0.0), silh=False),
                                _ligne(_e_drill_h, (-4.0, 1.65, 0.0), (1.0, 0.0, 0.0), silh=False),
                                _ligne(_e_drill_b, (-4.0, -1.65, 0.0), (1.0, 0.0, 0.0), silh=False),
                                _ligne(_e_out_b, (-4.0, -5.0, 0.0), (1.0, 0.0, 0.0), silh=False)]}}
_j = JournalCap()
_ok, _vo = dx.pose_spec(_m, {"kind": "thread", "value_mm": 4.0, "nominal_mm": 4.0,
                             "drill_diameter_mm": 3.3, "designation": "M4x0.7",
                             "label": "M4x0.7", "interne": True, "axis": "X",
                             "entities": ["cyl_drill"]},
                        dict(_FACE6, diameter_mm=3.3, face_id="cyl_drill"),
                        [_vue], _geoms, _j)
assert _ok, _j.lignes
assert _vue["obj"].sel == [(_e_drill_h, False), (_e_drill_b, True)], _vue["obj"].sel
assert _vue["obj"].dims[-1].textes.get(1) == "M4x0.7", _vue["obj"].dims[-1].textes  # §245 préfixe piloté
print("Y2 OK §184/§245 pose M4 : sélection des deux parois du foret, préfixe piloté posé")

_ea, _eb, _ec = object(), object(), object()
_gy3 = {"cercles": [], "sommets": [],
        "lignes": [_ligne(_ea, (-5.0, 3.0, 0.0), (1.0, 0.0, 0.0),
                          ends=((-8.0, 3.0, 0.0), (-2.0, 3.0, 0.0)), silh=False),
                   _ligne(_eb, (-17.0, -3.0, 0.0), (1.0, 0.0, 0.0),
                          ends=((-20.0, -3.0, 0.0), (-14.0, -3.0, 0.0)), silh=False),
                   _ligne(_ec, (-5.0, -3.0, 0.0), (1.0, 0.0, 0.0),
                          ends=((-8.0, -3.0, 0.0), (-2.0, -3.0, 0.0)), silh=False)]}
_paires_y3 = [c for c in dx._cands_diametre({"axis": "X"}, _FACE6, [_vuey],
                                            {id(_vuey): _gy3}, 6.0, "diametre")
               if c["tag"] == "paire"]
assert [c["ents"] for c in _paires_y3] == [[_ea, _ec]], _paires_y3
print("Y3 OK §184 paire diamétrale : stations disjointes rejetées, même tronçon retenu")

# ---------------------------------------------------------------------------
# Z) §185 Terrain : natif §183 à sélection simple rend (code, None)
# sans cote créée (re-scan stable) — l'ancien _flex_dim prenait
# l'entier pour une cote insupprimable et avortait le run.
# ---------------------------------------------------------------------------
_dim_z = FakeDim(0.0008)
assert dx._flex_dim((0, None)) is None
assert dx._flex_dim(0) is None
assert dx._flex_dim((None, _dim_z)) is _dim_z
assert dx._flex_dim((_dim_z, 0)) is _dim_z


class _DimSansDimension(FakeDim):
    def GetDimension2(self, i):
        return None


_dim_z2 = _DimSansDimension(0.0008, name="DZ2")
assert dx._flex_dim((0, _dim_z2)) is _dim_z2
print("Z1 OK §185 _flex_dim : tuple d'échec -> None, cote par nom si GetDimension2 muet")

_m = FakeModel()
_vue = _mkvue(_m, "Vue de mise en plan2")
_geoms = {id(_vue): {"cercles": [], "sommets": [], "_brut": {}, "_silh_sans": 0,
                     "lignes": [
                         _ligne(_eg, (0.0, 2.2, 0.0), (-0.7071, 0.7071, 0.0),
                                ends=((0.0, 2.2, 0.0), (-0.8, 3.0, 0.0)), silh=False),
                         _ligne(_el, (-4.0, 3.0, 0.0), (-1.0, 0.0, 0.0),
                                ends=((-0.8, 3.0, 0.0), (-8.0, 3.0, 0.0)), silh=False)]}}
_m.Extension.AddSpecificDimension = lambda x, y, z, t, e: (0, None)
_m.AddSpecificDimension = lambda *a: (0, None)
_j = JournalCap()
_ok_nat, _vue_nat, _refus_nat = dx.try_native_chamfer(_m, _spec_ch, _face_cone,
                                                      [_vue], _geoms, _j, "0,8 × 45°")
assert not _ok_nat and _vue_nat is None, (_ok_nat, _vue_nat, _j.lignes)
assert any("sans cote" in r for r in _refus_nat), _refus_nat
assert _vue["obj"].dims == [], _vue["obj"].dims
print("Z2 OK §185 natif : création refusée dégradée en repli, aucun arrêt")

_ok_scal, _det_scal = dx.delete_dim(_m, _vue, 0)
assert not _ok_scal and "scalaire" in _det_scal, _det_scal
print("Z3 OK §185 delete_dim : res scalaire refusé sans exception ni voie parasite")

_diag_z = dx._diag_threads([{"type": "Revolution", "name": "Rev1", "params": {},
                             "subfeatures": []},
                            {"type": "HoleWzd", "name": "Trou1", "params": {},
                             "subfeatures": []}])
assert len(_diag_z) == 1 and "aucun type thread" in _diag_z[0] \
    and "Revolution:Rev1" in _diag_z[0] and "HoleWzd:Trou1" in _diag_z[0], _diag_z
print("Z4 OK §185 diagnostic arbre : sans thread lu, l'arbre lu est listé")

# ---------------------------------------------------------------------------
# AA) §186 Recherche officielle : Insert > Annotations > Cosmetic
# Thread = feature absorbée (sous-feature du propriétaire) ; lecture
# par GetFirstSubFeature puis GetNextSubFeature() SUR la sous-feature
# (sans argument), GetTypeName() == "CosmeticThread", puis
# AccessSelections(doc) avant Edge() (exemple API 2024).
# ---------------------------------------------------------------------------
class _Feat186:
    def __init__(self, name, typ, params=None, subs=None):
        self._name = name
        self._typ = typ
        self._params = params or {}
        self._subs = list(subs or [])
        for _i, _s in enumerate(self._subs):
            _s._next_sub = self._subs[_i + 1] if _i + 1 < len(self._subs) else None
        self._next_sub = None
        self._next = None

    @property
    def Name(self):
        return self._name

    def GetTypeName2(self):
        return self._typ

    def GetTypeName(self):
        return self._typ

    def GetDefinition(self):
        return types.SimpleNamespace(**self._params)

    def GetFirstSubFeature(self):
        return self._subs[0] if self._subs else None

    def GetNextSubFeature(self, *args):
        if args:
            raise TypeError("signature officielle : aucun argument")
        return self._next_sub

    def GetNextFeature(self):
        return self._next

    def GetFirstDisplayDimension(self):
        return None

    def GetSpecificFeature2(self):
        return None


_sk186 = _Feat186("EsquisseRev", "ProfileFeature")
_cos186 = _Feat186("Représentation de filetage", "CosmeticThread",
                   {"ThreadCallout": "M6x1.0", "Size": "M6x1.0",
                    "BlindDepth": 0.003, "Diameter": 0.006})
_rev186 = _Feat186("Révolution1", "Revolution", subs=[_sk186, _cos186])
_skh186 = _Feat186("EsquisseTrou", "ProfileFeature")
_cosh186 = _Feat186("Filetage de perçage1", "CosmeticThread",
                    {"ThreadCallout": "Trou taraudé M4x0.7", "BlindDepth": 0.008})
_hole186 = _Feat186("Trou taraudé M4x0.71", "HoleWzd", subs=[_skh186, _cosh186])
_rev186._next = _hole186
_arbre186 = dx.read_feature_tree(types.SimpleNamespace(FirstFeature=_rev186))
assert [s["type"] for s in _arbre186[0]["subfeatures"]] == \
    ["ProfileFeature", "CosmeticThread"], _arbre186[0]["subfeatures"]
_faits186 = {t["designation"]: t for t in dx.faits_arbre(_arbre186)["threads"]}
assert _faits186["M6x1.0"]["interne"] is False and \
    abs(_faits186["M6x1.0"]["depth_mm"] - 3.0) <= 1e-9, _faits186
assert _faits186["M4x0.7"]["interne"] is True and \
    abs(_faits186["M4x0.7"]["depth_mm"] - 8.0) <= 1e-9, _faits186
assert any("M6x1.0" in l for l in dx._diag_threads(_arbre186)), dx._diag_threads(_arbre186)
print("AA1 OK §186 traversée : cosmétiques en 2e sous-feature atteints (M6 externe lu)")

_appels186 = []


class _Arete186:
    def GetCurve(self):
        return types.SimpleNamespace(
            IsCircle=True, CircleParams=[-0.002, 0.0, 0.0, -1.0, 0.0, 0.0, 0.003])

    def GetCurveParams2(self):
        return [-0.002, 0.0, 0.0, -1.0, 0.0, 0.0, 0.003]


class _Def186:
    ThreadCallout = "M6x1.0"
    BlindDepth = 0.003
    Diameter = 0.006

    def AccessSelections(self, doc, comp):
        _appels186.append(doc)
        return True

    def Edge(self):
        return _Arete186()

    def ReleaseSelectionAccess(self):
        _appels186.append("release")


_doc186 = object()
_prm186 = dx._params_definition(
    types.SimpleNamespace(GetDefinition=lambda: _Def186()), _doc186)
assert _prm186.get("ThreadCallout") == "M6x1.0" and \
    abs(_prm186.get("BlindDepth_mm") - 3.0) <= 1e-9, _prm186
assert abs(_prm186.get("EdgeRadius_mm") - 3.0) <= 1e-9 and \
    _prm186.get("EdgeCentre_mm") == [-2.0, 0.0, 0.0], _prm186
assert _appels186 == [_doc186, "release"], _appels186
print("AA2 OK §186 cosmétique : AccessSelections(doc) -> Edge() -> ReleaseSelectionAccess")

# ---------------------------------------------------------------------------
# AB) §187 Terrain (§185) : récolte principale sans arêtes (0 cercle)
# -> la cote 20 partait entre deux génératrices axiales (2356 mm
# relue, suppression refusée). Les bouts de lignes axiales/diagonales
# ne sont plus des appuis de longueur ; les transverses restent OK.
# ---------------------------------------------------------------------------
_eP1, _eP2, _eC1, _eC2 = object(), object(), object(), object()
_vuep187 = {"obj": FakeView("VueP187"), "nom": "VueP187", "dir": (0.0, 0.0, -1.0),
            "rang": 0, "coupe": False}
_gp187 = {"cercles": [], "sommets": [],
          "lignes": [_ligne(_eP1, (-20.0, 7.5, 0.0), (1.0, 0.0, 0.0),
                            ends=((-20.0, 7.5, 0.0), (-8.0, 7.5, 0.0)), silh=True),
                     _ligne(_eP2, (-2.0, 3.0, 0.0), (1.0, 0.0, 0.0),
                            ends=((-2.0, 3.0, 0.0), (0.0, 3.0, 0.0)), silh=True)]}
_vuec187 = {"obj": FakeView("VueC187"), "nom": "VueC187", "dir": (0.0, 0.0, -1.0),
            "rang": 0, "coupe": True}
_gc187 = {"cercles": [],
          "sommets": [{"ent": _eC1, "point": (0.0, 3.0, 0.0)},
                      {"ent": _eC2, "point": (-20.0, 3.0, 0.0)}],
          "lignes": []}
_spec187 = {"kind": "overall", "value_mm": 20.0, "axis": "X",
            "points_mm": [[0.0, 0.0, 0.0], [-20.0, 0.0, 0.0]]}
_cands187 = list(dx._cands_axial(_spec187, _FACE6, [_vuep187, _vuec187],
                                 {id(_vuep187): _gp187, id(_vuec187): _gc187}, 20.0))
assert _cands187 and all(c["vue"] is _vuec187 for c in _cands187), _cands187
assert _cands187[0]["ents"] == [_eC1, _eC2], _cands187[0]
print("AB1 OK §187 axial : génératrices axiales écartées, appuis de coupe retenus")

_eT1, _eT2 = object(), object()
_gc187b = {"cercles": [], "sommets": [],
           "lignes": [_ligne(_eT1, (0.0, 3.0, 0.0), (0.0, 1.0, 0.0),
                             ends=((0.0, -3.0, 0.0), (0.0, 3.0, 0.0)), silh=False),
                      _ligne(_eT2, (-20.0, 3.0, 0.0), (0.0, 1.0, 0.0),
                             ends=((-20.0, -3.0, 0.0), (-20.0, 3.0, 0.0)), silh=False)]}
_cands187b = list(dx._cands_axial(_spec187, _FACE6, [_vuec187],
                                  {id(_vuec187): _gc187b}, 20.0))
assert any(c["ents"] == [_eT1, _eT2] for c in _cands187b), _cands187b
print("AB2 OK §187 axial : lignes transverses de coupe toujours appuis valides")

# ---------------------------------------------------------------------------
# AC) §188 Choix utilisateur : la coupe ne reçoit que l'exclusif
# coupe (taraudage interne) ; M4 appuyée sur la représentation
# cosmétique du taraudage (Ø majeur nominal) plutôt que le foret.
# ---------------------------------------------------------------------------
_m = FakeModel()
_m.val_m = 0.006
_vue = _mkvue(_m, "Vue en coupe A-A")
_geoms = {id(_vue): {"cercles": [], "sommets": [], "_brut": {}, "_silh_sans": 0,
                     "lignes": [_ligne(_e1, (-4.0, 0.0, -3.0), (1.0, 0.0, 0.0), silh=False),
                                _ligne(_e2, (-4.0, 0.0, 3.0), (1.0, 0.0, 0.0), silh=False)]}}
_j = JournalCap()
_ok, _vo = dx.pose_spec(_m, {"kind": "diameter_profil", "value_mm": 6.0, "axis": "X",
                             "label": "Ø6", "entities": ["cyl_0001"]}, _FACE6, [_vue], _geoms, _j)
assert not _ok and _vue["obj"].dims == [] and _m.created == [], (_j.lignes, _m.created)
assert any("non posée" in l for l in _j.lignes), _j.lignes
print("AC1 OK §188 vue : Ø externe jamais posé en coupe (non posée journalisée)")

_e_arc = object()
_vuep188 = {"obj": FakeView("VueP188"), "nom": "VueP188", "dir": (0.0, 0.0, -1.0),
            "rang": 0, "coupe": False}
_gp188 = {"cercles": [], "sommets": [],
          "lignes": [_ligne(_e_arc, (-20.0, 6.5, 0.0), (-0.7071, 0.7071, 0.0),
                            ends=((-20.0, 6.5, 0.0), (-19.0, 7.5, 0.0)), silh=True)]}
_cands188 = list(dx._cands_rayon([_vuep188], {id(_vuep188): _gp188}, 1.0))
assert _cands188 and _cands188[0]["tag"] == "rayon-arc" \
    and _cands188[0]["ents"] == [_e_arc], _cands188
print("AC2 OK §188 rayon : arc de silhouette R1 candidat en vue principale")

_ec1, _ec2, _ed1, _ed2 = object(), object(), object(), object()
_m = FakeModel()
_m.val_m = 0.004
_vue = _mkvue(_m, "Vue en coupe A-A")
_geoms = {id(_vue): {"cercles": [], "sommets": [], "_brut": {}, "_silh_sans": 0,
                     "lignes": [
                         _ligne(_ec1, (-10.0, 2.0, 0.0), (1.0, 0.0, 0.0),
                                ends=((-10.0, 2.0, 0.0), (-18.0, 2.0, 0.0)), silh=False),
                         _ligne(_ed1, (-10.0, 1.65, 0.0), (1.0, 0.0, 0.0),
                                ends=((-10.0, 1.65, 0.0), (-21.5, 1.65, 0.0)), silh=False),
                         _ligne(_ec2, (-10.0, -2.0, 0.0), (1.0, 0.0, 0.0),
                                ends=((-10.0, -2.0, 0.0), (-18.0, -2.0, 0.0)), silh=False),
                         _ligne(_ed2, (-10.0, -1.65, 0.0), (1.0, 0.0, 0.0),
                                ends=((-10.0, -1.65, 0.0), (-21.5, -1.65, 0.0)), silh=False)]}}
_j = JournalCap()
_spec188 = {"kind": "thread", "value_mm": 4.0, "nominal_mm": 4.0,
            "drill_diameter_mm": 3.3, "designation": "M4x0.7",
            "label": "M4x0.7", "interne": True, "axis": "X",
            "entities": ["cyl_drill"]}
_face188 = dict(_FACE6, diameter_mm=3.3, face_id="cyl_drill")
_csc188 = dx._cands_thread_cosmetic(_spec188, _face188, [_vue], _geoms)
assert len(_csc188) == 1 and _csc188[0]["ents"] == [_ec1, _ec2] \
    and _csc188[0]["attendu"] == 4.0, _csc188
_ok, _vo = dx.pose_spec(_m, _spec188, _face188, [_vue], _geoms, _j)
assert _ok and _vo is _vue, _j.lignes
assert _vue["obj"].sel == [(_ec1, False), (_ec2, True)], _vue["obj"].sel
# §245 (référence RD9/RD2) : valeur = nominal -> valeur nue
# pilotée <DIM> seule, slots vides (fini « M » + « x0.7 » §221).
assert _vue["obj"].dims[-1].textes.get(1) == "" and \
    _vue["obj"].dims[-1].textes.get(2) == "", _vue["obj"].dims[-1].textes
print("AC3 OK §188/§245 taraudage : lignes cosmétiques Ø nominal, slots vides")

# ---------------------------------------------------------------------------
# AD) §189 Terrain §188 : arbre toujours tronqué malgré l'appel
# officiel (wrappers typés) -> repli GetFeatures(False) + owner ;
# lignes cosmétiques du taraudage non récoltées -> picking.
# ---------------------------------------------------------------------------
class _Feat189(_Feat186):
    def GetOwnerFeature(self):
        return getattr(self, "_owner", None)


_rev189 = _Feat189("Révolution1", "Revolution",
                   subs=[_Feat189("EsquisseRev", "ProfileFeature")])
_hole189 = _Feat189("Trou taraudé M4x0.71", "HoleWzd",
                    {"Diameter": 0.0033, "HoleDepth": 0.0115},
                    subs=[_Feat189("EsquisseTrou", "ProfileFeature")])
_cosM6_189 = _Feat189("Représentation de filetage", "CosmeticThread",
                      {"ThreadCallout": "M6x1.0", "Size": "M6x1.0",
                       "BlindDepth": 0.003, "Diameter": 0.006})
_cosM6_189._owner = _rev189
_cosM4_189 = _Feat189("Filetage de perçage1", "CosmeticThread",
                      {"ThreadCallout": "Trou taraudé M4x0.7", "BlindDepth": 0.008})
_cosM4_189._owner = _hole189
_rev189._next = _hole189
_fm189 = types.SimpleNamespace(
    GetFeatures=lambda top=False: [_rev189, _cosM6_189, _hole189, _cosM4_189])
_doc189 = types.SimpleNamespace(FirstFeature=_rev189, FeatureManager=_fm189)
_arbre189 = dx.read_feature_tree(_doc189)
assert [r.get("type") for r in _arbre189].count("CosmeticThread") == 2, \
    [(r.get("type"), r.get("name")) for r in _arbre189]
_faits189 = {t["designation"]: t for t in dx.faits_arbre(_arbre189)["threads"]}
assert _faits189["M6x1.0"]["interne"] is False and \
    abs(_faits189["M6x1.0"]["depth_mm"] - 3.0) <= 1e-9, _faits189
assert _faits189["M4x0.7"]["interne"] is True and \
    abs(_faits189["M4x0.7"]["drill_diameter_mm"] - 3.3) <= 1e-9, _faits189
print("AD1 OK §189 arbre : GetFeatures(False) retrouve les cosmétiques tronqués")

_m = FakeModel()
_m.val_m = 0.004
_m.Extension.SelectByID2 = lambda *a: True
_vue = _mkvue(_m, "Vue en coupe A-A")
_j = JournalCap()
_ok189, _vo189 = dx.pose_thread_cosmetic_pick(
    _m, {"kind": "thread", "value_mm": 4.0, "nominal_mm": 4.0, "pitch_mm": 0.7,
         "designation": "M4x0.7", "label": "M4x0.7", "interne": True, "axis": "X",
         "depth_mm": 8.0, "station_a_mm": -19.5, "station_b_mm": -8.0,
         "entities": ["cyl_drill"]},
    dict(_FACE6, diameter_mm=3.3, face_id="cyl_drill"), [_vue], {}, _j)
assert _ok189 and _vo189 is _vue, _j.lignes
assert any("cosmétique picking" in l and "4.00 mm relue" in l for l in _j.lignes), _j.lignes
# §245 : picking au nominal -> valeur nue pilotée <DIM> seule.
assert _vue["obj"].dims[-1].textes.get(1) == "" and \
    _vue["obj"].dims[-1].textes.get(2) == "", _vue["obj"].dims[-1].textes
print("AD2 OK §189/§245 taraudage : picking cosmétique Ø nominal, valeur nue <DIM>")

# ---------------------------------------------------------------------------
# AE) §190 Terrain §189 : cosmétiques trouvés mais paramètres None
# (fuites d'interfaces) -> lecture cosmétique isolée ; Edge en
# propriété ; picking M4 diagnostiqué quand il échoue.
# ---------------------------------------------------------------------------
_appels190 = []


class _Def190:
    Distance = 9.9  # appât type Chamfer : ne doit jamais fuiter
    ThreadCallout = "M6x1.0"
    Size = "M6x1.0"
    BlindDepth = 0.003
    Diameter = 0.005

    def AccessSelections(self, doc, comp):
        _appels190.append(doc)
        return True

    def ReleaseSelectionAccess(self):
        _appels190.append("release")


class _Arete190:
    def GetCurve(self):
        return types.SimpleNamespace(
            IsCircle=True, CircleParams=[-0.002, 0.0, 0.0, -1.0, 0.0, 0.0, 0.003])


_def190 = _Def190()
_def190.Edge = _Arete190()  # propriété, pas méthode
_feat190 = types.SimpleNamespace(GetDefinition=lambda: _def190)
_doc190 = object()
_prm190 = dx._params_definition(_feat190, _doc190, "CosmeticThread")
assert _prm190.get("ThreadCallout") == "M6x1.0" and \
    abs(_prm190.get("BlindDepth_mm") - 3.0) <= 1e-9 and \
    abs(_prm190.get("Diameter_mm") - 5.0) <= 1e-9, _prm190
assert "Distance_mm" not in _prm190 and "Distance" not in _prm190, _prm190
assert abs(_prm190.get("EdgeRadius_mm") - 3.0) <= 1e-9 and \
    _prm190.get("EdgeCentre_mm") == [-2.0, 0.0, 0.0], _prm190
assert _appels190 and _appels190[0] is _doc190 and "release" in _appels190, _appels190
print("AE1 OK §190 cosmétique isolé : paramètres lus, aucune fuite d'interface")

_info190 = dx._thread_edge_info(types.SimpleNamespace(Edge=_Arete190()))
assert abs(_info190.get("EdgeRadius_mm") - 3.0) <= 1e-9, _info190
print("AE2 OK §190 arête : Edge en propriété lu (centre/rayon)")

_m = FakeModel()
_vue = _mkvue(_m, "Vue en coupe A-A")
_j = JournalCap()
_ok190, _vo190 = dx.pose_thread_cosmetic_pick(
    _m, {"kind": "thread", "nominal_mm": 4.0, "designation": "M4x0.7",
         "label": "M4x0.7", "interne": True, "axis": "X", "entities": ["cyl_drill"]},
    dict(_FACE6, diameter_mm=3.3), [_vue], {}, _j)
assert not _ok190 and any("profondeur absente" in l or "profondeur=None" in l
                          for l in _j.lignes), _j.lignes
print("AE3 OK §190 picking : profondeur absente diagnostiquée au journal")

# ---------------------------------------------------------------------------
# AF) §191 Terrain §190 : ThreadDepth jamais lu (boucle générique
# court-circuitée par une mauvaise interface) -> sélection
# d'interface dirigée par le type ; sonde cosmétique au journal.
# ---------------------------------------------------------------------------
_def191 = types.SimpleNamespace(
    Diameter=0.0033, HoleDepth=0.0115, ThreadDepth=0.008,
    ThreadCallout="M4x0.7", BlindDepth=99.0, Distance=9.0)
_prm191 = dx._params_definition(
    types.SimpleNamespace(GetDefinition=lambda: _def191), None, "HoleWzd")
assert abs(_prm191.get("ThreadDepth_mm") - 8.0) <= 1e-9 and \
    abs(_prm191.get("HoleDepth_mm") - 11.5) <= 1e-9 and \
    abs(_prm191.get("Diameter_mm") - 3.3) <= 1e-9, _prm191
assert "BlindDepth_mm" not in _prm191 and "Distance_mm" not in _prm191, _prm191
print("AF1 OK §191 dirigé : HoleWzd -> wizard seul (ThreadDepth lu, zéro fuite)")

_prm191b = dx._params_definition(
    types.SimpleNamespace(GetDefinition=lambda: _def190), _doc190, "CosmeticThread")
assert _prm191b.get("ThreadCallout") == "M6x1.0", _prm191b
assert "_probe" in _prm191b and "M6x1.0" in _prm191b["_probe"] \
    and "raw=" in _prm191b["_probe"], _prm191b
print("AF2 OK §191 cosmétique : sonde de lecture consignée dans les paramètres")

_diag191 = dx._diag_threads([{"type": "CosmeticThread", "name": "C1",
                              "params": {"_probe": "sondeAF"}}])
assert len(_diag191) == 1 and "probe=sondeAF" in _diag191[0], _diag191
print("AF3 OK §191 diagnostic : la sonde du cosmétique est journalisée")

# ---------------------------------------------------------------------------
# AG) §192 Terrain §191 : prof=8 atteint le picking (lecture dirigée OK)
#     mais 0 sélection, et aucun probe cosmétique au journal (retour
#     anticipé nu quand GetDefinition rend None). Sonde toujours
#     présente, type vide au picking, diagnostic récolte des rayons.
# ---------------------------------------------------------------------------
def _boom192(*_a):
    raise RuntimeError("boomdef")

_prm192 = dx._params_cosmetique(
    types.SimpleNamespace(GetDefinition=_boom192), None)
assert "getdef=None" in _prm192.get("_probe", "") \
    and "boomdef" in _prm192["_probe"], _prm192
print("AG1 OK §192 sonde : GetDefinition en échec -> probe toujours présent")

_kinds192 = []


class _Ext192:
    def SelectByID2(self, name, kind, x, y, z, append, mark, callout, opt):
        _kinds192.append(kind)
        return kind == ""


assert dx._pick(_Ext192(), 0.001, 0.002, False) is True
assert "EDGE" in _kinds192 and "VERTEX" in _kinds192 and "" in _kinds192, _kinds192
print("AG2 OK §192 picking : type vide tenté après EDGE/VERTEX")

_vue192 = {"nom": "Vue en coupe A-A", "coupe": True,
           "mat": ((-1.0, 0.0, 0.0), (0.0, -1.0, 0.0), (0.0, 0.0, 1.0)),
           "proj": lambda p: (p[0] / 1000.0, p[1] / 1000.0), "obj": object()}
_face192 = {"axis": [-1, 0, 0], "origin_mm": [0, 0, 0],
            "box_min_mm": [-20.0, -1.65, -1.65],
            "box_max_mm": [-8.5, 1.65, 1.65], "diameter_mm": 3.3}
_spec192 = {"label": "M4x0.7", "kind": "thread", "interne": True,
            "nominal_mm": 4.0, "depth_mm": 8.0, "value_mm": 4.0}


def _L192(y):
    return {"dir": (-1.0, 0.0, 0.0), "point": (-12.0, y, 0.0),
            "ends": [(-20.0, y, 0.0), (-8.5, y, 0.0)],
            "ent": object(), "silh": False}


_geoms192 = {id(_vue192): {"lignes": [_L192(1.65), _L192(-1.65)],
                           "cercles": [], "sommets": []}}


class _Ext192b:
    def SelectByID2(self, *a):
        return False


_j192 = []
_ok192, _vr192 = dx.pose_thread_cosmetic_pick(
    types.SimpleNamespace(Extension=_Ext192b()), _spec192, _face192,
    [_vue192], _geoms192, _j192)
assert _ok192 is False and _vr192 is None, (_ok192, _j192)
assert any("récolte « Vue en coupe A-A »" in j and "1.65: 2" in j
           and "cible r=2" in j for j in _j192), _j192
assert any("sans sélection" in j for j in _j192), _j192
print("AG3 OK §192 picking : diagnostic récolte (rayons présents vs cible)")

# ---------------------------------------------------------------------------
# AH) §193 Terrain §192 : cosmétiques enfin lus (M6x1.0 + M4x0.7), schéma
#     14 cotes, M6 posée — mais picking M4 en couples axiaux du même
#     côté (8 p0, 0 paire), longueur M6 par points dans le vide, et
#     doublon M4 externe fantôme au schéma.
# ---------------------------------------------------------------------------
_arbre193 = [
    {"name": "Perçage taraudé", "type": "HoleWzd",
     "params": {"ThreadCallout": "M4x0.7", "Diameter_mm": 3.3,
                "ThreadDepth_mm": 8.0, "HoleDepth_mm": 11.5},
     "subfeatures": [], "sketch_dimensions": [], "display_dimensions": []},
    {"name": "Filetage de perçage1", "type": "CosmeticThread",
     "params": {"ThreadCallout": "Trou taraudé M4x0.7", "BlindDepth_mm": 8.0,
                "Diameter_mm": 4.0},
     "owner_name": "Chanfrein1", "owner_type": "Chamfer", "owner_params": {},
     "subfeatures": [], "sketch_dimensions": [], "display_dimensions": []},
]
_f193 = dx.faits_arbre(_arbre193)
assert len(_f193["threads"]) == 1, _f193["threads"]
_t193 = _f193["threads"][0]
assert _t193["interne"] is True and abs(_t193["drill_diameter_mm"] - 3.3) < 1e-9, _t193
assert abs(_t193["depth_mm"] - 8.0) < 1e-9, _t193
print("AH1 OK §193 dédup : cosmétique M4 fusionné au fait HoleWzd")

_appels193 = []


class _Ext193:
    def SelectByID2(self, name, kind, x, y, z, append, mark, callout, opt):
        _appels193.append((float(x), float(y), bool(append)))
        return kind == ""  # comme terrain §192 : le type vide accroche


_j193 = []
_ok193, _vr193 = dx.pose_thread_cosmetic_pick(
    types.SimpleNamespace(Extension=_Ext193()), _spec192, _face192,
    [_vue192], _geoms192, _j193)
assert _ok193 is False, _j193
_miroir193 = any(a2 and not a1 and abs(x1 - x2) < 1e-12 and abs(y1 + y2) < 1e-12
                 for (x1, y1, a1) in _appels193 for (x2, y2, a2) in _appels193)
assert _miroir193, _appels193
assert any("paires=" in j for j in _j193), _j193
print("AH2 OK §193 picking : paires opposées à même station (miroir axe)")

class _Ent193:
    def SelectEntity(self, append):
        return True

    def Select4(self, append, seldata):
        return True


class _Dim193:
    def GetDimension2(self, i):
        return types.SimpleNamespace(SystemValue=0.003)


class _Model193:
    def __init__(self):
        self.Extension = types.SimpleNamespace(SelectByID2=lambda *a: False)

    def AddVerticalDimension2(self, x, y, z):
        return _Dim193()

    def AddHorizontalDimension2(self, x, y, z):
        return _Dim193()


_vue193 = {"nom": "Vue de mise en plan1", "coupe": False,
           "mat": ((-1.0, 0.0, 0.0), (0.0, -1.0, 0.0), (0.0, 0.0, 1.0)),
           "proj": lambda p: (p[0] / 1000.0, p[1] / 1000.0), "obj": object()}
_face193 = {"axis": [-1, 0, 0], "origin_mm": [0, 0, 0],
            "box_min_mm": [-3.8, -3.0, -3.0], "box_max_mm": [-0.8, 3.0, 3.0],
            "diameter_mm": 6.0}
# §200 : stations en convention schéma (axe +X dominant positif,
# terrain §199 : paires négatives) — l'axe brut de _face193 est -X.
_spec193 = {"label": "Longueur filetage M6x1.0 3", "kind": "thread_length",
            "value_mm": 3.0, "nominal_mm": 6.0,
            "station_a_mm": -3.8, "station_b_mm": -0.8}


def _L193(x):
    return {"dir": (0.0, 1.0, 0.0), "point": (x, 0.0, 0.0),
            "ends": [(x, 3.0, 0.0), (x, -3.0, 0.0)],
            "ent": _Ent193(), "silh": False}


_geoms193 = {id(_vue193): {"lignes": [_L193(-0.8), _L193(-3.8)],
                           "cercles": [], "sommets": []}}
_j193b = []
_ok193b, _vue193r = dx.pose_thread_length(
    _Model193(), _spec193, _face193, [_vue193], _geoms193, _j193b)
assert _ok193b is True and _vue193r is _vue193, _j193b
assert any("arêtes réelles aux stations" in j for j in _j193b), _j193b
print("AH3 OK §193 longueur filetage : arêtes réelles aux stations, valeur relue")

# ---------------------------------------------------------------------------
# AI) §194 Terrain §193 : SolidWorks crashé deux fois de suite pendant
#     la récolte de la coupe (RPC indisponible) puis run zombie 0/14.
#     Détection de mort COM dans _call/_val/_essai, arrêt net propre.
# ---------------------------------------------------------------------------
_RPC194 = "(-2147023174, 'Le serveur RPC n'est pas disponible.', None, None)"
assert dx._est_mort(RuntimeError(_RPC194)) is True
# §195 : <unknown>.X seul n'est PAS une mort — attribut absent sur
# proxy à coclasse inconnue, serveur vivant (sonde Type2 de
# _enreg_dim aux runs sains §§188-192, avortée à tort au §194).
assert dx._est_mort(AttributeError("<unknown>.Type2")) is False
assert dx._est_mort(AttributeError("<unknown>.ActivateView")) is False
assert dx._est_mort(
    RuntimeError("(-2147352573, 'Membre introuvable.', None, None)")) is False
assert dx._est_mort(ValueError("boom")) is False
print("AI1 OK §195 mort COM : RPC seul détecté, <unknown> bénin épargné")


def _mort194(*_a):
    raise RuntimeError(_RPC194)


_obj194 = types.SimpleNamespace(Foo=_mort194)
for _fn194 in (lambda: dx._call(_obj194, "Foo"),
               lambda: dx._val(_obj194, "Foo"),
               lambda: dx._essai(_obj194, "Foo")):
    try:
        _fn194()
    except dx._SwMort:
        pass
    else:
        raise AssertionError("SwMort non levée")
assert dx._call(types.SimpleNamespace(
    Bar=lambda: (_ for _ in ()).throw(ValueError("x"))), "Bar", defaut="d") == "d"


class _Proxy194:
    @property
    def Type2(self):
        raise AttributeError("<unknown>.Type2")


assert dx._val(_Proxy194(), "Type2") is None  # §195 : bénin, serveur vivant
assert dx._val(_Proxy194(), "Type2", defaut="rien") == "rien"
assert issubclass(dx._SwMort, BaseException) \
    and not issubclass(dx._SwMort, Exception)
print("AI2 OK §194 _call/_val/_essai : SwMort sur RPC, erreurs avalées sinon")

_orig194 = dx._main_run
dx._main_run = lambda argv=None: (_ for _ in ()).throw(dx._SwMort("rpc mort"))
try:
    assert dx.main(["x.sldrw"]) == 1
finally:
    dx._main_run = _orig194
print("AI3 OK §194 main : SwMort -> arrêt propre, code 1")

# ---------------------------------------------------------------------------
# AJ) §196 Terrain §195 : run complet 13/14 — picking M4 paires=1 mais
#     dimNone=1 (sélection muette sur la création), longueur M6 sans
#     aucun refus « stations » journalisé, SW gelé jusqu'au passage
#     de souris (paint en attente après save).
# ---------------------------------------------------------------------------
class _Ext194:
    def SelectByID2(self, name, kind, x, y, z, append, mark, callout, opt):
        return kind == ""


class _SelMgr194:
    def GetSelectedObject6(self, i, mark=-1):
        return types.SimpleNamespace(Name=f"objet{i}")


class _Model194:
    def __init__(self):
        self.Extension = _Ext194()
        self.SelectionManager = _SelMgr194()

    def AddVerticalDimension2(self, x, y, z):
        return None

    def AddHorizontalDimension2(self, x, y, z):
        return None

    def AddDimension2(self, x, y, z):
        return None


_j194 = []
_ok194, _vr194 = dx.pose_thread_cosmetic_pick(
    _Model194(), _spec192, _face192, [_vue192], _geoms192, _j194)
assert _ok194 is False and _vr194 is None, _j194
assert any("paire sélectionnée" in j and "objet1" in j and "objet2" in j
           for j in _j194), _j194
assert any("dimNone=" in j for j in _j194), _j194
print("AJ1 OK §196 picking : sélection journalisée, repli AddDimension2 tenté")


class _Ent194:
    def SelectEntity(self, append):
        return False

    def Select4(self, append, seldata):
        return False


_geoms194 = {id(_vue193): {"lignes": [
    {"dir": (0.0, 1.0, 0.0), "point": (-0.8, 0.0, 0.0),
     "ends": [(-0.8, 3.0, 0.0), (-0.8, -3.0, 0.0)],
     "ent": _Ent194(), "silh": False},
    {"dir": (0.0, 1.0, 0.0), "point": (-3.8, 0.0, 0.0),
     "ends": [(-3.8, 3.0, 0.0), (-3.8, -3.0, 0.0)],
     "ent": _Ent194(), "silh": False}],
    "cercles": [], "sommets": []}}
_j194b = []
_ok194b, _vue194r = dx.pose_thread_length(
    _Model194(), _spec193, _face193, [_vue193], _geoms194, _j194b)
assert _ok194b is False and _vue194r is None, _j194b
assert any("longueur filetage stations" in j and "candidats=" in j
           and "sélections=0" in j for j in _j194b), _j194b
print("AJ2 OK §196 longueur : bilan stations journalisé (candidats/sélections)")

assert '_call(doc_t, "GraphicsRedraw2")' in _src
print("AJ3 OK §196 save : GraphicsRedraw2 après enregistrement (anti-stall souris)")

# ---------------------------------------------------------------------------
# AK) §197 Terrain §196 : stall « souris » dès la 1re récolte (vue pas
#     repeinte : 12/12 silhouettes sans courbe, fautes serveur
#     -2147417851) — récolte dégradée retentée après redraw/rebuild ;
#     bilan stations détaillé par station.
# ---------------------------------------------------------------------------
assert dx._recolte_degradee({"_brut": {"silhouettes": 12}, "_silh_sans": 12}) is True
assert dx._recolte_degradee({"_brut": {"silhouettes": 12}, "_silh_sans": 1}) is False
assert dx._recolte_degradee({"_brut": {"silhouettes": 0}, "_silh_sans": 0}) is False
assert dx._recolte_degradee(None) is False
assert dx._recolte_degradee({}) is False
print("AK1 OK §197 récolte dégradée : silhouettes toutes illisibles détectées")

_j194c = []
_ok194c, _vue194c = dx.pose_thread_length(
    _Model194(), _spec193, _face193, [_vue193], _geoms194, _j194c)
assert _ok194c is False and _vue194c is None, _j194c
assert any("(dernière paire s0:1 s1:1)" in j for j in _j194c), _j194c
print("AK2 OK §197 stations : effectifs par station au bilan")

# ---------------------------------------------------------------------------
# AL) §198 Terrain §197 : SolidWorks mort pendant la 1re récolte
#     (RPC -2147023174 après le redraw préventif §197). Critère
#     d'arrêt allégé (arêtes + sommets OU silhouettes), pose de vue
#     par UpdateViewDisplayGeometry, jalons streamés avant appels.
# ---------------------------------------------------------------------------
assert dx._harvest_ok({"aretes": [1], "sommets": [], "silhouettes": [1]}) is True
assert dx._harvest_ok({"aretes": [1], "sommets": [1], "silhouettes": []}) is True
assert dx._harvest_ok({"aretes": [1], "sommets": [], "silhouettes": []}) is False
assert dx._harvest_ok({"aretes": [], "sommets": [1], "silhouettes": [1]}) is False
assert dx._harvest_ok({}) is False and dx._harvest_ok(None) is False
print("AL1 OK §198 _harvest_ok : arêtes + (sommets ou silhouettes)")

class _VuePosee198:
    def __init__(self):
        self.appels = []
        self.pose = False

    def GetName2(self):
        return "VuePosee"

    def UpdateViewDisplayGeometry(self):
        self.pose = True

    def GetVisibleComponents(self):
        return []

    def GetVisibleEntities2(self, comp, typ):
        self.appels.append((comp, typ))
        if typ == 1:
            return [_EntRecolte()]
        if typ == 4:
            return [_SilhEnt()]
        return []

    def GetVisibleEntities(self, comp, typ):
        return []


_vue_posee = _VuePosee198()
_g_posee = dx.harvest({"obj": _vue_posee, "nom": "VuePosee"}, _ModeleRecolte())
assert _vue_posee.pose is True
assert _vue_posee.appels == [(None, 1), (None, 2), (None, 4)], _vue_posee.appels
assert _g_posee["_brut"] == {"aretes": 1, "sommets": 0, "silhouettes": 1}, _g_posee["_brut"]
print("AL2 OK §198 récolte : vue posée + arrêt après le 1er plan complet (3 appels)")


class _VueMort198(_VuePosee198):
    def GetVisibleEntities2(self, comp, typ):
        self.appels.append((comp, typ))
        if typ == 4:
            raise RuntimeError("(-2147023174, 'Le serveur RPC n’est pas disponible.')")
        return [_EntRecolte()] if typ == 1 else []


_jalons198 = []
_mort198 = False
try:
    dx.harvest({"obj": _VueMort198(), "nom": "VueMort"}, _ModeleRecolte(),
               _jalons198.append)
except dx._SwMort:
    _mort198 = True
assert _mort198 is True
assert _jalons198 and "silhouettes=4" in _jalons198[-1], _jalons198
assert any("UpdateViewDisplayGeometry" in j for j in _jalons198), _jalons198
print("AL3 OK §198 crash récolte : RPC -> _SwMort, dernier jalon = appel fautif")

# ---------------------------------------------------------------------------
# AM) §199 Terrain §198 : run complet 13/14 sans crash. Sélection M4
#     réelle mais diagnostic None/None (marque absente) et création
#     None ; longueur M6 picking sur voisines (24,8 relue/supprimée).
# ---------------------------------------------------------------------------
class _Ent199:
    def __init__(self):
        self.sel = []

    def Select4(self, append, data):
        self.sel.append((append, data))
        return True


class _SelMgr199:
    def __init__(self):
        self.objs = [_Ent199(), _Ent199()]

    def GetSelectedObject6(self, i, mark=-1):
        return self.objs[i - 1]

    def CreateSelectData(self):
        return types.SimpleNamespace(View=None)


class _Dim199:
    def __init__(self):
        self.texts = {}

    def GetDimension2(self, i):
        return types.SimpleNamespace(SystemValue=0.004)

    def GetText(self, i):
        return self.texts.get(i, "")

    def SetText(self, i, txt):
        self.texts[i] = txt


class _Model199:
    def __init__(self):
        self.Extension = types.SimpleNamespace(SelectByID2=lambda *a: a[1] == "")
        self.SelectionManager = _SelMgr199()
        self.n_appels = 0

    def AddVerticalDimension2(self, x, y, z):
        self.n_appels += 1
        return _Dim199() if self.n_appels >= 2 else None

    def AddHorizontalDimension2(self, x, y, z):
        return None

    def AddDimension2(self, x, y, z):
        return None


_j199 = []
_spec199 = dict(_spec192, designation="M4x0.7")
_mod199 = _Model199()
_ok199, _vr199 = dx.pose_thread_cosmetic_pick(
    _mod199, _spec199, _face192, [_vue192], _geoms192, _j199)
assert _ok199 is True and _vr199 is _vue192, _j199
assert any("ré-essai re-sélection" in j and "créée" in j for j in _j199), _j199
assert _mod199.SelectionManager.objs[0].sel and _mod199.SelectionManager.objs[1].sel
print("AM1 OK §199 picking M4 : marque -1, re-sélection Select4, cote créée")

class _Ext199:
    def __init__(self):
        self.kinds = []

    def SelectByID2(self, name, kind, x, y, z, append, mark, callout, opt):
        self.kinds.append(kind)
        return kind == ""


class _Model199b:
    def __init__(self):
        self.Extension = _Ext199()

    def AddVerticalDimension2(self, x, y, z):
        return _Dim193()

    def AddHorizontalDimension2(self, x, y, z):
        return _Dim193()

    def AddDimension2(self, x, y, z):
        return _Dim193()


_geoms199 = {id(_vue193): {"lignes": [], "cercles": [], "sommets": []}}
_j199b = []
_ok199b, _vue199b = dx.pose_thread_length(
    _Model199b(), _spec193, _face193, [_vue193], _geoms199, _j199b)
assert _ok199b is True and _vue199b is _vue193, _j199b
assert any("cosmétique exacte" in j for j in _j199b), _j199b
assert any("stations détail" in j and "cercles@" in j for j in _j199b), _j199b
print("AM2 OK §199 longueur : picking exact type vide + détail stations")

# ---------------------------------------------------------------------------
# AN) §200 Terrain §199 : paires stations en négatif (schéma, axe +X)
#     vs cercles récoltés en positif (axe brut de face -X) — signes
#     croisés muets ; 2e objet sélectionné M4 None à l'indice 2.
# ---------------------------------------------------------------------------
assert dx._axe_signe_schema((-1.0, 0.0, 0.0)) == (1.0, 0.0, 0.0)
assert dx._axe_signe_schema((0.0, -1.0, 0.0)) == (0.0, 1.0, 0.0)
assert dx._axe_signe_schema((1.0, 0.0, 0.0)) == (1.0, 0.0, 0.0)
assert dx._axe_signe_schema(None) is None
print("AN1 OK §200 signe d'axe : normalisé composante dominante positive")

_j200 = []
_ok200, _vue200 = dx.pose_thread_length(
    _Model193(), _spec193, _face193, [_vue193], _geoms193, _j200)
assert _ok200 is True and _vue200 is _vue193, _j200
assert any("arêtes réelles aux stations" in j for j in _j200), _j200
print("AN2 OK §200 stations : face en -X, schéma en +X -> candidats trouvés")

# ---------------------------------------------------------------------------
# AO) §201 Terrain §200 : signes alignés mais station intérieure
#     (-3,8) sans entité — picking d'extrémités du segment
#     cosmétique sur les voisines (24,8). Voie segment en son
#     milieu, entité seule dimensionnée, valeur relue exigée.
# ---------------------------------------------------------------------------
_j201 = []
_mod201 = _Model199b()
_ok201, _vue201 = dx.pose_thread_length(
    _mod201, _spec193, _face193, [_vue193], _geoms199, _j201)
assert _ok201 is True and _vue201 is _vue193, _j201
assert any("segment cosmétique exacte en son milieu" in j for j in _j201), _j201
print("AO1 OK §201 segment cosmétique : milieu exact, 3,0 relue, posée")

# ---------------------------------------------------------------------------
# AP) §202 Correction utilisateur : le plan de référence compte 15
#     cotes — la profondeur du taraudage M4 (8) manquait au schéma.
#     Pose en coupe par la voie segment (cosmétique au Ø majeur).
# ---------------------------------------------------------------------------
class _Dim202:
    def GetDimension2(self, i):
        return types.SimpleNamespace(SystemValue=0.008)


class _Model202:
    def __init__(self):
        self.Extension = _Ext199()

    def AddVerticalDimension2(self, x, y, z):
        return _Dim202()

    def AddHorizontalDimension2(self, x, y, z):
        return _Dim202()

    def AddDimension2(self, x, y, z):
        return _Dim202()


_spec202 = {"label": "Profondeur taraudage M4x0.7 8", "kind": "thread_depth",
            "value_mm": 8.0, "nominal_mm": 4.0, "cosmetic_diameter_mm": 4.0,
            "station_a_mm": -20.0, "station_b_mm": -12.0}
_geoms202 = {id(_vue192): {"lignes": [], "cercles": [], "sommets": []}}
_j202 = []
_ok202, _vue202 = dx.pose_thread_length(
    _Model202(), _spec202, _face192, [_vue192], _geoms202, _j202, interne=True)
assert _ok202 is True and _vue202 is _vue192, _j202
assert any("segment cosmétique exacte en son milieu" in j for j in _j202), _j202
assert any("profondeur taraudage stations détail" in j for j in _j202), _j202
print("AP1 OK §202 profondeur taraudage : coupe, segment Ø majeur, 8,0 relue")

# ---------------------------------------------------------------------------
# AQ) §203 Terrain §202 : milieu du segment = génératrice réelle
#     (foret 11,5 ; Ø4,4) — les cosmétiques ne passent ni par EDGE
#     ni par type vide. Essai ANNOTATION + silhouettes muettes.
# ---------------------------------------------------------------------------
class _Ext203:
    def SelectByID2(self, name, kind, x, y, z, append, mark, callout, opt):
        return kind == "ANNOTATION"


class _Model203:
    def __init__(self):
        self.Extension = _Ext203()

    def AddVerticalDimension2(self, x, y, z):
        return _Dim193()

    def AddHorizontalDimension2(self, x, y, z):
        return _Dim193()

    def AddDimension2(self, x, y, z):
        return _Dim193()


_j203 = []
_ok203, _vue203 = dx.pose_thread_length(
    _Model203(), _spec193, _face193, [_vue193], _geoms199, _j203)
assert _ok203 is True and _vue203 is _vue193, _j203
assert any("cosmétique annotation en son milieu" in j for j in _j203), _j203
print("AQ1 OK §203 segment annotation : type ANNOTATION au milieu, 3,0 relue")


class _Model203b:
    def __init__(self):
        self.Extension = types.SimpleNamespace(SelectByID2=lambda *a: False)

    def AddVerticalDimension2(self, x, y, z):
        return None

    def AddHorizontalDimension2(self, x, y, z):
        return _Dim193()

    def AddDimension2(self, x, y, z):
        return None


_geoms203 = {id(_vue193): {"lignes": [], "cercles": [], "sommets": [],
                           "_silh_muets": [_Ent193()]}}
_j203b = []
_ok203b, _vue203b = dx.pose_thread_length(
    _Model203b(), _spec193, _face193, [_vue193], _geoms203, _j203b)
assert _ok203b is True and _vue203b is _vue193, _j203b
assert any("segment muet de la récolte" in j for j in _j203b), _j203b
print("AQ2 OK §203 silhouettes muettes : entité seule dimensionnée, 3,0 relue")

# §204 Terrain §203 : plan déjà ouvert (enveloppe différente) ->
# suppression SelectByID2 en type mismatch partout, fausse cote
# « muette » créée en PRINCIPALE pour la profondeur (interne) ->
# arrêt global. Garde : interne = coupe seule, externe =
# principale seule, dans les 4 boucles de pose_thread_length.
_j204 = []
_ok204, _vue204 = dx.pose_thread_length(
    _Model203b(), _spec193, _face193, [_vue193], _geoms203, _j204, interne=True)
assert _ok204 is False and _vue204 is None, _j204
assert not any("segment muet de la récolte" in j for j in _j204), _j204
assert any("non posée" in j for j in _j204), _j204
print("AQ3 OK §204 vues allouées : interne ne tente jamais la principale")

# ---------------------------------------------------------------------------
# AR) §205 Terrain §204 : les traits cosmétiques ne sont ni dans
#     GetVisibleEntities2 ni accrochés par points (voisines lues
#     4,4/11,5). Voie officielle : énumérer les annotations
#     CThread de la vue (GetCThreads/GetAnnotation/entités
#     attachées), sélectionner PAR NOM (SelectByID2 ANNOTATION),
#     valeur relue exigée.
# ---------------------------------------------------------------------------
class _EntAttAR205:
    def __init__(self, r_mm):
        self._r = r_mm / 1000.0

    def GetCurve(self):
        return types.SimpleNamespace(CircleParams=(0, 0, 0, 0, 0, 1, self._r))

    def GetSurface(self):
        return None


class _AnnoAR205:
    def __init__(self, nom, rayons):
        self._nom = nom
        self._ents = [_EntAttAR205(r) for r in rayons]

    def GetName(self):
        return self._nom

    def GetAttachedEntities(self):
        return tuple(self._ents)

    def GetAttachedEntityTypes(self):
        return tuple(1 for _ in self._ents)


class _CtAR205:
    def __init__(self, nom, rayons):
        self._a = _AnnoAR205(nom, rayons)

    def GetAnnotation(self):
        return self._a


class _VueObjAR205:
    def __init__(self, cts):
        self._cts = cts
        self.dims = []

    def GetCThreads(self):
        return tuple(self._cts)

    def GetDisplayDimensions(self):
        return tuple(self.dims)


class _ExtAR205:
    def __init__(self, vobj):
        self._vobj = vobj

    def SelectByID2(self, name, kind, x, y, z, append, mark, callout, opt):
        if kind == "DIMENSION":
            return True
        return bool(name) and "CThread" in str(name)

    def DeleteSelection2(self, i):
        if self._vobj.dims:
            self._vobj.dims.pop()
            return True
        return False


class _DimAR205:
    def __init__(self, val_m, nom):
        self._v = val_m
        self._n = nom

    def GetDimension2(self, i):
        return types.SimpleNamespace(SystemValue=self._v)

    def GetNameForSelection(self):
        return self._n


class _ModelAR205:
    def __init__(self, vobj, valeurs):
        self._vobj = vobj
        self._vals = list(valeurs)
        self.Extension = _ExtAR205(vobj)

    def _cree(self):
        v, n = self._vals.pop(0)
        d = _DimAR205(v, n)
        self._vobj.dims.append(d)
        return d

    def AddVerticalDimension2(self, x, y, z):
        return self._cree()

    def AddHorizontalDimension2(self, x, y, z):
        return self._cree()

    def AddDimension2(self, x, y, z):
        return self._cree()


_vueAR = {"nom": "Vue de mise en plan1", "coupe": False,
          "mat": ((-1.0, 0.0, 0.0), (0.0, -1.0, 0.0), (0.0, 0.0, 1.0)),
          "proj": lambda p: (p[0] / 1000.0, p[1] / 1000.0),
          "obj": _VueObjAR205([_CtAR205("CThread1", [3.0])])}
_geomsAR = {id(_vueAR): {"lignes": [], "cercles": [], "sommets": []}}
_jAR = []
_okAR, _vueARr = dx.pose_thread_length(
    _ModelAR205(_vueAR["obj"], [(0.003, "RD41@Vue de mise en plan1")]),
    _spec193, _face193, [_vueAR], _geomsAR, _jAR)
assert _okAR is True and _vueARr is _vueAR, _jAR
assert any("annotation CThread CThread1" in j for j in _jAR), _jAR
print("AR1 OK §205 CThread par nom : annotation sélectionnée, 3,0 relue, posée")

_vueAR2 = {"nom": "Vue de mise en plan1", "coupe": False,
           "mat": ((-1.0, 0.0, 0.0), (0.0, -1.0, 0.0), (0.0, 0.0, 1.0)),
           "proj": lambda p: (p[0] / 1000.0, p[1] / 1000.0),
           "obj": _VueObjAR205([_CtAR205("CThreadA", [3.0]),
                                _CtAR205("CThreadB", [2.2])])}
_geomsAR2 = {id(_vueAR2): {"lignes": [], "cercles": [], "sommets": []}}
_jAR2 = []
_okAR2, _vueAR2r = dx.pose_thread_length(
    _ModelAR205(_vueAR2["obj"], [(0.005, "RD41a"), (0.003, "RD42a")]),
    _spec193, _face193, [_vueAR2], _geomsAR2, _jAR2)
assert _okAR2 is True and _vueAR2r is _vueAR2, _jAR2
assert any("annotation CThread CThreadB" in j for j in _jAR2), _jAR2
assert [d.GetNameForSelection() for d in _vueAR2["obj"].dims] == ["RD42a"], _jAR2
print("AR2 OK §205 CThread refusé (5,0) supprimé prouvé, suivant accepté (3,0)")

# §206 Terrain §205 : 15/15 atteint (segment annotation au rayon
# exact + duo exacte) mais énumération CThread vide sur les 2
# vues — activation de la vue avant énumération.
class _VueObjAR206:
    def __init__(self, cts):
        self._cts = cts
        self.dims = []
        self.active = False

    def GetCThreads(self):
        return tuple(self._cts) if self.active else ()

    def GetDisplayDimensions(self):
        return tuple(self.dims)


class _ModelAR206(_ModelAR205):
    def ActivateView(self, nom):
        self._vobj.active = True
        return True


_vueAR206 = {"nom": "Vue de mise en plan1", "coupe": False,
             "mat": ((-1.0, 0.0, 0.0), (0.0, -1.0, 0.0), (0.0, 0.0, 1.0)),
             "proj": lambda p: (p[0] / 1000.0, p[1] / 1000.0),
             "obj": _VueObjAR206([_CtAR205("CThread1", [3.0])])}
_geomsAR206 = {id(_vueAR206): {"lignes": [], "cercles": [], "sommets": []}}
_jAR206 = []
_okAR206, _vueAR206r = dx.pose_thread_length(
    _ModelAR206(_vueAR206["obj"], [(0.003, "RD43@Vue de mise en plan1")]),
    _spec193, _face193, [_vueAR206], _geomsAR206, _jAR206)
assert _okAR206 is True and _vueAR206r is _vueAR206, _jAR206
assert any("annotation CThread CThread1" in j for j in _jAR206), _jAR206
print("AR3 OK §206 CThread : énumération après activation de la vue, 3,0 relue")

# §207 Terrain §206 : annotations énumérées mais GetName vide /
# attachées illisibles sur l'enveloppe brute — résolution
# multi-enveloppes/multi-sources du nom.
class _AnnoAR207:
    def __init__(self, nom, rayons):
        self._nom = nom
        self._ents = [_EntAttAR205(r) for r in rayons]

    def GetName(self):
        return ""

    def GetNameForSelection(self):
        return self._nom

    def GetAttachedEntities(self):
        return tuple(self._ents)

    def GetAttachedEntityTypes(self):
        return tuple(1 for _ in self._ents)


class _CtAR207:
    def __init__(self, nom, rayons):
        self._a = _AnnoAR207(nom, rayons)

    def GetAnnotation(self):
        return self._a


_vueAR207 = {"nom": "Vue de mise en plan1", "coupe": False,
             "mat": ((-1.0, 0.0, 0.0), (0.0, -1.0, 0.0), (0.0, 0.0, 1.0)),
             "proj": lambda p: (p[0] / 1000.0, p[1] / 1000.0),
             "obj": _VueObjAR205([_CtAR207("CThread9", [3.0])])}
_geomsAR207 = {id(_vueAR207): {"lignes": [], "cercles": [], "sommets": []}}
_jAR207 = []
_okAR207, _vueAR207r = dx.pose_thread_length(
    _ModelAR205(_vueAR207["obj"], [(0.003, "RD44@Vue de mise en plan1")]),
    _spec193, _face193, [_vueAR207], _geomsAR207, _jAR207)
assert _okAR207 is True and _vueAR207r is _vueAR207, _jAR207
assert any("annotation CThread CThread9" in j for j in _jAR207), _jAR207
print("AR4 OK §207 CThread : nom résolu par source repli, 3,0 relue, posée")

# §209 Terrain §207 : picking segment non déterministe (6,00 au
# run §206, foret 8,5 au §207) et noms CThread vides partout —
# sélection directe de l'objet annotation énuméré (Select3).
class _AnnoAR209:
    def __init__(self, rayons):
        self._ents = [_EntAttAR205(r) for r in rayons]

    def GetName(self):
        return ""

    def GetNameForSelection(self):
        return ""

    def GetAttachedEntities(self):
        return tuple(self._ents)

    def GetAttachedEntityTypes(self):
        return tuple(1 for _ in self._ents)

    def Select3(self, append, data):
        return True


class _CtAR209:
    def __init__(self, rayons):
        self._a = _AnnoAR209(rayons)

    def GetAnnotation(self):
        return self._a


_vueAR209 = {"nom": "Vue de mise en plan1", "coupe": False,
             "mat": ((-1.0, 0.0, 0.0), (0.0, -1.0, 0.0), (0.0, 0.0, 1.0)),
             "proj": lambda p: (p[0] / 1000.0, p[1] / 1000.0),
             "obj": _VueObjAR205([_CtAR209([3.0])])}
_geomsAR209 = {id(_vueAR209): {"lignes": [], "cercles": [], "sommets": []}}
_jAR209 = []
_okAR209, _vueAR209r = dx.pose_thread_length(
    _ModelAR205(_vueAR209["obj"], [(0.003, "RD45@Vue de mise en plan1")]),
    _spec193, _face193, [_vueAR209], _geomsAR209, _jAR209)
assert _okAR209 is True and _vueAR209r is _vueAR209, _jAR209
assert any("annotation CThread" in j for j in _jAR209), _jAR209
assert any("rayons=[3.0]" in j for j in _jAR209), _jAR209
print("AR5 OK §209 CThread : sélection objet Select3 (nom vide), 3,0 relue, posée")

# §210 Terrain §209 : Select3/4/2 refusés sur l'objet annotation
# (toutes enveloppes, seldata View=vue GetViews) — variantes
# seldata.View=vue sélectionnée et IView.SelectEntity.
class _AnnoAR210:
    def __init__(self, rayons):
        self._ents = [_EntAttAR205(r) for r in rayons]

    def GetName(self):
        return ""

    def GetNameForSelection(self):
        return ""

    def GetAttachedEntities(self):
        return tuple(self._ents)

    def GetAttachedEntityTypes(self):
        return tuple(1 for _ in self._ents)

    def Select3(self, append, data):
        return False

    def Select4(self, append, data):
        return False

    def Select2(self, append, data):
        return False


class _CtAR210:
    def __init__(self, rayons):
        self._a = _AnnoAR210(rayons)

    def GetAnnotation(self):
        return self._a


class _VueObjAR210(_VueObjAR205):
    def SelectEntity(self, ent, append):
        return isinstance(ent, _AnnoAR210)


_vueAR210 = {"nom": "Vue de mise en plan1", "coupe": False,
             "mat": ((-1.0, 0.0, 0.0), (0.0, -1.0, 0.0), (0.0, 0.0, 1.0)),
             "proj": lambda p: (p[0] / 1000.0, p[1] / 1000.0),
             "obj": _VueObjAR210([_CtAR210([3.0])])}
_geomsAR210 = {id(_vueAR210): {"lignes": [], "cercles": [], "sommets": []}}
_jAR210 = []
_okAR210, _vueAR210r = dx.pose_thread_length(
    _ModelAR205(_vueAR210["obj"], [(0.003, "RD46@Vue de mise en plan1")]),
    _spec193, _face193, [_vueAR210], _geomsAR210, _jAR210)
assert _okAR210 is True and _vueAR210r is _vueAR210, _jAR210
assert any("annotation CThread" in j for j in _jAR210), _jAR210
assert any("CThread diag" in j for j in _jAR210), _jAR210
print("AR6 OK §210 CThread : Select3 refusé, SelectEntity via vue, 3,0 relue")

# §211 Terrain §210 : GetAnnotation() rend None sur les
# enveloppes terrain (diag absent, objet résolu None) — l'objet
# CThread énuméré est l'annotation en propre (ICThread :
# IAnnotation), candidat direct de sélection.
class _CtAR211:
    def __init__(self, rayons):
        self._ents = [_EntAttAR205(r) for r in rayons]

    def GetAnnotation(self):
        return None

    def GetName(self):
        return ""

    def GetNameForSelection(self):
        return ""

    def GetAttachedEntities(self):
        return tuple(self._ents)

    def GetAttachedEntityTypes(self):
        return tuple(1 for _ in self._ents)

    def Select3(self, append, data):
        return True


_vueAR211 = {"nom": "Vue de mise en plan1", "coupe": False,
             "mat": ((-1.0, 0.0, 0.0), (0.0, -1.0, 0.0), (0.0, 0.0, 1.0)),
             "proj": lambda p: (p[0] / 1000.0, p[1] / 1000.0),
             "obj": _VueObjAR205([_CtAR211([3.0])])}
_geomsAR211 = {id(_vueAR211): {"lignes": [], "cercles": [], "sommets": []}}
_jAR211 = []
_okAR211, _vueAR211r = dx.pose_thread_length(
    _ModelAR205(_vueAR211["obj"], [(0.003, "RD47@Vue de mise en plan1")]),
    _spec193, _face193, [_vueAR211], _geomsAR211, _jAR211)
assert _okAR211 is True and _vueAR211r is _vueAR211, _jAR211
assert any("annotation CThread" in j for j in _jAR211), _jAR211
assert any("CThread diag" in j for j in _jAR211), _jAR211
assert any("rayons=[3.0]" in j for j in _jAR211), _jAR211
print("AR7 OK §211 CThread : objet énuméré direct (GetAnnotation None), 3,0 relue")

# §212 Terrain §211 : diag « AttributeError: GetCThreads.GetName »
# — les objets d'un retour tableau pywin32 sont des wrappers
# vides ; le chaînage singulier GetFirstCThread/GetNext (aide
# 2013) donne des objets sains. Chaînage d'abord, tableau repli.
class _BrokenAR212:
    pass


class _VueObjAR212(_VueObjAR205):
    def GetFirstCThread(self):
        return _CtAR205("CThread1", [3.0])

    def GetFirstAnnotation3(self):
        return None


_vueAR212 = {"nom": "Vue de mise en plan1", "coupe": False,
             "mat": ((-1.0, 0.0, 0.0), (0.0, -1.0, 0.0), (0.0, 0.0, 1.0)),
             "proj": lambda p: (p[0] / 1000.0, p[1] / 1000.0),
             "obj": _VueObjAR212([_BrokenAR212(), _BrokenAR212()])}
_geomsAR212 = {id(_vueAR212): {"lignes": [], "cercles": [], "sommets": []}}
_jAR212 = []
_okAR212, _vueAR212r = dx.pose_thread_length(
    _ModelAR205(_vueAR212["obj"], [(0.003, "RD48@Vue de mise en plan1")]),
    _spec193, _face193, [_vueAR212], _geomsAR212, _jAR212)
assert _okAR212 is True and _vueAR212r is _vueAR212, _jAR212
assert any("annotation CThread CThread1" in j for j in _jAR212), _jAR212
assert any("CThread diag" in j for j in _jAR212), _jAR212
print("AR8 OK §212 CThread : chaînage singulier sain préféré au tableau cassé")

# §213 Terrain §212 : noms lisibles via la traversée d'annotations
# mais SelectByID2(nom) refusé — le nom de SÉLECTION
# (GetNameForSelection) est la clé de sélection par nom.
class _AnnoAR213(_AnnoAR205):
    def GetNameForSelection(self):
        return "SEL::" + self._nom


class _CtAR213(_CtAR205):
    def __init__(self, nom, rayons):
        self._a = _AnnoAR213(nom, rayons)


class _ExtAR213(_ExtAR205):
    def SelectByID2(self, name, kind, x, y, z, append, mark, callout, opt):
        if kind == "DIMENSION":
            return True
        return name == "SEL::CThread1"


class _ModelAR213(_ModelAR205):
    def __init__(self, vobj, valeurs):
        super().__init__(vobj, valeurs)
        self.Extension = _ExtAR213(vobj)


_vueAR213 = {"nom": "Vue de mise en plan1", "coupe": False,
             "mat": ((-1.0, 0.0, 0.0), (0.0, -1.0, 0.0), (0.0, 0.0, 1.0)),
             "proj": lambda p: (p[0] / 1000.0, p[1] / 1000.0),
             "obj": _VueObjAR205([_CtAR213("CThread1", [3.0])])}
_geomsAR213 = {id(_vueAR213): {"lignes": [], "cercles": [], "sommets": []}}
_jAR213 = []
_okAR213, _vueAR213r = dx.pose_thread_length(
    _ModelAR213(_vueAR213["obj"], [(0.003, "RD49@Vue de mise en plan1")]),
    _spec193, _face193, [_vueAR213], _geomsAR213, _jAR213)
assert _okAR213 is True and _vueAR213r is _vueAR213, _jAR213
assert any("annotation CThread CThread1" in j for j in _jAR213), _jAR213
assert any("selName='SEL::CThread1'" in j for j in _jAR213), _jAR213
print("AR9 OK §213 CThread : sélection par nom de sélection (GetNameForSelection)")

# §214 Terrain §213 : Select3 rend False SANS erreur sur une
# annotation saine — le retour peut mentir ; foi à l'état réel
# de la sélection (GetSelectedObject6) après chaque tentative.
class _SelMgrAR214:
    def __init__(self):
        self.sel = None

    def GetSelectedObject6(self, i, m):
        return self.sel


class _AnnoAR214(_AnnoAR205):
    def __init__(self, nom, rayons, smgr):
        super().__init__(nom, rayons)
        self._smgr = smgr

    def Select3(self, append, data):
        self._smgr.sel = self
        return False


class _CtAR214(_CtAR205):
    def __init__(self, nom, rayons, smgr):
        self._a = _AnnoAR214(nom, rayons, smgr)


_smgr214 = _SelMgrAR214()
_vueAR214 = {"nom": "Vue de mise en plan1", "coupe": False,
             "mat": ((-1.0, 0.0, 0.0), (0.0, -1.0, 0.0), (0.0, 0.0, 1.0)),
             "proj": lambda p: (p[0] / 1000.0, p[1] / 1000.0),
             "obj": _VueObjAR205([_CtAR214("CThread1", [3.0], _smgr214)])}
_geomsAR214 = {id(_vueAR214): {"lignes": [], "cercles": [], "sommets": []}}
_jAR214 = []
_mod214 = _ModelAR213(_vueAR214["obj"], [(0.003, "RD50@Vue de mise en plan1")])
_mod214.SelectionManager = _smgr214
_okAR214, _vueAR214r = dx.pose_thread_length(
    _mod214, _spec193, _face193, [_vueAR214], _geomsAR214, _jAR214)
assert _okAR214 is True and _vueAR214r is _vueAR214, _jAR214
assert any("annotation CThread CThread1" in j for j in _jAR214), _jAR214
assert any("selAprèsSelect3=" in j and "'CThread1'" in j for j in _jAR214), _jAR214
print("AR10 OK §214 CThread : Select3=False mais sélection vérifiée, 3,0 relue")

# §215 Terrain §214 : 13/13 atteint mais par le picking
# segment (chanceux) ; la sélection d'annotation est
# vraiment refusée (selAprèsSelect3=None/None) —
# AddSelectionListObject (aide officielle ISelectionMgr)
# alimente la liste de sélection directement par l'objet.
class _SelMgrAR215:
    def __init__(self):
        self.sel = None

    def GetSelectedObject6(self, i, m):
        return self.sel

    def CreateSelectData(self):
        return types.SimpleNamespace(View=None)

    def AddSelectionListObject(self, obj, data):
        self.sel = obj
        return 1


class _AnnoAR215(_AnnoAR205):
    def Select3(self, append, data):
        return False


class _CtAR215(_CtAR205):
    def __init__(self, nom, rayons):
        self._a = _AnnoAR215(nom, rayons)


class _ModelAR215(_ModelAR213):
    def ClearSelection2(self, flag):
        self.SelectionManager.sel = None
        return True


_smgr215 = _SelMgrAR215()
_vueAR215 = {"nom": "Vue de mise en plan1", "coupe": False,
             "mat": ((-1.0, 0.0, 0.0), (0.0, -1.0, 0.0), (0.0, 0.0, 1.0)),
             "proj": lambda p: (p[0] / 1000.0, p[1] / 1000.0),
             "obj": _VueObjAR205([_CtAR215("CThread1", [3.0])])}
_geomsAR215 = {id(_vueAR215): {"lignes": [], "cercles": [], "sommets": []}}
_jAR215 = []
_mod215 = _ModelAR215(_vueAR215["obj"], [(0.003, "RD51@Vue de mise en plan1")])
_mod215.SelectionManager = _smgr215
_okAR215, _vueAR215r = dx.pose_thread_length(
    _mod215, _spec193, _face193, [_vueAR215], _geomsAR215, _jAR215)
assert _okAR215 is True and _vueAR215r is _vueAR215, _jAR215
assert any("AddList=1" in j for j in _jAR215), _jAR215
assert any("annotation CThread CThread1" in j
           and "AddSelectionListObject" in j for j in _jAR215), _jAR215
print("AR11 OK §215 CThread : AddSelectionListObject sélectionne, 3,0 relue")

# §216 Terrain §215 : AddSelectionListObject -> type
# mismatch (0x80020005) sur l'objet typé — la forme
# plurielle AddSelectionListObjects (tableau) contourne.
class _SelMgrAR216:
    def __init__(self):
        self.sel = None

    def GetSelectedObject6(self, i, m):
        return self.sel

    def CreateSelectData(self):
        return types.SimpleNamespace(View=None)

    def AddSelectionListObject(self, obj, data):
        raise Exception("(-2147352571, 'type mismatch simule')")

    def AddSelectionListObjects(self, objs, data):
        self.sel = objs[0]
        return len(objs)


class _CtAR216(_CtAR205):
    def __init__(self, nom, rayons):
        self._a = _AnnoAR215(nom, rayons)


_smgr216 = _SelMgrAR216()
_vueAR216 = {"nom": "Vue de mise en plan1", "coupe": False,
             "mat": ((-1.0, 0.0, 0.0), (0.0, -1.0, 0.0), (0.0, 0.0, 1.0)),
             "proj": lambda p: (p[0] / 1000.0, p[1] / 1000.0),
             "obj": _VueObjAR205([_CtAR216("CThread1", [3.0])])}
_geomsAR216 = {id(_vueAR216): {"lignes": [], "cercles": [], "sommets": []}}
_jAR216 = []
_mod216 = _ModelAR215(_vueAR216["obj"], [(0.003, "RD52@Vue de mise en plan1")])
_mod216.SelectionManager = _smgr216
_okAR216, _vueAR216r = dx.pose_thread_length(
    _mod216, _spec193, _face193, [_vueAR216], _geomsAR216, _jAR216)
assert _okAR216 is True and _vueAR216r is _vueAR216, _jAR216
assert any("ALplur=1" in j for j in _jAR216), _jAR216
assert any("annotation CThread CThread1" in j
           and "sélection AddSelectionListObjects" in j for j in _jAR216), _jAR216
print("AR12 OK §216 CThread : singulier en mismatch, pluriel tableau sélectionne")

# §217 Terrain §216 : CreateSelectData absent du wrapper
# typé (membre introuvable) -> seldata None partout et
# mismatch AddList ; vrai ISelectData via l'enveloppe
# dynamique (premier appel typé en échec, second OK ici).
class _SelMgrAR217:
    def __init__(self):
        self.sel = None
        self.n_sd = 0

    def GetSelectedObject6(self, i, m):
        return self.sel

    def CreateSelectData(self):
        self.n_sd += 1
        if self.n_sd == 1:
            raise AttributeError("membre introuvable simule (wrapper type)")
        return types.SimpleNamespace(View=None)

    def AddSelectionListObject(self, obj, data):
        if data is None:
            raise Exception("(-2147352571, 'type mismatch sur None')")
        self.sel = obj
        return 1

    def AddSelectionListObjects(self, objs, data):
        if data is None:
            raise Exception("(-2147352571, 'type mismatch sur None')")
        self.sel = objs[0]
        return len(objs)


_smgr217 = _SelMgrAR217()
_vueAR217 = {"nom": "Vue de mise en plan1", "coupe": False,
             "mat": ((-1.0, 0.0, 0.0), (0.0, -1.0, 0.0), (0.0, 0.0, 1.0)),
             "proj": lambda p: (p[0] / 1000.0, p[1] / 1000.0),
             "obj": _VueObjAR205([_CtAR216("CThread1", [3.0])])}
_geomsAR217 = {id(_vueAR217): {"lignes": [], "cercles": [], "sommets": []}}
_jAR217 = []
_mod217 = _ModelAR215(_vueAR217["obj"], [(0.003, "RD53@Vue de mise en plan1")])
_mod217.SelectionManager = _smgr217
_okAR217, _vueAR217r = dx.pose_thread_length(
    _mod217, _spec193, _face193, [_vueAR217], _geomsAR217, _jAR217)
assert _okAR217 is True and _vueAR217r is _vueAR217, _jAR217
assert any("sdDyn=" in j and "S3sd=" in j for j in _jAR217), _jAR217
assert any("annotation CThread CThread1" in j
           and "sélection AddSelectionListObject," in j for j in _jAR217), _jAR217
print("AR13 OK §217 CThread : vrai seldata (dynamique) -> AddSelectionListObject sélectionne")

# §218 Retour terrain utilisateur (modification du modèle) :
# la cote chanfrein native est pilotée (valeurs système
# jambe/angle) — vérification par GetSystemChamferValues,
# sans valeur ni texte exploitables.
class _DimSysAR218:
    def GetSystemChamferValues(self, lv, av):
        import ctypes as _ct218

        _ct218.cast(lv, _ct218.POINTER(_ct218.c_double)).contents.value = 0.0008
        _ct218.cast(av, _ct218.POINTER(_ct218.c_double)).contents.value = math.pi / 4
        return True


class _DimNatAR218(FakeDim):
    def GetDimension2(self, i):
        return _DimSysAR218()


_m218 = FakeModel()
_vue218 = _mkvue(_m218, "Vue de mise en plan2")
_geoms218 = {id(_vue218): {"cercles": [], "sommets": [], "_brut": {}, "_silh_sans": 0,
                           "lignes": [
                               _ligne(_eg, (0.0, 2.2, 0.0), (-0.7071, 0.7071, 0.0),
                                      ends=((0.0, 2.2, 0.0), (-0.8, 3.0, 0.0)), silh=False),
                               _ligne(_el, (-4.0, 3.0, 0.0), (-1.0, 0.0, 0.0),
                                      ends=((-0.8, 3.0, 0.0), (-8.0, 3.0, 0.0)), silh=False)]}}
_m218.specific_dim = _DimNatAR218(0.0008, textes={}, name="DNAT2")
_m218.specific_dim.model = _m218
_spec218 = {"kind": "chamfer", "value_mm": 4.4, "mouth_diameter_mm": 4.4, "leg_mm": 0.8,
            "axial_mm": 0.8, "angle_deg": 45.0, "label": "0,8 × 45°", "axis": "X",
            "entities": ["con_0001", "cyl_0001"], "interne": False}
_j218 = JournalCap()
_ok218, _vo218 = dx.pose_spec(_m218, _spec218, _face_cone, [_vue218], _geoms218, _j218)
assert _ok218 and _vo218 is _vue218, _j218.lignes
assert _m218.specific_calls and _m218.specific_calls[0][2] == 10, _m218.specific_calls
assert any("natif posé" in l and "valeurs système pilotées=" in l and "0.0008" in l
           for l in _j218.lignes), _j218.lignes
print("AR14 OK §218 chanfrein natif piloté : valeurs système relues (0,0008 m / 45°), cote acceptée sans texte")

# §220 Terrain §219 : création native None err=0 sur extension
# typée — les variantes enveloppe (dynamique/doc) et placement
# décalé sont essayées avant le repli jambe.
class _ModelAR220(FakeModel):
    def __init__(self):
        super().__init__()
        self.n_asd = 0

    def AddSpecificDimension(self, x, y, z, typ, err):
        self.n_asd += 1
        self.specific_calls.append((x, y, typ))
        if self.n_asd < 3:
            return None
        d = self.specific_dim
        if d is not None and self.current is not None:
            self.current.dims.append(d)
            self.selected_dim = d
            self.nb = 1
        return d


_m220 = _ModelAR220()
_vue220 = _mkvue(_m220, "Vue de mise en plan2")
_geoms220 = {id(_vue220): {"cercles": [], "sommets": [], "_brut": {}, "_silh_sans": 0,
                           "lignes": [_geoms218[id(_vue218)]["lignes"][0],
                                      _geoms218[id(_vue218)]["lignes"][1]]}}
_m220.specific_dim = FakeDim(0.0008, textes={0: "0,8 × 45°"}, name="DNAT3")
_m220.specific_dim.model = _m220
_j220 = JournalCap()
_ok220, _vo220 = dx.pose_spec(_m220, _spec218, _face_cone, [_vue220], _geoms220, _j220)
assert _ok220 and _vo220 is _vue220, _j220.lignes
assert _m220.n_asd == 3, _m220.n_asd
assert any("natif posé" in l and "dép0" in l for l in _j220.lignes), _j220.lignes
print("AR15 OK §220 chanfrein natif : 3e enveloppe (doc) crée, cote pilotée acceptée")

# §221 puis §245 (référence RD9) : valeur = nominal -> valeur
# nue pilotée <DIM> seule, slots vides (fini préfixe/suffixe).
_m221 = FakeModel()
_m221.val_m = 0.006
_e221a, _e221b = object(), object()
_vue221 = _mkvue(_m221, "Vue de mise en plan2")
_geoms221 = {id(_vue221): {"cercles": [], "sommets": [], "_brut": {}, "_silh_sans": 0,
                           "lignes": [_ligne(_e221a, (-4.0, 0.0, -3.0), (1.0, 0.0, 0.0)),
                                      _ligne(_e221b, (-4.0, 0.0, 3.0), (1.0, 0.0, 0.0))]}}
_spec221 = {"kind": "thread", "value_mm": 6.0, "nominal_mm": 6.0, "pitch_mm": 1.0,
            "designation": "M6x1.0", "label": "M6x1.0", "interne": False, "axis": "X",
            "entities": ["cyl_0001"]}
_j221 = JournalCap()
_ok221, _vo221 = dx.pose_spec(_m221, _spec221, _FACE6, [_vue221], _geoms221, _j221)
assert _ok221, _j221.lignes
assert _m221.current.dims[-1].textes.get(1) == "", _m221.current.dims[-1].textes
assert _m221.current.dims[-1].textes.get(2) == "", _m221.current.dims[-1].textes
assert any("<DIM>" in l for l in _j221.lignes), _j221.lignes
print("AR16 OK §221/§245 désignation pilotée <DIM> : valeur nue seule, slots vides (référence RD9)")

# §222 (proposition utilisateur) : mode expérimental POSE-TOUT
# (aucune cote créée n'est supprimée, tri manuel ensuite) puis
# postanalyse = second journal des cotes présentes (lecture seule).
_vue222 = {"nom": "Vue de mise en plan1", "coupe": False,
           "mat": ((-1.0, 0.0, 0.0), (0.0, -1.0, 0.0), (0.0, 0.0, 1.0)),
           "proj": lambda p: (p[0] / 1000.0, p[1] / 1000.0),
           "obj": _VueObjAR205([_CtAR205("CThreadA", [3.0]),
                                _CtAR205("CThreadB", [2.2])])}
_geoms222 = {id(_vue222): {"lignes": [], "cercles": [], "sommets": []}}
_j222 = []
_mod222 = _ModelAR205(_vue222["obj"],
                      [(0.005, "RD61@Vue de mise en plan1"),
                       (0.003, "RD62@Vue de mise en plan1")])
dx.POSE_TOUT = True
try:
    _ok222, _vue222r = dx.pose_thread_length(
        _mod222, _spec193, _face193, [_vue222], _geoms222, _j222)
finally:
    dx.POSE_TOUT = False
assert _ok222 is True, _j222
assert len(_vue222["obj"].dims) == 2, _j222  # 5,0 gardée (EXP) + 3,0 posée
assert any("EXP-POSE-TOUT" in j for j in dx._EXP_GARDEES), dx._EXP_GARDEES
dx._EXP_GARDEES.clear()
_j222b = []
_n222 = dx.analyse_post_cotation(_mod222, [_vue222], _j222b)
assert _n222 == 2, _j222b
assert any("postanalyse" in j and "RD61@Vue de mise en plan1" in j
           and "5.0" in j for j in _j222b), _j222b
print("AR17 OK §222 pose-tout (5,0 gardée EXP) + postanalyse second journal (2 cotes)")

# §223 Terrain §222 : crash fin de run EXP — Journal.extend absent
# (flush des gardées EXP après « terminé 14/14 »). extend = appends.
_j223 = dx.Journal()
_j223.extend(["[test] ligne A", "[test] ligne B"])
assert _j223.lignes[-2:] == ["[test] ligne A", "[test] ligne B"], _j223.lignes
print("AR18 OK §223 Journal.extend : flush EXP sans crash")

# §224 (correction utilisateur) : en EXP libre, aucun repli imposé
# en texte figé (« si tu n'arrives pas, écris ça ») — on tente les
# voies liées (<DIM>) et sinon on garde la valeur numérique, journal.
class _DimAR224:
    def __init__(self, val_m):
        self._val = val_m
        self.texts = {0: "", 1: "", 2: ""}
        self.set_calls = []

    def GetDimension2(self, i):
        return types.SimpleNamespace(SystemValue=self._val)

    def GetText(self, i):
        return self.texts.get(i, "")

    def SetText(self, i, txt):
        self.set_calls.append((i, txt))
        self.texts[i] = txt


_spec224 = {"kind": "thread", "designation": "M4x0.7", "nominal_mm": 4.0}
dx.POSE_TOUT = True
try:
    _d224 = _DimAR224(0.0033)  # foret Ø3,3 : valeur != nominal
    _ok224, _det224 = dx.apply_text(_d224, _spec224, {"tag": "paire"})
    assert _ok224 is True, _det224
    # §245 : EXP hors nominal = préfixe complet (référence M4), pas M/x<pas>
    assert (1, "M4x0.7") in _d224.set_calls and (2, "") in _d224.set_calls, _d224.set_calls
    assert all(i != 0 for i, _t in _d224.set_calls), _d224.set_calls  # zéro littéral
    assert "EXP libre" in _det224, _det224
    _d224b = _DimAR224(0.001)
    _ok224b, _det224b = dx.apply_text(
        _d224b, {"kind": "chamfer", "leg_mm": 1.0, "angle_deg": 45.0},
        {"tag": "chanfrein-emb"})
    assert _ok224b is True and _d224b.set_calls == [], (_det224b, _d224b.set_calls)
    _d224c = _DimAR224(0.001)
    _ok224c, _det224c = dx.apply_text(
        _d224c, {"kind": "chamfer", "leg_mm": 1.0, "angle_deg": 45.0},
        {"tag": "chanfrein-jambe"})
    assert _ok224c is True and _d224c.set_calls == [], (_det224c, _d224c.set_calls)
finally:
    dx.POSE_TOUT = False
# hors EXP §245 : foret = préfixe piloté « M4x0.7 » (référence), plus de littéral figé slot0
_d224d = _DimAR224(0.0033)
_ok224d, _det224d = dx.apply_text(_d224d, _spec224, {"tag": "paire"})
assert _ok224d is True and (1, "M4x0.7") in _d224d.set_calls and all(i != 0 for i, _t in _d224d.set_calls), (_det224d, _d224d.set_calls)
print("AR19 OK §224/§245 EXP libre : foret en préfixe piloté, zéro littéral chanfrein ; normal aligné")

# §225 (demande utilisateur : TOUTES les possibilités d'appel de
# cote) : _creation_variantes essaie aussi AddSpecificDimension
# (types swDimensionType), AddDimensionExt (directions) et, en EXP
# seulement, AddSymmetricDimension + Specific Ordinate.
class _Ext225:
    def __init__(self, ok_types):
        self.ok_types = ok_types
        self.calls = []

    def AddSpecificDimension(self, x, y, z, typ, err):
        self.calls.append(("spec", typ))
        return _DimAR224(0.01) if typ in self.ok_types else None

    def AddDimension(self, x, y, z, direction):
        self.calls.append(("extadd", direction))
        return _DimAR224(0.01)

    def AddSymmetricDimension(self, x, y, z):
        self.calls.append(("sym",))
        return _DimAR224(0.01)


class _Model225:
    def __init__(self, ext, diam_ok=True):
        self.Extension = ext
        self._diam_ok = diam_ok

    def AddDiameterDimension2(self, x, y, z):
        return _DimAR224(0.01) if self._diam_ok else None

    def AddDimension2(self, x, y, z):
        return _DimAR224(0.01)


_vue225 = {"nom": "Vue225", "proj": lambda p: (p[0] / 1000.0, p[1] / 1000.0)}
_pt225 = (0.01, 0.02, 0.0)
_reps225 = [(0.0, 0.0, 0.0)]
# normal : AddDiameter muet -> Specific(6) prend le relais, stop.
_m225 = _Model225(_Ext225({6}), diam_ok=False)
_vars225 = dx._creation_variantes(_m225, _vue225, _pt225, "diametre", _reps225, 1)
assert [l for l, _r in _vars225] == ["AddSpecificDimension(6)"], _vars225
# EXP : toutes les variantes qui créent sont exécutées et gardées.
_m225b = _Model225(_Ext225({6, 15, 1}))
dx.POSE_TOUT = True
try:
    _vars225b = dx._creation_variantes(_m225b, _vue225, _pt225, "diametre", _reps225, 1)
finally:
    dx.POSE_TOUT = False
_lbls225 = [l for l, _r in _vars225b]
assert "AddDiameterDimension2" in _lbls225, _lbls225
assert "AddSpecificDimension(15)" in _lbls225, _lbls225
assert "AddSymmetricDimensionExt" in _lbls225, _lbls225  # EXP-only
assert "AddSpecificDimension(1=Ordinate)" in _lbls225, _lbls225  # EXP-only
print("AR20 OK §225 variantes création : Specific/AddDimensionExt en repli, EXP toutes gardées")

# §226 (correction utilisateur : ABSOLUMENT tout, toutes les vues) :
# allocation levée en EXP, cotes imaginées depuis les faces,
# imports automatiques tous tentés et journalisés.
assert dx._coupe_autorisee({"kind": "diameter_profil"}) is False
dx.POSE_TOUT = True
try:
    assert dx._coupe_autorisee({"kind": "diameter_profil"}) is True, "EXP toutes vues"
finally:
    dx.POSE_TOUT = False
_specs226 = dx._specs_exp({
    "cylindrical_faces": [{"diameter_mm": 15.0, "radius_mm": 7.5, "face_id": "c1"},
                          {"diameter_mm": 10.0, "radius_mm": 5.0, "face_id": "c2"}],
    "toroidal_faces": [{"minor_radius_mm": 1.5, "face_id": "t1"}],
    "conical_faces": [{"reference_radius_mm": 2.2, "face_id": "k1"}]})
_lbls226 = [s226["label"] for s226 in _specs226]
assert _lbls226 == ["EXP-Ø15", "EXP-R7,5", "EXP-Ø10", "EXP-R5",
                    "EXP-Rtor1,5", "EXP-Øcone4,4"], _lbls226


class _DXP226:
    GetAutoDimSchemeOption = "OPT226"

    def AutoDimensionScheme(self, opt):
        return True

    def GetFeatureCount(self):
        return 3


class _ExtMod226:
    def DimXpertManager(self, cfg, create):
        return types.SimpleNamespace(DimXpertPart=_DXP226())


class _Modele226:
    Extension = _ExtMod226()

    def GetActiveConfiguration(self):
        return types.SimpleNamespace(Name="Defaut")


class _Dessin226:
    AutoDimension = None

    def InsertModelAnnotations3(self, *a):
        return ["a", "b"]

    def InsertModelDimensions(self, o):
        return True

    def InsertBaseDim(self):
        return True


_j226 = []
dx.exploration_auto(_Dessin226(), _Modele226(),
                    [{"nom": "Vue1", "coupe": False},
                     {"nom": "Coupe1", "coupe": True}], _j226)
_j226txt = "\n".join(str(x) for x in _j226)
assert "AutoDimensionScheme" in _j226txt and "mgr=ok part=ok opt=ok" in _j226txt, _j226txt
assert "2 annotation(s) rendue(s)" in _j226txt, _j226txt
assert "InsertBaseDim" in _j226txt and "sonde" in _j226txt, _j226txt
print("AR21 OK §226 EXP totale : toutes vues, cotes imaginées, imports auto tentés")

# §227 (utilisateur : lever TOUS les interdits, uniquement en EXP) :
# surface DimXpert complète tentée dans le bloc EXP, distances
# entre plans parallèles générées ; mode normal inchangé (Z0).
_specs227 = dx._specs_exp({
    "cylindrical_faces": [], "toroidal_faces": [], "conical_faces": [],
    "planar_faces": [
        {"face_id": "p1", "normal": [1.0, 0.0, 0.0], "signed_offset_mm": -20.0},
        {"face_id": "p2", "normal": [1.0, 0.0, 0.0], "signed_offset_mm": -8.5},
        {"face_id": "p3", "normal": [-1.0, 0.0, 0.0], "signed_offset_mm": 0.0},
        {"face_id": "p4", "normal": [0.0, 1.0, 0.0], "signed_offset_mm": 3.0}]})
assert [s227["label"] for s227 in _specs227] == ["EXP-dist11,5", "EXP-dist20", "EXP-dist8,5"], _specs227


class _DXP227:
    GetAutoDimSchemeOption = "OPT227"

    def AutoDimensionScheme(self, opt):
        return True

    def GetFeatureCount(self):
        return 4

    def GetDimOption(self):
        return "DOPT227"

    def InsertLocationDimension(self, opt):
        return "loc-ok"

    def InsertSizeDimension(self, opt):
        return "size-ok"

    def GetAnnotations(self):
        return ["x", "y"]


class _ExtMod227:
    def DimXpertManager(self, cfg, create):
        return types.SimpleNamespace(DimXpertPart=_DXP227())


class _Modele227:
    Extension = _ExtMod227()

    def GetActiveConfiguration(self):
        return types.SimpleNamespace(Name="Defaut")


_j227 = []
dx.exploration_auto(_Dessin226(), _Modele227(), [{"nom": "V", "coupe": False}], _j227)
_j227txt = "\n".join(str(x) for x in _j227)
assert "InsertLocationDimension" in _j227txt and "InsertLocationDimension : None" not in _j227txt, _j227txt
assert "InsertSizeDimension" in _j227txt and "InsertSizeDimension : None" not in _j227txt, _j227txt
assert "GetAnnotations : 2 annotation(s)" in _j227txt, _j227txt
print("AR22 OK §227 interdits levés EXP : DimXpert complet tenté, distances plans générées")

# §228 Terrain §227 : (a) _axis_of sur face planaire sans clé axis
# levait IndexError (_dot((),()) indexé) — repli normale ; (b) les
# extras EXP chanfrein (AddChamferDim…) tournent APRÈS la voie
# native, plus entrelacés dans sa sélection ; (c) DimXpertManager
# retenté par nom de configuration et par enveloppe.
_face228 = {"normal": [0.0, 1.0, 0.0], "origin_mm": [0.0, 0.0, 0.0]}
assert dx._axis_of({}, _face228) == (0.0, 1.0, 0.0), dx._axis_of({}, _face228)
_vue228 = {"nom": "V228", "coupe": False,
           "mat": ((-1.0, 0.0, 0.0), (0.0, -1.0, 0.0), (0.0, 0.0, 1.0)),
           "proj": lambda p: (p[0] / 1000.0, p[1] / 1000.0)}
_g228 = {"lignes": [{"dir": (0.0, 1.0, 0.0), "point": (-20.0, 0.0, 0.0),
                     "ends": [(-20.0, 3.0, 0.0), (-20.0, -3.0, 0.0)],
                     "ent": object(), "silh": False}],
         "cercles": [], "sommets": []}
_c228 = list(dx._cands_axial({"value_mm": 11.5}, _face228, [_vue228],
                             {id(_vue228): _g228}, 11.5))
assert isinstance(_c228, list)  # aucun IndexError (liste, possiblement vide)
_src228 = open("dimxpert.py", encoding="utf-8").read()
assert "EXP §228 AddChamferDim" in _src228 and "EXP §226 AddChamferDim" not in _src228


class _ExtMod228:
    def DimXpertManager(self, cfg, create):
        return types.SimpleNamespace(DimXpertPart=_DXP227()) if cfg == "Default" else None


class _Modele228:
    Extension = _ExtMod228()

    def GetActiveConfiguration(self):
        return types.SimpleNamespace(Name="Defaut")


_j228 = []
dx.exploration_auto(_Dessin226(), _Modele228(), [{"nom": "V", "coupe": False}], _j228)
_j228txt = "\n".join(str(x) for x in _j228)
assert "DimXpertManager('Default') via ext : ok" in _j228txt, _j228txt
assert "mgr=ok part=ok opt=ok" in _j228txt, _j228txt
print("AR23 OK §228 terrain : axe planaire, extras chanfrein post-natif, DimXpertManager retenté")

# §229 : DimXpertManager inaccessible via Extension (terrain §228 :
# 6 essais None) — sonde par GetApplication/GetAddInObject, et
# candidats de configuration via Name/GetName dédupliqués.
class _ExtMod229:
    def DimXpertManager(self, cfg, create):
        return None


class _App229:
    def GetAddInObject(self, nom):
        return types.SimpleNamespace(DimXpertPart=_DXP227()) if nom == "DimXpert" else None


class _Modele229:
    Extension = _ExtMod229()

    def GetActiveConfiguration(self):
        return types.SimpleNamespace(Name="Defaut")

    def GetApplication(self):
        return _App229()


_j229 = []
dx.exploration_auto(_Dessin226(), _Modele229(), [{"nom": "V", "coupe": False}], _j229)
_j229txt = "\n".join(str(x) for x in _j229)
assert "GetAddInObject('DimXpert') : ok" in _j229txt, _j229txt
assert "mgr=ok part=ok opt=ok" in _j229txt, _j229txt
print("AR24 OK §229 DimXpertManager : sonde application GetAddInObject, candidats config")

# §230 : voie principale = dims marquées insérées (terrain §229),
# dédup §208 avec le schéma ; filetages/chanfrein jamais couverts.
_vue230 = {"nom": "V230", "obj": types.SimpleNamespace(
    GetDisplayDimensions=lambda: (_DimAR224(0.015), _DimAR224(0.01)))}
_vals230 = dx._valeurs_cotes_presentes(None, [_vue230])
assert _vals230 == {"V230": {15.0, 10.0}}, _vals230
print("AR25 OK §230 valeurs présentes par vue (diagnostic EXP §231)")

# §231 (terrain §230 + rappel utilisateur : « en coupe, que
# l'intérieur ») : l'insertion automatique surchargeait le moteur
# maison (doublons inter-vues, cotes externes en coupe, les deux
# tronçons « 5 » écrasés par la dédup par valeur) — retirée du mode
# NORMAL ; elle ne vit plus que dans exploration_auto (EXP), avec
# diagnostic des valeurs par vue.
_src231 = open("dimxpert.py", encoding="utf-8").read()
assert "couverte par dim insérée" not in _src231, "dédup §230 encore câblée"
assert "_insere_marquees" not in _src231, "insert normal encore présent"
assert "EXP §231 valeurs présentes" in _src231, "diagnostic EXP §231 absent"
print("AR26 OK §231 insert retiré du normal (surcharge/doublons), diagnostic EXP par vue")

# §232 (terrain §231, règle utilisateur) : « les deux cotes de Ø ne
# servent à rien, on ne cote jamais le diametre en bout de
# chanfrein » — plus d'Ø d'embouchure au schéma, et pas d'Ø sur un
# tronçon gorge inférieur au nominal du filetage externe voisin
# (col Ø4,4 devant le M6). Profondeur/longueur : segment en 3
# rondes (fractions 0,75 prouvé d'abord), duo ANNOTATION.
import copy as _copy232

_data232 = _copy232.deepcopy(_data_test2())
for _f232 in _data232["cylindrical_faces"]:
    if _f232["face_id"] == "cyl_0002":  # Ø10 : [-8,-2] -> [-8,-4]
        _f232["box_max_mm"][0] = -4.0
_gorge232 = _copy232.deepcopy(_data232["cylindrical_faces"][0])
_gorge232.update(face_id="cyl_gorge", diameter_mm=4.4, radius_mm=2.2,
                 box_min_mm=[-4.0, -2.2, -2.2], box_max_mm=[-2.0, 2.2, 2.2],
                 area_m2=1e-5)
_data232["cylindrical_faces"].append(_gorge232)
_pl232 = _copy232.deepcopy(_data232["planar_faces"][1])
_pl232.update(face_id="pln_gorge", origin_mm=[-4.0, 0.0, 0.0])
_data232["planar_faces"].append(_pl232)
_schema232 = dx.build_schema(_data232)
_dias232 = sorted(d["value_mm"] for d in _schema232["dimensions"]
                  if d["kind"] == "diameter_profil")
assert _dias232 == [10.0, 15.0], _dias232  # ni Ø4,4 gorge, ni Ø embouchure
assert any("gorge de relief" in n for n in _schema232["notes"]), _schema232["notes"]
_src232 = open("dimxpert.py", encoding="utf-8").read()
assert "for _frac_seg in (0.75, 0.5, 0.25)" in _src232, "fractions §232 absentes"
assert "for _ronde_seg in (1, 2, 3):" in _src232, "rondes segment §232 absentes"
assert 'kind="ANNOTATION"' in _src232, "duo ANNOTATION §232 absent"
print("AR27 OK §232 : ni Ø embouchure ni Ø gorge (règle utilisateur), segment 3 rondes fraction 0,75 d'abord")

# §233 (terrain §232 : 11/12, profondeur jamais prise en coupe
# malgré 3 rondes) : profondeur/longueur posées AVANT les
# désignations de filetage (la cote M4 RD1 en coupe concurrençait
# le picking) + diagnostic seg-diag de ce que chaque essai prend.
_src233 = open("dimxpert.py", encoding="utf-8").read()
assert "_specs_pose" in _src233 and '"thread_depth", "thread_length"' in _src233, "ordre §233 absent"
assert "_seg_det" in _src233 and "seg-diag" in _src233, "diagnostic segment §233 absent"
assert "GetSelectedObject6" in _src233, "lecture sélection §233 absente"
print("AR28 OK §233 : cotes segment avant filetages, seg-diag (mode/frac/signe/sel/valeur)")

# §234 (terrain §233 : seg-diag — en coupe le pick prend le
# cosmétique mais la création sur l'entité seule rend None, le
# repli prend le foret 11,5) : voie hybride bouche réelle
# (sélection par objet) + fond cosmétique (pick d'extrémité).
_src234 = open("dimxpert.py", encoding="utf-8").read()
assert "hybride bouche+fond" in _src234, "voie hybride §234 absente"
assert "_det_triees" in _src234, "diag trié §234 absent"
assert "_ents_station(g, _s_bouche)" in _src234, "bouche réelle §234 absente"
print("AR29 OK §234 hybride bouche réelle + fond cosmétique, seg-diag trié (valeurs créées d'abord)")

# §235 (question utilisateur : « c'est dérangeant si je sélectionne
# un dossier de plan ? ») : NON — le bouton dossier alimente déjà
# le lot de cotation (chaque .SLDDRW coté séquentiellement).
# Durcissement du cas limite : chemin de dossier au sélecteur de
# fichier = traitement dossier ; en CLI moteur, refus clair (2)
# avant toute connexion SolidWorks.
import tempfile as _tempfile235

assert dx._main_run([_tempfile235.mkdtemp()]) == 2, "dossier CLI non refusé (§235)"
_src235 = open("alice_app.py", encoding="utf-8").read()
assert "def _set_folder" in _src235 and "Path(path_str).is_dir()" in _src235, "UI dossier §235 absente"
print("AR30 OK §235 dossier de plans : lot UI prévu, chemin dossier redirigé, CLI refuse net (retour 2)")

# §236 (terrain §234 : hybride prenait un cercle faute d'entités
# aux stations) : les sommets de dessin rendent des coordonnées
# FEUILLE (extrémités@109,93 pour station -20) quand les courbes
# rendent le modèle — _vertex_point convertit via l'inverse de
# sheet_point_m (proj_params conservés à la vérification).
_vue236 = {"proj_params": ([[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]],
                           (0.1, 0.02), 2.0, False)}
_pt236 = dx._modele_depuis_feuille(_vue236, (120.0, 60.0, 0.0))
assert abs(_pt236[0] - 10.0) < 1e-6 and abs(_pt236[1] - 20.0) < 1e-6, _pt236
assert dx._modele_depuis_feuille({}, (120.0, 60.0, 0.0)) == (120.0, 60.0, 0.0)
_v236 = types.SimpleNamespace(GetPoint=lambda: (0.12, 0.06, 0.0))
_ptv236 = dx._vertex_point(_v236, _vue236)
assert abs(_ptv236[0] - 10.0) < 1e-6 and abs(_ptv236[1] - 20.0) < 1e-6, _ptv236
assert dx._vertex_point(_v236) == (120.0, 60.0, 0.0)  # sans vue : inchangé (fakes)
_src236 = open("dimxpert.py", encoding="utf-8").read()
assert '"proj_params"' in _src236 and "_modele_depuis_feuille(vue" in _src236
print("AR31 OK §236 récolte : sommets/extrémités feuille convertis en modèle (inverse proj), silhouettes inchangées")

# §238 (terrain §237 : stations converties = 0,2*réel-10 — les
# sommets bruts sont dans un repère à l'ÉCHELLE 1 (R*m + t_raw),
# pas en coordonnées feuille de la vue) : t_raw estimé par moindres
# carrés sur les lignes récoltées, conversion via R seul.
_I238 = [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]]
assert dx._proj_point(_I238, (0.0, 0.0), 1.0, False, (10.0, 20.0, 30.0)) == (0.01, 0.02)
_vue238 = {"proj_params": (_I238, (0.1, 0.02), 5.0, False)}
_lignes238 = [
    {"point": (10.0, 0.0, 0.0), "ends": ((110.0, 20.0, 0.0), (120.0, 20.0, 0.0)),
     "_ends_feuille": True},
    {"point": (10.0, 20.0, 0.0), "ends": ((110.0, 10.0, 0.0), (110.0, 30.0, 0.0)),
     "_ends_feuille": True},
]
_t238 = dx._estime_t_raw(_vue238, _lignes238)
assert _t238 is not None and abs(_t238[0] - 0.1) < 1e-9 and abs(_t238[1] - 0.02) < 1e-9, _t238
_pt238 = dx._modele_depuis_raw(_vue238, (110.0, 20.0, 0.0), _t238)
assert abs(_pt238[0] - 10.0) < 1e-6 and abs(_pt238[1]) < 1e-6, _pt238
assert dx._estime_t_raw({}, _lignes238) is None  # sans projection : indécidable
assert dx._estime_t_raw(_vue238, []) is None
_src238 = open("dimxpert.py", encoding="utf-8").read()
assert "_estime_t_raw(vue, lignes)" in _src238 and "_conv_brut" in _src238
assert "_choisir_proj_harvest" not in _src238, "ancien re-choix §237 encore présent"
print("AR32 OK §238 repère brut échelle 1 : t_raw moindres carrés, conversion R seul")

# §239 (terrain §238 : conversion validée — t_raw estimé, vraies
# stations — mais hybride lit 5,85 systématiquement, stations à 0
# candidat faute d'entité réelle au fond -12) : _ents_station
# tague le genre d'entité, l'hybride essaie les deux sens de cote
# et le seg-diag lit le type d'entité sélectionnée (seltype/cnt).
_src239 = open("dimxpert.py", encoding="utf-8").read()
assert '"ligne"))' in _src239 or '"ligne")' in _src239, "tag ligne §239 absent"
assert '"sommet"))' in _src239 or '"sommet")' in _src239, "tag sommet §239 absent"
assert "GetSelectedObjectType3" in _src239, "seltype §239 absent"
assert "for fn_h0 in (_fn_dom," in _src239, "deux sens hybride §239 absents"
assert "ent={_kind_b} rep_r=" in _src239, "diag bouche §239 absent"
print("AR33 OK §239 : genres d'entités aux stations, hybride deux sens, seg-diag seltype/cnt + bouche")

# §240 (terrain §239 : hybride 5,85 sur bouche ligne r4,57 dans les
# deux sens ; seg-diag seltype=12 = la VUE (index 1), pas l'entité) :
# le type de sélection CTHREAD (swSelCTHREADS=39) n'avait jamais
# été essayé — ni en nom (voie CThread), ni en picking au point
# (segment/hybride). §240 l'ajoute partout, filtre les directions
# radiales parallèles à l'axe (points sur l'axe, voisins accrochés),
# et lit le type de l'entité réelle (index 2, t2=) dans le diag.
_src240 = open("dimxpert.py", encoding="utf-8").read()
assert 'for _type_ct in ("CTHREAD", "ANNOTATION")' in _src240, "SelectByID2 CTHREAD §240 absent"
assert 'kind="CTHREAD"' in _src240, "pick CTHREAD §240 absent"
assert '"CTHREAD", "", "VERTEX"' in _src240, "mode hybride CTHREAD §240 absent"
assert "abs(_dot(v_rad, axe)) > 0.9" in _src240, "filtre radial segment §240 absent"
assert "abs(_dot(v_rad_h, axe)) > 0.9" in _src240, "filtre radial hybride §240 absent"
assert "t2={_seltype2_seg}" in _src240, "diag t2 segment §240 absent"
assert "t2={_seltype2_h}" in _src240, "diag t2 hybride §240 absent"
assert '"GetSelectedObjectType3", _idx_v, -1) == 39' in _src240, "vérif type 39 §240 absente"
print("AR34 OK §240 : type CTHREAD (39) essayé CThread/segment/hybride, radial ⟂ axe, diag t2 index entité")

# §241 (texte utilisateur sur le journal EXP §239 : la cote de
# profondeur 8 se VOIT en coupe après InsertModelAnnotations3
# types=32768 — 25 annotations, valeur 8,0 présente en coupe, plus
# §257 : 1048576 hole callouts) :
# import ciblé des marquées en dernier recours de la profondeur
# (interne, hors EXP) — garde la cote insérée de coupe à la
# valeur attendue hors doublon inter-vues (§231), supprime toutes
# les autres insérées, arrêt net si insupprimable.
_src241 = open("dimxpert.py", encoding="utf-8").read()
assert '"InsertModelAnnotations3", 0, 32768' in _src241, "import marquées §241 absent"
assert "cote insérée" in _src241 and "_garde241" in _src241, "garde §241 absente"
assert "doublon inter-vues" in _src241 or "_bases241" in _src241, "filtre doublon §231/§241 absent"
assert "import §241 pollué" in _src241, "arrêt pollution §241 absent"
print("AR35 OK §241 : profondeur par import ciblé des marquées (coupe, hors doublon §231, reste supprimé)")

# §242 (terrain §241 : 12/12 enfin — profondeur par segment
# cthread fraction 0,75 ronde 1, l'import §241 non sollicité ;
# mais retour utilisateur sur le M6 : « toi tu le force
# M<MOD-DIAM><DIM>x1.0 au lieu de <DIM> », déjà lisible en
# postanalyse §225 préfixe « M<MOD-DIAM> ») : la désignation
# pilotée doit être M + <DIM> + x<pas> SANS aucun MOD-DIAM/Ø —
# Diametric=False forcé, purge du préfixe, revérification avec
# refus si le token subsiste.
_src242 = open("dimxpert.py", encoding="utf-8").read()
assert 'setattr(_cible243, "DisplayAsLinear", True)' in _src242, "DisplayAsLinear §243 absent (AR36 amendé §243)"
assert '_t1_242.replace("<MOD-DIAM>"' in _src242, "purge MOD-DIAM §242 absente"
assert "_mont242" in _src242, "revérification MOD-DIAM §242 absente"
assert "sans MOD-DIAM (§242)" in _src242, "détail sans MOD-DIAM §242 absent"
print("AR36 OK §242/§245 : désignation filetage valeur nue <DIM> sans MOD-DIAM (purge, revérification)")

# §243 (terrain §242 : 12/12 mais « pas bon pour le M6, regarde
# tout est la » + bloc EXP — la cote M6 naît sur le cercle Ø6
# en type diamètre) : Diametric=False (§242) bascule
# diamètre/rayon ; le levier documenté pour afficher une cote
# diamètre en linéaire est DisplayAsLinear=True, posé AVANT
# les textes dans la branche filetage d'apply_text.
_src243 = open("dimxpert.py", encoding="utf-8").read()
assert 'setattr(_cible243, "DisplayAsLinear", True)' in _src243, "DisplayAsLinear=True §243 absent"
assert "_cast_typed(res, \"IDisplayDimension\")" in _src243, "cible DisplayDimension §243 absente"
assert 'setattr(_cible243, "Diametric", False)' not in _src243, "ancien levier Diametric=False encore présent §243"
print("AR37 OK §243 : M6 en affichage linéaire (DisplayAsLinear=True avant textes), purge/revérification §242 conservées")

# §244 (retour utilisateur : « tout est déjà donné » dans le
# journal EXP, « tu ne peux pas bêtement appliquer ça ») : les
# cotes gardées du journal (Ø15/Ø10/M6) naissent en
# Add{H,V}Dimension2 linéaire sur la paire de génératrices —
# pour les désignations filetage, le palier paire passe donc
# AVANT le cercle (type diamètre = <MOD-DIAM> dans le texte).
_src244 = open("dimxpert.py", encoding="utf-8").read()
assert '_cands_dia244.sort(key=lambda _c244: 0 if _c244.get("tag") == "paire" else 1)' in _src244, "paire d'abord §244 absent"
assert "_cands_dia244 = list(_cands_diametre" in _src244, "collecte candidats §244 absente"
print("AR38 OK §244 : désignations filetage créées linéaires sur la paire d'abord (patron EXP bêtement appliqué)")

# §245 (postanalyse de référence utilisateur : « c'est ça qui
# fonctionne » — 13 cotes : longueurs nues, Ø15/Ø10 préfixe
# <MOD-DIAM> type2, M6 6.0 slots vides, M4x0.7 préfixe sur
# foret piloté, DEUX chanfreins type10 45°, R préfixe) :
# copie bête des slots de la référence dans apply_text +
# double chanfrein du schéma (natif + AddChamferDim §228).
_src245 = open("dimxpert.py", encoding="utf-8").read()
assert '_set_dim_text(res, 1, "<MOD-DIAM>")' in _src245, "token <MOD-DIAM> §245 absent"
assert "valeur nue pilotée <DIM> seule, sans MOD-DIAM (§242)" in _src245, "valeur nue §245 absente"
assert "valeur foret pilot" in _src245, "foret préfixe §245 absent"
assert 't1.strip() != "R"' in _src245, "R toujours §245 absent"
assert "double_chamfer" in _src245 and "def try_addchamferdim" in _src245, "double chanfrein §245 absent"
assert "dict(_spec_ch245, double_chamfer=True)" in _src245, "copie schéma chanfrein §245 absente"
print("AR39 OK §245 : slots de la référence recopiés (Ø token, M6 nu, M4 préfixe, R, double chanfrein)")

# §247 (postanalyse utilisateur après EXP : les seules cotes
# gardées sont les IMPORTÉES du modèle — D@feature, Ø type6,
# angle type3, longueurs type2, R type5 ; zéro RD créé) :
# le normal applique ça à la lettre — import types=32768 tel
# quel, créations RD seulement si l'import rend vide.
_src247 = open("dimxpert.py", encoding="utf-8").read()
assert "def _import_modele_247(doc_plan, vues, journal, faits, geoms=None, interieurs=None, sw=None, diag_modele=None):" in _src247, "fonction import §247 absente"  # §315 : diag_modele ajouté
assert '_call(_dd, "InsertModelAnnotations3", 0, _types257, True, False, False, False)' in _src247 \
    and "32768 | 1048576" in _src247, "arguments import §247/§257 absents"
assert "_import247_ok, _nb247 = _import_modele_247(doc_plan, vues, journal, faits, geoms, _int251, sw, diag_modele=_diag247)" in _src247, "branche import §247 absente"  # §315
assert '_s.get("kind") == "chamfer" and not _s.get("double_chamfer")' in _src247, "filtre chanfrein §250 (AR40 amendé)"
assert "créations RD désactivées en normal" in _src247, "journal §247 absent"
print("AR40 OK §247 : normal = import des annotations du modèle tel quel (référence gardée), RD en repli si vide")

# §248 (règle rappelée par l'utilisateur) : pas de doublons
# entre les vues ; sur les coupes uniquement ce qui est à
# l'intérieur, rien d'autre — l'import §247 est nettoyé en
# conséquence (extérieur en principale seule, taraudage
# interne en coupe seule, PoseAbort si insupprimable).
_src248 = open("dimxpert.py", encoding="utf-8").read()
assert "_noms_int248" in _src248, "features internes §248 absentes"
assert "intérieur gardé en coupe seule" in _src248, "règle intérieur §248 absente"
assert "extérieur : rien d'autre en coupe" in _src248, "règle coupe §248 absente"
assert "pas de doublons entre les vues" in _src248, "règle doublons §248 absente"
print("AR41 OK §248 : import nettoyé (extérieur principale seule, intérieur coupe seule, PoseAbort si insupprimable)")

# §249 (terrain §248 : les cotes du taraudage interne gardées
# en PRINCIPALE et supprimées en coupe — la détection
# « intérieur » comparait le nom du parent HoleWzd au lieu du
# nom du cosmétique porté par les cotes importées) : le fait
# de filetage stocke cosmetic_name, §248 teste les deux noms.
_arbre249 = [{
    "type": "HoleWzd", "name": "Perçage1",
    "params": {"ThreadCallout": "Trou taraudé M4x0.7"},
    "subfeatures": [{"type": "CosmeticThread", "name": "Filetage de perçage1",
                     "params": {"ThreadCallout": "Trou taraudé M4x0.7",
                                "Diameter_mm": 4.0}}],
}, {
    "type": "CosmeticThread", "name": "Représentation de filetage1",
    "owner_name": "Boss-Extrusion1", "owner_type": "Extrude",
    "params": {"ThreadCallout": "M6x1.0", "Size": "M6x1.0", "Diameter_mm": 4.891},
}]
_faits249 = {t["designation"]: t for t in dx.faits_arbre(_arbre249)["threads"]}
assert _faits249["M4x0.7"]["interne"] is True and \
    _faits249["M4x0.7"].get("cosmetic_name") == "Filetage de perçage1", _faits249
assert _faits249["M6x1.0"]["interne"] is False and \
    _faits249["M6x1.0"].get("cosmetic_name") == "Représentation de filetage1", _faits249
_src249 = open("dimxpert.py", encoding="utf-8").read()
assert '"cosmetic_name"' in _src249 and 'for _k248 in ("source_feature", "cosmetic_name")' in _src249, \
    "détection intérieur §249 absente"
print("AR42 OK §249 : fait taraudage = nom du cosmétique (D@Filetage…), intérieur détecté en coupe")

# §250 (postanalyse utilisateur : les chanfreins importés —
# jambe type2 + angle type3 — remplacés à la main par UNE cote
# créée type10 jambe×angle pilotée) : les importées de
# feature chanfrein sont écartées au nettoyage §248 et le
# chanfrein de base est posé en création même import réussi.
_src250 = open("dimxpert.py", encoding="utf-8").read()
assert "_noms_chamf248" in _src250, "features chanfrein §250 absentes"
assert "chanfrein importé écarté (§250)" in _src250, "écart chanfrein §250 absent"
assert '_s.get("kind") == "chamfer" and not _s.get("double_chamfer")' in _src250, "filtre chanfrein créé §250 absent"
print("AR43 OK §250 : chanfrein importé écarté, chanfrein de base créé type10 (jambe×angle)")

# §251 (procédure généralisée utilisateur, plusieurs plans à
# venir) : importer uniquement les cotes dites (types 2/5/6) ;
# en coupe, intérieur gardé seulement là où l'élément est
# VISIBLE dans la géométrie récoltée (plusieurs coupes) ;
# intérieur supprimé des vues non-coupe ; chanfreins
# remplacés (§250 inchangé).
_src251 = open("dimxpert.py", encoding="utf-8").read()
assert "def _visible251(_vue251, _info251):" in _src251, "visibilité §251 absente"
assert "_hors_ref251 = _copies248[0][4] not in (2, 3, 5, 6)" in _src251, "filtre types §251/§257 absent"
assert "type hors référence écarté (§251)" in _src251, "motif type §251 absent"
assert "élément non visible dans cette coupe (§254)" in _src251, "motif visibilité §254 absent"
assert "_int251[_nm251] = _info251" in _src251, "contexte visibilité §251 absent"
print("AR44 OK §251 : cotes dites seules (types 2/5/6), intérieur gardé là où l'élément est visible")

# §252 (terrain pièce test 4, référence utilisateur 28 cotes) :
# vue à projection non vérifiable gardée pour l'import (plan5) ;
# visibilité intérieur dans toute vue (cercle de face ou
# génératrices) ; callout de trou remplaçant les cotes simples
# du trou taraudé ; faits fusionnés gardant tous les noms de
# cosmétiques ; natif chanfrein autorisé en coupe.
_arbre252 = [
    {"type": "CosmeticThread", "name": "Filetage de perçage1",
     "owner_name": "Perçage1", "owner_type": "HoleWzd",
     "owner_params": {"Diameter_mm": 5.0},
     "params": {"ThreadCallout": "Trou taraudé M6x1.0", "Diameter_mm": 6.0}},
    {"type": "CosmeticThread", "name": "Filetage de perçage2",
     "owner_name": "Perçage2", "owner_type": "HoleWzd",
     "owner_params": {"Diameter_mm": 5.0},
     "params": {"ThreadCallout": "Trou taraudé M6x1.0", "Diameter_mm": 6.0}},
]
_f252 = dx.faits_arbre(_arbre252)["threads"]
assert len(_f252) == 1 and _f252[0].get("cosmetic_names") == \
    ["Filetage de perçage1", "Filetage de perçage2"], _f252
_src252 = open("dimxpert.py", encoding="utf-8").read()
assert 'v["proj_ok"] = bool(ok)' in _src252, "vue gardée §252 absente"
assert 'if not POSE_TOUT and not v.get("proj_ok", True):' in _src252, "récolte sautée §252 absente"
assert "remplacé par le callout (§252)" in _src252, "callout §252 absent"
assert 'for _C251 in _g251.get("cercles") or []:' in _src252, "visibilité cercle §252 absente"
print("AR45 OK §252 : plan5 gardée pour l'import, intérieur visible toute vue, callout remplace, cosmétiques fusionnés nommés")

# §253 (règle utilisateur terrain pièce test 4 : « un
# enlèvement de matière est forcément dans une coupe pour la
# profondeur ; systématiquement la partie enlevée dans une
# coupe ») : faits_arbre détecte l'enlèvement par type API
# (« cut ») OU par nom (FR Enlèv. mat.-…, EN Cut-Extrude…),
# jamais un boss ; l'esquisse profil suit (sous-feature
# directe sinon esquisse consommée juste avant dans l'arbre) ;
# le nettoyage §248 garde ces cotes en coupe seule.
_arbre253 = [
    {"type": "ProfileFeature", "name": "Esquisse1", "params": {}, "subfeatures": []},
    {"type": "Extrusion", "name": "Boss-Extrusion1", "params": {}, "subfeatures": []},
    {"type": "ProfileFeature", "name": "Esquisse2", "params": {}, "subfeatures": []},
    {"type": "ExtrudeCut", "name": "Enlèv. mat.-Extru.3", "params": {}, "subfeatures": []},
    {"type": "Extrusion", "name": "Enlèv. mat.-Extru.7", "params": {},
     "subfeatures": [{"type": "ProfileFeature", "name": "Esquisse9",
                      "params": {}, "subfeatures": []}]},
    {"type": "Extrusion", "name": "Cut-Extrude2", "params": {}, "subfeatures": []},
]
_rem253 = dx.faits_arbre(_arbre253)["removals"]
assert [r["source_feature"] for r in _rem253] == \
    ["Enlèv. mat.-Extru.3", "Enlèv. mat.-Extru.7", "Cut-Extrude2"], _rem253
assert _rem253[0]["profile_sketch"] == "Esquisse2", _rem253
assert _rem253[1]["profile_sketch"] == "Esquisse9", _rem253
_src253 = open("dimxpert.py", encoding="utf-8").read()
assert "§253 enlèvements de matière détectés" in _src253, "détection journalisée §253 absente"
assert "enlèvement gardé en coupe seule (§253)" in _src253, "motif coupe §253 absent"
assert "elif _enlev253:" in _src253, "branche enlèvement §253 absente"
print("AR46 OK §253 : enlèvement détecté (type/nom), esquisse profil liée, coupe systématique au nettoyage")

# §254 (régression terrain pièce test 2 : §252 avait retiré
# l'exigence « coupe » du garde intérieur — les génératrices
# cachées de la principale passent _visible251, la copie
# principale gardée migrait les cotes hors de la coupe) :
# la coupe visible prime, repli toute-vue seulement si
# aucune copie n'est visible en coupe (plan5 pièce test 4).
_src254 = open("dimxpert.py", encoding="utf-8").read()
assert "_vis254 = [_c for _c in _copies248 if _visible251(_c[0], _info251)]" in _src254, \
    "collecte visible §254 absente"
assert "_pref248 = [_c for _c in _vis254 if _c[0].get(\"coupe\")] or _vis254" in _src254, \
    "priorité coupe §254 absente"
assert "_pref248 = [_c for _c in _copies248 if _visible251(_c[0], _info251)]" not in _src254, \
    "ancien garde toute-vue §252 encore présent"
print("AR47 OK §254 : intérieur gardé en coupe visible d'abord, repli toute-vue si aucune coupe visible")

# §255 REJEU FONCTIONNEL (règle de méthode post-§254) : le vrai
# _import_modele_247 conduit par de faux objets (les helpers
# _call/_val retombent en getattr simple sans COM), delete_dim
# espionné. Scénarios : pièce test 2 §250/§254 (intérieur en
# coupe malgré les génératrices cachées de la principale),
# esquisses pièce test 4 (Q1 profil vraie grandeur, Q2 une
# esquisse = une vue d'attache), G1 en vue non récoltée (Q4),
# remplacement par callout (§252).
class _Ann48:
    def __init__(self):
        self.Visible = False
        self.positions = []
        self.sels3 = []
    def Select3(self, *a):
        self.sels3.append(a)
        return True
    def GetPosition(self):
        return (0.1, 0.1, 0.0)
    def SetPosition2(self, x, y, z):
        self.positions.append((x, y, z))
        return True

class _Cote48:
    def __init__(self, nom, valeur_mm, type2, prefixe="", callout=False):
        self._nom = nom
        self._ms = valeur_mm / 1000.0
        self._type2 = type2
        self._pfx = prefixe
        self._callout = callout
        self.OffsetText = True
        self._ann48 = _Ann48()
    def GetNameForSelection(self):
        return self._nom
    def GetDimension2(self, i):
        return self
    def GetAnnotation(self):
        return self._ann48
    @property
    def SystemValue(self):
        return self._ms
    @property
    def Type2(self):
        return self._type2
    def GetText(self, i):
        return self._pfx if i == 1 else ""
    def IsHoleCallout(self):
        return self._callout
    def GetAnnotation(self):
        return self._ann48

class _Vue48:
    def __init__(self, cotes):
        self._cotes = cotes
    def GetDisplayDimensions(self):
        return list(self._cotes)
    def GetOutline(self):
        return (0.0, 0.0, 0.2, 0.16)

class _Doc48:
    def InsertModelAnnotations3(self, *args):
        return [object()]

_sup48 = []
def _delete48(model, vue, res):
    _sup48.append(res)
    return (True, "fake")
_ancien_delete48 = dx.delete_dim
dx.delete_dim = _delete48

def _rejeu48(defs, faits48, interieurs48):
    _sup48.clear()
    _vues48, _geoms48 = [], {}
    for _nom48, _coupe48, _cotes48, _geom48 in defs:
        _v48 = {"nom": _nom48, "obj": _Vue48(_cotes48), "coupe": _coupe48}
        _vues48.append(_v48)
        if _geom48 is not None:
            _geoms48[id(_v48)] = _geom48
    _j48 = []
    dx._import_modele_247(_Doc48(), _vues48, _j48, faits48, _geoms48, interieurs48)
    _res48 = {}
    for (_nom48, _cp48, _cotes48, _g48) in defs:
        for _c48 in _cotes48:
            if _c48 not in _sup48:
                _seg48 = _c48.GetNameForSelection().split("@")
                _base48 = _c48.GetNameForSelection() if _seg48[0].startswith("RD") \
                    else ("@".join(_seg48[:2]) if len(_seg48) > 1 else _seg48[0])
                _res48[_base48] = _nom48
    return _res48

def _c48(nom_b, vue_suffixe, val, typ, pfx="", callout=False):
    return _Cote48(nom_b + "@modele@" + vue_suffixe, val, typ, pfx, callout)

def _info48(rayon):
    return {"spec": {}, "face": {"axis": [1, 0, 0], "origin_mm": [0, 0, 0]},
            "a": None, "b": None, "rayons": [rayon]}

def _geom_ligne48(rayon):
    return {"cercles": [], "lignes": [{"point": [5.0, rayon, 0.0],
                                       "dir": [1.0, 0.0, 0.0],
                                       "ends": None, "silh": False}]}

# S1 — pièce test 2 : intérieur en coupe même si les génératrices
# cachées de la principale passent le test de visibilité (§254).
_s1_pr = [_c48("D1@Esquisse1", "pr", 2.0, 2), _c48("D2@Filetage de perçage1", "pr", 4.0, 6),
          _c48("D1@Filetage de perçage1", "pr", 8.0, 2), _c48("D1@Chanfrein1", "pr", 1.0, 2)]
_s1_cp = [_c48("D1@Esquisse1", "cp", 2.0, 2), _c48("D2@Filetage de perçage1", "cp", 4.0, 6),
          _c48("D1@Filetage de perçage1", "cp", 8.0, 2), _c48("D1@Chanfrein1", "cp", 1.0, 2)]
_r48 = _rejeu48(
    [("principale", False, _s1_pr, _geom_ligne48(2.0)),
     ("coupe", True, _s1_cp, _geom_ligne48(2.0))],
    {"threads": [{"interne": True, "designation": "M4x0.7",
                  "cosmetic_name": "Filetage de perçage1",
                  "source_feature": "Perçage1",
                  "cosmetic_names": ["Filetage de perçage1"]}],
     "chamfers": [{"source_feature": "Chanfrein1"}], "removals": [],
     "sketches": ["Esquisse1"]},
    {"Filetage de perçage1": _info48(2.0)})
assert _r48 == {"D1@Esquisse1": "principale",
                "D2@Filetage de perçage1": "coupe",
                "D1@Filetage de perçage1": "coupe"}, _r48

# S2 — pièce test 4, esquisses (Q1/Q2) : Esquisse1 -> plan7,
# Esquisse5 -> plan5 (même profil d'enlèvement !), Esquisse2 ->
# coupe par majorité de copies, profondeur Extru.3 -> coupe.
def _s2c(noms, suf):
    return [_c48(n, suf, 1.0, 2) for n in noms]
_s2_p5 = _s2c(["D1@Esquisse1", "D2@Esquisse1", "D1@Esquisse2", "D5@Esquisse2",
               "30@Esquisse5", "D1@Esquisse5", "D2@Esquisse5"], "p5")
_s2_cp = _s2c(["D1@Esquisse1", "D2@Esquisse1", "D3@Esquisse1", "D4@Esquisse1",
               "D1@Esquisse2", "D2@Esquisse2", "D3@Esquisse2", "D4@Esquisse2",
               "D5@Esquisse2", "D6@Esquisse2", "30@Esquisse5", "D1@Esquisse5",
               "D1@Enlèv. mat.-Extru.3"], "cp")
_s2_p7 = _s2c(["D1@Esquisse1", "D2@Esquisse1", "D3@Esquisse1", "D4@Esquisse1",
               "D2@Esquisse2", "D3@Esquisse2", "D4@Esquisse2", "D6@Esquisse2",
               "D2@Esquisse5", "D1@Enlèv. mat.-Extru.3"], "p7")
_s2_p5[0]._type2 = 6
_s2_p5[1]._type2 = 6
_r48 = _rejeu48(
    [("plan5", False, _s2_p5, {}), ("coupe", True, _s2_cp, {}),
     ("plan7", False, _s2_p7, {})],
    {"threads": [], "chamfers": [],
     "removals": [{"source_feature": "Enlèv. mat.-Extru.3",
                   "profile_sketch": "Esquisse2"},
                  {"source_feature": "Enlèv. mat.-Extru.1",
                   "profile_sketch": "Esquisse5"}],
     "sketches": ["Esquisse1", "Esquisse2", "Esquisse5"]},
    {})
assert _r48.get("D1@Esquisse1") == "plan7" and _r48.get("D4@Esquisse1") == "plan7", _r48
assert _r48.get("30@Esquisse5") == "plan5" and _r48.get("D1@Esquisse5") == "plan5" \
    and _r48.get("D2@Esquisse5") == "plan5", _r48
assert _r48.get("D1@Esquisse2") == "coupe" and _r48.get("D6@Esquisse2") == "coupe", _r48
assert _r48.get("D1@Enlèv. mat.-Extru.3") == "coupe", _r48

# S3 — G1 invisible partout mais présent en vue non récoltée (Q4) :
# gardé dans la vue non récoltée, pas supprimé.
_s3_p5 = [_c48("D2@Filetage de perçage3", "p5", 13.157, 6)]
_s3_cp = [_c48("D2@Filetage de perçage3", "cp", 13.157, 6)]
_s3_p7 = [_c48("D2@Filetage de perçage3", "p7", 13.157, 6)]
_r48 = _rejeu48(
    [("plan5", False, _s3_p5, None), ("coupe", True, _s3_cp, _geom_ligne48(20.0)),
     ("plan7", False, _s3_p7, _geom_ligne48(20.0))],
    {"threads": [{"interne": True, "designation": "G1/4",
                  "cosmetic_name": "Filetage de perçage3",
                  "source_feature": "Perçage3",
                  "cosmetic_names": ["Filetage de perçage3"]}],
     "chamfers": [], "removals": [], "sketches": []},
    {"Filetage de perçage3": _info48(6.5785)})
assert _r48 == {"D2@Filetage de perçage3": "plan5"}, _r48

# S4 — callout présent : les cotes simples du même trou sont
# remplacées (§252), le callout est gardé.
_s4_p5 = [_c48("RD1", "p5", 5.0, 6, "M6x1.0 - 6H A TRAVERS TOUT"),
          _c48("D2@Filetage de perçage1", "p5", 6.0, 6)]
_s4_cp = [_c48("D2@Filetage de perçage1", "cp", 6.0, 6)]
_r48 = _rejeu48(
    [("plan5", False, _s4_p5, {}), ("coupe", True, _s4_cp, {})],
    {"threads": [{"interne": True, "designation": "M6x1.0",
                  "cosmetic_name": "Filetage de perçage1",
                  "source_feature": "Perçage1",
                  "cosmetic_names": ["Filetage de perçage1"]}],
     "chamfers": [], "removals": [], "sketches": []},
    {"Filetage de perçage1": _info48(2.4455)})
assert _r48 == {"RD1@modele@p5": "plan5"}, _r48

dx.delete_dim = _ancien_delete48
print("AR48 OK rejeu §255 : test2 (§254) verrouillé, esquisses Q1/Q2, G1 Q4, callout §252")

# §255 (compléments du rejeu AR48) : faits_arbre exporte les
# noms d'esquisses ; la vue d'attache et le repli Q4 sont dans
# le nettoyage ; l'esquisse profil n'est plus forcée en coupe
# par §253 (fonction d'enlèvement seule).
_f255 = dx.faits_arbre(_arbre253)
assert _f255["sketches"] == ["Esquisse1", "Esquisse2", "Esquisse9"], _f255["sketches"]
_src255 = open("dimxpert.py", encoding="utf-8").read()
assert "_home255[_f255] = _best255[1]" in _src255, "vue d'attache §255 absente"
assert "esquisse gardée dans sa vue d'attache (§255)" in _src255, "motif esquisse §255 absent"
assert "(§255 repli vue non récoltée)" in _src255, "suffixe repli Q4 absent"
assert 'for _k253 in ("source_feature", "profile_sketch"):' not in _src255, \
    "§253 force encore le profil en coupe"
print("AR49 OK §255 : esquisses exportées, vue d'attache Q1/Q2, repli Q4, §253 recentré")

# §257 REJEU : angles importés (2e import + garde snapshot),
# callouts IMPORTÉS tokenisés (bit 1048576, doc officielle) —
# les simples correspondantes sont remplacées, le callout
# tuyauterie sans signature est écarté. Conduit le vrai
# _import_modele_247 (delete_dim espionné AR48).
_ancien_delete53 = dx.delete_dim
dx.delete_dim = _delete48

# S6 — angles type3 : esquisse cotée marquée (D1@Esquisse8) et
# répétition circulaire gardées, angle de chanfrein toujours écarté.
_s6_p5 = [_c48("D1@Esquisse8", "p5", 20.0, 3),
          _c48("D3@Répétition circulaire1", "p5", 349.0, 3),
          _c48("D2@Chanfrein1", "p5", 45.0, 3)]
_s6_cp = [_c48("D1@Esquisse8", "cp", 20.0, 3),
          _c48("D2@Chanfrein1", "cp", 45.0, 3)]
_r48 = _rejeu48(
    [("plan5", False, _s6_p5, {}), ("coupe", True, _s6_cp, {})],
    {"threads": [], "chamfers": [{"source_feature": "Chanfrein1"}],
     "removals": [], "sketches": ["Esquisse8"], "holes": []}, {})
assert _r48 == {"D1@Esquisse8": "plan5",
                "D3@Répétition circulaire1": "plan5"}, _r48

# S7 — callouts importés : M6 (valeur foret 5,0) gardé en plan5 et
# remplace les Ø6 simples ; callout G1 sans signature écarté,
# son Ø simple conservé.
_tpl7 = "<NUM_INST> x <MOD-DIAM> <hw-thrutapdrldia> <hw-thru>\n<hw-threaddesc> <hw-thru>"
_s7_p5 = [_c48("D1@Perçage1", "p5", 5.0, 6, _tpl7, True),
          _c48("D2@Filetage de perçage1", "p5", 6.0, 6),
          _c48("D1@Perçage3", "p5", 13.157, 6, "<hw-threaddesc> <hw-thru>", True),
          _c48("D2@Filetage de perçage3", "p5", 13.157, 6),
          _c48("RD9", "p5", 3.0, 5, "6 X16")]
_s7_cp = [_c48("D1@Perçage1", "cp", 5.0, 6, _tpl7, True),
          _c48("D2@Filetage de perçage1", "cp", 6.0, 6)]
_r48 = _rejeu48(
    [("plan5", False, _s7_p5, {}), ("coupe", True, _s7_cp, {})],
    {"threads": [{"interne": True, "designation": "M6x1.0", "nominal_mm": 6.0,
                  "pitch_mm": 1.0, "drill_diameter_mm": 5.0,
                  "cosmetic_name": "Filetage de perçage1",
                  "source_feature": "Perçage1",
                  "cosmetic_names": ["Filetage de perçage1"]},
                 {"interne": True, "designation": "G1/4", "nominal_mm": 13.157,
                  "pitch_mm": None, "drill_diameter_mm": None,
                  "cosmetic_name": "Filetage de perçage3",
                  "source_feature": "Perçage3",
                  "cosmetic_names": ["Filetage de perçage3"]}],
     "chamfers": [], "removals": [], "sketches": [],
     "holes": [{"source_feature": "Perçage1", "diameter_mm": 5.0,
                "designation": "M6x1.0", "nominal_mm": 6.0, "pitch_mm": 1.0,
                "cosmetic_name": "Filetage de perçage1",
                "cosmetic_diameter_mm": 6.0, "csink_diameter_mm": None,
                "csink_angle_deg": None, "cbore_diameter_mm": None,
                "cbore_depth_mm": None},
               {"source_feature": "Perçage3", "diameter_mm": 11.0,
                "designation": "G1/4", "nominal_mm": 13.157, "pitch_mm": None,
                "cosmetic_name": "Filetage de perçage3",
                "cosmetic_diameter_mm": 13.157, "csink_diameter_mm": None,
                "csink_angle_deg": None, "cbore_diameter_mm": None,
                "cbore_depth_mm": None}]},
    {})
assert _r48 == {"D1@Perçage1": "plan5",
                "D1@Perçage3": "plan5"}, _r48

# S8 — imports §258 en 3 temps : snapshot après le 1er, marquées
# cachées au 2e (admises), général au 3e (seuls les type3 nouveaux
# entrent). Conduit le vrai _import_modele_247.
class _Vue48bis(_Vue48):
    def __init__(self, *listes48):
        self._etapes48 = []
        _cum48 = []
        for _l48 in listes48:
            _cum48 = _cum48 + list(_l48)
            self._etapes48.append(list(_cum48))
        if not self._etapes48:
            self._etapes48 = [[]]
        self._n48 = 0
    def GetDisplayDimensions(self):
        self._n48 += 1
        return list(self._etapes48[min(self._n48 - 1,
                                        len(self._etapes48) - 1)])

_sup48.clear()
_s8_a = [_c48("D1@Esquisse1", "p5", 10.0, 2)]
_s8_b = [_c48("D1@Esquisse5", "p5", 10.0, 2)]
_s8_c = [_c48("D1@Esquisse8", "p5", 20.0, 3),
         _c48("D9@Esquisse9", "p5", 7.0, 2)]
_v8 = {"nom": "plan5", "obj": _Vue48bis([], [], _s8_a, _s8_b, _s8_c),
        "coupe": False}
dx._import_modele_247(_Doc48(), [_v8], [],
    {"threads": [], "chamfers": [], "removals": [],
     "sketches": ["Esquisse1", "Esquisse5", "Esquisse8", "Esquisse9"], "holes": []},
    {id(_v8): {}}, {})
_gardees8 = [_c8.GetNameForSelection() for _c8 in _s8_a + _s8_b + _s8_c
             if _c8 not in _sup48]
assert _gardees8 == ["D1@Esquisse1@modele@p5",
                     "D1@Esquisse5@modele@p5",
                     "D1@Esquisse8@modele@p5"], _gardees8
# S9 — §259 : l'angle de répétition circulaire importé est gardé
# en vue pleine et repositionné (visible) sous le contour de la vue.
_s9_p5 = [_c48("D3@Répétition circulaire1", "p5", 20.0, 3)]
_r48 = _rejeu48([("plan5", False, _s9_p5, {})],
                {"threads": [], "chamfers": [], "removals": [],
                 "sketches": [], "holes": []}, {})
assert _r48 == {"D3@Répétition circulaire1": "plan5"}, _r48
_ann9 = _s9_p5[0]._ann48
assert _ann9.Visible is True and len(_ann9.positions) == 1 \
    and abs(_ann9.positions[0][0] - 0.1) <= 1e-9 \
    and abs(_ann9.positions[0][1] - (-0.012)) <= 1e-9, _ann9.positions
# S10 — §260 (utilisateur : les deux) : D1@Esquisse2 (10, composante
# du centre G) garde SA copie en coupe (vue d'attache) ET sa copie
# en vue pleine (position du trou en plan5) ; D5@Esquisse2 (11, hors
# centres) n'a pas de doublon.
_s10_p5 = [_c48("D1@Esquisse2", "p5", 10.0, 2),
           _c48("D5@Esquisse2", "p5", 11.0, 2)]
_s10_cp = [_c48("D1@Esquisse2", "cp", 10.0, 2),
           _c48("D5@Esquisse2", "cp", 11.0, 2),
           _c48("D2@Esquisse2", "cp", 12.0, 2)]
_r48 = _rejeu48(
    [("plan5", False, _s10_p5, {}), ("coupe", True, _s10_cp, {})],
    {"threads": [{"interne": True, "designation": "G1/4",
                  "centre_mm": [50.0, -10.0, 35.0],
                  "cosmetic_name": "Filetage de perçage3",
                  "source_feature": "Perçage3"}],
     "chamfers": [], "removals": [], "sketches": ["Esquisse2"], "holes": []},
    {})
assert _s10_p5[0] not in _sup48 and _s10_cp[0] not in _sup48, _sup48
assert _s10_p5[1] in _sup48 and _s10_cp[1] not in _sup48, _sup48
# S11 — §261 : positions rendues par l'import marquées dans la
# vue active seule (D1@Esquisse6, vue plan9 de référence) admises ;
# nouveautés de l'import général hors type3 toujours écartées.
_sup48.clear()
_s11_a = []
_s11_c = [_c48("D1@Esquisse6", "p5", 40.0, 2)]
_s11_d = [_c48("D9@Esquisse9", "p5", 7.0, 2)]
_v11 = {"nom": "plan5", "obj": _Vue48bis(_s11_a, _s11_c, [], [], _s11_d),
        "coupe": False}
dx._import_modele_247(_Doc48(), [_v11], [],
    {"threads": [], "chamfers": [], "removals": [],
     "sketches": ["Esquisse6", "Esquisse9"], "holes": []},
    {id(_v11): {}}, {})
assert _s11_c[0] not in _sup48 and _s11_d[0] in _sup48, _sup48
# S12 — §264 (terrains §261-263 : imports par vue = 0) : doc
# officielle — DuplicateDims=True ÉLIMINE les doublons (donc
# rien après les imports 1-2), AllViews=False vise la vue
# SÉLECTIONNÉE ; combo officiel (0, 32768, False, False, False,
# False) après SelectByID2 DRAWINGVIEW.
class _Doc48rec(_Doc48):
    def __init__(self):
        self.appels = []
    def InsertModelAnnotations3(self, *a):
        self.appels.append(a)
        return [object()]
_sup48.clear()
_doc12 = _Doc48rec()
_v12 = {"nom": "plan5", "obj": _Vue48bis([], [], [], []), "coupe": False}
_j12 = []
dx._import_modele_247(_doc12, [_v12], _j12,
    {"threads": [], "chamfers": [], "removals": [],
     "sketches": [], "holes": []},
    {id(_v12): {}}, {})
assert (0, 32768, False, False, False, False) in _doc12.appels, _doc12.appels
assert (0, 32768, False, False, True, False) in _doc12.appels, _doc12.appels
assert any("§267C import marquées vue" in _l for _l in _j12), _j12
print("AR58 OK §267 : C hidden d'abord + A + sonde Types=8 par vue AVANT toutes-vues")
# S13 — §264 (terrain §263 : sélectionnée=True mais dup=True
# éliminait les doublons) : la vue est sélectionnée
# (SelectByID2 DRAWINGVIEW, append=False — patron officiel)
# AVANT l'import par vue au combo officiel.
class _Ext48rec:
    def __init__(self):
        self.sels = []
    def SelectByID2(self, *a):
        self.sels.append(a)
        return True
class _Doc48rec2(_Doc48rec):
    def __init__(self):
        super().__init__()
        self.Extension = _Ext48rec()
_sup48.clear()
_doc13 = _Doc48rec2()
_v13 = {"nom": "plan5", "obj": _Vue48bis([], [], [], []), "coupe": False}
_j13 = []
dx._import_modele_247(_doc13, [_v13], _j13,
    {"threads": [], "chamfers": [], "removals": [],
     "sketches": [], "holes": []},
    {id(_v13): {}}, {})
assert (0, 32768, False, False, False, False) in _doc13.appels, _doc13.appels
assert (0, 32768, False, False, True, False) in _doc13.appels, _doc13.appels
assert _doc13.Extension.sels and _doc13.Extension.sels[0][0] == "plan5" \
    and _doc13.Extension.sels[0][1] == "DRAWINGVIEW" \
    and _doc13.Extension.sels[0][5] is False, _doc13.Extension.sels
assert any("§267C import marquées vue" in _l for _l in _j13), _j13
print("AR59 OK §267 : sélection DRAWINGVIEW (append=False) avant imports par vue (dessin vierge)")
# S14 — §268E : vue temporaire (mécanisme UI plan9) : création,
# import des marquées dedans, cotes hors snapshot rattachées à
# la 1re vue pleine (AttachAnnotation option View=2), vue temp
# supprimée ; la cote rattachée est gardée au nettoyage.
class _VueTemp48:
    def __init__(self, cotes):
        self._cotes = cotes
        self._supprimee = False
    def GetDisplayDimensions(self):
        return list(self._cotes)
    def GetName2(self):
        return None if self._supprimee else "Vue de mise en plan99"
class _Doc48rec3(_Doc48rec2):
    def __init__(self, vue_temp):
        super().__init__()
        self._vue_temp = vue_temp
        self.creations = []
        self.attaches = []
        self.Extension.doc3 = self
    def CreateDrawViewFromModelView3(self, *a):
        self.creations.append(a)
        return self._vue_temp
    def AttachAnnotation(self, *a):
        self.attaches.append(a)
        return True
    def EditDelete(self, *a):
        return True
def _delsel48(self, *a):
    self.suppressions.append(a)
    if getattr(self, "doc3", None) is not None:
        self.doc3._vue_temp._supprimee = True
    return True
_Ext48rec.doc3 = None
_Ext48rec.suppressions = []
_Ext48rec.DeleteSelection2 = _delsel48
_sup48.clear()
_s14_tmp = _c48("D1@Esquisse6", "tmp", 40.0, 2)
_s14_p5 = _c48("D1@Esquisse6", "p5", 40.0, 2)
_doc14 = _Doc48rec3(_VueTemp48([_s14_tmp]))
_v14obj = _Vue48bis([], [], [], [], [_s14_p5])
_v14obj.GetReferencedModelName = lambda: "C:\\modele\\piece.SLDPRT"
_v14 = {"nom": "plan5", "obj": _v14obj, "coupe": False}
dx._import_modele_247(_doc14, [_v14], [],
    {"threads": [], "chamfers": [], "removals": [],
     "sketches": ["Esquisse6"], "holes": []},
    {id(_v14): {}}, {})
assert _doc14.creations and _doc14.creations[0][1] == "*Front", _doc14.creations
assert _doc14.attaches == [(2,)], _doc14.attaches
assert _s14_tmp._ann48.sels3, _s14_tmp._ann48.sels3
assert _doc14.Extension.suppressions, _doc14.Extension.suppressions
assert _s14_p5 not in _sup48, _sup48
print("AR60 OK §268E : vue temporaire importée, manquante rattachée (AttachAnnotation=2), temp supprimée, cote gardée")
dx.delete_dim = _ancien_delete53
print("AR53 OK rejeu §257 : angles type3 gardés (sauf chanfrein), callout importé remplace les simples, tuyauterie écartée, snapshot anti-flood")

_trous51 = [
    {"source_feature": "Perçage1", "diameter_mm": 5.0, "designation": "M6x1.0",
     "nominal_mm": 6.0, "cosmetic_name": "Filetage de perçage1",
     "cosmetic_diameter_mm": 6.0, "csink_diameter_mm": None,
     "csink_angle_deg": None, "cbore_diameter_mm": None, "cbore_depth_mm": None},
    {"source_feature": "Perçage2", "diameter_mm": 5.0, "designation": "M6x1.0",
     "nominal_mm": 6.0, "cosmetic_name": "Filetage de perçage2",
     "cosmetic_diameter_mm": 6.0, "csink_diameter_mm": None,
     "csink_angle_deg": None, "cbore_diameter_mm": None, "cbore_depth_mm": None},
    {"source_feature": "Perçage3", "diameter_mm": 11.0, "designation": "G1/4",
     "nominal_mm": 13.157, "cosmetic_name": "Filetage de perçage3",
     "cosmetic_diameter_mm": 13.157, "csink_diameter_mm": None,
     "csink_angle_deg": None, "cbore_diameter_mm": None, "cbore_depth_mm": None},
    {"source_feature": "Perçage3", "diameter_mm": 11.0, "designation": "M41",
     "nominal_mm": 41.0, "cosmetic_name": "Filetage de perçage3",
     "cosmetic_diameter_mm": 13.157, "csink_diameter_mm": None,
     "csink_angle_deg": None, "cbore_diameter_mm": None, "cbore_depth_mm": None},
    {"source_feature": "Perçage5", "diameter_mm": 4.5, "designation": None,
     "nominal_mm": None, "cosmetic_name": None, "cosmetic_diameter_mm": None,
     "csink_diameter_mm": 9.4, "csink_angle_deg": 90.0,
     "cbore_diameter_mm": None, "cbore_depth_mm": None},
    {"source_feature": "Perçage6", "diameter_mm": 4.5, "designation": None,
     "nominal_mm": None, "cosmetic_name": None, "cosmetic_diameter_mm": None,
     "csink_diameter_mm": 9.4, "csink_angle_deg": 90.0,
     "cbore_diameter_mm": None, "cbore_depth_mm": None},
    {"source_feature": "Perçage7", "diameter_mm": 4.5, "designation": None,
     "nominal_mm": None, "cosmetic_name": None, "cosmetic_diameter_mm": None,
     "csink_diameter_mm": None, "csink_angle_deg": None,
     "cbore_diameter_mm": 8.0, "cbore_depth_mm": 4.0},
    {"source_feature": "Perçage8", "diameter_mm": 6.0, "designation": None,
     "nominal_mm": None, "cosmetic_name": None, "cosmetic_diameter_mm": None,
     "csink_diameter_mm": None, "csink_angle_deg": None,
     "cbore_diameter_mm": None, "cbore_depth_mm": None},
]
_sigs51 = dx._callouts_depuis_trous(_trous51)
assert [s2["kind"] for s2 in _sigs51] == ["taraudage", "tuyauterie", "fraise", "lamage", "perçage"], _sigs51
assert _sigs51[0]["cible_mm"] == 5.0 and _sigs51[1]["cible_mm"] == 11.0 \
    and _sigs51[2]["cible_mm"] == 9.4 and _sigs51[3]["cible_mm"] == 8.0 \
    and _sigs51[4]["cible_mm"] == 6.0, _sigs51  # §314 : perçage simple Ø6 (Perçage8), doublon Perçage3 écarté
assert _sigs51[0]["noms_simples"] == {"Filetage de perçage1", "Filetage de perçage2",
                                      "Perçage1", "Perçage2"}, _sigs51[0]
assert _sigs51[0]["valeurs"] == [5.0, 6.0], _sigs51[0]
assert 9.4 in _sigs51[2]["valeurs"] and 4.5 in _sigs51[2]["valeurs"], _sigs51[2]
assert 8.0 in _sigs51[3]["valeurs"] and 4.5 in _sigs51[3]["valeurs"], _sigs51[3]
print("AR51 OK rejeu §256/§258 : 4 signatures (taraudage/tuyauterie/fraise/lamage), faux M41 exclu")

# §257 AR52 : Ø HoleWzd lu 0/absent au terrain (M6 §256 sans
# signature) — le foret du fait filetage sert de cible.
_trous52 = [{"source_feature": "Perçage1", "diameter_mm": None,
             "designation": "M6x1.0", "nominal_mm": 6.0, "pitch_mm": 1.0,
             "cosmetic_name": "Filetage de perçage1",
             "cosmetic_diameter_mm": 6.0, "csink_diameter_mm": None,
             "csink_angle_deg": None, "cbore_diameter_mm": None,
             "cbore_depth_mm": None}]
_threads52 = [{"interne": True, "designation": "M6x1.0", "nominal_mm": 6.0,
               "pitch_mm": 1.0, "drill_diameter_mm": 5.0,
               "cosmetic_name": "Filetage de perçage1",
               "source_feature": "Perçage1"}]
_sigs52 = dx._callouts_depuis_trous(_trous52, _threads52)
assert len(_sigs52) == 1 and _sigs52[0]["kind"] == "taraudage" \
    and _sigs52[0]["cible_mm"] == 5.0 and _sigs52[0]["valeurs"] == [5.0, 6.0], _sigs52
print("AR52 OK §257 : cible taraudage par foret du fait filetage si Ø trou absent")

# §258 AR54 : tuyauterie G — signature par foret du fait filetage
# (Ø11,8) ou nominal ; angles d'esquisse extraits de l'arbre.
_trous54 = [{"source_feature": "Perçage3", "diameter_mm": 11.0,
             "designation": "G1/4", "nominal_mm": 13.157, "pitch_mm": None,
             "cosmetic_name": "Filetage de perçage3",
             "cosmetic_diameter_mm": 13.157, "csink_diameter_mm": None,
             "csink_angle_deg": None, "cbore_diameter_mm": None,
             "cbore_depth_mm": None}]
_threads54 = [{"interne": True, "designation": "G1/4", "nominal_mm": 13.157,
               "pitch_mm": None, "drill_diameter_mm": 11.8,
               "cosmetic_name": "Filetage de perçage3",
               "source_feature": "Perçage3"}]
_sigs54 = dx._callouts_depuis_trous(_trous54, _threads54)
assert len(_sigs54) == 1 and _sigs54[0]["kind"] == "tuyauterie" \
    and _sigs54[0]["valeurs"] in ([11.8, 13.157], [13.157, 11.8]), _sigs54
_arbre54 = [{"name": "Esquisse8", "type": "ProfileFeature", "params": {},
             "display_dimensions": [],
             "sketch_dimensions": [
                 {"name": "D1", "full_name": "D1@Esquisse8",
                  "system_value": 0.3490658503988659, "type2": 3,
                  "driven_state": 0},
                 {"name": "D2", "full_name": "D2@Esquisse8",
                  "system_value": 0.01, "type2": 2, "driven_state": 0}],
             "subfeatures": []}]
_faits54 = dx.faits_arbre(_arbre54)
assert len(_faits54.get("angles") or []) == 1 \
    and abs(_faits54["angles"][0]["value_deg"] - 20.0) <= 0.01 \
    and _faits54["angles"][0]["name"] == "D1@Esquisse8", _faits54.get("angles")
print("AR54 OK §258 : signature tuyauterie G (foret 11,8) + angle esquisse extrait (20°)")

# §259 AR55 : angle de répétition circulaire lu dans les
# display_dimensions du motif (D3@Répétition circulaire1) ;
# l'angle de chanfrein (type3 aussi) n'entre pas dans les angles.
_arbre55 = [{"name": "Répétition circulaire1", "type": "CircularPattern",
             "params": {}, "display_dimensions": [
                 {"name": "D3", "full_name": "D3@Répétition circulaire1",
                  "system_value": 0.3490658503988659, "type2": 3,
                  "driven_state": 0}],
             "sketch_dimensions": [], "subfeatures": []},
            {"name": "Chanfrein1", "type": "Chamfer",
             "params": {"Distance_mm": 1.0, "Angle": 0.7853981633974483},
             "display_dimensions": [
                 {"name": "D2", "full_name": "D2@Chanfrein1",
                  "system_value": 0.7853981633974483, "type2": 3,
                  "driven_state": 0}],
             "sketch_dimensions": [], "subfeatures": []}]
_faits55 = dx.faits_arbre(_arbre55)
assert [a["name"] for a in _faits55.get("angles") or []] == \
    ["D3@Répétition circulaire1"], _faits55.get("angles")
assert abs(_faits55["angles"][0]["value_deg"] - 20.0) <= 0.01, _faits55["angles"]
print("AR55 OK §259 : angle de répétition extrait de l'arbre, chanfrein exclu")

# §260 AR56 : scan général de l'arbre (toute fonction, hors
# chanfreins) — un angle porté par une fonction quelconque est
# extrait, sans doublon si l'esquisse le déclare aussi.
_arbre56 = [{"name": "Esquisse8", "type": "ProfileFeature", "params": {},
             "display_dimensions": [
                 {"name": "D1", "full_name": "D1@Esquisse8",
                  "system_value": 0.3490658503988659, "type2": 3,
                  "driven_state": 0}],
             "sketch_dimensions": [
                 {"name": "D1", "full_name": "D1@Esquisse8",
                  "system_value": 0.3490658503988659, "type2": 3,
                  "driven_state": 0}],
             "subfeatures": []},
            {"name": "FonctionX", "type": "ExtrudeCut", "params": {},
             "display_dimensions": [
                 {"name": "D7", "full_name": "D7@FonctionX",
                  "system_value": 0.5235987755982988, "type2": 3,
                  "driven_state": 0}],
             "sketch_dimensions": [], "subfeatures": []}]
_faits56 = dx.faits_arbre(_arbre56)
assert [a["name"] for a in _faits56.get("angles") or []] == \
    ["D1@Esquisse8", "D7@FonctionX"], _faits56.get("angles")
assert abs(_faits56["angles"][1]["value_deg"] - 30.0) <= 0.01, _faits56["angles"]
print("AR56 OK §260 : scan arbre des angles type3 (toutes fonctions, dédupliqué, chanfreins exclus)")

# §260 AR57 : le centre du trou (arête du cosmétique) est stocké
# dans le fait filetage — base des positions de centres §260.
_arbre57 = [{"name": "Filetage de perçage3", "type": "CosmeticThread",
             "params": {"ThreadCallout": "Trou taraudé G1/4",
                        "Diameter_mm": 0.013157,
                        "EdgeCentre_mm": [50.0, -10.0, 35.0]},
             "display_dimensions": [], "sketch_dimensions": [],
             "subfeatures": [], "owner_name": "Perçage3",
             "owner_type": "HoleWzd", "owner_params": {}}]
_faits57 = dx.faits_arbre(_arbre57)
assert _faits57["threads"] and _faits57["threads"][0].get("centre_mm") == \
    [50.0, -10.0, 35.0], _faits57["threads"]
print("AR57 OK §260 : centre de trou stocké dans le fait filetage")

# §208 Terrain §206 (retour utilisateur : pièce sur-cotée, Ø4,4
# doublé col/embouchure, overall = somme des tronçons) : le
# schéma n'émet ni doublon de diamètre ni overall redondant ;
# overall conservé seulement si la chaîne des tronçons a un trou.
import copy as _copy208
_dias208 = [round(d["value_mm"], 3) for d in _dims if d["kind"] == "diameter_profil"]
assert len(_dias208) == len(set(_dias208)), _dias208
assert abs(sum(d["value_mm"] for d in _dims if d["kind"] == "turned_segment") - 20.0) < 0.01
_data_gap208 = _copy208.deepcopy(_data_test2())
for _f208 in _data_gap208["cylindrical_faces"]:
    if _f208["face_id"] == "cyl_0002":
        _f208["box_min_mm"] = [-4.0, -5.0, -5.0]
        _f208["face_box_size_mm"] = [2.0, 10.0, 10.0]
_dims_gap208 = dx.build_schema(_data_gap208)["dimensions"]
assert [d["value_mm"] for d in _dims_gap208 if d["kind"] == "overall"] == [20.0], _dims_gap208
print("AS1 OK §208 anti-sur-cotation : Ø jamais doublé, overall seulement si chaîne trouée")

# §219 Terrain §218 (variante M3.5x0.6) : nominal hors table +
# compteur collé au pas (« M3.5x0.61 ») -> désignation fantôme,
# dédup manquée, foret « non émis ». Recalibrage + fusion.
assert dx._designation("Trou taraudé M3.5x0.61") == ("M3.5x0.6", 3.5, 0.6), \
    dx._designation("Trou taraudé M3.5x0.61")
assert dx._designation("Trou taraudé M3.5x0.6") == ("M3.5x0.6", 3.5, 0.6)
_arbre219 = [
    {"type": "HoleWzd", "name": "Trou taraudé M3.5x0.61",
     "params": {"ThreadCallout": "", "Diameter_mm": 0.0, "HoleDepth_mm": 0.0,
                "ThreadDepth_mm": 0.007},
     "subfeatures": [{"type": "CosmeticThread", "name": "Filetage de perçage1",
                      "params": {"ThreadCallout": "Trou taraudé M3.5x0.6",
                                 "Diameter_mm": 0.0035, "BlindDepth_mm": 0.007}},
                     {"type": "Sketch",
                      "sketch_dimensions": [{"name": "Diamètre taraudage",
                                             "system_value": 0.0029}]}]},
    {"type": "CosmeticThread", "name": "Filetage de perçage1",
     "owner_name": "Trou taraudé M3.5x0.61", "owner_type": "HoleWzd",
     "params": {"ThreadCallout": "Trou taraudé M3.5x0.6",
                "Diameter_mm": 0.0035, "BlindDepth_mm": 0.007}},
]
_f219 = dx.faits_arbre(_arbre219)
assert len(_f219["threads"]) == 1, _f219["threads"]
_t219 = _f219["threads"][0]
assert _t219["designation"] == "M3.5x0.6" and _t219["interne"] is True, _t219
assert _t219.get("drill_diameter_mm") == 2.9, _t219
print("AS2 OK §219 désignation M3.5x0.6 recalée, thread interne unique, foret Ø2,9")

# §271 (terrain test 3 prismatique §270 : référence utilisateur
# « 10 x 45° » absente du plan Alice) : spec chanfrein plan émis
# depuis les faits quand aucun cône ne couvre la feature ;
# couvert ou sans distance = rien (+ note).
_s271, _n271 = dx._specs_chanfrein_plan(
    {"chamfers": [{"distance_mm": 10.0, "angle_deg": 45.0,
                   "source_feature": "Chanfrein1"}]}, set())
assert len(_s271) == 1 and _s271[0].get("planar") is True, _s271
assert _s271[0].get("leg_mm") == 10.0 and _s271[0].get("angle_deg") == 45.0, _s271
assert _s271[0].get("label") == "10 × 45°", _s271
_s271b, _ = dx._specs_chanfrein_plan(
    {"chamfers": [{"distance_mm": 10.0, "angle_deg": 45.0,
                   "source_feature": "Chanfrein1"}]}, {"Chanfrein1"})
assert _s271b == [], _s271b
_s271c, _n271c = dx._specs_chanfrein_plan(
    {"chamfers": [{"distance_mm": None, "angle_deg": 45.0,
                   "source_feature": "ChanfreinX"}]}, set())
assert _s271c == [] and _n271c, (_s271c, _n271c)
print("AR61 OK §271 : spec chanfrein plan si non couvert, jamais si couvert/sans distance")

# §272 (terrain test 5 tôlerie) : coin-brisé lu en faits (jambe
# type2 -> mm, angle 45° par défaut) et émis en spec chanfrein
# plan ; angle de pli 90° détecté pour écart au nettoyage.
_f272 = dx.faits_arbre([
    {"type": "BreakCorner", "name": "Coin-brisé2", "params": {},
     "display_dimensions": [{"type2": 2, "system_value": 0.001}]},
])
assert _f272["break_corners"] == [
    {"distance_mm": 1.0, "angle_deg": 45.0, "source_feature": "Coin-brisé2"}], _f272["break_corners"]
_s272, _ = dx._specs_chanfrein_plan(_f272, set())
assert len(_s272) == 1 and _s272[0].get("planar") is True, _s272
assert _s272[0].get("label") == "1 × 45°", _s272
assert dx._pli90_272("Pli d'arête1", 3, 1570.7963267948966) is True
assert dx._pli90_272("Tôle de base pliée1", 3, 1570.7963267948966) is True
assert dx._pli90_272("Esquisse1", 3, 1570.7963267948966) is False
assert dx._pli90_272("Pli d'arête1", 3, 2443.460952792067) is False
assert dx._pli90_272("Pli d'arête1", 2, 90.0) is False
print("AR62 OK §272 : coin-brisé -> spec plan « 1 × 45° », pli 90° détecté (pli seul, type3 seul)")

# §273 (terrain §272 test 5) : jambe coin-brisé lue dans
# l'esquisse de sous-feature quand la feature n'a ni params ni
# display_dimensions propres (Coin-brisé2 réel : « sans distance
# exploitable » au terrain §272).
_f273 = dx.faits_arbre([
    {"type": "BreakCorner", "name": "Coin-brisé2", "params": {},
     "display_dimensions": [],
     "subfeatures": [{"type": "Sketch", "name": "EsquisseCB", "params": {},
                      "sketch_dimensions": [{"type2": 2, "system_value": 0.001}],
                      "display_dimensions": [], "subfeatures": []}]},
])
assert _f273["break_corners"][0]["distance_mm"] == 1.0, _f273["break_corners"]
assert _f273["break_corners"][0]["angle_deg"] == 45.0, _f273["break_corners"]
print("AR63 OK §273 : jambe coin-brisé relue en sous-feature esquisse")

# §274 (terrain test 5 plan4 auxiliaire) : candidat chanfrein
# plan = longueur modèle attendue ET arête bien vue (ratio
# feuille/modèle) — le segment de 13 mm modèle / 6,5 mm feuille
# du terrain §272 est rejeté des deux côtés.
assert dx._cand_chamfrein_plan274(7.07, [7.071]) is True
assert dx._cand_chamfrein_plan274(13.0, [7.071]) is False
assert dx._cand_chamfrein_plan274(14.142, [14.142]) is True
assert dx._cand_chamfrein_plan274(1.414, [1.414]) is True
assert dx._cand_chamfrein_plan274(2.89, [1.414, 7.071]) is False
print("AR64 OK §275 : prédicat candidat chanfrein plan (longueur vue seule)")

# §275 (terrain §274) : jambe incohérente (unité fausse ×1000)
# jamais émise — note au schéma, aucun spec.
_s275, _n275 = dx._specs_chanfrein_plan(
    {"chamfers": [{"distance_mm": 1000.0, "angle_deg": 45.0,
                   "source_feature": "Coin-briséX"}]}, set())
assert _s275 == [] and _n275, (_s275, _n275)
print("AR65 OK §275 : jambe incohérente 1000 mm ignorée avec note")

# §277 (demande utilisateur) : purge des cotes existantes avant
# cotation — toutes les DisplayDimensions enlevées via le
# supprimeur injecté, comptage par re-scan, POSE_TOUT restauré.
class _Res277:
    def __init__(self, nom):
        self._nom = nom

    def GetNameForSelection(self):
        return self._nom


class _Vue277:
    def __init__(self, nom, noms):
        self._dims = [_Res277(n) for n in noms]

    def GetDisplayDimensions(self):
        return list(self._dims)


class _J277:
    def __init__(self):
        self.lignes = []

    def append(self, t):
        self.lignes.append(t)


def _sup277(doc, vue, res):
    vue["obj"]._dims.remove(res)
    return (True, "test")


_vues277 = [{"obj": _Vue277("V1", ["D1", "D2"]), "nom": "V1"},
            {"obj": _Vue277("V2", ["D3"]), "nom": "V2"}]
_j277 = _J277()
_garde_pose277 = dx.POSE_TOUT
dx.POSE_TOUT = True  # la purge doit lever le drapeau puis le restaurer
_sup277_n, _reste277 = dx._purge_cotes_existantes(None, _vues277, _j277,
                                                  supprimeur=_sup277)
assert dx.POSE_TOUT is True, "POSE_TOUT non restauré après purge"
dx.POSE_TOUT = _garde_pose277
assert (_sup277_n, _reste277) == (3, 0), (_sup277_n, _reste277)
assert any("§277 purge terminée : 3/3" in _l for _l in _j277.lignes), _j277.lignes
# Échec de suppression : compté en restantes au re-scan, jamais masqué.
_vues277b = [{"obj": _Vue277("V1", ["D1"]), "nom": "V1"}]
_j277b = _J277()
_sup_b, _reste_b = dx._purge_cotes_existantes(
    None, _vues277b, _j277b, supprimeur=lambda d, v, r: (False, "test"))
assert (_sup_b, _reste_b) == (0, 1), (_sup_b, _reste_b)
assert any("échecs de suppression" in _l for _l in _j277b.lignes), _j277b.lignes
print("AR68 OK §277 : purge toutes cotes (re-scan, échecs visibles, POSE_TOUT restauré)")

# §277 : plan d'export PDF/DXF (plan) + STEP (modèle), et mode
# export sur dossier (premier niveau seul, ~$ exclus, tri par nom).
_plan277 = dx._plan_export277("C:/plans/Piece1.SLDDRW", "C:/modeles/Boitier.sldprt")
assert _plan277["pdf"].name == "Piece1.pdf", _plan277
assert _plan277["dxf"].name == "Piece1.dxf", _plan277
assert _plan277["step"].name == "Boitier.step", _plan277
assert dx._plan_export277("C:/plans/Piece1.SLDDRW")["step"].name == "Piece1.step"


def _fake_exp277(sw, chemin, journal, formats=("PDF", "DXF", "STEP")):  # §286 : formats
    _exports277.append(_Path277(chemin).name)
    return True


import tempfile as _tf277
from pathlib import Path as _Path277

_exports277 = []
_orig_conn277, _orig_exp277 = dx._connecter_sw, dx._exporte_plan277
dx._connecter_sw = lambda: object()
dx._exporte_plan277 = _fake_exp277
try:
    with _tf277.TemporaryDirectory() as _d277:
        _rac277 = _Path277(_d277)
        (_rac277 / "b.SLDDRW").write_bytes(b"x")
        (_rac277 / "a.slddrw").write_bytes(b"x")
        (_rac277 / "~$a.SLDDRW").write_bytes(b"x")
        (_rac277 / "sous").mkdir()
        (_rac277 / "sous" / "c.SLDDRW").write_bytes(b"x")
        _rc277 = dx.export_main([str(_rac277), "--export"])
        assert _rc277 == 0, _rc277
        assert _exports277 == ["a.slddrw", "b.SLDDRW"], _exports277
finally:
    dx._connecter_sw, dx._exporte_plan277 = _orig_conn277, _orig_exp277
print("AR69 OK §277 : plan PDF/DXF/STEP + export_main dossier premier niveau")

# §286 (demande utilisateur) : cases à cocher PDF/DXF/STEP dans
# l'UI — --formats= au sous-processus, _exporte_plan277 ne tente
# que les formats demandés (non demandé = ni produit ni échec).
_f286, _r286 = dx._formats_export286(
    ["p.SLDDRW", "--export", "--formats=pdf,step"])
assert _f286 == ("PDF", "STEP") and _r286 == ["p.SLDDRW"], (_f286, _r286)
_f286b, _r286b = dx._formats_export286(["p.SLDDRW", "--export"])
assert _f286b == ("PDF", "DXF", "STEP") and _r286b == ["p.SLDDRW"], (_f286b, _r286b)
_fmts286_cap = []


def _fake_exp286(sw, chemin, journal, formats=("PDF", "DXF", "STEP")):
    _fmts286_cap.append(formats)
    return True


_orig_exp286, _orig_conn286 = dx._exporte_plan277, dx._connecter_sw
dx._exporte_plan277 = _fake_exp286
dx._connecter_sw = lambda: object()
try:
    with _tf277.TemporaryDirectory() as _d286:
        _un286 = _Path277(_d286) / "p.SLDDRW"
        _un286.write_bytes(b"x")
        assert dx.export_main([str(_un286), "--export", "--formats=DXF"]) == 0
        assert _fmts286_cap == [("DXF",)], _fmts286_cap
finally:
    dx._exporte_plan277, dx._connecter_sw = _orig_exp286, _orig_conn286
_dests286 = []
_orig_tdoc286, _orig_sauve286 = dx._trouver_doc, dx._sauve_export277
dx._trouver_doc = lambda sw, p: object()
dx._sauve_export277 = lambda doc, dest, sw=None, pdf=False, retirer=True: (
    _dests286.append(str(dest)), (True, "test"))[1]
try:
    _j286 = _J277()
    _ok286 = dx._exporte_plan277(object(), "C:/plans/Piece1.SLDDRW", _j286, ("PDF",))
    assert _ok286 is True, (_ok286, _j286.lignes)
    assert [_Path277(_d).name for _d in _dests286] == ["Piece1.pdf"], _dests286
    assert any("PDF : OK" in _l for _l in _j286.lignes), _j286.lignes
    assert not any("DXF" in _l or "STEP" in _l for _l in _j286.lignes), _j286.lignes
    _j286b = _J277()
    assert dx._exporte_plan277(object(), "C:/plans/Piece1.SLDDRW", _j286b, ()) is False
    assert any("aucun format demandé" in _l for _l in _j286b.lignes), _j286b.lignes
finally:
    dx._trouver_doc, dx._sauve_export277 = _orig_tdoc286, _orig_sauve286
print("AR78 OK §286 : --formats parsé (défaut les 3) + export limité aux formats demandés")

# §288 (demande utilisateur, terrain §286 « les exports c'est
# nickel ») : la pièce 3D est refermée après l'export STEP même
# si elle était déjà ouverte dans la session (ref_doc) — avant,
# seul un modèle ouvert par l'export était refermé. Un échec de
# fermeture ne doit pas invalider le STEP produit.
class _DocMod288:
    def GetTitle(self):
        return "modele.SLDPRT"

    def GetPathName(self):
        return "C:/modeles/modele.sldprt"


class _Sw288:
    def __init__(self):
        self.fermes288 = []

    def CloseDoc(self, titre):
        self.fermes288.append(titre)

    def ActivateDoc3(self, *a):
        return (0, 0)


class _Sw288b(_Sw288):
    def CloseDoc(self, titre):
        raise RuntimeError("fermeture refusée (jeu de test §288)")


_dests288 = []
_orig_tdoc288 = dx._trouver_doc
_orig_vues288 = dx._vues_du_plan
_orig_mod288 = dx._modele_depuis_vues
_orig_sauve288 = dx._sauve_export277
_doc288 = _DocMod288()
dx._trouver_doc = lambda sw, p: object()
dx._vues_du_plan = lambda doc, journal: []
dx._modele_depuis_vues = lambda vues: ("C:/modeles/modele.sldprt", _doc288)
dx._sauve_export277 = lambda doc, dest, sw=None, pdf=False, retirer=True: (
    _dests288.append(str(dest)), (True, "test"))[1]
try:
    _sw288 = _Sw288()
    _j288 = _J277()
    _ok288 = dx._exporte_plan277(_sw288, "C:/plans/Piece1.SLDDRW", _j288, ("STEP",))
    assert _ok288 is True, (_ok288, _j288.lignes)
    assert [_Path277(_d).name for _d in _dests288] == ["modele.step"], _dests288
    assert _sw288.fermes288 == ["modele.SLDPRT"], _sw288.fermes288
    assert any("refermé après l'export (§288)" in _l for _l in _j288.lignes), _j288.lignes
    _j288b = _J277()
    _ok288b = dx._exporte_plan277(_Sw288b(), "C:/plans/Piece1.SLDDRW", _j288b, ("STEP",))
    assert _ok288b is True, (_ok288b, _j288b.lignes)  # STEP valide malgré la fermeture refusée
finally:
    dx._trouver_doc = _orig_tdoc288
    dx._vues_du_plan = _orig_vues288
    dx._modele_depuis_vues = _orig_mod288
    dx._sauve_export277 = _orig_sauve288
print("AR80 OK §288 : pièce 3D refermée après le STEP (déjà ouverte ou non)")

# §278 (terrain export §277 : typé+VARIANT refusé, ExportData=""
# en type mismatch) : la boucle de voies essaie les enveloppes
# dans l'ordre et ne déclare le succès que sur fichier produit.
class _Ext277:  # signatures officielles §279 : SaveAs 6p, SaveAs2 8p
    def SaveAs(self, dest, v, o, data, e1, e2):
        _Path277(dest).write_bytes(b"export-test")
        return True

    def SaveAs2(self, dest, v, o, data, txt, pref, e1, e2):
        raise TypeError("type mismatch (jeu de test §278)")


class _Doc277:
    Extension = _Ext277()


class _Ext277b:
    def SaveAs(self, *a):
        raise TypeError("non (jeu de test §278)")

    def SaveAs2(self, *a):
        raise TypeError("non (jeu de test §278)")


class _Doc277b:
    Extension = _Ext277b()


with _tf277.TemporaryDirectory() as _d277b:
    _dest277 = _Path277(_d277b) / "x.pdf"
    _ok277, _det277 = dx._sauve_export277(_Doc277(), _dest277)
    assert _ok277 is True and _dest277.is_file(), (_ok277, _det277)
    _ok277b, _det277b = dx._sauve_export277(_Doc277b(), _dest277)
    assert _ok277b is False and _det277b, (_ok277b, _det277b)
print("AR70 OK §278 : voies d'export (succès sur fichier produit, échec détaillé)")

# §279 : cotes d'une vue sur la meilleure enveloppe (purge §277 :
# un scan vide sur une enveloppe ne doit pas conclure « 0 ») et
# détail par vue au journal de la purge.
class _VueVide279:
    def GetDisplayDimensions(self):
        return []


_vrai279 = _Vue277("V", ["D1", "D2"])
_orig_dyn279 = dx._dynamique
dx._dynamique = lambda o: _vrai279
try:
    _dims279 = dx._dims_vue277({"obj": _VueVide279(), "nom": "V"})
finally:
    dx._dynamique = _orig_dyn279
assert len(_dims279) == 2, _dims279
_j279 = _J277()
_vues279 = [{"obj": _Vue277("V1", ["D1", "D2"]), "nom": "V1"}]
_s279, _r279 = dx._purge_cotes_existantes(None, _vues279, _j279, supprimeur=_sup277)
assert (_s279, _r279) == (2, 0), (_s279, _r279)
assert any("V1=2" in _l for _l in _j279.lignes), _j279.lignes
print("AR71 OK §279 : cotes par meilleure enveloppe + détail par vue à la purge")

# §280 : activation du modèle avant STEP — ActivateDoc3 à 4
# paramètres (terrain §279 : 3 arguments -> « Paramètre non
# facultatif », STEP OK quand même sur documents frais).
class _Sw280:
    def __init__(self):
        self.appels = []

    def ActivateDoc3(self, *a):
        self.appels.append(a)
        return "DOC-ACTIF"


_sw280 = _Sw280()
_ok280, _det280 = dx._active_doc277(_sw280, "Modele")
assert _ok280 is True, (_ok280, _det280)
assert _sw280.appels and len(_sw280.appels[0]) == 4, _sw280.appels
print("AR72 OK §280 : ActivateDoc3 4 paramètres avant STEP")

# §281 (recherche doc IBreakCornerFeatureData) : jambe coin-brisé
# lue en dirigé via GetDefinition (Distance + BreakType) :
# BreakType=2 chanfrein -> spec 5 × 45° (params prioritaire sur
# les cotes affichées), BreakType=1 arrondi -> fillets, jamais
# de spec chanfrein (la cote R importée reste gérée §§248/251).
assert dx._DEFS_PAR_INTERFACE["IBreakCornerFeatureData"] == ("Distance", "BreakType")
assert dx._TYPE_VERS_INTERFACE["BreakCorner"] == ("IBreakCornerFeatureData",)
assert dx._TYPE_VERS_INTERFACE["CornerTrim"] == ("IBreakCornerFeatureData",)
assert "Distance" in dx._CLES_MM
_f281 = dx.faits_arbre([
    {"type": "BreakCorner", "name": "Coin-brisé3",
     "params": {"Distance_mm": 5.0, "BreakType": 2},
     "display_dimensions": [{"type2": 2, "system_value": 0.003}]},
    {"type": "BreakCorner", "name": "Coin-brisé1",
     "params": {"Distance_mm": 3.0, "BreakType": 0},  # §283 : valeur terrain arrondi
     "display_dimensions": []},
])
assert _f281["break_corners"] == [
    {"distance_mm": 5.0, "angle_deg": 45.0,
     "source_feature": "Coin-brisé3", "break_type": 2}], _f281["break_corners"]
assert _f281["fillets"] == [
    {"radius_mm": 3.0, "source_feature": "Coin-brisé1"}], _f281["fillets"]
_s281, _n281 = dx._specs_chanfrein_plan(_f281, set())
assert len(_s281) == 1 and _s281[0]["leg_mm"] == 5.0 \
    and _s281[0]["label"] == "5 × 45°", _s281


# §281 recours silhouettes muettes (terrain §274 plan4 : arête
# diagonale absente des lignes récoltées, 1 silhouette sans
# courbe) : la muette sélectionnée donne 5 × 45° système ->
# posée ; 3 mm -> refusée et supprimée (re-scan du double).
class _DimSysAR281:
    def __init__(self, jambe_m):
        self._j = jambe_m

    def GetSystemChamferValues(self, lv, av):
        import ctypes as _ct281

        _ct281.cast(lv, _ct281.POINTER(_ct281.c_double)).contents.value = self._j
        _ct281.cast(av, _ct281.POINTER(_ct281.c_double)).contents.value = math.pi / 4
        return True


class _DimNatAR281(FakeDim):
    def __init__(self, jambe_m, nom):
        super().__init__(jambe_m, textes={0: f"{jambe_m * 1000:g} × 45°"}, name=nom)
        self._j281 = jambe_m

    def GetDimension2(self, i):
        return _DimSysAR281(self._j281)


def _geoms_muettes281(vue):
    return {id(vue): {
        "cercles": [], "_brut": {}, "_silh_sans": 1,
        "sommets": [{"ent": object(), "point": (0.0, 0.0, 0.0)}],
        "lignes": [_ligne(object(), (0.0, 0.0, 0.0), (1.0, 0.0, 0.0),
                          ends=((0.0, 0.0, 0.0), (42.91, 0.0, 0.0)),
                          silh=False)],
        "_silh_muets": [object()]}}


_spec281 = {"kind": "chamfer", "planar": True, "leg_mm": 5.0,
            "angle_deg": 45.0, "label": "5 × 45°"}
_m281 = FakeModel()
_vue281 = _mkvue(_m281, "Vue de mise en plan4")
_m281.specific_dim = _DimNatAR281(0.005, "D281")
_m281.specific_dim.model = _m281
_j281 = JournalCap()
_ok281, _vo281, _ref281 = dx.try_planar_chamfer(
    _m281, _spec281, [_vue281], _geoms_muettes281(_vue281), _j281, "5 × 45°")
assert _ok281 is True and _vo281 is _vue281, (_ok281, _ref281, _j281.lignes)
assert any("silhouette muette §281" in l and "natif posé" in l
           for l in _j281.lignes), _j281.lignes
_m281n = FakeModel()
_vue281n = _mkvue(_m281n, "Vue de mise en plan4")
_m281n.specific_dim = _DimNatAR281(0.003, "D281N")
_m281n.specific_dim.model = _m281n
_j281n = JournalCap()
_ok281n, _vo281n, _ref281n = dx.try_planar_chamfer(
    _m281n, _spec281, [_vue281n], _geoms_muettes281(_vue281n), _j281n, "5 × 45°")
assert _ok281n is False and _vo281n is None, (_ok281n, _ref281n, _j281n.lignes)
assert _m281n.current is _vue281n["obj"] and _m281n.current.dims == [], \
    _m281n.current.dims
assert any("[muette §281]" in r and "supprimée=True" in r
           for r in _ref281n), _ref281n
print("AR73 OK §281 : jambe dirigée IBreakCornerFeatureData (arrondi écarté) "
      "+ recours silhouette muette vérifié système")

# §282 (terrain §281 test 5) : décision coin-brisé RECOUPÉE par
# les cotes propres — BreakType=1 lu mais cote type2 présente
# -> chanfrein (spec émis) ; type5 seul -> arrondi fillets.
_f282 = dx.faits_arbre([
    {"type": "BreakCorner", "name": "Coin-brisé3",
     "params": {"BreakType": 1},
     "display_dimensions": [{"type2": 2, "system_value": 0.005}]},
    {"type": "BreakCorner", "name": "Coin-brisé1",
     "params": {"BreakType": 0},  # §283 : valeur terrain arrondi
     "display_dimensions": [{"type2": 5, "system_value": 0.003}]},
])
assert _f282["break_corners"] == [
    {"distance_mm": 5.0, "angle_deg": 45.0,
     "source_feature": "Coin-brisé3", "break_type": 1}], _f282["break_corners"]
assert _f282["fillets"] == [
    {"radius_mm": 3.0, "source_feature": "Coin-brisé1"}], _f282["fillets"]
assert any("Coin-brisé3" in _n and "-> chanfrein jambe=5.0" in _n
           for _n in _f282["break_corner_notes"]), _f282["break_corner_notes"]
assert any("Coin-brisé1" in _n and "-> arrondi R=3.0" in _n
           for _n in _f282["break_corner_notes"]), _f282["break_corner_notes"]
_s282, _ = dx._specs_chanfrein_plan(_f282, set())
assert len(_s282) == 1 and _s282[0]["leg_mm"] == 5.0, _s282


# §282 voie lignes sans extrémités : entité d'arête réelle sans
# ends ni reconstruction possible (aucun sommet sur la droite) —
# sélectionnée, type10 vérifié système 5 × 45° -> posée ; 3 mm
# -> refusée et supprimée. Diag §282 journalisé dans les 2 cas.
def _geoms_sans_ends282(vue):
    return {id(vue): {
        "cercles": [], "_brut": {}, "_silh_sans": 0,
        "sommets": [{"ent": object(), "point": (0.5, 0.5, 0.5)}],
        "lignes": [_ligne(object(), (0.0, 0.0, 0.0), (0.7071, 0.7071, 0.0),
                          ends=None, silh=False)],
        "_silh_muets": []}}


_m282 = FakeModel()
_vue282 = _mkvue(_m282, "Vue de mise en plan4")
_m282.specific_dim = _DimNatAR281(0.005, "D282")
_m282.specific_dim.model = _m282
_j282 = JournalCap()
_ok282, _vo282, _ref282 = dx.try_planar_chamfer(
    _m282, _spec281, [_vue282], _geoms_sans_ends282(_vue282), _j282, "5 × 45°")
assert _ok282 is True and _vo282 is _vue282, (_ok282, _ref282, _j282.lignes)
assert any("§282 lignes sans extrémités" in l for l in _j282.lignes), _j282.lignes
assert any("ligne sans extrémités §282" in l and "natif posé" in l
           for l in _j282.lignes), _j282.lignes
_m282n = FakeModel()
_vue282n = _mkvue(_m282n, "Vue de mise en plan4")
_m282n.specific_dim = _DimNatAR281(0.003, "D282N")
_m282n.specific_dim.model = _m282n
_j282n = JournalCap()
_ok282n, _vo282n, _ref282n = dx.try_planar_chamfer(
    _m282n, _spec281, [_vue282n], _geoms_sans_ends282(_vue282n), _j282n, "5 × 45°")
assert _ok282n is False and _vo282n is None, (_ok282n, _ref282n, _j282n.lignes)
assert _m282n.current is _vue282n["obj"] and _m282n.current.dims == [], \
    _m282n.current.dims
assert any("[ligne sans extrémités §282]" in r and "supprimée=True" in r
           for r in _ref282n), _ref282n
print("AR74 OK §282 : décision coin-brisé recoupée par cotes propres "
      "+ voie ligne sans extrémités vérifiée système")

# §283 (terrain §282 test 5) : valeurs RÉELLES BreakType lues —
# arrondi R3 = 0.0, chanfrein 3 mm = 1.0, cotes propres vides
# (« cotes=[] ») ; règle : 0 -> arrondi, 1/2 -> chanfrein.
_f283 = dx.faits_arbre([
    {"type": "BreakCorner", "name": "Coin-brisé1",
     "params": {"BreakType": 0.0, "Distance_mm": 3.0},
     "display_dimensions": []},
    {"type": "BreakCorner", "name": "Coin-brisé2",
     "params": {"BreakType": 1.0, "Distance_mm": 3.0},
     "display_dimensions": []},
])
assert _f283["break_corners"] == [
    {"distance_mm": 3.0, "angle_deg": 45.0,
     "source_feature": "Coin-brisé2", "break_type": 1.0}], _f283["break_corners"]
assert _f283["fillets"] == [
    {"radius_mm": 3.0, "source_feature": "Coin-brisé1"}], _f283["fillets"]
assert any("Coin-brisé2" in _n and "-> chanfrein jambe=3.0" in _n
           for _n in _f283["break_corner_notes"]), _f283["break_corner_notes"]
assert any("Coin-brisé1" in _n and "-> arrondi R=3.0" in _n
           for _n in _f283["break_corner_notes"]), _f283["break_corner_notes"]


# §283 voie étendue : ligne DÉGRADÉE sans ends ni dir ni point
# (catégorie « aucun » du terrain §282 plan4) — entité réelle
# sélectionnable, point de pose = 1er sommet projeté ; vérifié
# système 5 × 45° -> posée, catégories journalisées.
def _geoms_degradee283(vue):
    return {id(vue): {
        "cercles": [], "_brut": {}, "_silh_sans": 0,
        "sommets": [{"ent": object(), "point": (0.5, 0.5, 0.5)}],
        "lignes": [{"ent": object(), "point": None, "dir": None,
                    "ends": None, "silh": False}],
        "_silh_muets": []}}


_m283 = FakeModel()
_vue283 = _mkvue(_m283, "Vue de mise en plan4")
_m283.specific_dim = _DimNatAR281(0.005, "D283")
_m283.specific_dim.model = _m283
_j283 = JournalCap()
_ok283, _vo283, _ref283 = dx.try_planar_chamfer(
    _m283, _spec281, [_vue283], _geoms_degradee283(_vue283), _j283, "5 × 45°")
assert _ok283 is True and _vo283 is _vue283, (_ok283, _ref283, _j283.lignes)
assert any("catégories={'aucun': 1}" in l for l in _j283.lignes), _j283.lignes
assert any("ligne sans extrémités §282" in l and "natif posé" in l
           for l in _j283.lignes), _j283.lignes
print("AR75 OK §283 : BreakType terrain (0 arrondi / 1 chanfrein) "
      "+ voie ligne dégradée sans extrémités")

# §284 (terrain §283 test 5 plan4/plan6) : ligne AVEC extrémités
# (longueur modèle 7,07 = 5√2) mais SANS direction (LineParams
# muet) — le prédicat §275 ne compare que la longueur 3D :
# candidate retenue (marqueur 'sdir' au journal), posée arête
# seule par le patron §271 inchangé.
def _geoms_sans_dir284(vue):
    return {id(vue): {
        "cercles": [], "_brut": {}, "_silh_sans": 0, "sommets": [],
        "lignes": [{"ent": object(), "point": (0.0, 0.0, 0.0),
                    "dir": None,
                    "ends": ((0.0, 0.0, 0.0), (5.0, 5.0, 0.0)),
                    "silh": False}],
        "_silh_muets": []}}


_m284 = FakeModel()
_vue284 = _mkvue(_m284, "Vue de mise en plan4")
_m284.specific_dim = _DimNatAR281(0.005, "D284")
_m284.specific_dim.model = _m284
_j284 = JournalCap()
_ok284, _vo284, _ref284 = dx.try_planar_chamfer(
    _m284, _spec281, [_vue284], _geoms_sans_dir284(_vue284), _j284, "5 × 45°")
assert _ok284 is True and _vo284 is _vue284, (_ok284, _ref284, _j284.lignes)
assert any("'sdir'" in l and "candidats" in l for l in _j284.lignes), _j284.lignes
assert any("natif posé" in l and "arête seule" in l for l in _j284.lignes), \
    _j284.lignes
print("AR76 OK §284 : candidate sans direction retenue (longueur 3D seule), "
      "posée arête seule")

# §285/§287 (terrain §284/§285 test 5) : ligne à extrémités
# COÏNCIDENTES mais dir+point valides — §287 la reconstruit
# depuis les sommets sur sa droite (patron §281) : candidate
# normale du patron §271, posée (arête seule ici, aucune
# adjacente dans la fixture), vérification système.
def _geoms_coinc285(vue):
    return {id(vue): {
        "cercles": [], "_brut": {}, "_silh_sans": 0,
        "sommets": [{"point": (0.0, 0.0, 0.0)}, {"point": (5.0, 5.0, 0.0)}],
        "lignes": [{"ent": object(), "point": (0.0, 0.0, 0.0),
                    "dir": (0.7071067811865476, 0.7071067811865476, 0.0),
                    "ends": ((0.0, 0.0, 0.0), (0.0, 0.0, 0.0)),
                    "silh": False}],
        "_silh_muets": []}}


_m285 = FakeModel()
_vue285 = _mkvue(_m285, "Vue de mise en plan4")
_m285.specific_dim = _DimNatAR281(0.005, "D285")
_m285.specific_dim.model = _m285
_j285 = JournalCap()
_ok285, _vo285, _ref285 = dx.try_planar_chamfer(
    _m285, _spec281, [_vue285], _geoms_coinc285(_vue285), _j285, "5 × 45°")
assert _ok285 is True and _vo285 is _vue285, (_ok285, _ref285, _j285.lignes)
assert any("reconstruite(s) depuis les sommets (§281/§287)" in l for l in _j285.lignes), _j285.lignes
assert any("candidats" in l and "7.07" in l for l in _j285.lignes), _j285.lignes
print("AR77 OK §287 : « ends coïncidentes » reconstruites depuis les sommets, "
      "candidate du patron §271 posée")

# §290 (terrain §289 : les créations plan2/3 venaient de supports
# ne touchant qu'UN sommet de la paire) : support bi-sommets
# exigé — ici le support ne touche que le 1er sommet (ends
# coïncidentes) → refus explicite, aucune pose tentée.
def _geoms_paires287(vue):
    return {id(vue): {
        "cercles": [], "_brut": {}, "_silh_sans": 0,
        "sommets": [{"point": (0.0, 0.0, 0.0)}, {"point": (5.0, 5.0, 0.0)}],
        "lignes": [
            {"ent": object(), "point": None, "dir": None,
             "ends": ((0.0, 0.0, 0.0), (0.0, 0.0, 0.0)), "silh": False},
            {"ent": object(), "point": (5.0, 5.0, 0.0), "dir": (0.0, 0.0, 1.0),
             "ends": ((5.0, 5.0, 0.0), (5.0, 5.0, 9.0)), "silh": False}],
        "_silh_muets": []}}


_m287 = FakeModel()
_vue287 = _mkvue(_m287, "Vue de mise en plan1")
_m287.specific_dim = _DimNatAR281(0.005, "D287")
_m287.specific_dim.model = _m287
_j287 = JournalCap()
_ok287, _vo287, _ref287 = dx.try_planar_chamfer(
    _m287, _spec281, [_vue287], _geoms_paires287(_vue287), _j287, "5 × 45°")
assert _ok287 is False and _vo287 is None, (_ok287, _ref287, _j287.lignes)
assert any("paires de sommets" in l and "7.07" in l for l in _j287.lignes), _j287.lignes
assert any("aucun support joignant les deux sommets" in _r for _r in _ref287), _ref287
print("AR79 OK §290 : support mono-sommet refusé (plus de création fausse)")

# §290 (terrain §289 plan4 : aucune paire malgré 18 sommets) :
# signature « points sommets restés en feuille brute » à 1:2 —
# paire à 3,54 mm (= 7,07/2) rejetée par le prédicat modèle mais
# consignée au diag « paires écartées ». (La pose sur support
# bi-sommets propre passe déjà par les candidates §271 : AR76.)
def _geoms_echelle290(vue):
    return {id(vue): {
        "cercles": [], "_brut": {}, "_silh_sans": 0,
        "sommets": [{"point": (0.0, 0.0, 0.0)}, {"point": (2.5, 2.5, 0.0)}],
        "lignes": [{"ent": object(), "point": (0.0, 0.0, 0.0),
                    "dir": (0.0, 1.0, 0.0),
                    "ends": ((0.0, 0.0, 0.0), (0.0, 8.0, 0.0)),
                    "silh": False}],
        "_silh_muets": []}}


_m290 = FakeModel()
_vue290 = _mkvue(_m290, "Vue de mise en plan4")
_m290.specific_dim = _DimNatAR281(0.005, "D290")
_m290.specific_dim.model = _m290
_j290 = JournalCap()
_ok290, _vo290, _ref290 = dx.try_planar_chamfer(
    _m290, _spec281, [_vue290], _geoms_echelle290(_vue290), _j290, "5 × 45°")
assert _ok290 is False and _vo290 is None, (_ok290, _ref290, _j290.lignes)
assert any("paires écartées" in l and "3.54" in l for l in _j290.lignes), _j290.lignes
print("AR81 OK §290 : paire ≈ cible×0,5 consignée au diag « paires écartées »")

# §291 (terrain §290 : en plan4, aucun sommet type-2 aux
# extrémités de la diagonale alors que ses sommets sont aussi
# les ends des arêtes d'entrée adjacentes, bien décodées — même
# chaîne de conversion §238) : la reconstruction des coïncidentes
# utilise les points géométriques enrichis (sommets ∪ ends) —
# ici AUCUN sommet type-2 sur la diagonale, seuls les ends des
# deux entrées la portent ; la ligne reconstruite devient
# candidate normale du patron §271 et se pose.
def _geoms_enrichis291(vue):
    return {id(vue): {
        "cercles": [], "_brut": {}, "_silh_sans": 0,
        "sommets": [{"point": (10.0, 0.0, 0.0)}],
        "lignes": [
            {"ent": object(), "point": (0.0, 0.0, 0.0),
             "dir": (0.7071067811865476, 0.7071067811865476, 0.0),
             "ends": ((0.0, 0.0, 0.0), (0.0, 0.0, 0.0)),
             "silh": False},
            {"ent": object(), "point": (0.0, 0.0, 0.0),
             "dir": (0.0, 0.0, 1.0),
             "ends": ((0.0, 0.0, 0.0), (0.0, 0.0, 10.0)),
             "silh": False},
            {"ent": object(), "point": (5.0, 5.0, 0.0),
             "dir": (0.0, 0.0, 1.0),
             "ends": ((5.0, 5.0, 0.0), (5.0, 5.0, 10.0)),
             "silh": False}],
        "_silh_muets": []}}


_m291 = FakeModel()
_vue291 = _mkvue(_m291, "Vue de mise en plan4")
_m291.specific_dim = _DimNatAR281(0.005, "D291")
_m291.specific_dim.model = _m291
_j291 = JournalCap()
_ok291, _vo291, _ref291 = dx.try_planar_chamfer(
    _m291, _spec281, [_vue291], _geoms_enrichis291(_vue291), _j291, "5 × 45°")
assert _ok291 is True and _vo291 is _vue291, (_ok291, _ref291, _j291.lignes)
assert any("reconstruite(s) depuis les sommets (§281/§287)" in l for l in _j291.lignes), _j291.lignes
assert any("natif posé" in l for l in _j291.lignes), _j291.lignes
print("AR82 OK §291 : diagonale reconstruite depuis les ends des entrées "
      "(aucun sommet type-2), candidate §271 posée")

# §292 (terrain §291 : ni support ends, ni droite de ligne sur la
# diagonale — les points enrichis n'ont rien ajouté) : sélection
# de l'arête AU POINT MILIEU feuille de la paire (SelectByID2
# exact kind EDGE), adjacente en append, patron §271, vérif
# système — ici AUCUNE ligne ne joint les deux sommets et
# aucune droite récoltée ne les contient tous les deux.
def _geoms_pick292(vue):
    return {id(vue): {
        "cercles": [], "_brut": {}, "_silh_sans": 0,
        "sommets": [{"point": (0.0, 0.0, 0.0)}, {"point": (5.0, 5.0, 0.0)}],
        "lignes": [
            {"ent": object(), "point": (0.0, 0.0, 0.0),
             "dir": (0.0, 0.0, 1.0),
             "ends": ((0.0, 0.0, 0.0), (0.0, 0.0, -8.0)),
             "silh": False},
            {"ent": object(), "point": (5.0, 5.0, 0.0),
             "dir": (0.0, 0.0, 1.0),
             "ends": ((5.0, 5.0, 0.0), (5.0, 5.0, -8.0)),
             "silh": False}],
        "_silh_muets": []}}


_m292 = FakeModel()
_vue292 = _mkvue(_m292, "Vue de mise en plan1")
_m292.specific_dim = _DimNatAR281(0.005, "D292")
_m292.specific_dim.model = _m292
_m292.Extension.SelectByID2 = lambda *a: len(a) > 1 and a[1] == "EDGE"
_j292 = JournalCap()
_ok292, _vo292, _ref292 = dx.try_planar_chamfer(
    _m292, _spec281, [_vue292], _geoms_pick292(_vue292), _j292, "5 × 45°")
assert _ok292 is True and _vo292 is _vue292, (_ok292, _ref292, _j292.lignes)
assert any("paires picking §292" in l and "natif posé" in l for l in _j292.lignes), _j292.lignes
print("AR83 OK §292 : arête diagonale sélectionnée au point milieu de la paire "
      "(picking EDGE), adjacente append, candidate posée")

# §295 (terrain §294 pièce test 1 mécano-soudée : 5 cotes @IPE 1201
# gardées à tort — esquisse de profil de bibliothèque ; décision
# utilisateur §294 : aucune cote d'esquisse du profilé) : feature
# parente absente de faits["feature_names"] (arbre du modèle) ->
# écartée partout au §248 ; sans feature_names (arbre non lu),
# règle inactive -> comportement historique inchangé.
dx.delete_dim = _delete48  # espion réinstallé (restauré ligne 4291)
_sup48.clear()
_s295_a = [_c48("D1@IPE 1201", "pr", 140.0, 2),
           _c48("D1@Esquisse1", "pr", 210.0, 2),
           _c48("D1@Esquisse13", "pr", 30.0, 6),
           _c48("D4@IPE 1201", "pr", 9.0, 2)]
_v295 = {"nom": "pr", "obj": _Vue48bis([], [], _s295_a), "coupe": False}
_j295 = []
dx._import_modele_247(_Doc48(), [_v295], _j295,
    {"threads": [], "chamfers": [], "removals": [],
     "sketches": ["Esquisse1", "Esquisse13"],
     "feature_names": {"Esquisse1", "Esquisse13", "Esquisse14",
                       "Enlèv. mat.-Extru.1", "Poutrelle upe 140(1)"},
     "weld_members": ["Poutrelle upe 140(1)"],  # §299 : contexte weldment requis
     "holes": []},
    {id(_v295): {}}, {})
_gardees295 = [_c.GetNameForSelection() for _c in _s295_a if _c not in _sup48]
assert _gardees295 == ["D1@Esquisse1@modele@pr",
                       "D1@Esquisse13@modele@pr"], _gardees295
assert any("profil externe" in _l for _l in _j295), _j295
_sup48.clear()
_s295_b = [_c48("D1@IPE 1201", "pr", 140.0, 2)]
_v295b = {"nom": "pr", "obj": _Vue48bis([], [], _s295_b), "coupe": False}
dx._import_modele_247(_Doc48(), [_v295b], [],
    {"threads": [], "chamfers": [], "removals": [],
     "sketches": ["Esquisse1"], "holes": []},
    {id(_v295b): {}}, {})
assert _s295_b[0] not in _sup48, _sup48  # sans noms d'arbre : gardée (garde)
print("AR84 OK §295 : cotes d'esquisse de profil externe écartées au §248 "
      "(feature absente de l'arbre), garde arbre non lu")

# §296 (demande utilisateur terrain §295 : bulle du profilé sur
# pièce soudée — capture « UPE 140 » sans forme, leader sur le
# membre) : désignation = nom du CutListFolder sans compteur ;
# bulle créée par InsertBOMBalloon2 (Style None, texte Custom),
# texte posé après création (SetBomBalloonText), accrochage au
# centre projeté. Sans membre weldment : aucune bulle.
assert dx._designation_cutlist296("UPE 140<1>") == "UPE 140"
assert dx._designation_cutlist296("HEA 200<12>") == "HEA 200"
assert dx._designation_cutlist296("Plat 100x10") == "Plat 100x10"


class _Opts296:
    pass


class _Ann296:
    def __init__(self):
        self.positions = []
    def GetPosition(self):
        return (0.1, 0.2, 0.0)
    def SetPosition(self, x, y, z):
        self.positions.append((x, y, z))
        return True


class _Note296:
    def __init__(self):
        self.textes = []
        self._ann = _Ann296()
    def SetBomBalloonText(self, *a):
        self.textes.append(a)
        return True
    def GetBomBalloonText(self, upper=True):  # §306 : arg booléen requis (doc/VBA)
        return (self.textes[-1][1] if self.textes else "", "")
    def GetAnnotation(self):
        return self._ann


class _Ext296:
    def __init__(self):
        self.notes = []
        self.opts = []
    def SelectByID2(self, *a):
        return len(a) > 1 and a[1] == "FACE"
    def CreateBalloonOptions(self):
        o = _Opts296()
        self.opts.append(o)
        return o
    def InsertBOMBalloon2(self, opts):
        n = _Note296()
        self.notes.append(n)
        return n


_vue296 = {"nom": "Vue de mise en plan1", "coupe": False,
           "proj": lambda p: (p[0] / 1000.0, p[1] / 1000.0)}
_doc296 = types.SimpleNamespace(Extension=_Ext296(),
                                ClearSelection2=lambda *a: None)
_data296 = {"bbox_min_mm": [0.0, 0.0, 0.0], "bbox_max_mm": [210.0, 140.0, 70.0]}
_j296 = []
_nb296 = dx._pose_bulles_profiles296(
    _doc296, [_vue296], _j296,
    {"cutlists": ["UPE 140<1>", "UPE 140<1>"],
     "weld_members": ["Poutrelle upe 140(1)"]}, _data296)
assert _nb296 == 1, (_nb296, _j296)
assert len(_doc296.Extension.notes) == 1, _doc296.Extension.notes
_note296 = _doc296.Extension.notes[0]
assert _note296.textes and _note296.textes[0][1] == "UPE 140", _note296.textes
_opts296 = _doc296.Extension.opts[0]
assert _opts296.Style == 0 and _opts296.UpperTextContent == 0, vars(_opts296)
assert _note296._ann.positions, _note296._ann.positions
assert any("bulle profilé posée" in _l and "UPE 140" in _l for _l in _j296), _j296
_j296b = []
_nb296b = dx._pose_bulles_profiles296(
    _doc296, [_vue296], _j296b,
    {"cutlists": ["UPE 140<1>"], "weld_members": []}, _data296)
assert _nb296b == 0 and len(_doc296.Extension.notes) == 1, (_nb296b, _j296b)
print("AR85 OK §296 : bulle profilé (désignation CutListFolder décomptée, "
      "texte Custom après création), aucune sans membre weldment")

# §299 (campagne §298 : la règle §295 écartait à tort les callouts
# RD — test 3 18->17, test 4 27->23 — et les features absentes de
# l'arbre hors weldment — test 5 Epaisseur@Tôlerie perdue) :
# (a) un callout RD suit §257, jamais le motif profil ;
# (b) sans weld_members, la règle profil est inactive même avec
# feature_names présent.
dx.delete_dim = _delete48
_sup48.clear()
_s299a = [_c48("RD1", "pr", 10.0, 6, "", True)]
_v299a = {"nom": "pr", "obj": _Vue48bis([], [], _s299a), "coupe": False}
_j299a = []
dx._import_modele_247(_Doc48(), [_v299a], _j299a,
    {"threads": [], "chamfers": [], "removals": [],
     "sketches": ["Esquisse1"],
     "feature_names": {"Esquisse1"},
     "weld_members": ["Poutrelle upe 140(1)"],
     "holes": []},
    {id(_v299a): {}}, {})
assert _s299a[0] in _sup48, _sup48  # supprimée par §257 (hors signatures)
assert not any("profil externe" in _l for _l in _j299a), _j299a
_sup48.clear()
_s299b = [_c48("D1@IPE 1201", "pr", 140.0, 2),
          _c48("Epaisseur@Tôlerie", "pr", 3.0, 2)]
_v299b = {"nom": "pr", "obj": _Vue48bis([], [], _s299b), "coupe": False}
dx._import_modele_247(_Doc48(), [_v299b], [],
    {"threads": [], "chamfers": [], "removals": [],
     "sketches": ["Esquisse1"],
     "feature_names": {"Esquisse1"},
     "holes": []},
    {id(_v299b): {}}, {})
assert all(_c not in _sup48 for _c in _s299b), _sup48  # hors weldment : gardées
print("AR86 OK §299 : callouts RD hors règle profil (§257), "
      "règle inactive hors weldment")

# §299 : anti-doublon bulle (la purge §277 ne supprime que les
# cotes : au 2e run test 6, la bulle §296 s'empilait).
class _Ann299:
    def __init__(self, texte):
        self._texte = texte
    def IsBomBalloon(self):
        return True
    def GetCompoundTextAtIndex(self, i):
        return self._texte if i == 0 else ""
    def GetNext3(self):
        return None


class _Vue299:
    def __init__(self, ann):
        self._ann = ann
    def GetFirstAnnotation3(self):
        return self._ann


assert dx._bulle_deja296({"obj": _Vue299(_Ann299("UPE 140"))}, "UPE 140") is True
assert dx._bulle_deja296({"obj": _Vue299(_Ann299("UPE 140"))}, "HEA 200") is False
assert dx._bulle_deja296({"obj": _Vue299(None)}, "UPE 140") is False
print("AR87 OK §299 : bulle existante détectée (pas de doublon entre runs)")

# §300 (directive utilisateur) : en mode purge « supprime les
# cotes », supprimer également les bulles BOM — revérifié par
# re-listage, et la purge déroule même sans aucune cote.
class _Ann300:
    def __init__(self, texte):
        self._texte = texte
        self.suiv = None

    def IsBomBalloon(self):
        return True

    def GetCompoundTextAtIndex(self, i):
        return self._texte if i == 0 else ""

    def GetNext3(self):
        return self.suiv


class _Vue300(_Vue277):
    def __init__(self, nom, noms, textes):
        super().__init__(nom, noms)
        self._bulles = [_Ann300(t) for t in textes]
        self._relie300()

    def _relie300(self):
        for _a, _b in zip(self._bulles, self._bulles[1:]):
            _a.suiv = _b
        if self._bulles:
            self._bulles[-1].suiv = None

    def GetFirstAnnotation3(self):
        return self._bulles[0] if self._bulles else None

    def enleve_bulle(self, ann):
        self._bulles.remove(ann)
        self._relie300()


def _sup_bulle300(doc, vue, ann, note=None):
    vue["obj"].enleve_bulle(ann)
    return True


_obj300a = _Vue300("V1", ["D1", "D2"], ["UPE 140", "UPE 140"])
_obj300b = _Vue300("V2", ["D3"], [])
_vues300 = [{"obj": _obj300a, "nom": "V1"}, {"obj": _obj300b, "nom": "V2"}]
_j300 = _J277()
_s300, _r300 = dx._purge_cotes_existantes(
    None, _vues300, _j300, supprimeur=_sup277,
    supprimeur_bulles=_sup_bulle300)
assert (_s300, _r300) == (3, 0), (_s300, _r300, _j300.lignes)
assert _obj300a._dims == [] and _obj300b._dims == [], (_obj300a._dims, _obj300b._dims)
assert _obj300a._bulles == [], _obj300a._bulles
assert any("2/2 bulle(s) supprimée(s), 0 restante(s)" in _l for _l in _j300.lignes), _j300.lignes
_obj300c = _Vue300("V1", [], ["UPE 140"])  # zéro cote : la purge déroule quand même
_j300c = _J277()
_s300c, _r300c = dx._purge_cotes_existantes(
    None, [{"obj": _obj300c, "nom": "V1"}], _j300c, supprimeur=_sup277,
    supprimeur_bulles=_sup_bulle300)
assert (_s300c, _r300c) == (0, 0) and _obj300c._bulles == [], (_s300c, _r300c, _j300c.lignes)
assert any("0 cote(s) et 1 bulle(s)" in _l for _l in _j300c.lignes), _j300c.lignes
_obj300d = _Vue300("V1", ["D1"], ["UPE 140"])  # échec bulle : visible, jamais masqué
_j300d = _J277()
_s300d, _r300d = dx._purge_cotes_existantes(
    None, [{"obj": _obj300d, "nom": "V1"}], _j300d, supprimeur=_sup277,
    supprimeur_bulles=lambda d, v, a, n=None: False)
assert (_s300d, _r300d) == (1, 0) and len(_obj300d._bulles) == 1, (_s300d, _r300d, _j300d.lignes)
assert any("bulles non supprimées" in _l for _l in _j300d.lignes), _j300d.lignes
assert any("0/1 bulle(s) supprimée(s), 1 restante(s)" in _l for _l in _j300d.lignes), _j300d.lignes
print("AR88 OK §300 : la purge supprime aussi les bulles (re-listage, "
      "zéro-cote déroulé, échecs visibles)")

# §301 (terrain §300 : purge « 0 bulle(s) » sur test 1/test 6 alors
# qu'une bulle §296 était enregistrée) : le listage passe par
# IView.GetAnnotations + GetSpecificAnnotation, et IsBomBalloon
# se lit en propriété OU méthode (_val) — fake ci-dessous en
# propriété booléenne, que l'ancien _call rendait None.
class _Note301:
    IsBomBalloon = True

    def GetCompoundTextAtIndex(self, i):
        return "UPE 140" if i == 0 else ""

    def GetText(self):
        return "UPE 140"

    def GetAnnotation(self):
        return _Ann301()


class _Ann301:
    def GetType(self):
        return 6

    def GetSpecificAnnotation(self):
        return _Note301()

    def GetNext3(self):
        return None


class _Vue301:
    def GetAnnotations(self):
        return [_Ann301()]


_b301 = dx._bulles_vue300({"obj": _Vue301()})
assert len(_b301) == 1 and _b301[0][2] == "UPE 140", _b301
assert dx._bulle_deja296({"obj": _Vue301()}, "UPE 140") is True
print("AR89 OK §301 : bulles lues via GetAnnotations/GetSpecificAnnotation, "
      "IsBomBalloon propriété ou méthode")

# §302 (reprise test 5, stand-by levé) : attaches des cotes
# chanfrein importées (GetAttachedEntities2 + leader) capturées
# au §248, puis voie §302 de try_planar_chamfer — sélection des
# entités attachées, vérification système stricte inchangée.
class _Ann302:
    def __init__(self, ents):
        self._ents = ents

    def GetAttachedEntities2(self):
        return list(self._ents)

    def GetLeaderCount(self):
        return 1

    def GetLeaderPointsAtIndex(self, i):
        return [0.1, 0.2, 0.0, 0.15, 0.25, 0.0]

    def GetPosition(self):
        return [0.3, 0.3, 0.0]


class _Ann302bis:  # repli GetAttachedEntities (obsolète)
    def GetAttachedEntities(self):
        return [_e302a]

    def GetLeaderCount(self):
        return 0

    def GetPosition(self):
        return [0.3, 0.3, 0.0]


class _Res302:
    def __init__(self, ann):
        self._ann = ann

    def GetAnnotation(self):
        return self._ann


_e302a, _e302b = object(), object()
_att302 = dx._attache_chamfrein302(_Res302(_Ann302([_e302a, _e302b])))
assert _att302 is not None and _att302[0] == [_e302a, _e302b] \
    and _att302[1] == (0.1, 0.2) and _att302[2] == (0.3, 0.3), _att302
_att302b = dx._attache_chamfrein302(_Res302(_Ann302bis()))
assert _att302b is not None and _att302b[0] == [_e302a] \
    and _att302b[1] is None and _att302b[2] == (0.3, 0.3), _att302b
assert dx._attache_chamfrein302(object()) is None
_m302 = FakeModel()
_vue302 = _mkvue(_m302, "Vue de mise en plan2")
_m302.specific_dim = _DimNatAR281(0.005, "D302")
_m302.specific_dim.model = _m302
_j302 = JournalCap()
_g302 = {id(_vue302): {"cercles": [], "_brut": {}, "_silh_sans": 0,
                       "sommets": [], "lignes": [], "_silh_muets": []},
         ("attaches302", id(_vue302)):
             [{"feature": "Coin-brisé2", "ents": [_e302a, _e302b],
               "pt": (0.1, 0.2), "pos": (0.3, 0.3)}]}
_ok302, _vo302, _ref302 = dx.try_planar_chamfer(
    _m302, _spec281, [_vue302], _g302, _j302, "3 × 45°")
assert _ok302 is True and _vo302 is _vue302, (_ok302, _ref302, _j302.lignes)
assert any("§302 attaches" in l for l in _j302.lignes), _j302.lignes
assert any("natif posé" in l and "§302" in l for l in _j302.lignes), _j302.lignes
print("AR90 OK §302 : attaches importées (entités+leader) -> type10 créé vérifié")

# §303 (terrain des 3 campagnes : croisement normal / « tout
# poser » / analyse) : trois voies jamais exercées au terrain.
# (a) test 5 — _attache_chamfrein302 n'appelait que
# GetAttachedEntities2 (doc 2023 : OBSOLÈTE, remplacé par …3) et
# rendait None en silence ; chemin §303 = …3 d'abord, diag
# journalisé par l'appelant.
# (b) test 4 — _val(doc, "GetApplication") rend toujours None
# (membre réel = propriété Application) : ShowNamedView2 jamais
# tenté, « modèle None » sur les 6 pièces.
# (c) tests 1/6 — purge « 0 bulle(s) » malgré une bulle §296
# présente et sauvée : diag §303 borné à la purge.
class _Ann303:
    def GetAttachedEntities3(self):
        return [_e302a, _e302b]

    def GetAttachedEntityCount3(self):
        return 2

    def GetLeaderCount(self):
        return 1

    def GetLeaderPointsAtIndex(self, i):
        return [0.11, 0.21, 0.0, 0.16, 0.26, 0.0]

    def GetPosition(self):
        return [0.31, 0.31, 0.0]


class _Ann302bis2:  # aucune méthode d'attaches : diag exigé, jamais muet
    pass


_att303 = dx._attache_chamfrein302(_Res302(_Ann303()))
assert _att303 is not None and _att303[0] == [_e302a, _e302b] \
    and _att303[1] == (0.11, 0.21) and _att303[2] == (0.31, 0.31), _att303
_diag303 = []
assert dx._attache_chamfrein302(_Res302(_Ann302bis2()), _diag303) is None
assert _diag303 and "GetAttachedEntities3" in _diag303[0], _diag303
_b301d = []
assert len(dx._bulles_vue300({"obj": _Vue301()}, _b301d)) == 1
assert _b301d and "1 bulle(s)" in _b301d[0], _b301d


print("AR91 OK §303 : GetAttachedEntities3 (diag si illisible), "
      "diag bulles borné à la purge")

# §304 (terrain §303 test 1, exe gelé : stdout cp1252) : le diag
# bulles contenait '∅' (et le journal imprimait brut) ->
# UnicodeEncodeError dans Journal.append -> crash de la
# cotation. Le diag n'utilise plus que du cp1252 et le journal
# ne lève jamais sur l'encodage (repli cp1252-replace).
class _StdoutCp1252:
    encoding = "cp1252"

    def __init__(self):
        self.parts = []

    def write(self, s):
        s.encode("cp1252")  # lève si caractère hors cp1252, comme print gelé
        self.parts.append(s)
        return len(s)

    def flush(self):
        pass


class _VueVide304:
    def GetAnnotations(self):
        return []


_stdout_avant304 = sys.stdout
_fake_stdout304 = _StdoutCp1252()
try:
    sys.stdout = _fake_stdout304
    _j304 = dx.Journal()
    _j304.append("test ∅ → ≤")  # ne doit pas lever
finally:
    sys.stdout = _stdout_avant304
assert _j304.lignes == ["test ∅ → ≤"], _j304.lignes
assert "".join(_fake_stdout304.parts).encode("cp1252"), _fake_stdout304.parts
assert "?" in "".join(_fake_stdout304.parts), _fake_stdout304.parts
_diag304 = []
assert dx._bulles_vue300({"obj": _VueVide304()}, _diag304) == []
assert _diag304 and "vide" in _diag304[0] and "∅" not in _diag304[0], _diag304
_diag304[0].encode("cp1252")
print("AR92 OK §304 : journal cp1252-safe (jamais de crash d'encodage), "
      "diag bulles sans symbole hors cp1252")

# §305 (terrain §303/§304 + analyse Alice post-cotation) :
# (a) test 5 — GetAttachedEntities3 rend [] partout (count3=0,
#     doc 2021 : annotation sans géométrie associée) mais le
#     leader est lisible : capture leader seul au §248, puis
#     picking exact §305 au point désigné par la copie importée
#     (vérification système stricte inchangée).
# (b) test 4 — §302B app=None via le document sur les 6 pièces :
#     l'app déjà connectée du run est passée à _import_modele_247.
# (c) test 6 — analyse Alice : bulle « Bosch 30×30L » répétée 2× :
#     re-listage post-pose et suppression des doublons (§305).
class _Ann305:
    def GetAttachedEntities3(self):
        return []

    def GetAttachedEntityCount3(self):
        return 0

    def GetLeaderCount(self):
        return 1

    def GetLeaderPointsAtIndex(self, i):
        return [0.12, 0.22, 0.0]

    def GetPosition(self):
        return [0.32, 0.32, 0.0]


_att305 = dx._attache_chamfrein302(_Res302(_Ann305()))
assert _att305 is not None and _att305[0] == [] and _att305[1] == (0.12, 0.22) \
    and _att305[2] == (0.32, 0.32), _att305
_m305 = FakeModel()
_vue305 = _mkvue(_m305, "Vue de mise en plan2")
_m305.specific_dim = _DimNatAR281(0.005, "D305")
_m305.specific_dim.model = _m305
_m305.Extension.SelectByID2 = lambda *a: len(a) > 1 and a[1] == "EDGE"
_j305 = JournalCap()
_g305 = {id(_vue305): {"cercles": [], "_brut": {}, "_silh_sans": 0,
                      "sommets": [], "lignes": [], "_silh_muets": []},
         ("attaches302", id(_vue305)):
             [{"feature": "Coin-brisé2", "ents": [],
               "pt": (0.12, 0.22), "pos": (0.32, 0.32)}]}
_ok305, _vo305, _ref305 = dx.try_planar_chamfer(
    _m305, _spec281, [_vue305], _g305, _j305, "5 × 45°")
assert _ok305 is True and _vo305 is _vue305, (_ok305, _ref305, _j305.lignes)
assert any("§305 leader" in l for l in _j305.lignes), _j305.lignes
_src305 = open("dimxpert.py", encoding="utf-8").read()
assert "interieurs=None, sw=None" in _src305, "paramètre sw §305 absent"
assert "_app302 = sw if sw is not None" in _src305, "app connectée §305 absente"
assert "_import_modele_247(doc_plan, vues, journal, faits, geoms, _int251, sw, diag_modele=_diag247)" in _src305, "site d'appel §305 absent"  # §315
_bloc305 = _src305.split("def _pose_bulles_profiles296")[1].split("def _attache_chamfrein302")[0]
assert "_bulles_vue300(vue_cible)" in _bloc305 and "_supprime_bulle300" in _bloc305, \
    "dédoublonnage bulle §305 absent"
print("AR93 OK §305 : leader seul (attaches vides) -> picking exact ; "
      "app connectée §302B ; bulle dédoublonnée post-pose")

# §306 (terrain §305 : purge enfin observée mais « 0 bulle(s) »
# partout alors que l'analyse voit les notes en double/triple ;
# leader toujours illisible) : (a) IsBomBalloon est une MÉTHODE
# (doc 2023) et la bulle libre §296 rend False — HasBalloon (True)
# ne doit plus être sauté sur False ; GetBomBalloonText prend un
# booléen requis (VBA officiel) ; (b) leader lu sur TOUTES les
# enveloppes (cast IAnnotation d'abord, res en repli) avec flag
# CDispatch ; (c) §302B : flag+essai ShowNamedView2, flag création,
# repli booléen CreateDrawViewFromModelView borné + re-scan.
class _Note306:
    def IsBomBalloon(self):
        return False  # ballon libre à texte custom (§296), pas un vrai BOM

    def HasBalloon(self):
        return True

    def GetBomBalloonText(self, upper=True):
        return "Bosch 30×30L" if upper else ""


class _Ann306:
    def GetType(self):
        return 6

    def GetSpecificAnnotation(self):
        return _Note306()


class _Vue306:
    def GetAnnotations(self):
        return [_Ann306()]


_b306 = dx._bulles_vue300({"obj": _Vue306()})
assert len(_b306) == 1 and _b306[0][2] == "Bosch 30×30L", _b306
assert dx._bulle_deja296({"obj": _Vue306()}, "Bosch 30×30L") is True
assert dx._bulle_deja296({"obj": _Vue306()}, "Autre") is False


class _AnnVide306:  # annotation sans leader lisible (§305 terrain)
    def GetAttachedEntities3(self):
        return []

    def GetAttachedEntityCount3(self):
        return 0


class _ResLeader306:  # le leader n'est lisible que via res (§306)
    def GetAnnotation(self):
        return _AnnVide306()

    def GetLeaderCount(self):
        return 1

    def GetLeaderPointsAtIndex(self, i):
        return [0.4, 0.5, 0.0]

    def GetPosition(self):
        return [0.6, 0.6, 0.0]


_att306 = dx._attache_chamfrein302(_ResLeader306())
assert _att306 is not None and _att306[0] == [] and _att306[1] == (0.4, 0.5) \
    and _att306[2] == (0.6, 0.6), _att306
_src306 = open("dimxpert.py", encoding="utf-8").read()
assert '_val(cand, "IsBomBalloon") or _val(cand, "HasBalloon")' in _src306, \
    "verdict bulle §306 absent"
assert '"GetBomBalloonText", _bt_arg' in _src306, "texte bulle §306 absent"
assert '"CreateDrawViewFromModelView",' in _src306, "repli booléen §306 absent"
assert '_flag(_cand302, "ShowNamedView2")' in _src306, "flag ShowNamedView2 §306 absent"
print("AR94 OK §306 : HasBalloon non sauté + GetBomBalloonText(bool) ; "
      "leader multi-enveloppes ; §302B flag/essai + repli booléen")

# §308 (terrain campagne §307 : crashs 3512/3522 dans
# _thread_edge_info — l'appel nu edge() levait com_error et
# read_model mourait, pièce entière perdue ; chanfreins coniques
# 3511/3521 « non posée » répétés 10×/12× faute de génératrice
# récoltée ; pièce 3533 arrêtée « schéma vide » AVANT l'import ;
# §302B muet : ShowNamedView2 à 1 argument + noms *Front
# inexistants sur SolidWorks localisé FR) :
# (a) un Edge illisible rend {} SANS exception propagée ;
# (b) le chemin nominal reste fonctionnel (rayon lu) ;
# (c) _nom_vue_modele308 résout *Front -> *Avant par rotation ;
# (d) marqueurs source des replis §308.
class _EdgeMort308:
    _oleobj_ = object()

    def __call__(self):
        raise RuntimeError("com_error simulee (Membre introuvable)")


class _DataMort308:
    Edge = _EdgeMort308()


assert dx._thread_edge_info(_DataMort308()) == {}, \
    "§308 : Edge illisible doit rendre {} sans lever"


class _Arete308:
    def GetCurve(self):
        return None

    def GetCurveParams2(self):
        return [0.001, 0.002, 0.003, 0.0, 0.0, 1.0, 0.004]


class _EdgeOk308:
    _oleobj_ = object()

    def __call__(self):
        return _Arete308()


class _DataOk308:
    Edge = _EdgeOk308()


_info308 = dx._thread_edge_info(_DataOk308())
assert _info308.get("EdgeRadius_mm") == 4.0, _info308


class _Ext308:
    def GetNamedViewRotation(self, nom):
        return {"*Avant": [1, 0, 0, 0, 1, 0, 0, 0, 1],
                "*Dessus": [1, 0, 0, 0, 0, 1, 0, -1, 0]}.get(nom)


class _Mod308:
    def __init__(self):
        self.Extension = _Ext308()

    def GetModelViewNames(self):
        return ["*Avant", "*Dessus", "*Droite"]

    def GetStandardViewRotation(self, vid):
        return {1: [1, 0, 0, 0, 1, 0, 0, 0, 1],
                2: [1, 0, 0, 0, 0, 1, 0, -1, 0]}.get(vid)


_j308 = []
assert dx._nom_vue_modele308(_Mod308(), "*Front", 1, _j308) == "*Avant", _j308
assert dx._nom_vue_modele308(_Mod308(), "*Top", 2, _j308) == "*Dessus", _j308
assert dx._nom_vue_modele308(_Mod308(), "*Right", 3, _j308) is not None, _j308
_src308 = open("dimxpert.py", encoding="utf-8").read()
assert "repli import-seul §247" in _src308, "repli schéma vide §308 absent"
assert "_essaie_attaches302_conique" in _src308, "attaches conique §308 absentes"
assert "répétition sautée" in _src308, "borne répétitions chanfrein §308 absente"
assert "(_nomvue308, _id302)" in _src308, "ShowNamedView2 (nom,id) §308 absent"
assert "vue temporaire NON créée" in _src308, "journal création honnête §308 absent"
assert "return {}" in _src308, "garde crash filetage §308 absente"
print("AR95 OK §308 : filetage illisible non fatal ; attaches coniques ; "
      "borne chanfreins ; schéma vide -> import-seul ; §302B noms localisés "
      "+ ShowNamedView2 (nom,id)")

# §309 (terrain §308 : NameError '_echoues308' non défini sur 3511 —
# l'initialisation ET l'enregistrement d'échec §308 avaient été
# perdus par des éditions parallèles du même fichier, le test AR95
# ne les verrouillait pas ; §302B : noms FR listés mais rotation
# sans correspondance via CDispatch -> repli '*Normal à' partout ;
# vues temporaires §268E non supprimées (plan4/5/6 sauvés dans les
# plans) ; bilan_campagne.txt muet en cas d'échec d'écriture) :
# (a) verrou source de l'initialisation + de l'enregistrement ;
# (b) repli noms FR comportemental (rotations muettes) ;
# (c) marqueurs suppression vue temporaire §309 ;
# (d) bilan §309 visible dans alice_app.py.
class _ModFr309:
    def GetModelViewNames(self):
        return ["*Normal à", "*Face", "*Arrière", "*Gauche", "*Droite",
                "*Dessus", "*Dessous", "*Isométrique"]

    def GetStandardViewRotation(self, vid):
        return None


_j309 = []
assert dx._nom_vue_modele308(_ModFr309(), "*Front", 1, _j309) == "*Face", _j309
assert dx._nom_vue_modele308(_ModFr309(), "*Top", 2, _j309) == "*Dessus", _j309
assert dx._nom_vue_modele308(_ModFr309(), "*Right", 3, _j309) == "*Droite", _j309
_src309 = open("dimxpert.py", encoding="utf-8").read()
assert "_echoues308 = {}" in _src309, "§309 : init _echoues308 absente (NameError terrain)"
assert "_echoues308[_sig308] = _echoues308.get(_sig308, 0) + 1" in _src309, \
    "§309 : enregistrement d'échec chanfrein absent"
assert "_activate_view(doc_plan, _tnom268)" in _src309, \
    "§309 : activation vue temporaire avant suppression absente"
assert "2e essai" in _src309 and ("_nom_apres309" in _src309
                                 or "_noms310" in _src309), \
    "§309/§310 : second essai de suppression absent (re-listage §310)"
assert "rotations nommées=" in _src309, "§309 : diag rotations absent"
assert "[bilan §309]" in open("alice_app.py", encoding="utf-8").read(), \
    "§309 : échec d'écriture du bilan non journalisé"
print("AR96 OK §309 : _echoues308 initialisé+alimenté (NameError corrigé) ; "
      "§302B repli noms FR + diag rotations ; suppression vue temporaire "
      "activée+2e essai ; bilan visible")

# §310 (terrain §309 : 120 suppressions de vues temporaires tentées,
# AUCUNE partie — GetName2 sur l'objet COM survit à la suppression ;
# §302B OK via replis FR (*Face/*Dessus/*Droite ×120, rotations lues
# toutes nulles via CDispatch malgré les casts) ; attaches coniques
# leader-seul : picking au point d'attache -> AddSpecificDimension
# sans cote partout (0 posé) ; bilan §307 écrit au chemin annoncé) :
# (a) suppression vue temporaire : plan réactivé + vérité terrain par
#     RE-LISTAGE des vues (_vues_du_plan), « vue_présente_après » ;
# (b) attaches coniques leader-seul : picking au point PROJETÉ sur les
#     lignes récoltées les plus proches (_dist_seg310, « bord §310 »).
_src310 = open("dimxpert.py", encoding="utf-8").read()
assert "_active_doc277(sw, _titre310)" in _src310, \
    "§310 : plan non réactivé avant suppression vue temporaire"
assert "_noms310 = [_v310.get(\"nom\")" in _src310, \
    "§310 : vérité terrain de suppression par re-listage absente"
assert "vue_présente_après=" in _src310, \
    "§310 : journal de suppression sans verdict re-listage"
assert "_dist_seg310" in _src310 and "bord §310" in _src310, \
    "§310 : picking projeté sur ligne proche (attaches coniques) absent"
assert "_cands310[:3]" in _src310, \
    "§310 : variantes bord d'attaches non bornées à 3 lignes"
print("AR97 OK §310 : suppression vue temporaire (plan réactivé + "
      "re-listage) ; attaches coniques picking projeté borné")

# §311 (audit terrain §309 : ShowNamedView2 0 succès / 720 essais
# mais création de vue 120/120 sans lui ; rotations nommées toutes
# nulles via CDispatch sur install FR) : mises en sommeil
# réversibles SOMMEIL_EXTRACTIONS — sonde rotation muette -> repli
# littéral direct sans balayer les vues ; sommeil adaptatif
# ShowNamedView2 après la 1re orientation en échec complet.
# EXP §226 déjà inerte (POSE_TOUT=False) : rien à endormir.
class _Ext311:
    def __init__(self):
        self.appels = 0

    def GetNamedViewRotation(self, nom):
        self.appels += 1
        return [0.0] * 9


class _Mod311:
    def __init__(self):
        self.Extension = _Ext311()

    def GetModelViewNames(self):
        return ["*Normal à", "*Face", "*Arrière", "*Gauche", "*Droite",
                "*Dessus", "*Dessous", "*Isométrique"]

    def GetStandardViewRotation(self, vid):
        return [1, 0, 0, 0, 1, 0, 0, 0, 1]


_m311 = _Mod311()
_j311 = []
assert dx._nom_vue_modele308(_m311, "*Front", 1, _j311) == "*Face", _j311
assert _m311.Extension.appels <= 3, _m311.Extension.appels  # sonde bornée
assert any("§311 rotation" in _l for _l in _j311), _j311
_src311 = open("dimxpert.py", encoding="utf-8").read()
assert "SOMMEIL_EXTRACTIONS" in _src311, "§311 : registre de sommeil absent"
assert dx.SOMMEIL_EXTRACTIONS.get("show_named_view2") is True
assert dx.SOMMEIL_EXTRACTIONS.get("rotation_vues302B") is True
assert "_sonde311" in _src311 and "en sommeil (échecs" in _src311, \
    "§311 : marqueurs de sommeil absents"
print("AR98 OK §311 : sommeil rotation (sonde muette -> littéral "
      "borné) ; sommeil adaptatif ShowNamedView2 ; registre réversible")

# §313 (demande utilisateur) : export PNG haute résolution — 4e
# format OPT-IN (défaut inchangé PDF/DXF/STEP) : destination .png à
# côté du plan ; préférences image « print capture » (slot 6 = 1) +
# DPI (slot 9 = 300) réglées avant l'export via
# Get/SetUserPreferenceIntegerValue (constantes type-lib
# swTiffScreenOrPrintCapture/swTiffPrintDPI), valeurs d'origine
# restaurées après ; dimensions du PNG relues dans l'IHDR.
class _AppPrefs313:
    def __init__(self):
        self.store313 = {6: 0, 9: 96}

    def GetUserPreferenceIntegerValue(self, slot):
        return self.store313.get(slot)

    def SetUserPreferenceIntegerValue(self, slot, val):
        self.store313[slot] = val
        return True


_app313 = _AppPrefs313()
_etat313 = dx._prefs_png313_pose(_app313, [])
assert _app313.store313 == {6: 1, 9: 300}, _app313.store313
dx._prefs_png313_restaure(_app313, _etat313, [])
assert _app313.store313 == {6: 0, 9: 96}, _app313.store313  # restaurées
assert dx._prefs_png313_pose(None, []) is None  # sw absent : pas d'exception
_f313, _r313 = dx._formats_export286(
    ["p.SLDDRW", "--export", "--formats=png,pdf"])
assert _f313 == ("PNG", "PDF"), _f313  # §313 : PNG accepté, opt-in
assert dx._plan_export277("C:/plans/Piece1.SLDDRW")["png"].name == "Piece1.png"
with _tf277.TemporaryDirectory() as _d313:
    _png313 = _Path277(_d313) / "x.png"
    _png313.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\x0dIHDR"
                        + (4961).to_bytes(4, "big")
                        + (3508).to_bytes(4, "big") + b"\x08\x02\x00\x00\x00")
    assert dx._png_dimensions313(_png313) == (4961, 3508)
    _png313.write_bytes(b"pas un png")
    assert dx._png_dimensions313(_png313) is None
_dests313 = []
_orig_tdoc313, _orig_sauve313 = dx._trouver_doc, dx._sauve_export277
dx._trouver_doc = lambda sw, p: object()
dx._sauve_export277 = lambda doc, dest, sw=None, pdf=False, retirer=True: (
    _dests313.append(str(dest)), (True, "test"))[1]
try:
    _app313b = _AppPrefs313()
    _j313 = _J277()
    _ok313 = dx._exporte_plan277(_app313b, "C:/plans/Piece1.SLDDRW",
                                 _j313, ("PNG",))
    assert _ok313 is True, (_ok313, _j313.lignes)
    assert [_Path277(_d).name for _d in _dests313] == ["Piece1.png"], _dests313
    assert _app313b.store313 == {6: 0, 9: 96}, _app313b.store313  # restaurées
    assert any("PNG : OK" in _l for _l in _j313.lignes), _j313.lignes
    assert any("PNG §313" in _l for _l in _j313.lignes), _j313.lignes
    assert not any("DXF : OK" in _l or "STEP" in _l for _l in _j313.lignes), \
        _j313.lignes  # PNG seul : aucun autre format tenté
finally:
    dx._trouver_doc, dx._sauve_export277 = _orig_tdoc313, _orig_sauve313
_src313_app = open("alice_app.py", encoding="utf-8").read()
assert '("PDF", "DXF", "STEP", "PNG")' in _src313_app, \
    "§313 : case PNG absente de l'UI d'export"
assert '_fmt286 != "PNG"' in _src313_app, \
    "§313 : PNG doit rester décochée par défaut"
print("AR99 OK §313 : export PNG opt-in (print capture 300 DPI "
      "réglé+restauré), IHDR lu, défaut PDF/DXF/STEP inchangé")

# §314 AR100 (terrain run-312) : perçages HoleWzd simples signaturés
# (4155 : callouts RD1/RD2 Ø6/Ø9 supprimés « hors signatures » ->
# plan vidé à 2 cotes), déduplication RD inter-vues par numéro+valeur
# (3506 : RD1 Ø15 gardé dans 2 vues), mémo chanfrein déjà posé
# (4112 : « 1 × 45° » natif posé 5× dans la même coupe), repli bord
# §310 lointain journalisé (3511 : aucun essai bord au journal).
_sigs314 = dx._callouts_depuis_trous([
    {"source_feature": "Diamètre du perçage Ø6.0 (6)4", "diameter_mm": 6.0,
     "designation": None, "nominal_mm": None, "cosmetic_name": None,
     "cosmetic_diameter_mm": None, "csink_diameter_mm": None,
     "cbore_diameter_mm": None},
    {"source_feature": "Diamètre du perçage Ø9.0 (9)1", "diameter_mm": 9.0,
     "designation": None, "nominal_mm": None, "cosmetic_name": None,
     "cosmetic_diameter_mm": None, "csink_diameter_mm": None,
     "cbore_diameter_mm": None},
])
assert [s["kind"] for s in _sigs314] == ["perçage", "perçage"], _sigs314
assert _sigs314[0]["cible_mm"] == 6.0 and _sigs314[0]["valeurs"] == [6.0], _sigs314
assert _sigs314[1]["cible_mm"] == 9.0 and _sigs314[1]["valeurs"] == [9.0], _sigs314
_src314 = open("dimxpert.py", encoding="utf-8").read()
assert "#{round(float(_val248g), 2)}" in _src314, "§314 : clé RD numéro+valeur absente"
assert "_rd_snap258" in _src314, "§314 : admission RD par numéro absente"
assert "_poses308.add(_sig308)" in _src314, "§314 : mémo chanfrein posé absent"
assert "identique déjà posé" in _src314, "§314 : saut chanfrein déjà posé absent"
assert "_lointain310" in _src314 and "géométrie récoltée dans cette vue" in _src314, \
    "§314 : repli bord lointain / journal de géométrie absents"
print("AR100 OK §314 : perçages simples signaturés, RD dédupliqué "
      "inter-vues, chanfrein posé mémorisé, bord §310 lointain journalisé")

# §315 AR101 (terrain run-312, 4111 : D4@Esquisse1 Ø300 de construction
# gardé en coupe B-B — cercle de l'esquisse de base sans rapport avec
# la pièce de 92 mm) : la purge écarte tout Ø (type6) supérieur à la
# diagonale du modèle ×1,05, seuil journalisé.
_src315d = open("dimxpert.py", encoding="utf-8").read()
assert "diag_modele" in _src315d and "_constr315" in _src315d, \
    "§315 : garde Ø de construction absente"
assert "diamètre de construction > diagonale du modèle (§315)" in _src315d
assert "_import_modele_247(doc_plan, vues, journal, faits, geoms, _int251, sw, diag_modele=_diag247)" in _src315d
print("AR101 OK §315 : garde Ø de construction (Ø > diagonale modèle "
      "écarté, seuil journalisé)")
