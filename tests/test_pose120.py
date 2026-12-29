# -*- coding: utf-8 -*-
"""§120 : premier vrai run planner-seul (journal-10, exe §119
confirmé par le titre) — mais pollué par l'import Model Items
§85, encore actif par défaut dans poser_cotes :
17 cotes importées = toutes les cotes d'esquisse du modèle
(angles 45°/118° géants dans la vue de face, Ø3,3 du foret,
profondeur 11,5, Ø4 nominal du taraudage…) posées par SW où il
veut, et le planner les croyant « déjà présentes » (20, Ø15, R1,
Ø10, tronçons) ne posait plus rien à leur place. Chanfrein
accepté « 5,09 × 45° » : GetText(0) en exception tuait la lecture
de jambe -> None -> accepté sur le seul angle. Notes refusées
§118 retrouvées sur le plan (deux vues) : suppression Select2
seul insuffisant + repère SetPosition visiblement relatif au
centre de vue sur ce poste.

Correctifs : import §85 OFF par défaut (journalisé) ; jambe de
chanfrein obligatoire (lecture par index, illisible = refus) ;
suppression de note en 3 stratégies comme les cotes (§47) ;
placement centre_vue essayé en repère feuille PUIS relatif au
centre du contour, gardé seulement si la relecture est dans le
contour.
"""
import sys, os, inspect, math, types
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import cotation_pose as cp

cp._pause = lambda s=0.25: None

# ---------- a) import désactivé par défaut ----------
_sig120 = inspect.signature(cp.poser_cotes)
assert _sig120.parameters["importer_model_items"].default is False
_appels120 = []
_orig_imp120 = cp._importe_model_items85
cp._importe_model_items85 = lambda m, v, j: (_appels120.append(1), [])[1]
try:
    _j120 = []
    cp.poser_cotes(object(), [], {"dimensions": []}, {}, [0.0, 0.0, 0.0],
                   [1.0, 1.0, 1.0], _j120)
    assert _appels120 == [], _appels120
    assert any("[import §85] désactivé (§120)" in _l for _l in _j120), _j120
finally:
    cp._importe_model_items85 = _orig_imp120
print("import Model Items désactivé par défaut §120 OK")

# ---------- b) chanfrein : jambe obligatoire ----------
class _DimCh120:
    def __init__(self, textes):
        self.textes = textes  # idx -> texte (None = exception simulée)
    def GetDimension2(self, i):
        return types.SimpleNamespace(SystemValue=2.356194)
    def GetText(self, idx):
        _t = self.textes.get(idx, "")
        if _t is None:
            raise RuntimeError("index invalide (terrain)")
        return _t
    def GetAnnotation(self):
        return types.SimpleNamespace(Select2=lambda *a: True)


class _Ext120:
    def __init__(self, dim): self.dim = dim
    def AddSpecificDimension(self, *a): return self.dim
    def DeleteSelection2(self, opt): return True


class _Model120:
    def __init__(self, dim):
        self.Extension = _Ext120(dim)
        self.SelectionManager = types.SimpleNamespace(
            GetSelectedObjectCount2=lambda m: 2)
    def ClearSelection2(self, a): pass
    def ActivateView(self, nom): pass


_VUE120 = {"nom": "Vue en coupe A-A",
           "mtv": [1, 0, 0, 0, 1, 0, 0, 0, 1, 0.2269, 0.2394, 0.0, 5.0],
           "mtv_directe": True, "dir": (0.0, 0.0, -1.0),
           "outline_mm": (0.0, 0.0, 400.0, 400.0), "vue_xform": [0, 0, 5]}
_FACE120 = {"axis": [1, 0, 0], "origin_mm": [0, 0, 0],
            "reference_radius_mm": 3.0, "half_angle_rad": math.pi / 4,
            "face_box_size_mm": [0.8, 6.0, 6.0]}
_COTE120 = {"value_mm": 4.4, "angle_deg": 45.0}
_orig120 = (cp._selectionne, cp._active_vue)
cp._selectionne = lambda *a, **k: (True, "")
cp._active_vue = lambda *a, **k: True
try:
    # jambe entièrement illisible -> refus (avant : acceptée)
    _ok120, _det120 = cp._pose_chamfer_natif(
        _Model120(_DimCh120({})), _VUE120, _FACE120, _COTE120,
        [-20, -7.5, -7.5], [0, 7.5, 7.5])
    assert _ok120 is False, (_ok120, _det120)
    # jambe lue à l'index 2 seulement (0 en exception) -> acceptée
    _ok120b, _det120b = cp._pose_chamfer_natif(
        _Model120(_DimCh120({0: None, 2: "0.8 × 45°"})), _VUE120, _FACE120, _COTE120,
        [-20, -7.5, -7.5], [0, 7.5, 7.5])
    assert _ok120b is True, (_ok120b, _det120b)
    # jambe fausse lue à l'index 3 -> refusée
    _ok120c, _det120c = cp._pose_chamfer_natif(
        _Model120(_DimCh120({3: "5.09 × 45°"})), _VUE120, _FACE120, _COTE120,
        [-20, -7.5, -7.5], [0, 7.5, 7.5])
    assert _ok120c is False, (_ok120c, _det120c)
finally:
    cp._selectionne, cp._active_vue = _orig120
print("jambe de chanfrein obligatoire §120 OK")

# ---------- c) suppression de note : stratégie par nom ----------
class _ExtSup120:
    def __init__(self):
        self.appels = []
    def DeleteSelection2(self, opt):
        self.appels.append(("delete", opt)); return True
    def SelectByID2(self, *a):
        self.appels.append(("selectbyid", a)); return True


class _ModelSup120:
    def __init__(self):
        self.Extension = _ExtSup120()
        self.SelectionManager = types.SimpleNamespace(
            GetSelectedObjectCount2=lambda m: 0)
    def ClearSelection2(self, a): pass


class _AnnSup120:
    def Select2(self, *a): return False
    def GetNameForSelection(self): return "Objet de détail999"


_msup120 = _ModelSup120()
assert cp._supprime_annotation(_msup120, _AnnSup120()) is True
_selsup120 = [a for a in _msup120.Extension.appels if a[0] == "selectbyid"]
assert _selsup120 and _selsup120[0][1][0] == "Objet de détail999" and _selsup120[0][1][1] == "NOTE", _msup120.Extension.appels
print("suppression note par nom §120 OK")

# ---------- d) note : repère relatif au centre de vue ----------
class _AnnN120:
    def __init__(self): self.setpos = []
    def SetPosition(self, x, y, z): self.setpos.append((x, y, z))
    def GetPosition(self):  # repère relatif simulé (terrain journal-10)
        if self.setpos and abs(self.setpos[-1][0]) < 0.05 and abs(self.setpos[-1][1]) < 0.05:
            return (0.27, 0.18, 0.0)
        return (0.6, 0.4, 0.0)


class _NoteN120:
    def __init__(self, ann): self.ann = ann
    def GetAnnotation(self): return self.ann


class _ModelN120:
    def __init__(self, ann): self.ann = ann
    def InsertNote(self, txt): return _NoteN120(self.ann)
    def ClearSelection2(self, a): pass
    def ActivateView(self, nom): pass
    def ViewZoomTo2(self, *a): pass


_VUEN120 = {"nom": "Vue en coupe A-A",
            "mtv": [1, 0, 0, 0, 1, 0, 0, 0, 1, 0.27, 0.18, 0.0, 5.0],
            "mtv_directe": True, "dir": (0.0, 0.0, -1.0),
            "outline_mm": (225.0, 127.0, 313.0, 239.0), "vue_xform": [0, 0, 5]}
_ann120 = _AnnN120()
assert cp._note_texte(_ModelN120(_ann120), _VUEN120, (0, 0, 0),
                      "M4x0.7, prof. 8", centre_vue=True) is True
assert len(_ann120.setpos) >= 2, _ann120.setpos  # feuille (rejetée) puis relatif (accepté)
assert abs(_ann120.setpos[-1][0]) < 0.05 and abs(_ann120.setpos[-1][1]) < 0.05, _ann120.setpos
print("note en repère relatif §120 OK")
print("OK")
