# -*- coding: utf-8 -*-
"""§93 EXPÉRIMENTAL : Cotation 3 — Qwen (Ollama) pilote librement les
outils natifs par tool calling. Boucle simulée hors COM : séquence
d'outils, réponse sans outil, Ollama injoignable, plafond de tours,
outils inconnus. + régression : le défaut natif §92 doit bien être
branché dans main() (bug terrain découvert en §93 : l'appel restait
sur l'ancien opt-in == "1")."""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import cotation_pose as cp

cp._pause = lambda s=0.25: None
cp._clear = lambda m: None


def _rep_tool(nom, args=None):
    return {"message": {"tool_calls": [
        {"function": {"name": nom, "arguments": args or {}}}]}}


# ---------- a) séquence complète pilotée ----------
_seq = iter([
    _rep_tool("lister_cotes"),
    _rep_tool("autodimension"),
    _rep_tool("supprimer_cote", {"nom": "D1"}),
    _rep_tool("terminer", {"resume": "plan propre"}),
])
_ordre = []
_orig = (cp._lister_cotes93, cp._spike_autodim88, cp.nettoyage_cotes)
cp._lister_cotes93 = lambda vues: (_ordre.append("lister"), "D1 | lin 30 mm | V1")[1]
cp._spike_autodim88 = lambda m, v, j: (_ordre.append("autodim"), 1)[1]
cp.nettoyage_cotes = lambda m, noms, j: _ordre.append(f"suppr:{noms[0]}")
try:
    _j = []
    _tours = cp._pilote_llm93(object(), [], {}, _j, appel=lambda p: next(_seq))
finally:
    cp._lister_cotes93, cp._spike_autodim88, cp.nettoyage_cotes = _orig
assert _ordre == ["lister", "autodim", "suppr:D1"], _ordre
assert _tours == 4, _tours
assert any("[llm §93] pilotage libre démarré" in l for l in _j), _j
assert any("tour 1 : lister_cotes" in l for l in _j), _j
assert any("tour 3 : supprimer_cote" in l and "D1" in l for l in _j), _j
assert any("terminé par le modèle" in l and "plan propre" in l for l in _j), _j
print("séquence pilotée §93 OK")

# ---------- b) réponse sans outil : relances bornées (§95) puis arrêt ----------
_j = []
_t = cp._pilote_llm93(object(), [], {}, _j,
                      appel=lambda p: {"message": {"content": "je ne sais pas"}})
assert _t == 3, _t  # 2 relances (_nudges) puis arrêt au 3e tour sans outil
assert sum("réponse sans outil" in l for l in _j) == 3, _j
assert sum("relance " in l and "/2" in l for l in _j) == 2, _j

# ---------- c) Ollama injoignable : journal + retour 0, pas d'exception ----------
def _ko(p):
    raise RuntimeError("connexion refusée")


_j = []
_t = cp._pilote_llm93(object(), [], {}, _j, appel=_ko)
assert _t == 0 and any("Ollama injoignable" in l for l in _j), _j
print("replis §93 OK")

# ---------- d) plafond de tours ----------
_j = []
_t = cp._pilote_llm93(object(), [], {}, _j,
                      appel=lambda p: _rep_tool("lister_cotes"), tours_max=3)
assert _t == 3 and any("plafond de 3 tours" in l for l in _j), _j

# ---------- e) outils inconnus / plan indisponible ----------
_res, _fin = cp._execute_outil93("bidon", {}, object(), [], {}, None, None, None, [], None)
assert "inconnu" in _res and not _fin, _res
_res, _fin = cp._execute_outil93("cotation_complete", {}, object(), [], {}, None, None, None, [], None)
assert "indisponible" in _res and not _fin, _res
_res, _fin = cp._execute_outil93("supprimer_cote", {}, object(), [], {}, None, None, None, [], None)
assert "nom manquant" in _res and not _fin, _res
print("outils §93 OK")

# ---------- f) payload Ollama : tools + modèle exposés ----------
_ancien_modele = os.environ.pop("ALICE_LLM_MODELE", None)
_vus = []


def _cap(p):
    _vus.append(p)
    return {"message": {"content": "stop"}}


try:
    cp._pilote_llm93(object(), [], {}, [], appel=_cap)
finally:
    if _ancien_modele is not None:
        os.environ["ALICE_LLM_MODELE"] = _ancien_modele
assert _vus and _vus[0]["model"] == "qwen2.5:7b", _vus[:1]
assert _vus[0].get("think") is False, _vus[0].keys()  # §98 : thinking off sur les tours d'outils
_noms = [t["function"]["name"] for t in _vus[0]["tools"]]
assert _noms == ["lister_cotes", "autodimension", "supprimer_cote",
                 "cotation_complete", "terminer"], _noms
print("payload §93 OK")

# ---------- g) régressions de branchement (sources) ----------
_rac = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_src = open(os.path.join(_rac, "cotation_pose.py"), encoding="utf-8").read()
assert "spike_autodim=_spike_defaut92())" in _src, "défaut §92 non branché dans main()"
assert '"--llm-libre"' in _src and "_pilote_llm93(doc, vues_ok, plan, journal" in _src
_src_app = open(os.path.join(_rac, "alice_app.py"), encoding="utf-8").read()
assert "_start_cotation(3)" in _src_app and '"--llm-libre"' in _src_app
assert "cotation3_btn" in _src_app
print("branchements §92/§93 OK")

# ---------- h) consignes lues dans le fichier (§96) ----------
_txt96 = cp._consignes_llm93()
assert "lister_cotes" in _txt96 and "terminer" in _txt96, _txt96[:200]
assert "Doublons entre vues" in _txt96, _txt96[:300]
assert _txt96 != cp._SYSTEME_LLM93  # le fichier fait foi quand il est présent
assert cp._consignes_llm93("/chemin/inexistant-96.txt") == cp._SYSTEME_LLM93  # repli sûr
print("consignes fichier §96 OK")

# ---------- i) modèle dérivé Modelfile (§97) ----------
_mf = open(os.path.join(_rac, "Modelfile.cotation3"), encoding="utf-8").read()
assert "FROM qwen3.5:4b" in _mf
assert "PARAMETER temperature 0.2" in _mf and "PARAMETER num_ctx" in _mf
assert "SYSTEM" in _mf and "Doublons entre vues" in _mf
assert "alice-cotation" in _src_app
print("modelfile §97 OK")

# ---------- j) natif seul Cotation 1 (§99) ----------
_ordre99 = []
_orig99 = (cp._spike_autodim88, cp._supprime_redondantes92)
cp._spike_autodim88 = lambda m, v, j: (_ordre99.append("spike"), 3)[1]
cp._supprime_redondantes92 = lambda m, v, p, j, phase: (_ordre99.append(f"suppr:{phase}"), 2)[1]
try:
    _n99 = cp._natif_seul99(object(), [], {}, [])
finally:
    cp._spike_autodim88, cp._supprime_redondantes92 = _orig99
assert _n99 == 2 and _ordre99 == ["spike", "suppr:natif seul"], (_n99, _ordre99)
# §117 BASE SAINE : la fonction legacy §99 reste testée ci-dessus,
# mais plus AUCUNE interface ne l'appelle — Cotation 1 et 2 posent
# le planner déterministe seul (AutoDimension en opt-in env. seul).
assert "--planner-seul" in _src and "_mode_planner117" in _src
assert "_natif_seul99(doc, vues_ok, plan, journal" not in _src
assert '"--planner-seul"' in _src_app and '"--natif-seul"' not in _src_app
print("base saine §117 OK (legacy natif-seul §99 conservé, débranché)")

print("test_pose93 OK")
