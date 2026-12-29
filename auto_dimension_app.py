"""Tkinter front-end for SolidWorks parts; drawings use the guided CLI.

The drawing path is deliberately redirected to ``guided_dimension_cli.py``:
this window must not expose the rejected whole-view automatic mode.
"""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any

from solidworks_auto import run_automatic_dimensioning

try:  # Keep the engine importable on Linux for deterministic unit tests.
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk
except ImportError:  # pragma: no cover - depends on the host Python installation
    tk = None
    filedialog = None
    messagebox = None
    ttk = None


class AutoDimensionApp:
    def __init__(self, root: Any = None) -> None:
        if tk is None:
            raise RuntimeError("tkinter est requis pour lancer l’interface graphique.")
        self.root = root or tk.Tk()
        self.root.title("Cotation SolidWorks 2023 — pièces et guidage des plans")
        self.root.geometry("760x560")
        self.root.minsize(680, 500)
        self.running = False
        self.source_var = tk.StringVar()
        self.output_var = tk.StringVar()
        self.scheme_var = tk.StringVar(value="baseline")
        self.strict_var = tk.BooleanVar(value=True)
        self.in_place_var = tk.BooleanVar(value=False)
        self._build()

    def _build(self) -> None:
        container = ttk.Frame(self.root, padding=16)
        container.pack(fill="both", expand=True)

        ttk.Label(
            container,
            text="Cotation DimXpert des pièces — SolidWorks 2023 SP5.0",
            font=("Segoe UI", 15, "bold"),
        ).pack(anchor="w")
        ttk.Label(
            container,
            text="Pièces .SLDPRT ici — plans .SLDDRW : scripts guidés, aperçu sans sauvegarde",
        ).pack(anchor="w", pady=(4, 14))

        source_frame = ttk.Frame(container)
        source_frame.pack(fill="x")
        ttk.Label(source_frame, text="Document source").grid(row=0, column=0, sticky="w")
        ttk.Entry(source_frame, textvariable=self.source_var).grid(
            row=1, column=0, columnspan=2, sticky="ew", pady=(3, 8)
        )
        ttk.Button(source_frame, text="Parcourir…", command=self._pick_source).grid(
            row=1, column=2, padx=(8, 0), pady=(3, 8)
        )
        source_frame.columnconfigure(0, weight=1)

        output_frame = ttk.Frame(container)
        output_frame.pack(fill="x")
        ttk.Label(output_frame, text="Copie de sortie (laissée vide pour un nom automatique)").grid(
            row=0, column=0, sticky="w"
        )
        self.output_entry = ttk.Entry(output_frame, textvariable=self.output_var)
        self.output_entry.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(3, 8))
        self.output_button = ttk.Button(output_frame, text="Choisir…", command=self._pick_output)
        self.output_button.grid(row=1, column=2, padx=(8, 0), pady=(3, 8))
        output_frame.columnconfigure(0, weight=1)

        options = ttk.Frame(container)
        options.pack(fill="x", pady=(4, 10))
        ttk.Label(options, text="Schéma DimXpert de la pièce").grid(row=0, column=0, sticky="w")
        ttk.Combobox(
            options,
            textvariable=self.scheme_var,
            values=("baseline", "ordinate", "chain"),
            state="readonly",
            width=14,
        ).grid(row=0, column=1, padx=(8, 18), sticky="w")
        ttk.Checkbutton(
            options,
            text="Bloquer l’enregistrement en cas de doublon possible",
            variable=self.strict_var,
        ).grid(row=0, column=2, sticky="w")
        ttk.Checkbutton(
            options,
            text="Modifier directement le source (test jetable, sans copie)",
            variable=self.in_place_var,
            command=self._update_mode,
        ).grid(row=1, column=0, columnspan=3, sticky="w", pady=(6, 0))

        self.start_button = ttk.Button(container, text="Lancer la cotation de la pièce", command=self._start)
        self.start_button.pack(fill="x", pady=(4, 10))
        self.progress = ttk.Progressbar(container, mode="determinate", maximum=100)
        self.progress.pack(fill="x")
        self.status_var = tk.StringVar(
            value="Sélectionnez une pièce .SLDPRT. Pour un plan, utilisez guided_dimension_cli.py."
        )
        ttk.Label(container, textvariable=self.status_var, wraplength=700).pack(anchor="w", pady=(6, 8))

        self.log = tk.Text(container, height=13, wrap="word", state="disabled")
        self.log.pack(fill="both", expand=True)
        ttk.Label(
            container,
            text=(
                "Prototype : le rapport doit être inspected. La cotation automatique ne certifie pas "
                "l absence de sous-cotation ou de sur-cotation pour un modèle arbitraire."
            ),
            wraplength=700,
            foreground="#8a4b00",
        ).pack(anchor="w", pady=(8, 0))
        self.root.protocol("WM_DELETE_WINDOW", self._close)
        self._update_mode()

    def _update_mode(self) -> None:
        state = "disabled" if self.in_place_var.get() else "normal"
        self.output_entry.configure(state=state)
        self.output_button.configure(state=state)

    def _pick_source(self) -> None:
        path = filedialog.askopenfilename(
            title="Choisir un plan ou une pièce SolidWorks",
            filetypes=[
                ("Documents SolidWorks", "*.SLDDRW *.slddrw *.SLDPRT *.sldprt"),
                ("Plans", "*.SLDDRW *.slddrw"),
                ("Pièces", "*.SLDPRT *.sldprt"),
                ("Tous les fichiers", "*.*"),
            ],
        )
        if path:
            self.source_var.set(path)
            if (
                Path(path).suffix.lower() != ".slddrw"
                and not self.output_var.get()
                and not self.in_place_var.get()
            ):
                source = Path(path)
                self.output_var.set(str(source.with_name(f"{source.stem}_cote_auto{source.suffix}")))
            if Path(path).suffix.lower() == ".slddrw":
                self.status_var.set(
                    "Le mode All=1 est désactivé. Utilisez guided_dimension_cli.py inspect/run."
                )
            else:
                self.status_var.set("Pièce sélectionnée. Fermez-la dans SolidWorks avant de lancer.")

    def _pick_output(self) -> None:
        source = self.source_var.get()
        extension = Path(source).suffix if source else ".SLDPRT"
        path = filedialog.asksaveasfilename(
            title="Choisir la copie de sortie",
            defaultextension=extension,
            filetypes=[("Document SolidWorks", f"*{extension}"), ("Tous les fichiers", "*.*")],
        )
        if path:
            self.output_var.set(path)

    def _append_log(self, message: str) -> None:
        self.log.configure(state="normal")
        self.log.insert("end", message.rstrip() + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def _set_progress(self, message: str, percent: int) -> None:
        self.status_var.set(message)
        self.progress.configure(value=max(0, min(100, int(percent))))
        self._append_log(message)

    def _start(self) -> None:
        source = self.source_var.get().strip()
        if not source:
            messagebox.showwarning("Document manquant", "Sélectionnez d’abord un document SolidWorks.")
            return
        if not Path(source).is_file():
            messagebox.showerror("Fichier introuvable", source)
            return
        if Path(source).suffix.lower() == ".slddrw":
            messagebox.showinfo(
                "Cotation guidée des plans",
                "Le mode automatique All=1 est désactivé car il peut surcoter le plan. "
                "Ouvrez une copie dans SolidWorks, sélectionnez la vue, les entités et les datums, "
                "puis utilisez guided_dimension_cli.py inspect et guided_dimension_cli.py run. "
                "Le mode guidé ne sauvegarde jamais automatiquement.",
            )
            return
        if self.running:
            return
        self.running = True
        self.start_button.configure(state="disabled")
        self.progress.configure(value=0)
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.configure(state="disabled")
        in_place = self.in_place_var.get()
        output = None if in_place else self.output_var.get().strip() or None
        scheme = self.scheme_var.get()
        strict = self.strict_var.get()

        def progress(message: str, percent: int) -> None:
            self.root.after(0, self._set_progress, message, percent)

        def worker() -> None:
            try:
                report = run_automatic_dimensioning(
                    source,
                    output,
                    scheme=scheme,
                    strict_duplicates=strict,
                    progress=progress,
                    in_place=in_place,
                )
            except Exception as exc:  # surfaced on the Tk thread below
                self.root.after(0, self._on_error, exc)
            else:
                self.root.after(0, self._on_success, report)

        threading.Thread(target=worker, daemon=True).start()

    def _finish(self) -> None:
        self.running = False
        self.start_button.configure(state="normal")

    def _on_success(self, report: dict[str, Any]) -> None:
        self._finish()
        self._set_progress(report.get("message", "Terminé"), 100)
        quality = report.get("quality") or {}
        counts = quality.get("counts") or {}
        self._append_log(
            f"Cotes avant/après : {report.get('dimensions_before')} / {report.get('dimensions_after')}\n"
            f"Doublons bloquants : {counts.get('duplicate_errors', 0)}\n"
            f"Rapport : {report.get('report', 'non disponible')}"
        )
        if report.get("output"):
            title = (
                "Document source modifié — inspection requise"
                if report.get("mode") == "in_place"
                else "Copie créée — inspection requise"
            )
            messagebox.showinfo(
                title,
                report.get("message", "Le document a été traité.")
                + "\n\n"
                + "Ouvrez le rapport JSON et vérifiez la cotation dans SolidWorks avant utilisation.",
            )
        else:
            messagebox.showwarning("Traitement bloqué", report.get("message", "Aucun fichier de sortie."))

    def _on_error(self, exc: Exception) -> None:
        self._finish()
        message = str(exc)
        self._set_progress(message, float(self.progress["value"] or 0))
        self._append_log(message)
        report = getattr(exc, "report", None)
        if isinstance(report, dict) and report.get("report"):
            self._append_log(f"Rapport d’erreur : {report['report']}")
        messagebox.showerror("Cotation automatique impossible", message)

    def _close(self) -> None:
        if self.running:
            messagebox.showwarning(
                "Traitement en cours",
                "Attendez la fin du traitement avant de fermer la fenêtre.",
            )
            return
        self.root.destroy()


def main() -> None:
    if tk is None:
        raise SystemExit("tkinter est absent de cette installation Python.")
    app = AutoDimensionApp()
    app.root.mainloop()


if __name__ == "__main__":
    main()
