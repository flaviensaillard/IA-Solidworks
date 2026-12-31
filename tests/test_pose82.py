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

print("test_pose82 OK")
