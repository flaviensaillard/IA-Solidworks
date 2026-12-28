import copy, json, sys, types
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import cotation_pose as cp
import cotation_plan as cplan
import analyze_drawing as az
cp._pause = lambda s=0.25: None

# ---------- A) Plan : littéral sans 6H + jeton HOLE-DEPTH, flag interne ----------
for f_src, desig, lit, interne in (
        ('pièce test 3_cotation_src-4.json', 'G1/8', 'G1/8 <HOLE-DEPTH> 19,46', True),
        ('pièce test 2_cotation_src.json', 'M4x0.7', 'M4x0.7 <HOLE-DEPTH> 8', True),  # §72 : « 8,00 » -> « 8 »
        ('pièce test 2_cotation_src.json', 'M6x1.0', None, False)):
    d = json.load(open('/tmp/arena-coding-uploads/' + f_src, encoding='utf-8'))
    plan = cplan.build_cotation_plan(d)
    for x in plan['dimensions']:
        if x['kind'] == 'thread' and desig in x['designation']:
            assert x.get('thread_callout_literal') == lit, (desig, x.get('thread_callout_literal'))
            assert x.get('interne') is interne, (desig, x.get('interne'))
            assert '6H' not in x['label'], x['label']
print("A plan littéral/interne OK")

# ---------- B) Pose : appel de perçage natif (A) et repli littéral (B) ----------
VUE = {"nom": "Vue test", "mtv": [1, 0, 0, 0, 1, 0, 0, 0, 1, 0.2, 0.2, 0.0, 1.0],
       "mtv_directe": True, "dir": (0.0, 0.0, 1.0),
       "outline_mm": (0.0, 0.0, 500.0, 500.0), "vue_xform": [0, 0, 1]}

class FakeDim:
    def __init__(self, v_m, textes=None):
        self._v = v_m; self.textes = textes if textes is not None else {}
    def GetDimension2(self, i): return types.SimpleNamespace(SystemValue=self._v)
    def SetText(self, idx, txt): self.textes[idx] = txt

class FakeExt:
    def __init__(self, m): self.m = m
    def SelectByID2(self, *a):
        self.m.nb += 1
        return True
    def DeleteSelection2(self, opt): return True

class FakeModel:
    def __init__(self, avec_appel):
        self.nb = 0; self.textes = {}; self.callouts = 0; self.diam_crees = 0
        self.Extension = FakeExt(self)
        self.SelectionManager = types.SimpleNamespace(GetSelectedObjectCount2=lambda m: self.nb)
        if avec_appel:
            self.AddHoleCallout2 = self._add_hole_callout
    def _add_hole_callout(self, x, y, z):
        self.callouts += 1
        return FakeDim(0.0088, self.textes)
    def ClearSelection2(self, a): self.nb = 0
    def ActivateView(self, nom): pass
    def AddDiameterDimension2(self, x, y, z):
        self.diam_crees += 1
        return FakeDim(0.0088, self.textes)
    def AddDimension2(self, x, y, z):
        self.diam_crees += 1
        return FakeDim(0.0088, self.textes)

# B1) Outil présent -> appel de perçage natif, aucun SetText
m = FakeModel(avec_appel=True)
st, _p, _n, det = cp._pose_dimension(
    m, VUE, [(0, 0, 0)], 0, kind="thread", attendu_mm=8.8,
    texte_all="G1/8 <HOLE-DEPTH> 19,46", appel_percage=True)
print("B1:", st, "|", det, "| callouts:", m.callouts, "| textes:", m.textes)
assert st == "ok" and m.callouts == 1 and m.diam_crees == 0 and m.textes == {}
assert "AddHoleCallout2" in det and "appel de perçage natif" in det

# B2) Outil indisponible -> repli cote Ø paramétrique (§83 : plus de
# littéral SetText(0) « G1/8 <HOLE-DEPTH> 19,46 » figé — la désignation
# ne se décompose pas autour de 8,8, la cote Ø reste dynamique nue)
m = FakeModel(avec_appel=False)
st, _p, _n, det = cp._pose_dimension(
    m, VUE, [(0, 0, 0)], 0, kind="thread", attendu_mm=8.8,
    texte_all="G1/8 <HOLE-DEPTH> 19,46", appel_percage=True)
print("B2:", st, "|", det, "| textes:", m.textes)
assert st == "ok" and m.callouts == 0 and m.diam_crees == 1
assert m.textes == {} and "texte de cote posé" not in det, (m.textes, det)
print("B appel de perçage / repli OK")

# ---------- C) DisplayAsLinear : Ø parasite (rainure §60/§61) ----------
class FakeDimP:
    def __init__(self, v_m, prefixe, settext_muette=False):
        self._v = v_m; self.prefixe = prefixe; self.DisplayAsLinear = False
        self.settext_muette = settext_muette; self.settext = []
    def GetDimension2(self, i): return types.SimpleNamespace(SystemValue=self._v)
    def GetText(self, idx): return self.prefixe if idx == 1 else None
    def SetText(self, idx, txt):
        self.settext.append((idx, txt))
        if not self.settext_muette and idx == 1:
            self.prefixe = txt

class FakeModelP:
    def __init__(self, dim):
        self.nb = 0; self.dim = dim
        self.Extension = FakeExt(self)
        self.SelectionManager = types.SimpleNamespace(GetSelectedObjectCount2=lambda m: self.nb)
    def ClearSelection2(self, a): self.nb = 0
    def ActivateView(self, nom): pass
    def AddHorizontalDimension2(self, x, y, z): return self.dim

dim = FakeDimP(0.010, "<MOD-DIAM>")
st, _p, _n, det = cp._pose_dimension(
    FakeModelP(dim), VUE, [(0, 0, 0), (10, 0, 0)], 0,
    kind="slot_width", attendu_mm=10.0)
print("C1:", st, "|", det, "| DisplayAsLinear:", dim.DisplayAsLinear)
assert st == "ok" and dim.DisplayAsLinear is True and dim.prefixe == ""
assert "Ø parasite retiré" in det

class FakeDimPBloque(FakeDimP):
    # DisplayAsLinear qui ne tient pas (setter muet) : le forçage
    # §63 doit échouer franchement et retomber sur le littéral relu.
    @property
    def DisplayAsLinear(self):
        return False
    @DisplayAsLinear.setter
    def DisplayAsLinear(self, v):
        pass

dim = FakeDimPBloque(0.010, "<MOD-DIAM>", settext_muette=True)
st, _p, _n, det = cp._pose_dimension(
    FakeModelP(dim), VUE, [(0, 0, 0), (10, 0, 0)], 0,
    kind="slot_width", attendu_mm=10.0)
print("C2:", st, "|", det)
assert st == "ok" and "NON retiré" in det
print("C DisplayAsLinear OK")

# ---------- D) Analyseur : formes appel natif / littéral / couple coupe ----------
p3 = json.load(open('/tmp/arena-coding-uploads/pièce test 3-6.json', encoding='utf-8'))
def _thread_dim(dd):
    for dim in dd['dimensions']:
        if dim.get('dimension_type_code') == 5 and abs(float(dim.get('system_value') or 0) * 1000 - 8.8) < 0.01:
            return dim
assert az.analyze_drawing(copy.deepcopy(p3))['findings'] == []
d_tok = copy.deepcopy(p3); _thread_dim(d_tok)['display_text_parts'] = {
    'prefix': '<MOD-DIAM>', 'suffix': None,
    'callout_above': '<hw-threaddesc> <HOLE-DEPTH> <hw-threaddepth>', 'callout_below': None}
f_tok = az.analyze_drawing(d_tok)['findings']
print("D jetons natifs:", [f['message'][:50] for f in f_tok])
assert f_tok == []
d_lit = copy.deepcopy(p3); _thread_dim(d_lit)['display_text_parts'] = {
    'prefix': 'G1/8 <HOLE-DEPTH> 19,46', 'suffix': None,
    'callout_above': None, 'callout_below': None}
assert az.analyze_drawing(d_lit)['findings'] == []
print("D littéral OK")

p2 = json.load(open('/tmp/arena-coding-uploads/pièce test 2-7.json', encoding='utf-8'))
base2 = [f['message'] for f in az.analyze_drawing(copy.deepcopy(p2))['findings']]
print("D base test2:", len(base2), "findings, dont M4:",
      [m[:45] for m in base2 if 'M4' in m])
src_dim = next(d for d in p2['dimensions'] if d.get('dimension_type_code') == 2)
d_sec = copy.deepcopy(p2)
d_diam = copy.deepcopy(src_dim)
d_diam['annotation_name'] = 'SECT_D'; d_diam['system_value'] = 0.0033
d_diam['display_text_parts'] = {'prefix': 'M4x0.7', 'suffix': None,
                                'callout_above': None, 'callout_below': None}
d_long = copy.deepcopy(src_dim)
d_long['annotation_name'] = 'SECT_L'; d_long['system_value'] = 0.008
d_long['display_text_parts'] = {'prefix': None, 'suffix': None,
                                'callout_above': None, 'callout_below': None}
d_sec['dimensions'] += [d_diam, d_long]
f_sec = [f['message'] for f in az.analyze_drawing(d_sec)['findings']]
print("D coupe mutée:", len(f_sec), "findings, dont M4:",
      [m[:45] for m in f_sec if 'M4' in m])
assert not any('M4' in m for m in f_sec), f_sec
print("D couple coupe Ø+longueur OK")
print("OK")
