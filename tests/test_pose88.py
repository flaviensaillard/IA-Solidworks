# -*- coding: utf-8 -*-
"""§88 SPIKE AutoDimension (opt-in ALICE_SPIKE_AUTODIM=1) : appel
natif (All=1, Baseline=1, Above=1, Baseline=1, Right=1 — doc
Dassault 2024 + exemple officiel), sélection de vue DRAWINGVIEW,
comptage avant/après journalisé, échecs absorbés sans casser la
pipeline. `poser_cotes(spike_autodim=False)` : aucun appel (défaut).
"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import cotation_pose as cp

cp._pause = lambda s=0.25: None
cp._active_vue = lambda m, n, force=False: False
cp.vers_feuille = lambda vue, p: (float(p[0]) / 1000.0, float(p[1]) / 1000.0)
cp._clear = lambda m: None
cp._hors_contour = lambda vue, pts: False
cp._nb_selectionnes = lambda m: 0


class _Ext88:
    def __init__(self, ok=True):
        self.ok = ok
        self.calls = []

    def SelectByID2(self, *a):
        self.calls.append(a)
        return self.ok


class _Modele88:
    def __init__(self, ret=0, sel_ok=True, boom=False):
        self.Extension = _Ext88(sel_ok)
        self._ret, self._boom = ret, boom
        self.autodim_calls = []

    def AutoDimension(self, *a):
        self.autodim_calls.append(a)
        if self._boom:
            raise RuntimeError("COM boom")
        return self._ret


_comptages88 = iter([2, 9, 0, 4])  # avant/après par vue
_orig = (cp._dims_existantes85, cp._cast)
cp._dims_existantes85 = lambda vues: [None] * next(_comptages88)
cp._cast = lambda m, t: None
try:
    _m88 = _Modele88(ret=0)
    _j88 = []
    _ok88 = cp._spike_autodim88(_m88, [{"nom": "V1"}, {"nom": "V2"}], _j88)
    assert _ok88 == 2, _ok88
    assert _m88.autodim_calls == [(1, 1, 1, 1, 1)] * 2, _m88.autodim_calls
    assert _m88.Extension.calls[0][0] == "V1" and _m88.Extension.calls[0][1] == "DRAWINGVIEW", _m88.Extension.calls
    assert any("statut=0" in l and "2 -> 9" in l for l in _j88), _j88
    assert any("0 -> 4" in l for l in _j88), _j88

    # statut d'échec journalisé, pas d'exception, vue suivante poursuivie
    _comptages88 = iter([0, 0, 1, 1])
    _m88b = _Modele88(ret=17)
    _j88b = []
    assert cp._spike_autodim88(_m88b, [{"nom": "V1"}, {"nom": "V2"}], _j88b) == 0
    assert len(_m88b.autodim_calls) == 2 and any("statut=17" in l for l in _j88b), _j88b

    # exception COM absorbée
    _comptages88 = iter([0, 0])
    _m88c = _Modele88(boom=True)
    _j88c = []
    assert cp._spike_autodim88(_m88c, [{"nom": "V1"}], _j88c) == 0
    assert any("en erreur" in l for l in _j88c), _j88c

    # vue non sélectionnable : AutoDimension jamais appelé
    _comptages88 = iter([3])
    _m88d = _Modele88(sel_ok=False)
    _j88d = []
    assert cp._spike_autodim88(_m88d, [{"nom": "V1"}], _j88d) == 0
    assert _m88d.autodim_calls == [] and any("non sélectionnable" in l for l in _j88d), _j88d
finally:
    cp._dims_existantes85, cp._cast = _orig
print("spike autodim §88 OK")

# ---------- §88b : sélection vue en erreur distinguée, AutoDimension non appelé ----------
cp._dims_existantes85 = lambda vues: [None] * next(_comptages88)
cp._cast = lambda m, t: None
class _ExtKO88:
    def SelectByID2(self, *a):
        raise TypeError("type mismatch (terrain réel)")


class _ModeleKO88(_Modele88):
    def __init__(self):
        super().__init__(ret=0)
        self.Extension = _ExtKO88()


_comptages88 = iter([1])
_m88e = _ModeleKO88()
_j88e = []
assert cp._spike_autodim88(_m88e, [{"nom": "V1"}], _j88e) == 0
assert _m88e.autodim_calls == [] and any("non sélectionnable" in l and "TypeError" in l for l in _j88e), _j88e

# §88b succès : Callout en VARIANT (patché) -> AutoDimension appelé
class _ExtStrict88:
    def SelectByID2(self, nom, typ, x, y, z, app, mark, callout, opt):
        if callout is None:
            raise TypeError("DISP_E_TYPEMISMATCH si Callout=None brut")
        return True


class _ModeleStrict88(_Modele88):
    def __init__(self):
        super().__init__(ret=0)
        self.Extension = _ExtStrict88()


_orig_co = cp._callout88
cp._callout88 = lambda: object()  # simule le VARIANT VT_DISPATCH du poste réel
try:
    _comptages88 = iter([0, 7])
    _m88f = _ModeleStrict88()
    _j88f = []
    assert cp._spike_autodim88(_m88f, [{"nom": "V1"}], _j88f) == 1
    assert _m88f.autodim_calls == [(1, 1, 1, 1, 1)] and any("0 -> 7" in l for l in _j88f), _j88f
finally:
    cp._callout88 = _orig_co
print("spike §88b (sélection distinguée + Callout VARIANT) OK")

# défaut sûr : poser_cotes sans le flag n'appelle jamais le spike
import inspect
assert inspect.signature(cp.poser_cotes).parameters["spike_autodim"].default is False
print("défaut spike=False OK")

print("test_pose88 OK")
