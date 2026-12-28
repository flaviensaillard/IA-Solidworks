# -*- coding: utf-8 -*-
"""§87 (retour terrain §86) : variantes collapsées en projection
écartées, anti-bascule §85B (même entité exclue au 2e point d'une
paire), matcher ligne au critère feuille seul, tessellation par
paramètres quand GetTessPts est muet, dialogues d'appel plafonnés
par cote (holder), garde anti-dimension angulaire, bilan du
nettoyage de notes journalisé.
"""
import sys, os, time, types
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import cotation_pose as cp

cp._pause = lambda s=0.25: None
cp._active_vue = lambda m, n, force=False: False
cp.vers_feuille = lambda vue, p: (float(p[0]) / 1000.0, float(p[1]) / 1000.0)
cp._clear = lambda m: None
cp._hors_contour = lambda vue, pts: False
cp._nb_selectionnes = lambda m: 1

# ---------- a) filtre des paires collapsées en projection ----------
_vue87 = {"nom": "V"}
_coll = [(10.0, 0.0, 50.0), (10.0, 0.0, -50.0)]   # même point feuille (0.01, 0)
_bonne = [(0.0, 0.0, 0.0), (26.0, 0.0, 0.0)]
_out = cp._filtre_paires_collapsees87(_vue87, [_coll, _bonne])
assert _out == [_bonne], _out
# tout collapsé -> liste d'origine conservée
assert cp._filtre_paires_collapsees87(_vue87, [_coll]) == [_coll]
# singletons intacts
assert cp._filtre_paires_collapsees87(_vue87, [[(1.0, 2.0, 3.0)]]) == [[(1.0, 2.0, 3.0)]]
print("filtre paires collapsées §87 OK")

# ---------- b+c+d) matchers entité : anti-bascule, ligne feuille, tess paramètres ----------
_orig_ent, _orig_par, _orig_sel = cp._entites_vue85, cp._params_courbe85, cp._select_entite_objet85
_ent_c = object()
_cache_c = {"edges": [_ent_c], "verts": [], "silh": [], "params": {}, "tess": {}}
cp._entites_vue85 = lambda model, vue: _cache_c
cp._params_courbe85 = lambda ent, cache: ("circle", [0, 0, 0, 0, 0, 1, 0.013])
cp._select_entite_objet85 = lambda model, obj, ent, append: True
try:
    _vue_c = {"nom": "V", "objet": object()}
    _sortie = []
    _ok, _det = cp._selectionne_entite85(
        object(), _vue_c, (13.0, 0.0, 0.0), (0.013, 0.0),
        deadline=time.monotonic() + 30, _sortie_ent=_sortie)
    assert (_ok, _det) == (True, "cercle §85") and _sortie == [_ent_c], (_ok, _det, _sortie)
    # 2e point de la paire : même cercle exclu -> aucun candidat (pas de bascule)
    _ok, _det = cp._selectionne_entite85(
        object(), _vue_c, (-13.0, 0.0, 0.0), (-0.013, 0.0),
        deadline=time.monotonic() + 30, exclure={id(_ent_c)}, _sortie_ent=[])
    assert _ok is False and "aucun candidat" in _det, (_ok, _det)

    # ligne : pied modèle à 50 mm (profondeur) mais pied feuille exact -> acceptée
    _ent_l = object()
    _cache_l = {"edges": [_ent_l], "verts": [], "silh": [], "params": {}, "tess": {}}
    cp._entites_vue85 = lambda model, vue: _cache_l
    cp._params_courbe85 = lambda ent, cache: ("line", [0, 0, 0, 1, 0, 0])
    _ok, _det = cp._selectionne_entite85(
        object(), _vue_c, (10.0, 0.0, 50.0), (0.010, 0.0),
        deadline=time.monotonic() + 30)
    assert (_ok, _det) == (True, "ligne §85"), (_ok, _det)

    # tessellation de repli par paramètres (GetTessPts muet sur object())
    cp._params_courbe85 = lambda ent, cache: ("circle", [0, 0, 0, 0, 0, 1, 0.05])
    _cache_t = {"edges": [], "verts": [], "silh": [], "params": {}, "tess": {}}
    _pts_t = cp._tess_feuille85(_vue_c, object(), _cache_t)
    assert len(_pts_t) >= 70, len(_pts_t)
    assert any(abs(p[0] - 0.05) < 1e-9 and abs(p[1]) < 1e-9 for p in _pts_t), _pts_t[:3]
finally:
    cp._entites_vue85, cp._params_courbe85, cp._select_entite_objet85 = _orig_ent, _orig_par, _orig_sel
print("anti-bascule + ligne feuille + tess paramètres §87 OK")

# ---------- e) dialogues plafonnés par cote (holder) ----------
_appels87 = []
_orig = (cp._selectionne_entite85, cp._appel_percage, cp._cree_dimension)
cp._selectionne_entite85 = lambda *a, **k: (True, "ent")
cp._appel_percage = lambda model, pt: (_appels87.append(pt), None)[1]
cp._cree_dimension = lambda *a, **k: (True, "fake", 10.0, object())
try:
    _vue_d = {"nom": "V"}
    cp._NB_DLG87[0] = 2  # plafond atteint (autre appel de la même cote déjà passé)
    _st, _pts, _nb, _det = cp._pose_dimension(
        object(), _vue_d, [(0.0, 0.0, 0.0)], 0, kind="diameter",
        attendu_mm=10.0, appel_percage=True)
    assert _st == "ok" and _appels87 == [], (_st, _appels87)
    cp._NB_DLG87[0] = 0
    _st, _pts, _nb, _det = cp._pose_dimension(
        object(), _vue_d, [(0.0, 0.0, 0.0)], 0, kind="diameter",
        attendu_mm=10.0, appel_percage=True)
    assert _st == "ok" and len(_appels87) == 1, (_st, _appels87)  # None -> repli Ø classique
finally:
    cp._selectionne_entite85, cp._appel_percage, cp._cree_dimension = _orig
print("dialogues par cote §87 OK")

# ---------- f) garde anti-dimension angulaire ----------
class _Dim87:
    def __init__(self, type2, val_m):
        self.Type2 = type2
        self._v = val_m

    def GetDimension2(self, i):
        return types.SimpleNamespace(SystemValue=self._v)


class _Model87:
    def __init__(self, dim):
        self._dim = dim

    def AddDimension2(self, x, y, z):
        return self._dim


_suppr87 = []
_orig_sup = cp._supprime_dimension
cp._supprime_dimension = lambda model, dim: (_suppr87.append(dim), True)[1]
try:
    _ok87, _det87, _val87, _res87 = cp._cree_dimension(
        _Model87(_Dim87(3, 1.5708)), "overall", [(0.0, 0.0), (0.01, 0.0)], 0.0, 0.0)
    assert _ok87 is False and "angulaire" in _det87 and len(_suppr87) == 1, (_ok87, _det87)
    _ok87, _det87, _val87, _res87 = cp._cree_dimension(
        _Model87(_Dim87(12, 0.035)), "overall", [(0.0, 0.0), (0.01, 0.0)], 0.0, 0.0)
    assert _ok87 is True and abs(_val87 - 35.0) < 1e-9, (_ok87, _val87)
finally:
    cp._supprime_dimension = _orig_sup
print("garde angulaire §87 OK")

# ---------- g) nettoyage de notes : bilan énumération journalisé ----------
class _Spec87:
    def __init__(self, t):
        self._t = t

    def GetText(self):
        return self._t


class _An87:
    def __init__(self, nom, texte):
        self._n, self._t = nom, texte

    def GetNameForSelection(self):
        return self._n

    def GetSpecificAnnotation(self):
        return _Spec87(self._t)


_orig_n = (cp._vues_plan, cp._notes_objets_vue83, cp._cast)
cp._vues_plan = lambda model: ([{"nom": "V", "objet": object(), "outline_mm": None}], None)
cp._notes_objets_vue83 = lambda o: _notes87
cp._cast = lambda m, t: None
_notes87 = [_An87("N1", "UPE 140"), _An87("N1", "UPE 140"), _An87("N2", "Autre")]
try:
    _journal87 = []
    _suppr_n = cp._nettoie_notes_doublons(object(), "UPE 140", _journal87)
    assert _suppr_n == 0, _suppr_n
    _bilan = [l for l in _journal87 if "_notes §87" in l or "nettoyage notes" in l]
    assert _bilan and "3 note(s) énumérée(s)" in _bilan[0] and "1 au texte" in _bilan[0], _journal87
finally:
    cp._vues_plan, cp._notes_objets_vue83, cp._cast = _orig_n
print("bilan nettoyage notes §87 OK")

print("test_pose87 OK")
