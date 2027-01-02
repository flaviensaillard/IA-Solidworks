"""Alice: Assistante IA Solidworks - Desktop GUI (v1).

Single-drawing workflow:
1. Runs ``solidworks_extractor.py --include-model-geometry`` (read-only)
2. Runs ``analyze_drawing.py`` (deterministic ISO/B-Rep/GD&T checks)
3. Calls local Ollama (``qwen2.5:7b`` by default, or ``qwen2.5:3b``) so Alice
   reformulates the deterministic finding lines in French, always using "tu".
   The model's text is validated by ``alice_guard`` against the report before
   display; on any mismatch the deterministic lines are shown instead.

100% local. No data leaves the workstation.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

# Modes enfants de l'exe PyInstaller (« gele ») : la GUI relance sa propre
# copie pour l'extraction COM et l'analyse. Place AVANT les imports GUI :
# aucun tkinter/customtkinter n'est charge dans ces modes.
if __name__ == "__main__" and len(sys.argv) > 1 and sys.argv[1] in ("--alice-extract", "--alice-analyze", "--alice-dimxpert", "--alice-postanalyse", "--alice-export"):
    if sys.argv[1] == "--alice-extract":
        from solidworks_probe import main as _extract_main

        raise SystemExit(_extract_main(sys.argv[2:], tool_name="solidworks_extractor"))
    if sys.argv[1] == "--alice-dimxpert":  # §154 : cotation DimXpert officielle (feuille vierge)
        from dimxpert import main as _dimxpert_main

        raise SystemExit(_dimxpert_main(sys.argv[2:]))
    if sys.argv[1] == "--alice-postanalyse":  # §222 : second journal, lecture seule
        from dimxpert import main as _dimxpert_main

        raise SystemExit(_dimxpert_main(sys.argv[2:] + ["--postanalyse"]))
    if sys.argv[1] == "--alice-export":  # §277 : export PDF + DXF + STEP du plan
        from dimxpert import main as _dimxpert_main

        raise SystemExit(_dimxpert_main(sys.argv[2:] + ["--export"]))
    from analyze_drawing import main as _analyze_main

    raise SystemExit(_analyze_main(sys.argv[2:]))

from tkinter import filedialog, messagebox

import customtkinter as ctk
from PIL import Image

from alice_guard import rediger_avis  # garde-fou d'affichage (rejet dans le code)

APP_DIR = (
    Path(sys.executable).resolve().parent
    if getattr(sys, "frozen", False)
    else Path(__file__).resolve().parent
)
_BUNDLE_DIR = Path(getattr(sys, "_MEIPASS", APP_DIR))

# §154 : version du build lue depuis le fichier généré par alice.spec
# (« V153 »…), repli local si absent — aucun ancien module n'est lu.
try:
    _ALICE_VERSION = (_BUNDLE_DIR / "alice_version.txt").read_text(encoding="utf-8").strip() or "V154"
except Exception:
    _ALICE_VERSION = "V154"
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
    "Va droit au but avec des phrases concrètes et tranchées en reprenant UNIQUEMENT les informations présentes dans les lignes ci-dessous "
    "(ne mentionne jamais de valeur, de lettre de référence, de vue ou de matériau qui n'y figure pas). "
    "N'écris JAMAIS la phrase de conclusion 'Sinon, je ne détecte pas d'autres erreurs.' : "
    "elle sera ajoutée automatiquement à la toute fin. "
    "S'il n'y a aucune erreur ni avertissement, réponds exactement : "
    "'Aucune erreur détectée, tu peux envoyer en fabrication !' "
    "N'invente JAMAIS de valeur ou de défaut qui n'est pas dans les lignes."
)


def call_ollama(model: str, lignes: list[str]) -> str:
    # Le modèle ne reçoit plus le JSON du rapport : uniquement les lignes
    # déjà rédigées par le code (une par finding, alice_guard), à reformuler.
    # La validation du texte produit se fait ensuite dans alice_guard.
    payload = {
        "model": model,
        "system": SYSTEM_PROMPT,
        "prompt": (
            "Voici les constats déterministes du plan à reformuler en français :\n\n"
            + "\n".join(lignes)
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


def lister_plans_dossier(folder: Path) -> list[Path]:
    """Tous les .SLDDRW d'un dossier, sous-dossiers IGNORÉS (§82).

    Seuls les plans directement présents dans `folder` sont retenus :
    ni les sous-dossiers ni leur contenu n'entrent dans le lot —
    pour l'analyse et la cotation DimXpert, qui passent tous deux par
    cette liste. Tri par nom (ordre stable d'un
    lot), fichiers temporaires SolidWorks (~$...) exclus.
    """
    racine = Path(folder)
    if not racine.is_dir():
        return []
    plans = [p_ for p_ in racine.iterdir()
             if p_.is_file() and p_.suffix.lower() == ".slddrw"
             and not p_.name.startswith("~$")]
    plans.sort(key=lambda p_: p_.name.lower())
    return plans


def _resume_campagne(nom, lignes, retour, timeout=False, duree_s=0.0, erreur=""):
    """§307 : résumé compact d'une pièce de campagne (une ligne).

    Marqueurs stables du journal dimxpert : « terminé : X/Y »,
    §248 gardées/supprimées, §296 bulles posées, comptages
    ILLISIBLE / non posée, Traceback, SolidWorks injoignable.
    Écrit au fil de l'eau dans raw_json/bilan_campagne.txt : si la
    campagne s'interrompt à la pièce n, les n-1 premiers résumés
    sont déjà sur disque. Aucun champ n'est obligatoire — seuls le
    statut et le nom sont garantis."""
    import re as _re307

    lignes = list(lignes or [])
    if timeout:
        statut = "TIMEOUT"
    elif retour == 0:
        statut = "OK"
    elif retour is None:
        statut = "ERREUR"
    else:
        statut = f"ÉCHEC({retour})"
    morceaux = [f"[{statut}] {nom} — {int(duree_s)}s"]

    def _cherche(patron):
        trouve = None
        for _l307 in lignes:
            _trouve = _re307.search(patron, _l307)
            if _trouve:
                trouve = _trouve
        return trouve

    _m = _cherche(r"terminé : (\d+)/(\d+)")
    if _m:
        morceaux.append(f"{_m.group(1)}/{_m.group(2)} cotes")
    else:
        _m = _cherche(r"postanalyse terminée : (\d+) cote")
        if _m:
            morceaux.append(f"{_m.group(1)} cotes (postanalyse)")
    _m = _cherche(r"§248 : (\d+) cote\(s\) gardée\(s\), (\d+) supprimée\(s\)")
    if _m:
        morceaux.append(f"§248 {_m.group(1)}/{_m.group(2)}")
    _m = _cherche(r"§296 : (\d+) bulle\(s\) profilé\(s\) posée\(s\)")
    if _m:
        morceaux.append(f"bulle(s) {_m.group(1)}")
    morceaux.append(f"ILLISIBLE {sum(1 for _l307 in lignes if 'ILLISIBLE' in _l307)}")
    morceaux.append(f"non posée {sum(1 for _l307 in lignes if 'non posée :' in _l307)}")
    if erreur:
        morceaux.append(f"erreur lancement : {str(erreur)[:100]}")
    if any("SolidWorks injoignable" in _l307 for _l307 in lignes):
        morceaux.append("⚠ SW injoignable")
    if any(_l307.startswith("Traceback") for _l307 in lignes):
        morceaux.append("⚠ Traceback")
    if statut != "OK":
        _tail307 = [_l307.strip() for _l307 in lignes if _l307.strip()]
        if _tail307:
            morceaux.append("fin: " + " | ".join(_tail307[-3:])[:220])
    return " · ".join(morceaux)


class AliceApp(ctk.CTk):
    def __init__(self) -> None:
        super().__init__()
        ctk.set_appearance_mode("system")
        ctk.set_default_color_theme("blue")

        self.title(f"Alice: Assistante IA Solidworks — {_ALICE_VERSION}")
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

        # §154 : UNE seule cotation — la méthode DimXpert officielle
        # (schéma DimXpert du modèle importé dans les vues du plan).
        self.dimxpert_btn = ctk.CTkButton(
            header, text="Cotation par Alice", width=150, state="disabled",
            command=self._start_dimxpert,
            fg_color="#7c3aed", hover_color="#6d28d9",
        )
        self.dimxpert_btn.pack(side="right", padx=(0, 4))

        # §222 : second journal — analyse du plan après cotation
        # et suppressions manuelles (lecture seule).
        self.postanalyse_btn = ctk.CTkButton(
            header, text="Post-analyse (2e journal)", width=170, state="disabled",
            command=self._start_postanalyse,
            fg_color="#0f766e", hover_color="#115e59",
        )
        self.postanalyse_btn.pack(side="right", padx=(0, 4))
        self.pose_tout_var = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(
            header, text="Tout poser (expérimental)", variable=self.pose_tout_var,
        ).pack(side="right", padx=(0, 4))

        title_box = ctk.CTkFrame(header, fg_color="transparent")
        title_box.pack(side="left", fill="x", expand=True)
        ctk.CTkLabel(
            title_box, text="Alice: Assistante IA Solidworks", font=ctk.CTkFont(size=22, weight="bold")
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
        self.sans_ia_var = ctk.BooleanVar(value=False)

        ctk.CTkCheckBox(
            ctrl, text="Sans IA", variable=self.sans_ia_var, width=86
        ).pack(side="left", padx=(0, 6), pady=10)

        self.analyze_btn = ctk.CTkButton(
            ctrl, text="Analyse de cotation", width=150, state="disabled", command=self._start_analysis
        )
        self.analyze_btn.pack(side="left", padx=(6, 12), pady=10)

        # §277+§300 : case « enlever toutes les cotes et bulles déjà
        # présentes avant la cotation » — la cotation repart d'un
        # plan sans aucune cote ni bulle (fini les suppressions
        # manuelles entre deux essais).
        opts = ctk.CTkFrame(self, fg_color="transparent")
        opts.pack(fill="x", padx=20, pady=(0, 2))
        self.purge_var = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(
            opts, text="Effacer toutes les cotes et bulles existantes avant la cotation",
            variable=self.purge_var,
        ).pack(side="left", padx=12, pady=2)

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

        # §277 : export du plan (ou du dossier) sélectionné ;
        # §286 : cases à cocher des formats à exporter (PDF/DXF/STEP) ;
        # §313 : PNG (haute résolution) décochée par défaut = les
        # exports habituels ne changent pas ; cocher pour l'image.
        self.export_vars = {}
        self.export_checks = {}
        for _fmt286 in ("PDF", "DXF", "STEP", "PNG"):
            _var286 = ctk.BooleanVar(value=(_fmt286 != "PNG"))
            self.export_vars[_fmt286] = _var286
            _cb286 = ctk.CTkCheckBox(
                footer, text=_fmt286, variable=_var286, width=64)
            _cb286.pack(side="left", padx=(6, 0), pady=10)
            self.export_checks[_fmt286] = _cb286
        self.export_btn = ctk.CTkButton(
            footer, text="Exporter", width=110, state="disabled",
            fg_color="#0369a1", hover_color="#075985", command=self._start_export,
        )
        self.export_btn.pack(side="left", padx=(8, 0), pady=10)

        self._start_update_check()

    def _pick_file(self) -> None:
        path_str = filedialog.askopenfilename(
            title="Choisir un plan SolidWorks",
            filetypes=[("Plans SolidWorks", "*.SLDDRW;*.slddrw"), ("Tous les fichiers", "*.*")],
        )
        if not path_str:
            return
        if Path(path_str).is_dir():  # §235 : dossier tapé au sélecteur de fichier
            self._set_folder(Path(path_str))
            return
        self.selected_file = Path(path_str)
        self.selected_files = [self.selected_file]
        self.file_label.configure(text=self.selected_file.name)
        self.analyze_btn.configure(state="normal")
        self.dimxpert_btn.configure(state="normal")
        self.postanalyse_btn.configure(state="normal")
        self.export_btn.configure(state="normal")
        self._set_export_checks("normal")  # §286
        self.status_label.configure(text=f"Prête à analyser : {self.selected_file.name}")

    def _pick_folder(self) -> None:
        dir_str = filedialog.askdirectory(title="Choisir un dossier contenant des plans .SLDDRW")
        if not dir_str:
            return
        self._set_folder(Path(dir_str))

    def _set_folder(self, folder) -> None:  # §235 : partagé fichier/dossier
        # §82 : dossier NON récursif (sous-dossiers ignorés) pour
        # l'analyse, les cotations de lot et l'export PNG — seuls les
        # .SLDDRW directement dans le dossier choisi comptent.
        files = lister_plans_dossier(folder)
        if not files:
            messagebox.showwarning("Dossier vide", "Aucun fichier .SLDDRW trouvé dans ce dossier.")
            return
        self.selected_file = files[0]
        self.selected_files = files
        self.file_label.configure(text=f"{folder.name} ({len(files)} plans)")
        self.analyze_btn.configure(state="normal")
        self.dimxpert_btn.configure(state="normal")
        self.postanalyse_btn.configure(state="normal")
        self.export_btn.configure(state="normal")
        self._set_export_checks("normal")  # §286
        self.status_label.configure(text=f"Prête à analyser {len(files)} plans dans {folder.name} (sous-dossiers ignorés)")

    def _set_status(self, text: str, badge_text: str | None = None, color: str | None = None) -> None:
        self.after(0, lambda: self.status_label.configure(text=text))
        if badge_text and color:
            self.after(0, lambda: self.badge.configure(text=badge_text, fg_color=color))

    def _set_output(self, text: str) -> None:
        def _update() -> None:
            self.output.delete("1.0", "end")
            self.output.insert("1.0", text)
            self.last_report_text = text

        self.after(0, _update)

    def _start_analysis(self) -> None:
        if not getattr(self, "selected_files", None):
            return
        self.analyze_btn.configure(state="disabled")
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

                    # Step 3: Rédaction IA gardée par alice_guard (rejet dans
                    # le code si le texte cite un élément hors rapport) ou,
                    # en mode « Sans IA », liste déterministe directe.
                    if self.sans_ia_var.get():
                        self._set_status(
                            f"{prefix}Liste déterministe (sans IA) : {drawing.name}…")
                        review = rediger_avis(report, None)
                    else:
                        self._set_status(f"{prefix}Rédaction Alice ({model}) : {drawing.name}…")
                        review = rediger_avis(
                            report, lambda lignes: call_ollama(model, lignes))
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

    # ------------------------------------------------------------------
    # Cotation par Alice (méthode officielle, §154 — seul mode de cotation)
    # ------------------------------------------------------------------

    def _start_dimxpert(self) -> None:
        if not getattr(self, "selected_files", None):
            return
        self.dimxpert_btn.configure(state="disabled")
        self.postanalyse_btn.configure(state="disabled")
        self.analyze_btn.configure(state="disabled")
        self.export_btn.configure(state="disabled")
        self._set_export_checks("disabled")  # §286
        self._set_status("Cotation par Alice : schéma du modèle puis import dans les vues…",
                         "DimXpert…", "#7c3aed")
        threading.Thread(target=self._run_dimxpert,
                         args=("cotation", bool(self.pose_tout_var.get()),
                               bool(self.purge_var.get())),
                         daemon=True).start()

    def _start_postanalyse(self) -> None:
        # §222 : second journal — énumère les cotes présentes sur
        # le plan après le tri manuel (lecture seule).
        if not getattr(self, "selected_files", None):
            return
        self.dimxpert_btn.configure(state="disabled")
        self.postanalyse_btn.configure(state="disabled")
        self.analyze_btn.configure(state="disabled")
        self.export_btn.configure(state="disabled")
        self._set_export_checks("disabled")  # §286
        self._set_status("Post-analyse : énumération des cotes présentes sur le plan…",
                         "Post-analyse", "#0f766e")
        threading.Thread(target=self._run_dimxpert,
                         args=("postanalyse", False), daemon=True).start()

    def _run_dimxpert(self, mode="cotation", pose_tout=False, purge=False) -> None:  # §277 : purge
        sections: list[str] = []
        resumes307: list[str] = []  # §307 : bilan compact de campagne
        try:
            drawings: list[Path] = list(getattr(self, "selected_files", []))
            py_exe = sys.executable
            raw_dir = APP_DIR / "raw_json"
            raw_dir.mkdir(exist_ok=True)
            _bilan307 = raw_dir / ("bilan_postanalyse.txt" if mode == "postanalyse"
                                   else "bilan_campagne.txt")  # §307
            _entete307 = (f"Campagne {'post-analyse' if mode == 'postanalyse' else 'cotation'}"
                          f"{' tout poser' if pose_tout else ''}{' avec purge' if purge else ''} — "
                          f"{time.strftime('%Y-%m-%d %H:%M:%S')} — {len(drawings)} plan(s)\n")

            _bilan_err309 = []  # §309 : 1re erreur d'écriture du bilan (visible)

            def _ecrit_bilan307():
                try:
                    _bilan307.write_text(_entete307 + "\n".join(resumes307) + "\n",
                                         encoding="utf-8")
                except Exception as _exc309:
                    # §309 (terrain §308 : bilan_campagne.txt « vieux »
                    # dans dist\Alice\raw_json, échecs avalés en silence) :
                    # l'erreur sort au journal de campagne une seule fois.
                    if not _bilan_err309:
                        _bilan_err309.append(str(_exc309)[:120])
                        sections.append(
                            f"[bilan §309] écriture impossible dans {_bilan307} : "
                            f"{_bilan_err309[0]} — récap non tenu à jour "
                            f"dans ce fichier.")

            sections.append(f"[bilan §307] récap incrémental : {_bilan307}")  # §309 : chemin visible
            _ecrit_bilan307()  # §307 : bilan présent dès la première pièce
            for idx, drawing in enumerate(drawings, start=1):
                prefix = f"[{idx}/{len(drawings)}] " if len(drawings) > 1 else ""
                _mode_arg = "--alice-postanalyse" if mode == "postanalyse" else "--alice-dimxpert"
                cmd = (
                    [py_exe, _mode_arg]
                    if getattr(sys, "frozen", False)
                    else [py_exe, str(APP_DIR / "dimxpert.py")]
                )
                _args_plan = [str(drawing)]
                if mode == "postanalyse":
                    _args_plan.append("--postanalyse")
                elif pose_tout:
                    _args_plan.append("--pose-tout")
                if purge and mode == "cotation":  # §277 : case « Effacer les cotes existantes »
                    _args_plan.append("--purge-cotes")
                sections.append(f"=== {drawing.name} ===")
                self._set_status(f"{prefix}{'Post-analyse' if mode == 'postanalyse' else 'Cotation par Alice'} : {drawing.name}…",
                                 "Post-analyse…" if mode == "postanalyse" else "DimXpert…",
                                 "#0f766e" if mode == "postanalyse" else "#7c3aed")
                try:
                    import queue as _queue

                    file_q: _queue.Queue = _queue.Queue()

                    def _reader(proc, q=file_q):
                        try:
                            while True:
                                ligne = proc.stdout.readline()
                                if not ligne:
                                    break
                                q.put(ligne)
                        except Exception:
                            pass
                        q.put(None)

                    _t0_307 = time.time()  # §307 : durée + timeout de la pièce
                    _timeout307 = False
                    proc = subprocess.Popen(
                        cmd + _args_plan, stdout=subprocess.PIPE,
                        stderr=subprocess.STDOUT, text=True, errors="replace")
                    threading.Thread(target=_reader, args=(proc,), daemon=True).start()
                    deadline = time.time() + 900
                    lignes_plan: list[str] = []
                    while True:
                        try:
                            item = file_q.get(timeout=1.0)
                        except _queue.Empty:
                            if time.time() > deadline:
                                proc.kill()
                                _timeout307 = True  # §307
                                lignes_plan.append("Cotation interrompue (délai dépassé).")
                                break
                            continue
                        if item is None:
                            break
                        lignes_plan.append(item.rstrip("\n"))
                        self._set_output("\n\n".join(sections + ["\n".join(lignes_plan)]))
                    proc.wait()
                    sections.append("\n".join(lignes_plan))
                    _nom_journal = (f"{drawing.stem}_postanalyse_journal.txt"
                                    if mode == "postanalyse"
                                    else f"{drawing.stem}_dimxpert_journal"
                                    f"{'_posetout' if pose_tout else ''}{'_purge' if purge else ''}.txt")
                    (raw_dir / _nom_journal).write_text(
                        "\n".join(lignes_plan), encoding="utf-8")
                    if proc.returncode == 0:
                        sections.append(f"[{drawing.name}] {'post-analyse terminée (second journal ci-dessus).' if mode == 'postanalyse' else 'cotation par Alice terminée (voir journal ci-dessus).'}")
                    else:
                        sections.append(f"[{drawing.name}] échec ou import sans gain — voir le journal ci-dessus.")
                    resumes307.append(_resume_campagne(  # §307
                        drawing.name, lignes_plan, proc.returncode,
                        _timeout307, time.time() - _t0_307))
                    _ecrit_bilan307()
                except Exception as exc:
                    sections.append(f"[{drawing.name}] erreur de lancement : {exc}")
                    resumes307.append(_resume_campagne(  # §307
                        drawing.name, [], None, False,
                        time.time() - _t0_307, str(exc)))
                    _ecrit_bilan307()
            if len(drawings) > 1:
                try:
                    (raw_dir / "bilan_dimxpert_dossier.txt").write_text(
                        "\n\n".join(sections), encoding="utf-8")
                except Exception:
                    pass
            _nok307 = sum(1 for _r307 in resumes307 if _r307.startswith("[OK]"))  # §307
            self._set_status("Post-analyse terminée." if mode == "postanalyse"
                             else "Cotation par Alice terminée.",
                             (f"Campagne {_nok307}/{len(drawings)} OK" if len(drawings) > 1
                              else "Post-analyse" if mode == "postanalyse" else "DimXpert"),
                             "#0f766e" if mode == "postanalyse" else "#7c3aed")
        except Exception as exc:
            sections.append(f"Erreur pendant la cotation DimXpert : {exc}")
            self._set_status("Erreur pendant la cotation DimXpert.", "Erreur", "#dc2626")
        finally:
            texte = "\n\n".join(sections) if sections else "Aucun plan traité."
            self.after(0, lambda: self._show_journal(texte))
            self.after(0, lambda: (self.dimxpert_btn.configure(state="normal"),
                                   self.analyze_btn.configure(state="normal"),
                                   self.postanalyse_btn.configure(state="normal"),
                                   self.export_btn.configure(state="normal"),
                                   self._set_export_checks("normal")))

    def _set_export_checks(self, etat: str) -> None:  # §286 : (dés)active les cases de formats
        for _cb in getattr(self, "export_checks", {}).values():
            try:
                _cb.configure(state=etat)
            except Exception:
                pass

    def _start_export(self) -> None:  # §277 ; §286 : formats cochés (cases PDF/DXF/STEP)
        if not getattr(self, "selected_files", None):
            return
        _fmts286 = [_f for _f in ("PDF", "DXF", "STEP", "PNG")
                    if self.export_vars[_f].get()]
        if not _fmts286:
            self._set_status("Export : coche au moins un format (PDF, DXF, STEP ou PNG).",
                             "Export", "#dc2626")
            return
        self.dimxpert_btn.configure(state="disabled")
        self.postanalyse_btn.configure(state="disabled")
        self.analyze_btn.configure(state="disabled")
        self.export_btn.configure(state="disabled")
        self._set_export_checks("disabled")
        self._set_status(f"Export {' + '.join(_fmts286)} du plan sélectionné…",
                         "Export…", "#0369a1")
        threading.Thread(target=self._run_export,
                         args=(",".join(_fmts286),), daemon=True).start()

    def _run_export(self, formats_csv: str = "PDF,DXF,STEP") -> None:  # §277 ; §286 : formats_csv
        _label286 = formats_csv.replace(",", "+")  # §286 : libellés dynamiques
        sections: list[str] = []
        try:
            drawings: list[Path] = list(getattr(self, "selected_files", []))
            py_exe = sys.executable
            raw_dir = APP_DIR / "raw_json"
            raw_dir.mkdir(exist_ok=True)
            for idx, drawing in enumerate(drawings, start=1):
                prefix = f"[{idx}/{len(drawings)}] " if len(drawings) > 1 else ""
                cmd = (
                    [py_exe, "--alice-export"]
                    if getattr(sys, "frozen", False)
                    else [py_exe, str(APP_DIR / "dimxpert.py")]
                )
                sections.append(f"=== {drawing.name} ===")
                self._set_status(f"{prefix}Export {_label286} : {drawing.name}…",
                                 "Export…", "#0369a1")
                try:
                    import queue as _queue

                    file_q: _queue.Queue = _queue.Queue()

                    def _reader(proc, q=file_q):
                        try:
                            while True:
                                ligne = proc.stdout.readline()
                                if not ligne:
                                    break
                                q.put(ligne)
                        except Exception:
                            pass
                        q.put(None)

                    proc = subprocess.Popen(
                        cmd + [str(drawing), "--export", f"--formats={formats_csv}"], stdout=subprocess.PIPE,
                        stderr=subprocess.STDOUT, text=True, errors="replace")
                    threading.Thread(target=_reader, args=(proc,), daemon=True).start()
                    deadline = time.time() + 900
                    lignes_plan: list[str] = []
                    while True:
                        try:
                            item = file_q.get(timeout=1.0)
                        except _queue.Empty:
                            if time.time() > deadline:
                                proc.kill()
                                lignes_plan.append("Export interrompu (délai dépassé).")
                                break
                            continue
                        if item is None:
                            break
                        lignes_plan.append(item.rstrip("\n"))
                        self._set_output("\n\n".join(sections + ["\n".join(lignes_plan)]))
                    proc.wait()
                    sections.append("\n".join(lignes_plan))
                    try:
                        (raw_dir / f"{drawing.stem}_export_journal.txt").write_text(
                            "\n".join(lignes_plan), encoding="utf-8")
                    except Exception:
                        pass
                    if proc.returncode == 0:
                        sections.append(f"[{drawing.name}] export terminé ({_label286} déposé(s) à côté du plan).")
                    else:
                        sections.append(f"[{drawing.name}] export incomplet — voir le journal ci-dessus.")
                except Exception as exc:
                    sections.append(f"[{drawing.name}] erreur de lancement : {exc}")
            self._set_status("Export terminé.", "Export", "#0369a1")
        except Exception as exc:
            sections.append(f"Erreur pendant l'export : {exc}")
            self._set_status("Erreur pendant l'export.", "Erreur", "#dc2626")
        finally:
            texte = "\n\n".join(sections) if sections else "Aucun plan traité."
            self.after(0, lambda: self._show_journal(texte, f"Export {_label286} — journal"))
            self.after(0, lambda: (self.dimxpert_btn.configure(state="normal"),
                                   self.analyze_btn.configure(state="normal"),
                                   self.postanalyse_btn.configure(state="normal"),
                                   self.export_btn.configure(state="normal"),
                                   self._set_export_checks("normal")))

    def _show_journal(self, texte: str, titre: str = "Cotation par Alice — journal") -> None:  # §277 : titre (export)
        win = ctk.CTkToplevel(self)
        win.title(titre)
        win.geometry("720x560")
        win.minsize(520, 380)
        try:
            if ICO_PATH.is_file():
                win.iconbitmap(str(ICO_PATH))
        except Exception:
            pass
        ctk.CTkLabel(
            win,
            text="Schéma DimXpert du modèle importé dans les vues ; plan enregistré sur lui-même (modèle non enregistré).",
            text_color="gray",
        ).pack(anchor="w", padx=16, pady=(14, 4))
        box = ctk.CTkTextbox(win, wrap="word", font=ctk.CTkFont(size=12))
        box.pack(fill="both", expand=True, padx=16, pady=(4, 8))
        box.insert("end", texte)
        box.configure(state="disabled")

        def copie_journal():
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
            win, variable=self.model_var, values=["qwen3.5:4b", "qwen2.5:7b", "qwen3:8b", "qwen2.5:14b", "qwen3:14b", "qwen2.5:3b"], width=200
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
