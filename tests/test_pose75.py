# §75 — retours sur le premier PNG du bouton §74 (terrain test1) :
# 1) cadrage : la feuille n'occupait que 43 % de l'image (zoom sur la vue
#    active au lieu de la feuille) -> ViewZoomToSheet + redraw avant capture ;
# 2) bulle profilé posée SOUS le cadre de la feuille -> ancrage vérifié
#    dans le contour d'une vue et dans la zone des vues (repli historique).
import os
import sys
import tempfile
import types
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import cotation_pose as cp
import export_png as ep

cp._pause = lambda s=0.25: None

# ---------- 1) export : ViewZoomToSheet d'abord, redraw, puis SaveBMP ----------
try:
    from PIL import Image
    _pil = True
except Exception:
    _pil = False

if _pil:
    class FakeView75:
        def GetOutline(self):
            return [0.0, 0.0, 0.42, 0.297]

    class FakeDoc75:
        def __init__(self):
            self.appels = []
            self.Extension = types.SimpleNamespace(
                ViewZoomToSheet=lambda: self.appels.append("sheet"))

        def GetTitle(self):
            return "plan.SLDDRW"

        def GetFirstView(self):
            return FakeView75()

        def ViewZoomtofit2(self):
            self.appels.append("fit2")

        def ViewZoomout(self):
            self.appels.append("out")

        def GraphicsRedraw2(self):
            self.appels.append("redraw")

        def SaveBMP(self, path, w, h):
            self.appels.append("bmp")
            Image.new("RGB", (int(w), int(h)), (255, 255, 255)).save(path)
            return True

    class FakeSW75:
        def __init__(self, doc):
            self.doc = doc
            self.ActiveDoc = None

        def GetDocuments(self):
            return None

        def OpenDoc6(self, *a):
            return self.doc

        def CloseDoc(self, titre):
            return True

    with tempfile.TemporaryDirectory() as td:
        plan = Path(td) / "plan.SLDDRW"
        plan.write_bytes(b"factice")
        doc = FakeDoc75()
        ok = ep._exporte_plan(FakeSW75(doc), plan, 3000, [])
        assert ok, doc.appels
        # §76/§79 : dézoom x3 après le cadrage feuille, puis redraw, puis capture
        assert doc.appels == ["sheet", "out", "out", "out", "redraw", "bmp"], doc.appels
        print("export : ViewZoomToSheet -> ViewZoomout x3 -> GraphicsRedraw2 -> SaveBMP OK")
else:
    print("PIL absent : zoom export sauté")

# ---------- 2) bulle profilé ancrée dans la feuille ----------
def _vue(outline):
    return {"nom": "Vue test",
            "mtv": [1, 0, 0, 0, 1, 0, 0, 0, 1, 0.2, 0.2, 0.0, 1.0],
            "mtv_directe": True, "dir": (0.0, 0.0, 1.0),
            "outline_mm": outline, "vue_xform": [0, 0, 1]}


class FakeNote75:
    def __init__(self):
        self.notes = []
        self.positions = []
        self.nb = 0
        self.SelectionManager = types.SimpleNamespace(
            GetSelectedObjectCount2=lambda m: self.nb)

    def ClearSelection2(self, a):
        self.nb = 0

    def InsertNote(self, texte):
        self.notes.append(texte)
        ann = types.SimpleNamespace(
            SetPosition=lambda x, y, z: self.positions.append((x, y, z)))
        return types.SimpleNamespace(GetAnnotation=lambda: ann)


_COTE = {"kind": "profile_note", "axis": "X", "value_mm": 0.0, "label": "UPE 140",
         "profile_designation": "UPE 140", "profile_note_text": "UPE 140",
         "entities": []}

# Contour 300x300 mm décalé à (200,200) : bbox_max (210,65,140) projette à
# (410,265) mm, HORS contour — l'ancien code y ancrerait la note (~425 mm).
_m = FakeNote75()
_j: list[str] = []
cp.poser_cotes(_m, [_vue((0.0, 0.0, 300.0, 300.0))],
               {"frame": {}, "dimensions": [_COTE], "source_drawing": None},
               {}, [0.0, 0.0, 0.0], [210.0, 65.0, 140.0], _j)
assert _m.notes == ["UPE 140"], (_m.notes, _j)
assert _m.positions, "SetPosition jamais appelé"
_px, _py = _m.positions[-1][0] * 1000.0, _m.positions[-1][1] * 1000.0
assert -20.0 <= _px <= 320.0 and -20.0 <= _py <= 320.0, (_px, _py)
print(f"bulle ancrée dans la feuille : position ({_px:.0f}, {_py:.0f}) mm OK")

# Repli : contour minuscule, aucun candidat dedans -> la note est quand
# même créée (comportement historique préservé).
_m2 = FakeNote75()
_j2: list[str] = []
cp.poser_cotes(_m2, [_vue((0.0, 0.0, 50.0, 50.0))],
               {"frame": {}, "dimensions": [_COTE], "source_drawing": None},
               {}, [0.0, 0.0, 0.0], [210.0, 65.0, 140.0], _j2)
assert _m2.notes == ["UPE 140"], (_m2.notes, _j2)
print("bulle repli historique OK")

# ---------- recadrage PIL sur le cadre de feuille (§76) ----------
if _pil:
    from PIL import Image as _PImage
    from PIL import ImageDraw as _PDraw
    _im = _PImage.new("RGB", (400, 283), (255, 255, 255))
    _PDraw.Draw(_im).rectangle([40, 30, 360, 253], outline=(0, 0, 0), width=2)
    _boite = ep._cadre_contenu(_im)
    assert _boite is not None and _boite[0] <= 41 and _boite[1] <= 31 and _boite[2] >= 360, _boite
    _fin = ep._finalise_png(_im, 300)
    assert _fin.size[0] == 300 and 205 <= _fin.size[1] <= 215, _fin.size
    _blanc = _PImage.new("RGB", (200, 100), (255, 255, 255))
    assert ep._cadre_contenu(_blanc) is None
    assert ep._finalise_png(_blanc, 300).size == (300, 150)
    print("recadrage cadre de feuille + côté long OK")

print("OK")
