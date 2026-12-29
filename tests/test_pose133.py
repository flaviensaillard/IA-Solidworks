# -*- coding: utf-8 -*-
"""§133 (terrain journal-18, run V131) :
- Silhouettes toujours aveugles en face malgré le cast §131
  (Ø10 : « plus proche à 12,5 mm » inchangé, M6 5,0->4,0, R1 5,4->2,2)
  alors que les points du plan sont DANS l'emprise des segments
  (vérifié hors ligne sur l'extraction jointe : stations à mi-tronçon).
  Diagnostic borné au journal ([diag silhouettes §133]) pour lire
  enfin l'espace réel des courbes/extrémités renvoyées par SW.
- DisplayAsLinear « illisible » : les candidats n'étaient pas
  enveloppés _late() (dispatch bruts « unknown » sans membres) —
  chaîne réécrite tout en liaison tardive, toujours relue.
- Chanfrein : le repli Ø d'embouchure partait à 0,0 s (budget de la
  cote mangé par l'essai natif) -> budgets FRAIS de 8 s par repli.
- R1 : 17,7 s brûlées en face sans plafond par vue -> plafond 8 s/vue
  + échec final explicite (patron §129).
"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import cotation_pose as cp

_rac = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_src = open(os.path.join(_rac, "cotation_pose.py"), encoding="utf-8").read()

# --- garde-fous source ---
assert "def _diag_silhouettes85" in _src and "[diag silhouettes §133]" in _src
assert "_diag_silhouettes85(_vue85, _c85)" in _src
assert "_late(_o131)" in _src and "_com_get(_cree_late131," in _src
assert _src.count("deadline=time.monotonic() + 8.0") >= 2  # replis chanfrein frais
assert "rayon refusé dans toutes les vues candidates (§133)" in _src

# --- comportement : DisplayAsLinear (chaîne §133) ---
class _FauxOk:
    DisplayAsLinear = False

_faux = _FauxOk()
_det = cp._force_lineaire131(_faux)
assert "relu" in _det and _faux.DisplayAsLinear is True, _det

class _FauxRefus:
    @property
    def DisplayAsLinear(self):
        return False
    @DisplayAsLinear.setter
    def DisplayAsLinear(self, _v):
        raise OSError("propriété refusée (simulation COM)")

assert "NON retiré" in cp._force_lineaire131(_FauxRefus())

# --- comportement : diagnostic silhouettes sur fausse entité ---
class _FausseSilhouette:
    def GetStartPoint(self):
        return [0.001, 0.002, 0.003]
    def GetEndPoint(self):
        return [0.011, 0.002, 0.003]

_cache133 = {"params": {}, "tess": {}, "edges": [], "verts": [],
             "silh": [_FausseSilhouette()]}
_diag = cp._diag_silhouettes85({}, _cache133)
assert "[diag silhouettes §133]" in _diag and "extrémités 1" in _diag, _diag
assert "courbes 0" in _diag, _diag  # pas de GetCurve sur le fake

print("§133 diag silhouettes + DisplayAsLinear _late + budgets chanfrein/R1 OK")
print("OK")
