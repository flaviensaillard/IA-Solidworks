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

_src2_62 = '/tmp/arena-coding-uploads/pièce test 2_cotation_src.json'
if not os.path.exists(_src2_62):
    _src2_62 = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'Rapport-Alice-3', 'pièce test 2_cotation_src.json')
SRC = json.load(open(_src2_62, encoding='utf-8'))
plan = cplan.build_cotation_plan(SRC)

# --- thread_length M6 (blind 3.0, face 7.2, tronçon 2.0) ---
tls = [d for d in plan['dimensions'] if d['kind'] == 'thread_length']
assert len(tls) == 1, tls
tl = tls[0]
assert abs(float(tl['value_mm']) - 3.0) <= 0.05, tl
assert 'M6x1.0' in tl['label'], tl
p0, p1 = tl['points_mm'][0], tl['points_mm'][1]
assert abs(abs(p1[0] - p0[0]) - 2.1) <= 0.05, tl['points_mm']  # §123 : points rentrés d'abord (3 - 2*0,45)
assert any(abs(abs(v[1][0] - v[0][0]) - 3.0) <= 0.05 for v in (tl.get('points_variantes_mm') or [])), tl.get('points_variantes_mm')  # variante coin conservée en repli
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

# --- §63 : _dirs_feuille / _paires_vue (génératrices alignées feuille) ---
# Vue coupe fictive : sheet_x = X, sheet_y = Z (la vraie coupe test2,
# où les directions Y du plan projetaient sur l'axe).
_vue63 = {"nom": "coupe", "mtv": [5.0, 0, 0, 0, 0, 5.0, 0, -5.0, 0, 0.2269, 0.1361, 0, 5.0]}
_dirs63 = cp._dirs_feuille(_vue63)
assert len(_dirs63) == 2 and _dirs63[0] == (0.0, 0.0, 1.0), _dirs63  # sheet_y = Z d'abord
_pairs63 = cp._paires_vue(_vue63, (-20.0, 0.0, 0.0), (1.0, 0.0, 0.0), 1.65, 0.0, 5.0)
assert _pairs63, _pairs63
_p0, _p1 = _pairs63[0]
assert abs(abs(_p0[2]) - 1.65) <= 0.01 and abs(_p0[1]) <= 0.01, _pairs63[0]  # décalage en Z
assert abs(abs(_p1[0] - _p0[0]) - 5.0) <= 0.01, _pairs63[0]
print('paires vue §63 OK:', _pairs63[0])

# --- §63 : _nettoie_appel (convention maison sur l'appel natif) ---
class _FakeAppel:
    def __init__(self, parties):
        self.parties = dict(parties)
    def GetText(self, i):
        return self.parties.get(i, "")
    def SetText(self, i, txt):
        self.parties[i] = txt

_fa = _FakeAppel({1: "G1/8 - 6H <HOLE-DEPTH> 19.46", 3: "<MOD-DIAM> 8.8 <HOLE-DEPTH> 22.18"})
assert cp._nettoie_appel(_fa) is True
assert _fa.parties[1] == "G1/8 <HOLE-DEPTH> 19.46", _fa.parties
assert _fa.parties[3] == "", _fa.parties
_fb = _FakeAppel({1: "Ø8.8 <HOLE-DEPTH> 19.46"})  # trou lisse : rien à nettoyer
assert cp._nettoie_appel(_fb) is False
print('nettoyage appel §63 OK')

# --- §63 : plan test4 — plus aucun spacing < 1 mm (bruit 0,25) ---
_p4 = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                   'Rapport-Alice-3', 'pièce test 4_cotation_src.json')
if os.path.exists(_p4):
    _src4 = json.load(open(_p4, encoding='utf-8'))
    _plan4 = cplan.build_cotation_plan(_src4)
    _petits = [d for d in _plan4['dimensions']
               if d['kind'] in ('spacing', 'position')
               and isinstance(d.get('value_mm'), (int, float)) and d['value_mm'] < 1.0]
    assert not _petits, _petits[:3]
    print('plan test4 sans micro-spacing OK')

# --- §64 : anti-surcotation — Ø15 test2 couvert par l'encombrement ---
_base64 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_src2_64 = os.path.join(_base64, 'Rapport-Alice-3', 'pièce test 2_cotation_src.json')
_probe2_64 = os.path.join(_base64, 'Rapport-Alice-3', 'pièce test 2.json')
if os.path.exists(_src2_64):
    _plan2_64 = cplan.build_cotation_plan(json.load(open(_src2_64, encoding='utf-8')))
    _dp15 = [d for d in _plan2_64['dimensions'] if d['kind'] == 'diameter_profil'
             and abs(float(d['value_mm']) - 15.0) <= 0.05]
    assert not _dp15, _dp15
    assert any(str(d.get('value_mm')) == '10.0' for d in _plan2_64['dimensions']
               if d['kind'] == 'diameter_profil')  # Ø10 toujours généré
    assert any('surcotation' in n for n in _plan2_64.get('notes', [])), _plan2_64.get('notes')
    print('plan test2 : Ø15 supprimé (anti-surcotation) OK')
if os.path.exists(_probe2_64):
    import analyze_drawing as _az64, copy as _copy64
    _probe64 = json.load(open(_probe2_64, encoding='utf-8'))
    # Simulation du plan §64 : on retire le Ø15 (RD7 coupe, 0.015) du
    # relevé terrain — l'analyseur ne doit voir ni doublon ni manquant.
    # §69 : le probe Rapport-Alice-3 a ete remplace par un releve de plan
    # VIERGE (pose terrain en echec, aucune cote) — la simulation n'a
    # alors plus de sens : on ne l'applique que si le RD7 d'origine est
    # present dans le releve.
    _dims64 = _probe64.get('dimensions') or []
    _a_rd7 = any(x.get('annotation_name') == 'RD7' and 'coupe' in (x.get('view') or '')
                 for x in _dims64)
    if _a_rd7:
        _probe64['dimensions'] = [x for x in _dims64
                                  if not (x.get('annotation_name') == 'RD7'
                                          and 'coupe' in (x.get('view') or ''))]
        _f64 = _az64.analyze_drawing(_probe64)['findings']
        assert not [f for f in _f64 if f['rule'] == 'DUPLICATE_DIM'], _f64
        assert not [f for f in _f64 if 'Ø15' in f['message'] and 'manque' in f['message']], _f64
        print('analyseur sans RD7 : ni doublon ni Ø15 manquant OK')
    else:
        print('probe test2 vierge (terrain §68/§69) : simulation §64 sans objet — ignore')
