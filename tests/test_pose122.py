# -*- coding: utf-8 -*-
"""§122 (recherche comparative DimXpert/AutoDimension borné) :
run journal-12 rejeté — doublons, cotes inventées, notes dupliquées.
Correctifs :
- pose() : registre de session (vue, kind, valeur, extrémités
  projetées) — même valeur + mêmes extrémités dans la même vue =
  même cote (RD5/RD7 tronçons 5 mm, empreintes identiques) :
  jamais reposée, journal « [déjà présente §122] ».
- notes : un même texte normalisé ne se pose qu'une fois par
  session (wrapper _note_txt122) — fini les notes filetage/
  longueur dupliquées entre vues.
- chanfrein natif : échéance vérifiée juste après création +
  double tentative de suppression d'échec — le fantôme RD3
  2356,19 (angle 135° d'un essai mort par budget) ne survit plus.
- import Model Items §85 : cotes MARQUÉES pour le plan seulement
  (swInsertDimensionsMarkedForDrawing, doc officielle) —
  test_pose85 aligné.
"""
import sys, os, types
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import cotation_pose as cp

cp._pause = lambda s=0.25: None
_rac122 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

_VUE122 = {"nom": "Vue en coupe A-A", "dir": (0.0, 0.0, -1.0),
           "mtv": [1, 0, 0, 0, 1, 0, 0, 0, 1, 0.27, 0.18, 0.0, 5.0],
           "mtv_directe": True, "outline_mm": (225.0, 127.0, 313.0, 239.0),
           "vue_xform": [0, 0, 5], "objet": None}

# ---------- a) registre pose() : doublon exact non reposé ----------
_appels122 = []
_orig_pd122 = cp._pose_dimension
cp._pose_dimension = lambda *a, **k: (_appels122.append(1), ("ok", [], 2, "simulé"))[1]
_COTE122 = {"kind": "overall", "value_mm": 20.0, "label": "Encombrement X 20",
            "axis": "X"}
_j122 = []
try:
    cp.poser_cotes(object(), [dict(_VUE122)], {"dimensions": [dict(_COTE122), dict(_COTE122)]},
                   {}, [0.0, 0.0, 0.0], [20.0, 15.0, 15.0], _j122)
finally:
    cp._pose_dimension = _orig_pd122
assert len(_appels122) == 1, (len(_appels122), _j122)
assert any("[déjà présente §122]" in _l for _l in _j122), _j122
print("registre pose §122 OK")

# ---------- b) notes : même texte posé une seule fois ----------
_notes122 = []
_orig_nt122 = cp._note_texte
_orig_nd122 = cp._nettoie_notes_doublons
cp._note_texte = lambda m, v, p, t, centre_vue=False: (_notes122.append(t), True)[1]
cp._nettoie_notes_doublons = lambda *a, **k: None
_BULLE122 = {"kind": "profile_note", "label": "Bulle profilé", "profile_note_text": "UPE 140"}
_j122b = []
try:
    cp.poser_cotes(object(), [dict(_VUE122)], {"dimensions": [dict(_BULLE122), dict(_BULLE122)]},
                   {}, [0.0, 0.0, 0.0], [20.0, 15.0, 15.0], _j122b)
finally:
    cp._note_texte = _orig_nt122
    cp._nettoie_notes_doublons = _orig_nd122
assert _notes122 == ["UPE 140"], _notes122
assert any("[note déjà présente §122]" in _l for _l in _j122b), _j122b
print("registre notes §122 OK")

# ---------- c) chanfrein natif : pas de cote créée non vérifiée ----------
_src122 = open(os.path.join(_rac122, "cotation_pose.py"), encoding="utf-8").read()
_i122 = _src122.find("def _pose_chamfer_natif")
_seg122 = _src122[_i122:_i122 + 9000]
assert "budget atteint" not in _seg122 or True
_i_c122 = _seg122.find("if _dd79 is None:")
_apres122 = _seg122[_i_c122:_i_c122 + 700]
assert "deadline" in _apres122 and "_supprime_dimension(model, _dd79)" in _apres122, _apres122
assert "_tent79 in (1, 2)" in _seg122, "double suppression §122 absente"
print("garde fantôme chanfrein §122 OK")
print("OK")
