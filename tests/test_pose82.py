# -*- coding: utf-8 -*-
"""§82 — sélection de dossier NON récursive (demande utilisateur) :

quand l'utilisateur choisit un dossier dans Alice (« Dossier… »),
l'analyse, les cotations de lot (Cotation 1/2) et l'export PNG ne
prennent en compte QUE les .SLDDRW directement dans ce dossier ;
les sous-dossiers (et leur contenu, à toute profondeur) sont
ignorés. Avant §82, lister_plans_dossier était récursif (§69).

La fonction est extraite de alice_app.py par AST (pas de tkinter
en sandbox), comme test_pose69 §4.
"""
import ast
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

_src = Path(__file__).resolve().parent.parent / "alice_app.py"
_arbre = ast.parse(_src.read_text(encoding="utf-8"))
_fn = next(n for n in _arbre.body if isinstance(n, ast.FunctionDef)
           and n.name == "lister_plans_dossier")
_ns = {"Path": Path}
exec(compile(ast.Module(body=[_fn], type_ignores=[]), str(_src), "exec"), _ns)
_lister = _ns["lister_plans_dossier"]

with tempfile.TemporaryDirectory() as _tmp:
    _rac = Path(_tmp)
    # Plans au premier niveau : retenus (tri par nom, casse libre).
    (_rac / "b.SLDDRW").write_bytes(b"x")
    (_rac / "A.slddrw").write_bytes(b"x")
    # Exclus : temporaire SW, autre extension.
    (_rac / "~$b.SLDDRW").write_bytes(b"x")
    (_rac / "note.txt").write_bytes(b"x")
    # Exclus §82 : tout ce qui est dans un sous-dossier, quelle que
    # soit la profondeur — y compris un dossier nommé « *.SLDDRW ».
    (_rac / "sous").mkdir()
    (_rac / "sous" / "c.SLDDRW").write_bytes(b"x")
    (_rac / "sous" / "profond").mkdir()
    (_rac / "sous" / "profond" / "d.SLDDRW").write_bytes(b"x")
    (_rac / "dossier.SLDDRW").mkdir()
    (_rac / "dossier.SLDDRW" / "e.SLDDRW").write_bytes(b"x")

    _noms = [p.name for p in _lister(_rac)]
    assert _noms == ["A.slddrw", "b.SLDDRW"], _noms
    print("premier niveau seul retenu, sous-dossiers ignorés OK :", _noms)

    # Dossier ne contenant que des sous-dossiers -> liste vide
    # (Alice affiche alors « Aucun fichier .SLDDRW trouvé »).
    _vide = _rac / "que_sous"
    _vide.mkdir()
    (_vide / "s").mkdir()
    (_vide / "s" / "f.SLDDRW").write_bytes(b"x")
    assert _lister(_vide) == []
    # Dossier vide / inexistant -> liste vide, jamais d'exception.
    assert _lister(_rac / "n_existe_pas") == []
    print("dossier sans plan au premier niveau -> vide OK")

# Le sélecteur de dossier d'Alice passe bien par cette liste unique
# (analyse, Cotation 1/2 et PNG consomment selected_files construit ici).
_src_txt = _src.read_text(encoding="utf-8")
assert "files = lister_plans_dossier(folder)" in _src_txt
assert "sous-dossiers ignorés" in _src_txt
print("sélecteur « Dossier… » branché sur la liste non récursive OK")

# §277+§300 : case « Effacer toutes les cotes et bulles existantes
# avant la cotation » (flag --purge-cotes au sous-processus) et
# bouton d'export PDF+DXF+STEP (mode --alice-export, un plan par appel).
assert "Effacer toutes les cotes et bulles existantes avant la cotation" in _src_txt
assert '"--purge-cotes"' in _src_txt
assert "--alice-export" in _src_txt
assert 'text="Exporter"' in _src_txt  # §286 : bouton générique + cases de formats
assert "_fmt286" in _src_txt  # §286 : cases de formats à côté du bouton
assert "--formats=" in _src_txt  # §286 : flag transmis au sous-processus
assert "Exporter PDF + DXF + STEP" not in _src_txt  # §286 : ancien libellé mort
assert "def _run_export" in _src_txt
print("§277 : case purge + bouton export branchés OK")

# §307 : campagne multi-pièces — bilan compact par pièce
# (raw_json/bilan_campagne.txt, écrit au fil de l'eau) : le résumé
# extrait les marqueurs stables du journal, le statut vient du code
# retour / timeout, un échec n'interrompt jamais la campagne.
_fn307 = next(n for n in _arbre.body if isinstance(n, ast.FunctionDef)
              and n.name == "_resume_campagne")
_ns307 = {}
exec(compile(ast.Module(body=[_fn307], type_ignores=[]), str(_src), "exec"), _ns307)
_resume307 = _ns307["_resume_campagne"]

_j_ok = [
    "[dimxpert maison] §248 : 9 cote(s) gardée(s), 19 supprimée(s) (regle)",
    "[dimxpert maison] §296 bulle profilé posée « UPE 140 » dans « Vue 1 »",
    "[dimxpert maison] §296 : 1 bulle(s) profilé(s) posée(s)",
    "[dimxpert maison] §303 attache chanfrein X ILLISIBLE : blah",
    "[dimxpert maison] terminé : 9/9 cote(s) posée(s)",
]
_r_ok = _resume307("pièce test 1.SLDDRW", _j_ok, 0, False, 83.4)
assert _r_ok.startswith("[OK] pièce test 1.SLDDRW — 83s"), _r_ok
assert "9/9 cotes" in _r_ok and "§248 9/19" in _r_ok and "bulle(s) 1" in _r_ok, _r_ok
assert "ILLISIBLE 1" in _r_ok and "non posée 0" in _r_ok, _r_ok

_j_ko = [
    "[dimxpert maison] démarrage",
    "Traceback (most recent call last):",
    "UnicodeEncodeError: 'charmap' codec can't encode character",
]
_r_ko = _resume307("pièce X.SLDDRW", _j_ko, 1, False, 12.0)
assert _r_ko.startswith("[ÉCHEC(1)]"), _r_ko
assert "⚠ Traceback" in _r_ko and "UnicodeEncodeError" in _r_ko, _r_ko

_r_to = _resume307("pièce Y.SLDDRW", ["Cotation interrompue (délai dépassé)."],
                   None, True, 900.0)
assert _r_to.startswith("[TIMEOUT] pièce Y.SLDDRW — 900s"), _r_to

_r_err = _resume307("pièce Z.SLDDRW", [], None, False, 0.5, "Permission denied")
assert _r_err.startswith("[ERREUR]") and "Permission denied" in _r_err, _r_err

_r_vide = _resume307("pièce W.SLDDRW", [], 0)
assert _r_vide.startswith("[OK]") and "ILLISIBLE 0" in _r_vide, _r_vide

assert "bilan_campagne.txt" in _src_txt and "_ecrit_bilan307" in _src_txt
assert "Campagne {_nok307}" in _src_txt or "Campagne " in _src_txt
print("§307 : bilan de campagne compact + incrémental OK")

print("test_pose82 OK")
