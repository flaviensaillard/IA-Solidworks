"""§69 — terrain post-§68 (Rapport-Alice-3 mis à jour) :

- calibrage du repère de projection de chaque vue sur son contour
  GetOutline : si la matrice stockée est la transposée de la vraie
  rotation, le mode "transpose" doit gagner et vers_feuille doit
  retomber dans le contour (test2 : points à y=333 mm hors feuille,
  sélections à zéro) ;
- porte hors-contour : une variante projetée hors du contour de la
  vue échoue net SANS appel COM (plus de grind par cote) ;
- lot dossier : lister_plans_dossier (non récursif depuis §82,
  trié, ~$ exclus ; §69 le voulait récursif)
  extrait de alice_app.py par AST (pas de tkinter en sandbox).
"""
import ast, math, os, sys, tempfile, types
from pathlib import Path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import cotation_pose as cp
cp._pause = lambda s=0.25: None

# --- 1) Calibrage : matrice stockée transposee de la vraie rotation ---
# Vraie rotation : sheetX = Tx - 5*Ymodele ; sheetY = Ty + 5*Xmodele ;
# centre boite (-10,0,0) -> (301.5, 183.3) => T = (301.5, 233.3).
_R_vraie = [0, -1, 0, 1, 0, 0, 0, 0, 1]
_R_stockee = [0, 1, 0, -1, 0, 0, 0, 0, 1]  # transposee
_mtv69 = list(_R_stockee) + [0.3015, 0.2333, 0.0, 5.0]
_vue69 = {"nom": "Vue en coupe A-A", "mtv": list(_mtv69), "mtv_directe": True,
          "dir": (0.0, 0.0, 1.0), "vue_xform": [0.3015, 0.1833, 5.0],
          "outline_mm": (264.0, 133.3, 339.0, 233.3)}
_bmin, _bmax = [-20.0, -7.5, -7.5], [0.0, 7.5, 7.5]
lignes = cp.calibre_vues([_vue69], _bmin, _bmax)
assert _vue69.get("mode_projection") == "transpose", _vue69
assert _vue69.get("calib_ecart_mm", 99) < 1.0, _vue69
assert any("projection=transpose" in l for l in lignes), lignes
_pt = cp.vers_feuille(_vue69, (-10.0, 0.0, 0.0))
assert abs(_pt[0] * 1000 - 301.5) < 0.2 and abs(_pt[1] * 1000 - 183.3) < 0.2, _pt
assert not cp._hors_contour(_vue69, [_pt])
print("calibrage transpose OK:", lignes[0])

# Contour en ordre inverse (xmin/xmax melanges) : meme choix.
_vue69b = dict(_vue69); _vue69b["mtv"] = list(_mtv69); _vue69b.pop("mode_projection", None)
_vue69b["outline_mm"] = (339.0, 233.3, 264.0, 133.3)
cp.calibre_vues([_vue69b], _bmin, _bmax)
assert _vue69b.get("mode_projection") == "transpose", _vue69b
print("calibrage contour inverse OK")

# --- 2) Mode actuel conserve quand il est deja juste (test3) ---
_vue_ok = {"nom": "Vue ok", "mtv": [1, 0, 0, 0, 1, 0, 0, 0, 1, 0.211, 0.2089, 0.0, 1.0],
           "mtv_directe": True, "dir": (0.0, 0.0, 1.0),
           "vue_xform": [0.211, 0.2089, 1.0], "outline_mm": (161.0, 158.9, 261.0, 258.9)}
cp.calibre_vues([_vue_ok], [0.0, 0.0, -25.0], [100.0, 100.0, 25.0])
assert _vue_ok.get("mode_projection") == "actuel", _vue_ok
print("calibrage actuel conserve OK")

# --- 3) Porte hors-contour : aucun appel COM ---
class _ExtMuette:
    def __init__(self, m): self.m = m
    def SelectByID2(self, *a):
        self.m.nb_sel += 1
        return True
    def DeleteSelection2(self, opt): return True

class _ModeleMuets:
    def __init__(self):
        self.nb_sel = 0
        self.Extension = _ExtMuette(self)
        self.SelectionManager = types.SimpleNamespace(GetSelectedObjectCount2=lambda m: 0)
    def ClearSelection2(self, a): pass
    def ActivateView(self, nom): pass
    def AddHorizontalDimension2(self, x, y, z): return types.SimpleNamespace()

_vue_hc = {"nom": "Vue test2", "mtv": [1, 0, 0, 0, 1, 0, 0, 0, 1, 0.3015, 0.3333, 0.0, 5.0],
           "mtv_directe": True, "dir": (0.0, 0.0, 1.0),
           "vue_xform": [0.3015, 0.1833, 5.0],
           "outline_mm": (263.9, 134.4, 338.9, 233.3)}  # contour reel coupe test2
_m = _ModeleMuets()
_st, _pts, _nb, _det = cp._pose_dimension(
    _m, _vue_hc, [(0.0, 0.0, 0.0), (-20.0, 0.0, 0.0)], 0,
    kind="overall", attendu_mm=20.0)
assert _st == "selection" and "hors contour" in _det, (_st, _det)
assert _m.nb_sel == 0, "la porte hors-contour ne doit faire AUCUN appel COM"
print("porte hors-contour OK (0 appel COM) :", _det)

# --- 4) Lot dossier : lister_plans_dossier NON recursif §82 (AST, sans tkinter) ---
_src = Path(__file__).resolve().parent.parent / "alice_app.py"
_arbre = ast.parse(_src.read_text(encoding="utf-8"))
_fn = next(n for n in _arbre.body if isinstance(n, ast.FunctionDef)
           and n.name == "lister_plans_dossier")
_ns = {"Path": Path}
exec(compile(ast.Module(body=[_fn], type_ignores=[]), str(_src), "exec"), _ns)
with tempfile.TemporaryDirectory() as _tmp:
    _rac = Path(_tmp)
    (_rac / "b.SLDDRW").write_bytes(b"x")
    (_rac / "a.slddrw").write_bytes(b"x")
    (_rac / "~$b.SLDDRW").write_bytes(b"x")
    (_rac / "note.txt").write_bytes(b"x")
    (_rac / "sous").mkdir()
    (_rac / "sous" / "c.SLDDRW").write_bytes(b"x")
    _plans = _ns["lister_plans_dossier"](_rac)
    _noms = [p.name for p in _plans]
    # §82 : le plan du sous-dossier ("sous/c.SLDDRW") est IGNORÉ.
    assert _noms == ["a.slddrw", "b.SLDDRW"], _noms
print("lister_plans_dossier non recursif §82 OK")

print("OK")
