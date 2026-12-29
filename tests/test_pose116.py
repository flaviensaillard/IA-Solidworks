# -*- coding: utf-8 -*-
"""§116 : REPARTIR PROPRE (demande utilisateur : « sur le plan ça
devient n'importe quoi, il faut repartir sur des bases saines »).
Les runs répétés sur un plan déjà coté accumulaient orphelines
(notes §113) et doublons (chanfreins §114) que les règles par
valeurs ne rattrapent pas. `_nettoie_tout116` efface TOUTES les
cotes (GetDisplayDimensions) et notes de vues (GetAnnotations
type note) avant cotation ; le cartouche n'est jamais touché.
Option GUI « Repartir propre » -> flag CLI `--repartir-propre`,
tous modes (1/2/3)."""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import cotation_pose as cp

cp._pause = lambda s=0.25: None


class _FakeAnn116:
    def GetType(self):
        return 6


class _FakeVue116:
    def __init__(self, dims, anns):
        self._dims = dims; self._anns = anns
    def GetDisplayDimensions(self):
        return list(self._dims)
    def GetAnnotations(self):
        return list(self._anns)
    def GetNotes(self):
        return []


_suppr_dims116 = []
_suppr_anns116 = []
_orig116 = (cp._supprime_dimension, cp._supprime_annotation, cp._active_vue)


def _fake_suppr_dim(model, disp):
    _suppr_dims116.append(disp)
    return disp != "KO"


def _fake_suppr_ann(model, an):
    _suppr_anns116.append(an)
    return True


try:
    cp._supprime_dimension = _fake_suppr_dim
    cp._supprime_annotation = _fake_suppr_ann
    cp._active_vue = lambda *a, **k: True
    _ann1, _ann2 = _FakeAnn116(), _FakeAnn116()
    _vues116 = [
        {"nom": "Vue de mise en plan2",
         "objet": _FakeVue116(["D1", "D2"], [_ann1])},
        {"nom": "Vue en coupe A-A",
         "objet": _FakeVue116(["D3", "KO"], [_ann2])},
        {"nom": "Fantôme sans objet", "objet": None},
    ]
    _j116 = []
    _tot116 = cp._nettoie_tout116(object(), _vues116, _j116)
    print(_j116)
    # 3 cotes supprimées (le « KO » échoue), 2 notes supprimées.
    assert _tot116 == 5, _tot116
    assert _suppr_dims116 == ["D1", "D2", "D3", "KO"], _suppr_dims116
    assert _suppr_anns116 == [_ann1, _ann2], _suppr_anns116
    assert any("[repartir propre §116] « Vue de mise en plan2 » : 2 cote(s) + 1 note(s)" in _l for _l in _j116), _j116
    assert any("feuille vierge : 3 cote(s) et 2 note(s) supprimée(s) ; 1 échec(s)" in _l for _l in _j116), _j116
finally:
    cp._supprime_dimension, cp._supprime_annotation, cp._active_vue = _orig116
print("nettoyage complet §116 OK")
print("OK")
