#!/usr/bin/env python3
"""Non-régression du plan de tournage « pièce test 2 » (référence unique).

Rejoue l'analyse du plan de référence (tests/golden/piece-test-2_entree.json,
copie brute de l'extraction) via analyze_drawing.analyze_drawing(), normalise
les findings (rule, severity, message — triés par rule puis message, sans
timestamp, sans chemin, sans identifiant instable) et les compare à la sortie
attendue (tests/golden/piece-test-2_sortie-attendue.json).

Code 0 si identique, 1 sinon. Le diff est lisible : constats apparus (+),
disparus (-), sévérité changée (~).

Mise à jour de la référence : --update, uniquement après lecture du diff,
sur confirmation explicite (taper « JE CONFIRME »). Chaque mise à jour
ajoute une ligne datée dans ETAT.md.
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GOLDEN = ROOT / "tests" / "golden"
ENTREE = GOLDEN / "piece-test-2_entree.json"
ATTENDUE = GOLDEN / "piece-test-2_sortie-attendue.json"
ETAT = ROOT / "ETAT.md"

sys.path.insert(0, str(ROOT))


def _normaliser(findings: list[dict]) -> list[dict]:
    """Findings réduits à (rule, severity, message), triés par rule puis message."""
    out = []
    for f in findings:
        out.append({
            "rule": str(f.get("rule") or ""),
            "severity": str(f.get("severity") or ""),
            "message": str(f.get("message") or ""),
        })
    out.sort(key=lambda f: (f["rule"], f["message"], f["severity"]))
    return out


def _analyser() -> list[dict]:
    import analyze_drawing  # import paresseux : message clair si le module casse

    data = json.loads(ENTREE.read_text(encoding="utf-8"))
    rapport = analyze_drawing.analyze_drawing(data)
    return _normaliser(rapport.get("findings") or [])


def _diff(attendus: list[dict], actuels: list[dict]) -> list[str]:
    """Lignes de diff lisible entre référence et sortie actuelle."""
    lignes: list[str] = []
    att = Counter((f["rule"], f["message"], f["severity"]) for f in attendus)
    act = Counter((f["rule"], f["message"], f["severity"]) for f in actuels)

    # Sévérités changées : même (rule, message), sévérité différente.
    cles_am = {(r, m) for r, m, _s in att} | {(r, m) for r, m, _s in act}
    for regle, message in sorted(cles_am):
        sev_att = [s for (r, m, s) in att if (r, m) == (regle, message)]
        sev_act = [s for (r, m, s) in act if (r, m) == (regle, message)]
        paires = min(sum(att[(regle, message, s)] for s in sev_att),
                     sum(act[(regle, message, s)] for s in sev_act))
        for _ in range(paires):
            sa = next((s for s in sev_att
                       if att[(regle, message, s)] > act[(regle, message, s)]), None)
            sb = next((s for s in sev_act
                       if act[(regle, message, s)] > att[(regle, message, s)]), None)
            if sa is not None and sb is not None:
                att[(regle, message, sa)] -= 1
                act[(regle, message, sb)] -= 1
                lignes.append(f"~ SEVERITE {regle} : {sa} -> {sb} | {message}")

    for (regle, message, sev), n in sorted((act - att).items()):
        for _ in range(n):
            lignes.append(f"+ APPARU   [{sev}] {regle} | {message}")
    for (regle, message, sev), n in sorted((att - act).items()):
        for _ in range(n):
            lignes.append(f"- DISPARU  [{sev}] {regle} | {message}")
    return lignes


def _resume(lignes: list[str]) -> str:
    app = sum(1 for l in lignes if l.startswith("+"))
    disp = sum(1 for l in lignes if l.startswith("-"))
    sev = sum(1 for l in lignes if l.startswith("~"))
    parties = []
    if app:
        parties.append(f"{app} apparu(s)")
    if disp:
        parties.append(f"{disp} disparu(s)")
    if sev:
        parties.append(f"{sev} sévérité(s) changée(s)")
    return ", ".join(parties) if parties else "aucun écart"


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    mise_a_jour = "--update" in argv

    if not ENTREE.is_file():
        print(f"ERREUR : entrée de référence absente : {ENTREE.relative_to(ROOT)}")
        return 1
    actuels = _analyser()

    if not ATTENDUE.is_file():
        if not mise_a_jour:
            print(f"ERREUR : sortie attendue absente : {ATTENDUE.relative_to(ROOT)}")
            print("Création initiale : python tests/run_regression.py --update")
            return 1
        attendus: list[dict] = []
    else:
        attendus = _normaliser(
            json.loads(ATTENDUE.read_text(encoding="utf-8")).get("findings") or [])

    lignes = _diff(attendus, actuels)

    if not lignes:
        print(f"TOURNAGE {len(actuels)}/{len(attendus)} identiques")
        return 0

    print("DIFF REFERENCE / SORTIE ACTUELLE :")
    for ligne in lignes:
        print(ligne)
    print(f"Total : {_resume(lignes)}")

    if not mise_a_jour:
        print("\nRéférence NON modifiée. Si ce diff est le comportement voulu,")
        print("relance avec --update (confirmation « JE CONFIRME » exigée).")
        return 1

    saisie = input("\nMettre à jour la référence ? Tape « JE CONFIRME » pour valider : ")
    if saisie.strip() != "JE CONFIRME":
        print("Confirmation non reçue — référence inchangée.")
        return 1
    motif = input("Motif de la mise à jour (une ligne, pour ETAT.md) : ").strip()

    ATTENDUE.write_text(
        json.dumps({"findings": actuels}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")

    entree_etat = f"- {date.today().isoformat()} — référence pièce test 2 mise à jour : {_resume(lignes)}. {motif}\n"
    if ETAT.is_file():
        texte = ETAT.read_text(encoding="utf-8")
        marqueur = "## Historique des références"
        bloc = f"{marqueur}\n\n{entree_etat}"
        if marqueur in texte:
            texte = texte.replace(marqueur + "\n", bloc, 1)
        else:
            texte = texte.rstrip() + "\n\n" + bloc
        ETAT.write_text(texte, encoding="utf-8")

    print(f"Référence mise à jour : {ATTENDUE.relative_to(ROOT)} ({len(actuels)} findings)")
    print("Ligne ajoutée dans ETAT.md.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
