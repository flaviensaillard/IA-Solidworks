import sys, types
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import cotation_pose as cp
cp._pause = lambda s=0.25: None

VUE = {"nom": "Vue test", "mtv": [1, 0, 0, 0, 1, 0, 0, 0, 1, 0.2, 0.2, 0.0, 1.0],
       "mtv_directe": True, "dir": (0.0, 0.0, 1.0),
       "outline_mm": (0.0, 0.0, 500.0, 500.0), "vue_xform": [0, 0, 1]}

class FakeDim:
    def __init__(self, v_m, prefixe):
        self._v = v_m; self.prefixe = prefixe; self.settext = []
    def GetDimension2(self, i): return types.SimpleNamespace(SystemValue=self._v)
    def GetText(self, idx): return self.prefixe if idx == 1 else None
    def SetText(self, idx, txt):
        self.settext.append((idx, txt))
        if idx == 1: self.prefixe = txt

class FakeExt:
    def __init__(self, m): self.m = m
    def SelectByID2(self, *a):
        self.m.nb += 1
        return True
    def DeleteSelection2(self, opt): return True

class FakeModel:
    def __init__(self, prefixe, valeur_mm):
        self.nb = 0; self.dim = FakeDim(valeur_mm / 1000.0, prefixe)
        self.Extension = FakeExt(self)
        self.SelectionManager = types.SimpleNamespace(GetSelectedObjectCount2=lambda m: self.nb)
    def ClearSelection2(self, a): self.nb = 0
    def ActivateView(self, nom): pass
    def AddHorizontalDimension2(self, x, y, z): return self.dim
    def AddVerticalDimension2(self, x, y, z): return self.dim
    def AddRadialDimension2(self, x, y, z): return self.dim

# 1) Rainure : préfixe Ø parasite (<MOD-DIAM>) retiré (DisplayAsLinear §61)
m = FakeModel("<MOD-DIAM>", 10.0)
st, _pts, _nb, det = cp._pose_dimension(
    m, VUE, [(0, 0, 0), (10, 0, 0)], 0, kind="slot_width", attendu_mm=10.0)
print("slot:", st, "|", det, "| settext:", m.dim.settext)
assert st == "ok" and m.dim.prefixe == "" and "parasite" in det
assert (1, "") in m.dim.settext

# 2) Rainure sans préfixe : rien à retirer, aucun SetText
m = FakeModel("", 10.0)
st, _pts, _nb, det = cp._pose_dimension(
    m, VUE, [(0, 0, 0), (10, 0, 0)], 0, kind="slot_width", attendu_mm=10.0)
print("slot propre:", st, "|", det, "| settext:", m.dim.settext)
assert st == "ok" and m.dim.settext == [] and "parasite" not in det

# 3) Rayon : le préfixe « R » n'est jamais touché (kind hors liste)
m = FakeModel("R", 5.0)
st, _pts, _nb, det = cp._pose_dimension(
    m, VUE, [(0, 0, 0)], 0, kind="radius", attendu_mm=5.0)
print("rayon:", st, "|", det, "| settext:", m.dim.settext)
assert st == "ok" and m.dim.settext == [] and m.dim.prefixe == "R"

print("OK")
