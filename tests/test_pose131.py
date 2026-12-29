# -*- coding: utf-8 -*-
"""§131 (terrain journal-17, run V130) :
- Silhouettes de vue de dessin : ISilhouetteEdge (cast typé) —
  sans lui GetCurve est muet en liaison tardive (probe §482) :
  _match_lignes85/_match_segments_feuille85 n'ont jamais rien reçu
  en face (« plus proche à 12,5 mm » inchangé depuis le §128).
  Correctif : _courbe_entite85 (cast) + extrémités
  GetStartPoint/GetEndPoint -> droite synthétique (_params) et
  segment feuille (_tess) + sélection via l'interface typée.
- DisplayAsLinear : propriété IDisplayDimension posée PUIS RELUE
  (_force_lineaire131) — le journal §128 revendiquait « pas de Ø
  parasite » sans contrôle alors que le PNG rendait « M Ø6x1.0 ».
- thread_length : paires « inset » à portée fausse filtrées avant
  pose (elles brûlaient les budgets par vue, journal-17).
"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import cotation_pose as cp

_rac = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_src = open(os.path.join(_rac, "cotation_pose.py"), encoding="utf-8").read()

# --- garde-fous source ---
assert "def _courbe_entite85" in _src and '"ISilhouetteEdge"' in _src
assert "def _extremites_silh85" in _src and "GetStartPoint" in _src and "GetEndPoint" in _src
assert "_courbe_entite85(ent, cache)" in _src  # utilisé par params ET tess
assert '("line", [_ends85[0][0]' in _src  # droite synthétique des extrémités
assert "def _force_lineaire131" in _src and "GetFirst3" in _src
assert "DisplayAsLinear relu" in _src and "DisplayAsLinear illisible" in _src
assert "filetage en linéaire forcé (pas de Ø parasite)" not in _src  # ancien claim sans contrôle
assert "_fil131" in _src and "0.06" in _src  # filtre de portée des paires

# --- comportement : DisplayAsLinear relu sur un faux positif ---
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

_det2 = cp._force_lineaire131(_FauxRefus())
assert "NON retiré" in _det2, _det2

# --- comportement : extrémités -> droite synthétique (_params) ---
class _FausseSilhouette:
    def GetStartPoint(self):
        return [0.0, 0.0, 0.0]
    def GetEndPoint(self):
        return [0.01, 0.0, 0.0]

_cache131 = {"params": {}, "tess": {}, "edges": [], "verts": [], "silh": []}
_typ131, _par131 = cp._params_courbe85(_FausseSilhouette(), _cache131)
assert _typ131 == "line" and _par131[:3] == [0.0, 0.0, 0.0], (_typ131, _par131)
assert abs(_par131[3] - 0.01) < 1e-12, _par131
# le pied d'un point mi-ligne tombe dessus (distance ~0) : le matcher
# ligne apparie enfin les génératrices en face
_foot = cp._ligne_foot85(_par131, (5.0, 0.0, 0.0))
assert _foot is not None and _foot[0] < 1e-9, _foot

print("§131 silhouettes ISilhouetteEdge + DisplayAsLinear relu + filtre de portée OK")
print("OK")
