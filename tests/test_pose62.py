"""§62 — terrain test2 (build §60) :
- plan : thread_length M6 externe depuis blind_depth (boîte 7.2 >
  tronçon 2.0) -> cote 3.00 ;
- plan : variantes halo 0,15 mm des tronçons ;
- pose : _cree_dimension 1pt + méthode imposée -> AddDiameterDimension2
  d'abord (§62 chanfrein / Ø profil en un point).
"""
import json, os, sys, types
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import cotation_plan as cplan
import cotation_pose as cp

SRC = json.load(open('/tmp/arena-coding-uploads/pièce test 2_cotation_src.json', encoding='utf-8'))
plan = cplan.build_cotation_plan(SRC)

# --- thread_length M6 (blind 3.0, face 7.2, tronçon 2.0) ---
tls = [d for d in plan['dimensions'] if d['kind'] == 'thread_length']
assert len(tls) == 1, tls
tl = tls[0]
assert abs(float(tl['value_mm']) - 3.0) <= 0.05, tl
assert 'M6x1.0' in tl['label'], tl
p0, p1 = tl['points_mm'][0], tl['points_mm'][1]
assert abs(abs(p1[0] - p0[0]) - 3.0) <= 0.05, tl['points_mm']
print('thread_length M6 blind OK:', tl['label'], tl['points_mm'])

# --- halo tronçons : variantes supplémentaires à 0,15 des extrémités ---
segs = [d for d in plan['dimensions'] if d['kind'] == 'turned_segment']
assert segs
assert any(len(d.get('points_variantes_mm') or []) >= 8 for d in segs), segs[:1]
print('halo variantes OK')

# --- _cree_dimension 1pt forcé -> AddDiameterDimension2 d'abord ---
class FakeDim:
    def __init__(self, v): self._v = v
    def GetDimension2(self, i): return types.SimpleNamespace(SystemValue=self._v)

class FakeModel:
    def __init__(self): self.appels = []
    def AddDiameterDimension2(self, x, y, z):
        self.appels.append('Diam'); return FakeDim(0.0076)
    def AddDimension2(self, x, y, z):
        self.appels.append('Add'); return FakeDim(0.0076)

m = FakeModel()
ok, detail, valeur, _res = cp._cree_dimension(
    m, 'diameter', [(0.0, 0.0, 0.0)], 0.10, 0.20,
    methode_forcee='AddDiameterDimension2')
assert ok and m.appels[0] == 'Diam', (ok, detail, m.appels)
assert abs(valeur - 7.6) <= 0.05, valeur
print('1pt forcé diamètre OK:', detail)

print('OK')
