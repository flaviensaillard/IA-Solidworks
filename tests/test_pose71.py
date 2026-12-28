"""§71 — deux boutons de cotation distincts, sans casser l'existant :

- « Cotation 1 » : méthode historique (§65–§69) — extraction → plan →
  pose → analyse, AUCUN nettoyage ;
- « Cotation 2 » : même chaîne + nettoyage des doublons désignés
  (§70) puis ré-analyse.
Vérification structurelle par AST (pas de tkinter en sandbox).
"""
import ast, os, sys
_RAC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_src = open(os.path.join(_RAC, "alice_app.py"), encoding="utf-8").read()
_arbre = ast.parse(_src)

# Les deux boutons existent, avec le mode passe en argument.
_btns = {}
for _n in ast.walk(_arbre):
    if isinstance(_n, ast.Call) and getattr(_n.func, "attr", "") == "CTkButton":
        _kw = {k.arg: k.value for k in _n.keywords}
        _txt = _kw.get("text")
        if isinstance(_txt, ast.Constant) and _txt.value in ("Cotation 1", "Cotation 2"):
            _cmd = _kw.get("command")
            _mode = None
            if isinstance(_cmd, ast.Lambda) and isinstance(_cmd.body, ast.Call):
                for _a in _cmd.body.args:
                    if isinstance(_a, ast.Constant):
                        _mode = _a.value
            _btns[_txt.value] = _mode
assert _btns == {"Cotation 1": 1, "Cotation 2": 2}, _btns
print("boutons Cotation 1/2 OK :", _btns)

# _start_cotation(mode=2) mémorise le mode (§78 : défaut Cotation 2).
_fn = next(n for n in ast.walk(_arbre)
           if isinstance(n, ast.FunctionDef) and n.name == "_start_cotation")
_args = [a.arg for a in _fn.args.args]
assert _args == ["self", "mode"], _args
_dflt = _fn.args.defaults[-1]
assert isinstance(_dflt, ast.Constant) and _dflt.value == 2, ast.dump(_dflt)
print("_start_cotation(mode=2) OK")

# Le nettoyage (§70) n'est déclenché qu'en mode 2 dans _run_cotation.
_seg = _src[_src.index("    def _run_cotation(self) -> None:"):]
assert "mode_cotation = getattr(self, \"cotation_mode\", 2) if getattr(self, \"cotation_mode\", 2) in (1, 2, 3) else 2" in _seg  # §78 repli = 2, §93 : mode 3 IA libre
assert "if _cibles70 and mode_cotation == 2:" in _seg
# Aucune ancienne référence au libellé unique ni à l'ancien appel sans mode.
assert 'command=self._start_cotation,' not in _src
assert 'text="Coter le plan"' not in _src
assert 'text=f"Coter le dossier' not in _src
print("nettoyage réservé à Cotation 2 OK")

print("OK")
