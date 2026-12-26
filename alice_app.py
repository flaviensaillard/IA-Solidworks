"""Alice SolidWorks Assistante - Desktop GUI (v1).

Single-drawing workflow:
1. Runs ``solidworks_extractor.py --include-model-geometry`` (read-only)
2. Runs ``analyze_drawing.py`` (deterministic ISO/B-Rep/GD&T checks)
3. Calls local Ollama (``qwen2.5:7b`` by default, or ``qwen2.5:3b``) so Alice
   summarizes the compact ``rapport_*.json`` in French, always using "tu".

100% local. No data leaves the workstation.
"""

from __future__ import annotations

import json
import re
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import urllib.error
import urllib.request
from pathlib import Path

# Modes enfants de l'exe PyInstaller (« gele ») : la GUI relance sa propre
# copie pour l'extraction COM et l'analyse. Place AVANT les imports GUI :
# aucun tkinter/customtkinter n'est charge dans ces modes.
if __name__ == "__main__" and len(sys.argv) > 1 and sys.argv[1] in ("--alice-extract", "--alice-analyze", "--alice-cotation-pose", "--alice-cotation-extract"):
    if sys.argv[1] == "--alice-extract":
        from solidworks_probe import main as _extract_main

        raise SystemExit(_extract_main(sys.argv[2:], tool_name="solidworks_extractor"))
    if sys.argv[1] == "--alice-cotation-extract":
        from cotation_extraction import main as _cot_extract_main

        raise SystemExit(_cot_extract_main(sys.argv[2:]))
    if sys.argv[1] == "--alice-cotation-pose":
        from cotation_pose import main as _pose_main

        raise SystemExit(_pose_main(sys.argv[2:]))
    from analyze_drawing import main as _analyze_main

    raise SystemExit(_analyze_main(sys.argv[2:]))

from tkinter import filedialog, messagebox

import customtkinter as ctk
from PIL import Image

from cotation_plan import build_cotation_plan, render_plan_text

APP_DIR = (
    Path(sys.executable).resolve().parent
    if getattr(sys, "frozen", False)
    else Path(__file__).resolve().parent
)
_BUNDLE_DIR = Path(getattr(sys, "_MEIPASS", APP_DIR))
LOGO_PATH = _BUNDLE_DIR / "logo_application_round.png"
if not LOGO_PATH.is_file():
    LOGO_PATH = APP_DIR / "logo_application_round.png"
ICO_PATH = _BUNDLE_DIR / "alice.ico"
if not ICO_PATH.is_file():
    ICO_PATH = APP_DIR / "alice.ico"
OLLAMA_URL = "http://localhost:11434/api/generate"

SYSTEM_PROMPT = (
    "Tu es Alice, l'assistante de revue de plans mécaniques SolidWorks de l'utilisateur. "
    "Tu parles TOUJOURS en français naturel et direct, en tutoyant l'utilisateur ('tu'), "
    "comme une collègue dessinatrice expérimentée qui lui fait une relecture rapide du plan. "
    "N'utilise PAS de plan robotique type '1. Verdict global / 4. Points positifs'. "
    "Ne liste pas les compteurs techniques inutiles (nombre de faces planes, coaxiaux, etc.). "
    "Présente UNE ligne d'erreur par cote (ne regroupe jamais plusieurs cotes sur une même ligne). "
    "N'écris pas de détails internes SolidWorks entre parenthèses comme '(Objet de détail86)'. "
    "Va droit au but avec des phrases concrètes et tranchées en reprenant UNIQUEMENT les informations présentes dans le rapport JSON "
    "(ne mentionne jamais de lettre de référence, de vue ou de matériau s'ils ne sont pas dans le message). "
    "N'écris JAMAIS la phrase de conclusion 'Sinon, je ne détecte pas d'autres erreurs.' : "
    "elle sera ajoutée automatiquement à la toute fin. "
    "S'il n'y a aucune erreur ni avertissement, réponds exactement : "
    "'Aucune erreur détectée, tu peux envoyer en fabrication !' "
    "N'invente JAMAIS de valeur ou de défaut qui n'est pas dans le JSON."
)


def call_ollama(model: str, report: dict) -> str:
    # Strip severity=="info" entries so the LLM never turns internal counters into fake warnings.
    filtered_findings = [
        f for f in (report.get("findings") or [])
        if str(f.get("severity") or "").lower() in ("error", "warning")
    ]
    if not filtered_findings:
        return "Aucune erreur détectée, tu peux envoyer en fabrication !"
    slim_report = {"findings": filtered_findings}
    payload = {
        "model": model,
        "system": SYSTEM_PROMPT,
        "prompt": (
            "Voici le rapport JSON du plan SolidWorks à relire :\n\n"
            + json.dumps(slim_report, ensure_ascii=False, indent=2)
        ),
        "stream": False,
        "options": {"temperature": 0.2},
    }
    req = urllib.request.Request(
        OLLAMA_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=180) as resp:
            body = json.loads(resp.read().decode("utf-8"))
            text = str(body.get("response") or "").strip()
            closing = "Sinon, je ne détecte pas d'autres erreurs."
            no_err = "Aucune erreur détectée, tu peux envoyer en fabrication !"
            text = text.replace(closing, "").replace(no_err, "").replace(
                "Aucune autre erreur détectée, tu peux envoyer en fabrication !", ""
            ).strip()
            if text:
                text = f"{text}\n\n{closing}"
            return text
    except urllib.error.URLError as exc:
        raise RuntimeError(
            f"Impossible de joindre Ollama sur {OLLAMA_URL}. Vérifie qu'Ollama est lancé.\n({exc})"
        ) from exc


UPDATE_BRANCH = "arena/905b3414-ia-solidworks"


def _find_repo_dir(start: Path) -> Path | None:
    # En exe onedir, l'exe vit dans dist\Alice\ : le depot est deux
    # crans au-dessus. On remonte jusqu'a 4 parents pour couvrir les
    # deux modes (onefile : dist\, onedir : dist\Alice\).
    for cand in (start, *start.parents[:4]):
        if (cand / ".git").exists():
            return cand
    return None


def _git_exe() -> str | None:
    found = shutil.which("git")
    if found:
        return found
    for cand in (
        r"C:\Program Files\Git\cmd\git.exe",
        r"C:\Program Files (x86)\Git\cmd\git.exe",
    ):
        if Path(cand).is_file():
            return cand
    return None


def _update_plan(repo: Path, frozen: bool, build_prefix: list[str]) -> dict:
    """Commandes de la MAJ integree : git pull puis rebuild PyInstaller.

    En mode gele, le build vise un dossier d'attente (dist_new) car
    l'exe en cours d'execution ne peut pas etre ecrase directement ;
    un script detache copie le nouveau dossier apres la fermeture.
    Pas de --clean ici : rebuild incremental rapide ; le build
    manuel (build_exe.bat) garde --clean comme reference propre.
    """
    plan: dict = {
        "branch": UPDATE_BRANCH,
        "repo": repo,
        "staging": repo / "dist_new",
    }
    if frozen:
        plan["build_cmd"] = build_prefix + [
            "-m", "PyInstaller", "--noconfirm",
            "--distpath", str(plan["staging"]), "alice.spec",
        ]
        plan["exe_dir"] = plan["staging"] / "Alice"
    else:
        plan["build_cmd"] = build_prefix + [
            "-m", "PyInstaller", "--noconfirm", "alice.spec",
        ]
        plan["exe_dir"] = repo / "dist" / "Alice"
    return plan


def _restart_script(staging_dir: Path, target_dir: Path) -> str:
    """Écrit le .bat temporaire de fin de MAJ et retourne son chemin.

    Le .bat attend la fermeture d'Alice, copie le dossier du nouvel
    exe (mode onedir : exe + _internal) à la place de l'ancien via
    robocopy avec réessais (tant que des fichiers sont verrouillés
    par l'ancien processus), puis relance. Pas de /MIR : les
    fichiers présents dans la cible mais absents de la source
    (raw_json, surcharges CSV éventuelles) sont conservés.
    """
    bat_path = Path(tempfile.gettempdir()) / "alice_update_restart.bat"
    cible_exe = target_dir / "Alice.exe"
    lignes = [
        "@echo off",
        'set "n=0"',
        ":boucle",
        "set /a n+=1",
        f'robocopy "{staging_dir}" "{target_dir}" /E /R:0 /W:0 /NFL /NDL /NJH /NJS >nul',
        "if %ERRORLEVEL% LSS 8 goto lance",
        "if %n% GEQ 20 goto lance",
        "ping -n 2 127.0.0.1 >nul",
        "goto boucle",
        ":lance",
        f'start "" "{cible_exe}"',
    ]
    contenu = "\r\n".join(lignes) + "\r\n"
    with open(bat_path, "w", encoding="cp1252", newline="") as f:
        f.write(contenu)
    return str(bat_path)


def _no_window_kwargs() -> dict:
    """CRÉATION sans fenêtre console pour les sous-processus (MAJ/check)."""
    if sys.platform == "win32":
        return {"creationflags": 0x08000000}  # CREATE_NO_WINDOW
    return {}


def _check_update_status(start: Path) -> str:
    """'behind' | 'current' | 'unknown' : HEAD local vs origin (fetch silencieux)."""
    repo = _find_repo_dir(start)
    git_exe = _git_exe()
    if repo is None or not git_exe:
        return "unknown"
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
    try:
        p_fetch = subprocess.run(
            [git_exe, "-C", str(repo), "fetch", "--quiet", "origin", UPDATE_BRANCH],
            capture_output=True, text=True, timeout=60, env=env, **_no_window_kwargs(),
        )
        if p_fetch.returncode != 0:
            return "unknown"
        p_count = subprocess.run(
            [git_exe, "-C", str(repo), "rev-list", "--count", "HEAD..FETCH_HEAD"],
            capture_output=True, text=True, timeout=30, env=env, **_no_window_kwargs(),
        )
        if p_count.returncode != 0:
            return "unknown"
        return "behind" if int((p_count.stdout or "0").strip() or 0) > 0 else "current"
    except Exception:
        return "unknown"


def _releve_manquants(data: dict) -> list[str]:
    """Relevé EXHAUSTIF des cotes manquantes, cote par cote (§51).

    L'analyseur (gelé) regroupe par valeur et par fonction : il ne peut
    pas énumérer. Ici, le plan de cotation du modèle
    (build_cotation_plan) sert de liste attendue et CHAQUE cote est
    vérifiée contre les dimensions réellement présentes dans
    l'extraction du plan (valeur, type, axe du segment attaché, textes).
    Déterministe, sans IA : rien ne peut y être « oublié » par
    regroupement ou par résumé.
    """
    try:
        plan = build_cotation_plan(data)
    except Exception:
        return []
    attendues = plan.get("dimensions") or []
    if not attendues:
        return []
    dims = data.get("dimensions") or []
    mg = data.get("model_geometry_evidence") or {}
    feat: dict[str, str] = {}
    for cle in ("cylindrical_faces", "conical_faces", "toroidal_faces"):
        for f in mg.get(cle) or []:
            if isinstance(f, dict) and f.get("face_id"):
                feat[str(f["face_id"])] = str(f.get("source_feature_name") or "")
    frame = plan.get("frame") or {}
    axes_modeles = frame.get("model_axes_for_local") or {}
    TOL = 0.06

    def _fmt(v):
        return f"{float(v):.2f}".replace(".", ",")

    def _val(d):
        v = d.get("system_value")
        return float(v) * 1000.0 if isinstance(v, (int, float)) else None

    def _txt(d):
        morceaux = [str(x) for x in (d.get("display_text_parts") or {}).values() if x]
        def _rec(o):
            if isinstance(o, str):
                morceaux.append(o)
            elif isinstance(o, dict):
                for v in o.values():
                    _rec(v)
            elif isinstance(o, (list, tuple)):
                for v in o:
                    _rec(v)
        _rec(d.get("display_text_part_evidence"))
        _rec(d.get("callout_text_evidence"))
        return " ".join(morceaux)

    def _seg_axis(d):
        ae = [e for e in (d.get("attached_entities") or []) if isinstance(e, dict)]
        if not ae or len(ae) > 2:
            return None
        milieux = []
        for e in ae:
            s_, t_ = e.get("start_mm"), e.get("end_mm")
            if not (isinstance(s_, (list, tuple)) and isinstance(t_, (list, tuple))
                    and len(s_) == 3 and len(t_) == 3):
                return None
            milieux.append(tuple((float(s_[k]) + float(t_[k])) / 2.0 for k in range(3)))
        if len(ae) == 1:
            s_, t_ = ae[0]["start_mm"], ae[0]["end_mm"]
            return max(range(3), key=lambda k: abs(float(t_[k]) - float(s_[k])))
        return max(range(3), key=lambda k: abs(milieux[1][k] - milieux[0][k]))

    def _formes(dim):
        noms: list[str] = []
        for eid in dim.get("entities") or []:
            n = feat.get(str(eid)) or str(eid)
            if n not in noms:
                noms.append(n)
        return ", ".join(noms) if noms else "?"

    def _present_lineaire(target, axe_modele=None):
        for d in dims:
            v = _val(d)
            if v is None or abs(v - target) > TOL:
                continue
            if d.get("diametric") or d.get("dimension_type_code") in (3, 4):
                continue
            if axe_modele is not None:
                sa = _seg_axis(d)
                if sa is not None and sa != axe_modele:
                    continue
            return True
        return False

    def _present_diametre(target, revolution=False):
        for d in dims:
            v = _val(d)
            txt = _txt(d)
            if (v is not None and abs(v - target) <= TOL
                    and (d.get("diametric") or d.get("dimension_type_code") in (3, 4)
                         or "Ø" in txt or "⌀" in txt)):
                return True
            # Pièces de révolution : le diamètre se cote en LINÉAIRE en
            # vue de profil (convention que l'analyseur accepte aussi).
            if revolution and v is not None and abs(v - target) <= TOL:
                return True
            for m in re.finditer(r"[Ø⌀]\s*([0-9]+(?:[.,][0-9]+)?)", txt):
                if abs(float(m.group(1).replace(",", ".")) - target) <= TOL:
                    return True
        return False

    def _present_rayon(target):
        for d in dims:
            v = _val(d)
            txt = _txt(d)
            tp = d.get("display_text_parts") or {}
            if v is not None and abs(v - target) <= TOL:
                if str(tp.get("prefix") or "").strip().upper().startswith("R"):
                    return True
                if d.get("dimension_type_code") == 4:
                    return True
            for m in re.finditer(r"\bR\s*([0-9]+(?:[.,][0-9]+)?)", txt.upper()):
                if abs(float(m.group(1).replace(",", ".")) - target) <= TOL:
                    return True
        return False

    _motif_filet = re.compile(
        r"(G\s?\d+/\d+|M\s?\d+(?:[.,]\d+)?(?:\s*[xX×]\s*[0-9]+(?:[.,][0-9]+)?)?)")

    def _token_filet(dim):
        m = _motif_filet.search(str(dim.get("designation") or dim.get("label") or ""))
        return re.sub(r"\s+", "", m.group(1)).upper() if m else ""

    def _variantes_token(token):
        vars_ = {token}
        if "X" in token:
            maj, pas = token.split("X", 1)
            vars_.add(maj + "X" + pas.rstrip("0").rstrip("."))
            vars_.add(maj + "X" + pas.replace(".", ","))
        return vars_

    def _filetage_present(token):
        if not token:
            return False
        variantes = _variantes_token(token)
        for d in dims:
            txt = re.sub(r"\s+", "", _txt(d)).replace("×", "X").upper()
            if any(v in txt for v in variantes):
                return True
        return False

    def _profondeur_presente(depth):
        for d in dims:
            for m in re.finditer(r"(?:prof\.?|depth|deep|↧)\s*([0-9]+(?:[.,][0-9]+)?)",
                                  _txt(d), re.IGNORECASE):
                if abs(float(m.group(1).replace(",", ".")) - depth) <= TOL:
                    return True
        return _present_lineaire(depth)

    manquantes: list[str] = []
    for dim in attendues:
        kind = dim.get("kind") or ""
        val = dim.get("value_mm")
        formes = _formes(dim)
        if kind == "overall" and isinstance(val, (int, float)):
            axe = str(dim.get("axis") or "?")
            if not _present_lineaire(float(val), axes_modeles.get(axe)):
                manquantes.append(f"- Encombrement {axe} manquant : {_fmt(val)} mm")
        elif kind == "diameter" and isinstance(val, (int, float)):
            _facettes = {str(f.get("face_id")): f
                         for f in (mg.get("cylindrical_faces") or []) if isinstance(f, dict)}
            _rev = any(str((_facettes.get(str(e)) or {}).get("source_feature_type") or "").startswith("Rev")
                       for e in (dim.get("entities") or []))
            if not _present_diametre(float(val), revolution=_rev):
                manquantes.append(f"- Diamètre manquant : Ø{_fmt(val)} ({formes})")
        elif kind == "radius" and isinstance(val, (int, float)):
            if not _present_rayon(float(val)):
                manquantes.append(f"- Rayon manquant : R{_fmt(val)} ({formes})")
        elif kind == "thread":
            token = _token_filet(dim)
            depth = dim.get("depth_mm")
            if not _filetage_present(token):
                manquantes.append(f"- Filetage manquant : {token or '?'} ({formes})")
            elif isinstance(depth, (int, float)) and not _profondeur_presente(float(depth)):
                manquantes.append(
                    f"- Profondeur Z du filetage {token} manquante : "
                    f"prof. {_fmt(depth)} ({formes})")
        elif kind in ("position", "spacing") and isinstance(val, (int, float)):
            axe = str(dim.get("axis") or "?")
            if not _present_lineaire(float(val), axes_modeles.get(axe)):
                nom = "Position" if kind == "position" else "Espacement"
                manquantes.append(f"- {nom} en {axe} manquante : {_fmt(val)} mm ({formes})")
        elif kind == "chamfer" and isinstance(val, (int, float)):
            if not _present_diametre(float(val)):
                manquantes.append(f"- Chanfrein manquant : {dim.get('label') or val} ({formes})")
        else:
            manquantes.append(f"- Cote manquante ({kind} {dim.get('label') or ''}) : {formes}")
    if not manquantes:
        return ["Relevé exhaustif : aucune cote manquante "
                f"({len(attendues)} cotes attendues toutes présentes)."]
    return [f"Relevé exhaustif : {len(manquantes)} cote(s) manquante(s) "
            f"sur {len(attendues)} attendues :"] + manquantes


def _resume_apres_pose(report: dict) -> list[str]:
    """Resume le releve d'analyse apres pose (manquants restants).

    Les findings de l'analyseur ne portent que severity/rule/message :
    pas de geometrie exploitable pour poser — ce releve sert de
    controle independant a posteriori, pas de generateur (§48).
    """
    findings = report.get("findings") or []
    erreurs = [f for f in findings if f.get("severity") == "error"]
    warns = [f for f in findings if f.get("severity") == "warning"]
    lignes = [
        f"Analyse après pose : {len(erreurs)} manquant(s), "
        f"{len(warns)} alerte(s) restant(s)."
    ]
    for f in (erreurs + warns)[:15]:
        lignes.append(f"  - [{f.get('severity')}] {f.get('message', '')}")
    if len(erreurs) + len(warns) > 15:
        lignes.append("  - ... (détail dans le rapport complet)")
    return lignes


class AliceApp(ctk.CTk):
    def __init__(self) -> None:
        super().__init__()
        ctk.set_appearance_mode("system")
        ctk.set_default_color_theme("blue")

        self.title("Alice SolidWorks Assistante")
        self.geometry("820x660")
        self.minsize(700, 560)
        # Icône native de la fenêtre (barre des tâches / Alt+Tab) : logo Alice.
        try:
            if ICO_PATH.is_file():
                self.iconbitmap(str(ICO_PATH))
        except Exception:
            pass

        self.selected_file: Path | None = None
        self.last_report_text: str = ""

        # Header
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.pack(fill="x", padx=20, pady=(16, 8))

        if LOGO_PATH.is_file():
            pil_img = Image.open(LOGO_PATH)
            self.logo_img = ctk.CTkImage(light_image=pil_img, dark_image=pil_img, size=(64, 64))
            ctk.CTkLabel(header, image=self.logo_img, text="").pack(side="left", padx=(0, 14))

        ctk.CTkButton(
            header, text="⚙ Paramètres", width=120, command=self._open_settings
        ).pack(side="right", padx=(0, 4))

        self.cotation_btn = ctk.CTkButton(
            header, text="Coter le plan", width=120, state="disabled",
            command=self._start_cotation, fg_color="#7c3aed", hover_color="#6d28d9",
        )
        self.cotation_btn.pack(side="right", padx=(0, 4))

        title_box = ctk.CTkFrame(header, fg_color="transparent")
        title_box.pack(side="left", fill="x", expand=True)
        ctk.CTkLabel(
            title_box, text="Alice SolidWorks Assistante", font=ctk.CTkFont(size=22, weight="bold")
        ).pack(anchor="w")
        ctk.CTkLabel(
            title_box,
            text="Revue de plans .SLDDRW locale (lecture seule • API SolidWorks + Ollama)",
            text_color="gray",
        ).pack(anchor="w")

        # Controls
        ctrl = ctk.CTkFrame(self)
        ctrl.pack(fill="x", padx=20, pady=8)

        self.file_label = ctk.CTkLabel(ctrl, text="Aucun plan ou dossier sélectionné", anchor="w")
        self.file_label.pack(side="left", fill="x", expand=True, padx=12, pady=10)

        ctk.CTkButton(ctrl, text="Plan…", width=90, command=self._pick_file).pack(
            side="left", padx=4, pady=10
        )
        ctk.CTkButton(ctrl, text="Dossier…", width=95, command=self._pick_folder).pack(
            side="left", padx=4, pady=10
        )

        self.model_var = ctk.StringVar(value="qwen2.5:7b")

        self.analyze_btn = ctk.CTkButton(
            ctrl, text="Analyser", width=110, state="disabled", command=self._start_analysis
        )
        self.analyze_btn.pack(side="left", padx=(6, 12), pady=10)

        # Status bar
        status_row = ctk.CTkFrame(self, fg_color="transparent")
        status_row.pack(fill="x", padx=20, pady=(4, 4))

        self.badge = ctk.CTkLabel(
            status_row,
            text="En attente",
            width=120,
            corner_radius=6,
            fg_color="#6b7280",
            text_color="white",
            font=ctk.CTkFont(weight="bold"),
        )
        self.badge.pack(side="left", padx=(0, 12))

        self.status_label = ctk.CTkLabel(status_row, text="Sélectionne un fichier .SLDDRW pour commencer.")
        self.status_label.pack(side="left", fill="x", expand=True, anchor="w")

        # Output textbox
        self.output = ctk.CTkTextbox(self, wrap="word", font=ctk.CTkFont(size=13))
        self.output.pack(fill="both", expand=True, padx=20, pady=8)

        # Footer
        footer = ctk.CTkFrame(self, fg_color="transparent")
        footer.pack(fill="x", padx=20, pady=(0, 14))
        self.version_btn = ctk.CTkButton(
            footer, text="Vérification MAJ…", width=150,
            fg_color="#6b7280", command=self._open_settings,
        )
        self.version_btn.pack(side="left", padx=(4, 0), pady=10)

        self.export_btn = ctk.CTkButton(
            footer, text="Exporter le rapport (.txt)", state="disabled", command=self._export_report
        )
        self.export_btn.pack(side="right")
        self._start_update_check()

    def _pick_file(self) -> None:
        path_str = filedialog.askopenfilename(
            title="Choisir un plan SolidWorks",
            filetypes=[("Plans SolidWorks", "*.SLDDRW;*.slddrw"), ("Tous les fichiers", "*.*")],
        )
        if not path_str:
            return
        self.selected_file = Path(path_str)
        self.selected_files = [self.selected_file]
        self.file_label.configure(text=self.selected_file.name)
        self.analyze_btn.configure(state="normal")
        self.cotation_btn.configure(state="normal")
        self.status_label.configure(text=f"Prête à analyser : {self.selected_file.name}")

    def _pick_folder(self) -> None:
        dir_str = filedialog.askdirectory(title="Choisir un dossier contenant des plans .SLDDRW")
        if not dir_str:
            return
        folder = Path(dir_str)
        files = sorted(
            [p for p in folder.iterdir() if p.is_file() and p.suffix.lower() == ".slddrw" and not p.name.startswith("~$")]
        )
        if not files:
            messagebox.showwarning("Dossier vide", "Aucun fichier .SLDDRW trouvé dans ce dossier.")
            return
        self.selected_file = files[0]
        self.selected_files = files
        self.file_label.configure(text=f"{folder.name} ({len(files)} plans)")
        self.analyze_btn.configure(state="normal")
        self.cotation_btn.configure(state="normal")
        self.status_label.configure(text=f"Prête à analyser {len(files)} plans dans {folder.name}")

    def _set_status(self, text: str, badge_text: str | None = None, color: str | None = None) -> None:
        self.after(0, lambda: self.status_label.configure(text=text))
        if badge_text and color:
            self.after(0, lambda: self.badge.configure(text=badge_text, fg_color=color))

    def _set_output(self, text: str) -> None:
        def _update() -> None:
            self.output.delete("1.0", "end")
            self.output.insert("1.0", text)
            self.last_report_text = text
            self.export_btn.configure(state="normal" if text.strip() else "disabled")

        self.after(0, _update)

    def _start_analysis(self) -> None:
        if not getattr(self, "selected_files", None):
            return
        self.analyze_btn.configure(state="disabled")
        self.export_btn.configure(state="disabled")
        self._set_output("")
        threading.Thread(target=self._run_pipeline, daemon=True).start()

    def _run_pipeline(self) -> None:
        try:
            drawings: list[Path] = list(getattr(self, "selected_files", []))
            py_exe = sys.executable
            model = self.model_var.get()
            sections: list[str] = []
            ok_count = 0
            warn_count = 0
            err_count = 0

            for idx, drawing in enumerate(drawings, start=1):
                prefix = f"[{idx}/{len(drawings)}] " if len(drawings) > 1 else ""
                # Raw extraction JSONs are kept PERSISTENTLY in raw_json/
                # (instead of the deleted temp dir) so any finding can be
                # re-adjudicated after the run. The extractor refuses to
                # overwrite an existing --out file: clear a stale export.
                raw_dir = APP_DIR / "raw_json"
                raw_dir.mkdir(exist_ok=True)
                with tempfile.TemporaryDirectory(prefix="alice_sw_") as tmp:
                    tmp_dir = Path(tmp)
                    raw_json = raw_dir / f"{drawing.stem}.json"
                    if raw_json.exists():
                        raw_json.unlink()
                    report_json = tmp_dir / f"rapport_{drawing.stem}.json"

                    # Step 1: SolidWorks native extraction (read-only)
                    self._set_status(
                        f"{prefix}Extraction SolidWorks : {drawing.name}…",
                        f"{idx}/{len(drawings)}" if len(drawings) > 1 else "Extraction…",
                        "#2563eb",
                    )
                    _extract_cmd = (
                        [py_exe, "--alice-extract"]
                        if getattr(sys, "frozen", False)
                        else [py_exe, str(APP_DIR / "solidworks_extractor.py")]
                    )
                    p1 = subprocess.run(
                        _extract_cmd + [

                            str(drawing),
                            "--include-model-geometry",
                            "--out",
                            str(raw_json),
                        ],
                        capture_output=True,
                        text=True,
                    )
                    if p1.returncode != 0:
                        err_count += 1
                        sections.append(f"=== {drawing.name} ===\nÉchec extraction : {p1.stderr or p1.stdout}")
                        self._set_output("\n\n".join(sections))
                        continue

                    # Step 2: Offline deterministic analysis
                    self._set_status(f"{prefix}Analyse des règles : {drawing.name}…")
                    _analyze_cmd = (
                        [py_exe, "--alice-analyze"]
                        if getattr(sys, "frozen", False)
                        else [py_exe, str(APP_DIR / "analyze_drawing.py")]
                    )
                    p2 = subprocess.run(
                        _analyze_cmd + [

                            str(raw_json),
                            "--out",
                            str(report_json),
                        ],
                        capture_output=True,
                        text=True,
                    )
                    if p2.returncode != 0:
                        err_count += 1
                        sections.append(f"=== {drawing.name} ===\nÉchec analyse : {p2.stderr or p2.stdout}")
                        self._set_output("\n\n".join(sections))
                        continue

                    report = json.loads(report_json.read_text(encoding="utf-8"))
                    findings = report.get("findings") or []
                    has_err = any(f.get("severity") == "error" for f in findings)
                    has_warn = any(f.get("severity") == "warning" for f in findings)
                    if has_err:
                        err_count += 1
                    elif has_warn:
                        warn_count += 1
                    else:
                        ok_count += 1

                    # Step 3: Local Ollama review
                    self._set_status(f"{prefix}Rédaction Alice ({model}) : {drawing.name}…")
                    review = call_ollama(model, report)
                    # Relevé exhaustif deterministe (§51) : l'analyseur
                    # regroupe, la rédaction IA peut résumer — cette liste
                    # est calculée cote par cote depuis le modèle.
                    try:
                        _lignes_rel = _releve_manquants(
                            json.loads(raw_json.read_text(encoding="utf-8")))
                        if _lignes_rel:
                            review += ("\n\n" + "\n".join(_lignes_rel)
                                       + f"\n(Extraction : {raw_json.name})")
                    except Exception:
                        pass
                    if len(drawings) > 1:
                        sections.append(f"=== {drawing.name} ===\n{review}")
                    else:
                        sections.append(review)
                    self._set_output("\n\n".join(sections))

            if len(drawings) > 1:
                summary = f"Terminé : {ok_count}/{len(drawings)} OK, {warn_count} avertissement(s), {err_count} erreur(s)."
                badge_color = "#16a34a" if (err_count == 0 and warn_count == 0) else ("#d97706" if err_count == 0 else "#dc2626")
                self._set_status(summary, f"{ok_count}/{len(drawings)} OK", badge_color)
            else:
                if err_count:
                    self._set_status("Analyse terminée avec erreur(s).", "Erreurs", "#dc2626")
                elif warn_count:
                    self._set_status("Analyse terminée avec avertissement(s).", "À vérifier", "#d97706")
                else:
                    self._set_status("Aucune erreur détectée.", "OK", "#16a34a")
        except Exception as exc:
            self._set_output(f"Oups, j'ai rencontré un souci :\n\n{exc}")
            self._set_status("Erreur pendant l'analyse.", "Erreur", "#dc2626")
        finally:
            self.after(0, lambda: self.analyze_btn.configure(state="normal"))

    def _export_report(self) -> None:
        if not self.last_report_text or not self.selected_file:
            return
        save_path = filedialog.asksaveasfilename(
            title="Exporter le rapport d'Alice",
            initialfile=f"avis_alice_{self.selected_file.stem}.txt",
            defaultextension=".txt",
            filetypes=[("Fichier texte", "*.txt"), ("Markdown", "*.md")],
        )
        if not save_path:
            return
        Path(save_path).write_text(self.last_report_text, encoding="utf-8")
        messagebox.showinfo("Export réussi", f"Rapport enregistré dans :\n{save_path}")

    # ------------------------------------------------------------------
    # Cotation automatique (fonctionnalité séparée de l'analyse)
    # ------------------------------------------------------------------

    def _start_cotation(self) -> None:
        if not getattr(self, "selected_files", None):
            return
        self.cotation_btn.configure(state="disabled")
        self._set_status("Cotation : extraction du plan…", "Cotation…", "#7c3aed")
        threading.Thread(target=self._run_cotation, daemon=True).start()

    def _run_cotation(self) -> None:
        sections: list[str] = []
        try:
            drawings: list[Path] = list(getattr(self, "selected_files", []))
            py_exe = sys.executable
            raw_dir = APP_DIR / "raw_json"
            raw_dir.mkdir(exist_ok=True)
            for idx, drawing in enumerate(drawings, start=1):
                prefix = f"[{idx}/{len(drawings)}] " if len(drawings) > 1 else ""
                # Extraction cotation : Alice ouvre le plan elle-même si
                # besoin (lecture seule silencieuse, cycle de vie du probe,
                # refermé ensuite) ; s'il est déjà ouvert, il est réutilisé
                # tel quel. JSON séparé (<plan>_cotation_src) pour ne jamais
                # écraser le JSON d'analyse.
                raw_json = raw_dir / f"{drawing.stem}_cotation_src.json"
                if raw_json.exists():
                    raw_json.unlink()
                self._set_status(
                    f"{prefix}Lecture du plan (Alice l'ouvre si besoin) : {drawing.name}…",
                    f"{idx}/{len(drawings)}" if len(drawings) > 1 else "Lecture…",
                    "#7c3aed",
                )
                _extract_cmd = (
                    [py_exe, "--alice-cotation-extract"]
                    if getattr(sys, "frozen", False)
                    else [py_exe, str(APP_DIR / "cotation_extraction.py")]
                )
                try:
                    p1 = subprocess.run(
                        _extract_cmd + [str(drawing), str(raw_json)],
                        capture_output=True,
                        text=True,
                        timeout=600,
                    )
                except subprocess.TimeoutExpired:
                    sections.append(f"=== {drawing.name} ===\nLecture du plan interrompue (délai dépassé).")
                    continue
                if p1.returncode != 0:
                    sortie_ext = ((p1.stdout or "") + (p1.stderr or "")).strip()
                    sections.append(
                        f"=== {drawing.name} ===\nLecture du plan impossible :\n{sortie_ext}"
                    )
                    continue
                self._set_status(f"{prefix}Calcul du plan de cotation : {drawing.name}…")
                data = json.loads(raw_json.read_text(encoding="utf-8"))
                plan = build_cotation_plan(data)
                plan_path = raw_dir / f"{drawing.stem}_cotation.json"
                plan_path.write_text(
                    json.dumps(plan, indent=2, ensure_ascii=False), encoding="utf-8"
                )
                # Phase 2 : pose des cotes dans SolidWorks + enregistrement copie
                self._set_status(f"{prefix}Pose des cotes dans SolidWorks : {drawing.name}…")
                _pose_cmd = (
                    [py_exe, "--alice-cotation-pose"]
                    if getattr(sys, "frozen", False)
                    else [py_exe, str(APP_DIR / "cotation_pose.py")]
                )
                try:
                    p3 = subprocess.run(
                        _pose_cmd + [str(raw_json), str(plan_path), str(drawing)],
                        capture_output=True, text=True, timeout=900,
                    )
                    sortie_pose = ((p3.stdout or "") + (p3.stderr or "")).strip()
                except subprocess.TimeoutExpired:
                    sortie_pose = "Pose interrompue (délai dépassé) : vérifie SolidWorks."
                # Boucle de verification (§48) : extraction + analyse du
                # plan fraichement enregistre (meme chaine que le bouton
                # Analyser) ; releve complet dans raw_json, resume dans
                # le journal. Non bloquant : la pose est deja sauvee.
                releve_txt = ""
                try:
                    self._set_status(f"{prefix}Analyse après pose : {drawing.name}…")
                    raw_analyse = raw_dir / f"{drawing.stem}.json"
                    if raw_analyse.exists():
                        raw_analyse.unlink()
                    _extract_cmd2 = (
                        [py_exe, "--alice-extract"]
                        if getattr(sys, "frozen", False)
                        else [py_exe, str(APP_DIR / "solidworks_extractor.py")]
                    )
                    p4 = subprocess.run(
                        _extract_cmd2 + [str(drawing), "--include-model-geometry",
                                         "--out", str(raw_analyse)],
                        capture_output=True, text=True, timeout=600,
                    )
                    if p4.returncode != 0:
                        releve_txt = "Analyse après pose impossible (extraction du plan coté)."
                    else:
                        _analyze_cmd2 = (
                            [py_exe, "--alice-analyze"]
                            if getattr(sys, "frozen", False)
                            else [py_exe, str(APP_DIR / "analyze_drawing.py")]
                        )
                        rapport_path = raw_dir / f"{drawing.stem}_apres_pose.json"
                        if rapport_path.exists():
                            rapport_path.unlink()
                        p5 = subprocess.run(
                            _analyze_cmd2 + [str(raw_analyse), "--out", str(rapport_path)],
                            capture_output=True, text=True, timeout=300,
                        )
                        if p5.returncode != 0:
                            releve_txt = "Analyse après pose impossible (analyse)."
                        else:
                            rapport = json.loads(rapport_path.read_text(encoding="utf-8"))
                            releve_txt = "\n".join(_resume_apres_pose(rapport))
                            releve_txt += f"\nRapport complet : {rapport_path.name}"
                except Exception as exc:
                    releve_txt = f"Analyse après pose impossible ({exc})."
                sections.append(
                    f"=== {drawing.name} ===\n{render_plan_text(plan)}\n"
                    f"Plan de cotation enregistré : {plan_path.name}\n"
                    f"Pose des cotes :\n{sortie_pose or '(aucune sortie)'}"
                    + (f"\n{releve_txt}" if releve_txt else "")
                )
            self._set_status("Plan de cotation prêt.", "Cotation", "#7c3aed")
        except Exception as exc:
            sections.append(f"Erreur pendant la cotation : {exc}")
            self._set_status("Erreur pendant la cotation.", "Erreur", "#dc2626")
        finally:
            texte = "\n\n".join(sections) if sections else "Aucun plan traité."
            self.after(0, lambda: self._show_cotation_plan(texte))
            self.after(0, lambda: self.cotation_btn.configure(state="normal"))

    def _show_cotation_plan(self, texte: str) -> None:
        win = ctk.CTkToplevel(self)
        win.title("Plan de cotation — Alice")
        win.geometry("720x560")
        win.minsize(520, 380)
        try:
            if ICO_PATH.is_file():
                win.iconbitmap(str(ICO_PATH))
        except Exception:
            pass
        ctk.CTkLabel(
            win,
            text="Cotes posées dans SolidWorks (voir le journal) ; plan enregistré sur lui-même. Relis et déplace ce qui doit l'être.",
            text_color="gray",
        ).pack(anchor="w", padx=16, pady=(14, 4))
        box = ctk.CTkTextbox(win, wrap="word", font=ctk.CTkFont(size=12))
        box.pack(fill="both", expand=True, padx=16, pady=(4, 8))
        box.insert("end", texte)
        box.configure(state="disabled")

        def copie_journal():
            """Copie le journal complet dans le presse-papiers (un clic)."""
            try:
                win.clipboard_clear()
                win.clipboard_append(texte)
                win.update()
                copie_btn.configure(text="Journal copié ✓")
            except Exception:
                pass

        copie_btn = ctk.CTkButton(win, text="Copier le journal", command=copie_journal)
        copie_btn.pack(pady=(0, 4))
        ctk.CTkButton(win, text="Fermer", command=win.destroy).pack(pady=(0, 14))
        try:
            win.transient(self)
        except Exception:
            pass

    def _open_settings(self) -> None:
        win = ctk.CTkToplevel(self)
        win.title("Paramètres — Alice")
        win.geometry("520x560")
        win.minsize(460, 420)
        try:
            if ICO_PATH.is_file():
                win.iconbitmap(str(ICO_PATH))
        except Exception:
            pass

        ctk.CTkLabel(
            win, text="Modèle IA (Ollama local)", font=ctk.CTkFont(size=15, weight="bold")
        ).pack(anchor="w", padx=20, pady=(16, 4))
        ctk.CTkOptionMenu(
            win, variable=self.model_var, values=["qwen2.5:7b", "qwen2.5:3b"], width=200
        ).pack(anchor="w", padx=20, pady=(0, 4))
        ctk.CTkLabel(
            win,
            text="Résumé des findings par Ollama (modèle à télécharger via ollama pull).",
            text_color="gray",
        ).pack(anchor="w", padx=20, pady=(0, 16))

        ctk.CTkLabel(
            win, text="Mise à jour d'Alice", font=ctk.CTkFont(size=15, weight="bold")
        ).pack(anchor="w", padx=20, pady=(4, 4))
        ctk.CTkLabel(
            win,
            text="Récupère la dernière version (git pull) puis reconstruit Alice.exe.\n"
            "En mode exe, Alice se fermera et redémarrera automatiquement.",
            text_color="gray",
        ).pack(anchor="w", padx=20, pady=(0, 8))

        log_box = ctk.CTkTextbox(win, height=150, wrap="word", font=ctk.CTkFont(size=11))
        update_btn = ctk.CTkButton(
            win, text="Mettre à jour Alice",
            command=lambda: self._start_update(win, update_btn, log_box, progress),
        )
        update_btn.pack(anchor="w", padx=20, pady=(0, 10))
        progress = ctk.CTkProgressBar(win, mode="determinate", width=440)
        progress.set(0)
        progress.pack(fill="x", padx=20, pady=(0, 10))
        log_box.pack(fill="both", expand=True, padx=20, pady=(0, 16))
        try:
            win.transient(self)
            win.grab_set()
        except Exception:
            pass

    def _start_update(self, win, update_btn, log_box, progress) -> None:
        def _log(text: str) -> None:
            def _append() -> None:
                log_box.configure(state="normal")
                log_box.insert("end", text + "\n")
                log_box.see("end")
                log_box.configure(state="disabled")

            try:
                win.after(0, _append)
            except Exception:
                pass

        def _on_done(ok: bool) -> None:
            def _apply() -> None:
                try:
                    progress.stop()
                    progress.set(1.0 if ok else 0.0)
                    update_btn.configure(state="normal")
                except Exception:
                    pass

            try:
                win.after(0, _apply)
            except Exception:
                pass

        update_btn.configure(state="disabled")
        try:
            progress.configure(mode="indeterminate")
            progress.start()
        except Exception:
            pass
        threading.Thread(target=self._run_update, args=(_log, _on_done), daemon=True).start()

    def _run_update(self, log, on_done) -> None:
        ok = False
        try:
            ok = bool(self._run_update_inner(log))
        finally:
            on_done(ok)

    def _run_update_inner(self, log) -> bool:
        try:
            frozen = bool(getattr(sys, "frozen", False))
            repo = _find_repo_dir(APP_DIR)
            if repo is None:
                log("Dépôt Git introuvable à côté d'Alice (attendu : le dossier IA-Solidworks ou un de ses sous-dossiers dist ou dist\\Alice).")
                log("Mets à jour manuellement depuis PowerShell dans ce cas.")
                return False
            git_exe = _git_exe()
            if not git_exe:
                log("Git introuvable (PATH) : installe Git for Windows, ou mets à jour via PowerShell.")
                return False
            if frozen:
                py = shutil.which("py")
                if py:
                    build_prefix = [py, "-3.11"]
                elif shutil.which("python"):
                    build_prefix = ["python"]
                else:
                    log("Lanceur Python (py) introuvable : impossible de reconstruire l'exe.")
                    return False
                exe_path = Path(sys.executable).resolve()
            else:
                build_prefix = [sys.executable]
                exe_path = None
            plan = _update_plan(repo, frozen, build_prefix)

            log(f"Dépôt : {repo}")
            log("Récupération de la dernière version (git pull)…")
            p1 = subprocess.run(
                [git_exe, "-C", str(repo), "pull", "origin", plan["branch"]],
                capture_output=True, text=True,
                env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},
                **_no_window_kwargs(),
            )
            tail = ((p1.stdout or "") + (p1.stderr or "")).strip()
            if tail:
                log(tail[-1500:])
            if p1.returncode != 0:
                log("Échec du git pull (conflits ou changements locaux ?) — rien n'a été reconstruit.")
                return False

            log("Reconstruction de Alice.exe (quelques minutes)…")
            p2 = subprocess.run(
                plan["build_cmd"], cwd=str(repo), capture_output=True, text=True,
                **_no_window_kwargs(),
            )
            if p2.returncode != 0:
                err = ((p2.stderr or "") + (p2.stdout or "")).strip()
                log("Échec de la reconstruction PyInstaller :")
                log(err[-2500:] if err else "(aucune sortie)")
                return False
            log(f"Build OK : {plan['exe_dir']}")

            if frozen and exe_path is not None:
                log("Redémarrage d'Alice avec la nouvelle version…")
                script = _restart_script(plan["exe_dir"], exe_path.parent)
                flags = (0x08000000 | 0x00000200) if sys.platform == "win32" else 0  # CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP
                subprocess.Popen(
                    ["cmd.exe", "/c", script],
                    creationflags=flags,
                    close_fds=True,
                )
                self.after(400, self.destroy)
                return True
            else:
                log("Alice.exe est à jour dans dist\\Alice\\Alice.exe — relance-le pour utiliser la nouvelle version.")
                log("Redémarrage de la fenêtre sur le code à jour…")
                try:
                    flags = (0x08000000 | 0x00000200) if sys.platform == "win32" else 0
                    subprocess.Popen(
                        [sys.executable, str(Path(__file__).resolve())],
                        creationflags=flags,
                        close_fds=True,
                    )
                    self.after(400, self.destroy)
                except Exception:
                    pass
                return True
        except Exception as exc:
            log(f"Erreur pendant la mise à jour : {exc}")
            return False

    def _start_update_check(self) -> None:
        threading.Thread(target=self._check_update_worker, daemon=True).start()

    def _check_update_worker(self) -> None:
        status = _check_update_status(APP_DIR)

        def _apply() -> None:
            try:
                if status == "behind":
                    self.version_btn.configure(
                        text="MAJ disponible", state="normal",
                        fg_color="#d97706", hover_color="#b45309",
                    )
                elif status == "current":
                    self.version_btn.configure(
                        text="À jour", state="normal",
                        fg_color="#16a34a", hover_color="#15803d",
                    )
                else:
                    self.version_btn.configure(text="MAJ ?")
            except Exception:
                pass

        try:
            self.after(0, _apply)
        except Exception:
            pass


if __name__ == "__main__":
    try:
        from multiprocessing import freeze_support

        freeze_support()
    except Exception:
        pass
    app = AliceApp()
    app.mainloop()
