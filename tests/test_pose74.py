# §74 — bouton « PNG des plans » d'Alice : export PNG (3000 px) des plans
# sélectionnés (fichier ou dossier) à côté des .SLDDRW, sans rouvrir
# chaque plan à la main. Module export_png (SaveBMP -> PIL -> PNG).
import ast
import os
import sys
import tempfile
import types
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import cotation_pose as cp
import export_png as ep

cp._pause = lambda s=0.25: None
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# ---------- App : bouton + dispatch ----------
src = open(os.path.join(ROOT, "alice_app.py"), encoding="utf-8").read()
tree = ast.parse(src)
bouton_ok = False
for node in ast.walk(tree):
    if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Attribute) and t.attr == "png_btn"
            for t in node.targets):
        kw = {k.arg: k.value for k in node.value.keywords if k.arg}
        if (isinstance(kw.get("text"), ast.Constant)
                and kw["text"].value == "PNG des plans"
                and isinstance(kw.get("command"), ast.Attribute)
                and kw["command"].attr == "_start_export_png"):
            bouton_ok = True
assert bouton_ok, "bouton png_btn « PNG des plans » introuvable"
assert src.count('"--alice-export-png"') >= 2, "dispatch --alice-export-png incomplet"
assert "from export_png import main" in src
for meth in ("def _start_export_png", "def _run_export_png"):
    assert meth in src, meth
assert src.count('self.png_btn.configure(state="normal")') >= 3
assert src.count('self.png_btn.configure(state="disabled")') >= 2
print("app : bouton PNG + dispatch + activations OK")

# ---------- Dimensions depuis le contour de feuille ----------
assert ep._dims_depuis_outline([0, 0, 0.42, 0.297], 3000) == (3000, 2121)
assert ep._dims_depuis_outline([0, 0, 0.297, 0.42], 3000) == (2121, 3000)
assert ep._dims_depuis_outline(None, 3000) == (3000, 2121)  # repli A3 paysage
assert ep._dims_depuis_outline([], 3000) == (3000, 2121)
assert ep._dims_depuis_outline([0, 0, 0, 0], 1000) == (1000, 707)
print("_dims_depuis_outline OK")

# ---------- Export simulé de bout en bout ----------
try:
    from PIL import Image
    _pil = True
except Exception:
    _pil = False

if _pil:
    class FakeView:
        def GetOutline(self):
            return [0.0, 0.0, 0.42, 0.297]  # A3 paysage

    class FakeDoc:
        def __init__(self):
            self.zoom = 0
            self.saved = None

        def GetTitle(self):
            return "pièce test1.SLDDRW"

        def GetFirstView(self):
            return FakeView()

        def ViewZoomToFit(self):
            self.zoom += 1

        def SaveBMP(self, path, w, h):
            self.saved = (path, w, h)
            Image.new("RGB", (int(w), int(h)), (255, 255, 255)).save(path)
            return True

    class FakeSW:
        def __init__(self, doc):
            self.doc = doc
            self.closed = []
            self.ActiveDoc = None

        def GetDocuments(self):
            return None

        def OpenDoc6(self, *a):
            return self.doc

        def CloseDoc(self, titre):
            self.closed.append(titre)
            return True

    with tempfile.TemporaryDirectory() as td:
        plan = Path(td) / "pièce test1.SLDDRW"
        plan.write_bytes(b"factice")
        doc = FakeDoc()
        sw = FakeSW(doc)
        journal: list[str] = []
        ok = ep._exporte_plan(sw, plan, 3000, journal)
        png = Path(td) / "pièce test1.PNG"
        assert ok, journal
        assert png.exists(), list(Path(td).iterdir())
        with Image.open(png) as im:
            assert im.size[0] == 3000 and im.size[1] in (2121, 2122), im.size
        assert not (Path(td) / "pièce test1.png.bmp").exists(), "bmp temporaire nettoyé"
        # §76 : capture surdimensionnée (5000x3536), PNG final recadré à 3000 px
        assert doc.zoom == 1 and doc.saved[1:] == (5000, 3536), doc.saved
        assert sw.closed == ["pièce test1.SLDDRW"], sw.closed  # refermé, sans sauver
        assert any(j.startswith("[export] pièce test1.SLDDRW -> pièce test1.PNG (3000x212")
                   for j in journal), journal
        print("export simulé : PNG 3000x2121 à côté du plan, doc refermé OK")
else:
    print("PIL absent : export simulé sauté")

# ---------- main : usage sans plan (aucune connexion COM) ----------
assert ep.main([]) == 2
print("main usage OK")

print("OK")
