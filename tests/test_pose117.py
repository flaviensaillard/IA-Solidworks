# -*- coding: utf-8 -*-
"""§117 BASE SAINE (demande utilisateur terrain test2 post-§116 :
« en repartant propre, les cotes déjà présentes sont enlevées —
très bien — mais les cotes insérées, c'est n'importe quoi ; il
faut repartir de bases saines »).

Diagnostic : même sur feuille vierge, AutoDimension (§88/§92)
impose ses chaînes baseline toutes vues — radiales en coupe,
doublons inter-vues, cotes illisibles — et les §§109-115 ont
passé sept runs à supprimer/corriger ses dégâts sans jamais y
arriver sur la pièce tournée test2. La base saine existante est
la pose déterministe du planner (Cotation 2 d'origine §71,
validée test1 « cotation parfaite » §107) : chaque cote est
choisie sur les entités de la vue, sa valeur est relue, et elle
est retirée si elle est fausse.

§117 rebase donc tout :
- Cotation 1 (`--planner-seul`, alias déprécié `--natif-seul`
  routé vers la même branche) = planner déterministe SEUL,
  spike_autodim=False, sans nettoyage RD (filet §71) ;
- Cotation 2 = planner seul par défaut + nettoyage RD §70 ;
  AutoDimension seulement en opt-in explicite
  ALICE_SPIKE_AUTODIM=1 (pipeline §92 de poser_cotes) ;
- Cotation 3 inchangée (l'outil `autodimension` reste à la
  demande explicite du LLM) ;
- `_natif_seul99` n'est plus appelé par aucune interface
  (conservée pour référence/tests des mini-plans §§105-113) ;
- « Repartir propre » §116 inchangé, toujours explicite.
"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import cotation_pose as cp

cp._pause = lambda s=0.25: None

# ---------- a) défaut env : inactif sauf « 1 » exact ----------
_anc117 = os.environ.pop("ALICE_SPIKE_AUTODIM", None)
try:
    assert cp._spike_defaut92() is False            # non défini -> sain
    os.environ["ALICE_SPIKE_AUTODIM"] = "1"
    assert cp._spike_defaut92() is True             # opt-in explicite
    for _v117 in ("0", "oui", "vrai", ""):
        os.environ["ALICE_SPIKE_AUTODIM"] = _v117
        assert cp._spike_defaut92() is False, _v117
finally:
    if _anc117 is None:
        os.environ.pop("ALICE_SPIKE_AUTODIM", None)
    else:
        os.environ["ALICE_SPIKE_AUTODIM"] = _anc117
print("défaut spike §117 (opt-in seul) OK")

# ---------- b) branchements sources (main + GUI) ----------
_rac117 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_src117 = open(os.path.join(_rac117, "cotation_pose.py"), encoding="utf-8").read()
_app117 = open(os.path.join(_rac117, "alice_app.py"), encoding="utf-8").read()
_i117 = _src117.find("elif _mode_planner117:")
assert _i117 > 0, "branche Cotation 1 §117 introuvable"
_seg117 = _src117[_i117:_i117 + 1200]
assert "spike_autodim=False" in _seg117, _seg117[:600]
assert "_natif_seul99" not in _seg117, _seg117[:600]
assert "[base saine §117]" in _seg117, _seg117[:600]
assert "_natif_seul99(doc, vues_ok, plan, journal" not in _src117
assert '"--planner-seul"' in _app117 and '"--natif-seul"' not in _app117
assert "spike_autodim=_spike_defaut92())" in _src117  # Cotation 2 : défaut désormais False
assert "ALICE_SPIKE_AUTODIM" in _src117
print("branchements §117 OK")

# ---------- c) comportement : spike False n'appelle jamais le natif ----------
_appels117 = []
_orig117 = (cp._spike_autodim88, cp._importe_model_items85, cp._supprime_redondantes92)
cp._spike_autodim88 = lambda m, v, j: (_appels117.append("spike"), 0)[1]
cp._importe_model_items85 = lambda m, v, j: []
cp._supprime_redondantes92 = lambda m, v, p, j, phase: (_appels117.append("suppr"), 0)[1]
try:
    _j117 = []
    cp.poser_cotes(object(), [], {"dimensions": []}, {}, [0.0, 0.0, 0.0],
                   [1.0, 1.0, 1.0], _j117, spike_autodim=False)
    assert _appels117 == [], _appels117        # base saine : zéro AutoDimension
    cp.poser_cotes(object(), [], {"dimensions": []}, {}, [0.0, 0.0, 0.0],
                   [1.0, 1.0, 1.0], _j117, spike_autodim=True)
    assert _appels117 == ["spike", "suppr"], _appels117  # opt-in §92 inchangé
finally:
    cp._spike_autodim88, cp._importe_model_items85, cp._supprime_redondantes92 = _orig117
print("pose planner seule §117 OK (opt-in §92 conservé)")
print("OK")
