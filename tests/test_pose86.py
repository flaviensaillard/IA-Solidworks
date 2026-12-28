# -*- coding: utf-8 -*-
"""§86 (retour terrain B+C) : échéance dans les matchers, Ø littéral
normalisé en <MOD-DIAM>, clé de dédup des notes par nom seul,
consommation pool croisée overall, exemption profilé conditionnée à
la note réellement présente.

Simulé : _params_courbe85 lent + échéance courte -> « budget §85 » ;
FakeDim préfixe « Ø » seul -> SetText(1, "<MOD-DIAM>") ; analyze_drawing
sur données minimales avec/sans note de désignation.
"""
import sys, os, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import cotation_pose as cp

cp._pause = lambda s=0.25: None
cp._active_vue = lambda m, n, force=False: False
cp.vers_feuille = lambda vue, p: (float(p[0]) / 1000.0, float(p[1]) / 1000.0)
cp._clear = lambda m: None
cp._hors_contour = lambda vue, pts: False
cp._nb_selectionnes = lambda m: 0

# ---------- a) échéance atteinte EN PLEIN matcher -> « budget §85 » ----------
_cache86 = {"edges": [object(), object(), object()], "verts": [], "silh": []}
_orig_ent, _orig_par = cp._entites_vue85, cp._params_courbe85
cp._entites_vue85 = lambda model, vue: _cache86


def _params_lent(ent, cache):
    time.sleep(0.06)
    return "line", ((0.0, 0.0, 0.0), (0.0, 0.0, 0.0))
cp._params_courbe85 = _params_lent
try:
    _vue86 = {"nom": "V", "objet": object()}
    _ok, _det = cp._selectionne_entite85(
        object(), _vue86, (0.0, 0.0, 0.0), (0.0, 0.0),
        deadline=time.monotonic() + 0.09)  # entrée OK, 2e arête trop tard
    assert (_ok, _det) == (False, "budget §85"), (_ok, _det)
    # échéance déjà dépassée à l'entrée : même verdict, aucun matcher
    _ok, _det = cp._selectionne_entite85(
        object(), _vue86, (0.0, 0.0, 0.0), (0.0, 0.0),
        deadline=time.monotonic() - 1.0)
    assert (_ok, _det) == (False, "budget §85"), (_ok, _det)
finally:
    cp._entites_vue85, cp._params_courbe85 = _orig_ent, _orig_par
print("budget en plein matcher §86 OK")

# ---------- b) Ø littéral seul -> jeton <MOD-DIAM> (terrain test2 ØØ) ----------
class _FakeDim86:
    def __init__(self, prefixe):
        self.parts = {0: "", 1: prefixe, 2: ""}
        self.settext = []

    def GetText(self, i):
        return self.parts.get(i, "")

    def SetText(self, i, t):
        self.settext.append((i, t))
        self.parts[i] = t


_fd = _FakeDim86("Ø")
_det = cp._verifie_diam_unique(_fd, 4.4)
assert _fd.parts[1] == "<MOD-DIAM>", _fd.parts
assert cp._nb_diam_rendus(_fd.parts[1]) == 1
assert "normalisé" in _det, _det
# jeton déjà seul : silence, aucun SetText
_fd = _FakeDim86("<MOD-DIAM>")
assert cp._verifie_diam_unique(_fd, 10.0) == "" and _fd.settext == []
print("Ø littéral normalisé §86 OK")

# ---------- c) clé de dédup des notes : nom seul ----------
class _An86:
    def __init__(self, nom):
        self._n = nom

    def GetNameForSelection(self):
        return self._n

    def GetPosition(self):
        return (0.1, 0.2, 0.0)


assert cp._cle_annotation86 if hasattr(cp, "_cle_annotation86") else True
assert cp._cle_annotation83(_An86("Note1"), "UPE 140") == ("n", "Note1")
assert cp._cle_annotation83(_An86(""), "UPE 140") is None  # jamais (« p », position)
assert cp._cle_annotation83(_An86(None), "UPE 140") is None
print("clé note par nom seul §86 OK")

# ---------- d) pool : consommation croisée overall seulement ----------
_pool = [["diam", 100.0, "V1"], ["lin", 50.0, "V2"]]
# overall linéaire 100 trouve l'importé Ø100 (classe diam)
_e = cp._pool_pour_cote85(_pool, {"kind": "overall"}, "lin", 100.0)
assert _e is not None and _e[0] == "diam", _e
# overall ∅50 : classe diam cherchée, importé lin 50 consommé en croisé
_pool += [["lin", 50.0, "V3"]]
_e = cp._pool_pour_cote85(_pool, {"kind": "overall", "texte_all": "Ø50"}, "diam", 50.0)
assert _e is not None and _e[0] == "lin", _e
# non-overall : pas de croisement
_pool2 = [["diam", 30.0, "V1"]]
assert cp._pool_pour_cote85(_pool2, {"kind": "position"}, "lin", 30.0) is None
assert _pool2 == [["diam", 30.0, "V1"]]  # rien consommé
print("pool croisé overall §86 OK")

# ---------- e) exemption profilé conditionnée à la note (§83->§86) ----------
import analyze_drawing as az


def _donnees(note_presente):
    _ann = ([{"annotation_type_code": 7,
              "text_reads": [{"text": "UPE 140"}]}] if note_presente else [])
    return {
        "dimensions": [],
        "notes": ([{"text": "UPE 140", "view": "Vue1"}] if note_presente else []),
        "annotation_view_evidence": [{"annotations": _ann}],
        "model_geometry_evidence": {
            "profile_names": ["UPE 140"],
            "bounding_box": {"size_xyz_mm": [300.0, 140.0, 70.0],
                             "size_sorted_desc_mm": [300.0, 140.0, 70.0]},
            "cylindrical_faces": [],
        },
    }


_rep = az.analyze_drawing(_donnees(False))
_regles = [f.get("rule") for f in _rep["findings"]]
assert "PROFILE_NAME_MISSING" in _regles, _regles
assert "BBOX_DIM_MISSING" in _regles, _regles  # §86 : plus d'exemption sans note

_rep = az.analyze_drawing(_donnees(True))
_regles = [f.get("rule") for f in _rep["findings"]]
assert "PROFILE_NAME_MISSING" not in _regles, _regles
assert "BBOX_DIM_MISSING" not in _regles, _regles  # §83 : note présente -> section couverte
print("exemption profilé conditionnelle §86 OK")

print("test_pose86 OK")
