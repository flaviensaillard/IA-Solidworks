"""Local Windows desktop UI for SolidWorks Review.

Tkinter is imported lazily so the deterministic review package remains usable
in headless environments. The UI never starts SolidWorks and never sends data
outside the machine; optional explanations go only to local Ollama.
"""

from __future__ import annotations

import json
import os
import queue
import tempfile
import threading
from pathlib import Path
from typing import Any

from .batch_review import BatchReviewError, analyze_batch
from .local_ai import LocalAIError, ask_local_ollama

_APP_TITLE = "SolidWorks Review — assistant BE"
_MANIFEST_NAME = "solidworks-extractor-batch-manifest.json"
_BATCH_REVIEW_FORMAT = "solidworks_review_batch"


def _batch_report_paths(folder: Path, manifest_path: Path | None = None) -> list[Path]:
    """List source JSONs, ignoring this application's own exported review JSONs."""
    manifest_resolved = manifest_path.resolve() if manifest_path is not None else None
    report_paths: list[Path] = []
    for path in folder.iterdir():
        if not path.is_file() or path.suffix.casefold() != ".json":
            continue
        resolved = path.resolve()
        if manifest_resolved is not None and resolved == manifest_resolved:
            continue
        try:
            payload = json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            report_paths.append(path)
            continue
        if isinstance(payload, dict) and payload.get("format") == _BATCH_REVIEW_FORMAT:
            continue
        report_paths.append(path)
    return sorted(report_paths, key=lambda path: path.name.casefold())


def _same_file_path(left: Path, right: Path) -> bool:
    try:
        if left.resolve() == right.resolve():
            return True
        return left.exists() and right.exists() and os.path.samefile(left, right)
    except OSError:
        return False


def _write_review_export(path: Path, payload: dict[str, Any], *, overwrite: bool) -> None:
    """Write a review without racing into an unconfirmed replacement."""
    path.parent.mkdir(parents=True, exist_ok=True)
    serialized = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    if not overwrite:
        created = False
        try:
            with path.open("x", encoding="utf-8", newline="\n") as stream:
                created = True
                stream.write(serialized)
                stream.flush()
        except OSError:
            if created:
                path.unlink(missing_ok=True)
            raise
        return

    temporary: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            newline="\n",
            prefix=f".{path.name}.",
            suffix=".tmp",
            dir=path.parent,
            delete=False,
        ) as stream:
            stream.write(serialized)
            temporary = Path(stream.name)
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def main() -> int:
    try:
        import tkinter as tk
        from tkinter import filedialog, messagebox, ttk
    except ImportError as exc:
        print(
            "Interface Windows indisponible : installe/répare Python 3.11 avec Tcl/Tk. "
            f"Détail: {exc}"
        )
        return 2

    class ReviewDesktopApp(tk.Tk):
        def __init__(self) -> None:
            super().__init__()
            self.title(_APP_TITLE)
            self.geometry("1360x900")
            self.minsize(1024, 720)
            self.configure(background="#f3f6fa")
            self.review: dict[str, Any] | None = None
            self.report_by_id: dict[str, dict[str, Any]] = {}
            self.finding_by_id: dict[str, dict[str, Any]] = {}
            self._ai_queue: queue.Queue[tuple[str, str]] = queue.Queue()
            self._ai_request_active = False
            self.status_var = tk.StringVar(value="Choisis le dossier de sortie contenant les JSON et le manifeste.")
            self.folder_var = tk.StringVar()
            self.model_var = tk.StringVar(value="qwen2.5:3b")
            self.question_var = tk.StringVar()
            self.metric_vars = {
                "drawings": tk.StringVar(value="—"),
                "dimensions": tk.StringVar(value="—"),
                "findings": tk.StringVar(value="—"),
                "gtol": tk.StringVar(value="—"),
                "feature_links": tk.StringVar(value="—"),
            }
            self._configure_style(tk, ttk)
            self._build_layout(tk, ttk, filedialog, messagebox)
            self.after(100, self._poll_ai_queue)

        @staticmethod
        def _configure_style(tk: Any, ttk: Any) -> None:
            style = ttk.Style()
            try:
                style.theme_use("clam")
            except tk.TclError:
                pass
            style.configure("App.TFrame", background="#f3f6fa")
            style.configure("Card.TFrame", background="#ffffff", relief="flat")
            style.configure("Header.TLabel", background="#f3f6fa", foreground="#12243a", font=("Segoe UI", 22, "bold"))
            style.configure("Subheader.TLabel", background="#f3f6fa", foreground="#53657a", font=("Segoe UI", 10))
            style.configure("MetricName.TLabel", background="#ffffff", foreground="#586a7e", font=("Segoe UI", 9))
            style.configure("MetricValue.TLabel", background="#ffffff", foreground="#123b59", font=("Segoe UI", 20, "bold"))
            style.configure("Section.TLabel", background="#f3f6fa", foreground="#17344f", font=("Segoe UI", 12, "bold"))
            style.configure("TButton", font=("Segoe UI", 9), padding=(10, 6))
            style.configure("Treeview", rowheight=27, font=("Segoe UI", 9), background="#ffffff", fieldbackground="#ffffff")
            style.configure("Treeview.Heading", font=("Segoe UI", 9, "bold"))
            style.configure("TLabel", font=("Segoe UI", 9))
            style.configure("TNotebook.Tab", font=("Segoe UI", 9, "bold"), padding=(12, 7))

        def _build_layout(self, tk: Any, ttk: Any, filedialog: Any, messagebox: Any) -> None:
            self._tk = tk
            self._ttk = ttk
            self._filedialog = filedialog
            self._messagebox = messagebox

            root = ttk.Frame(self, style="App.TFrame", padding=(22, 18))
            root.pack(fill="both", expand=True)

            header = ttk.Frame(root, style="App.TFrame")
            header.pack(fill="x", pady=(0, 14))
            ttk.Label(header, text=_APP_TITLE, style="Header.TLabel").pack(anchor="w")
            ttk.Label(
                header,
                text="Revue déterministe traçable · assistant IA local optionnel · validation finale par le BE",
                style="Subheader.TLabel",
            ).pack(anchor="w", pady=(3, 0))

            source = ttk.LabelFrame(root, text="Lot de rapports natifs", padding=(12, 10))
            source.pack(fill="x", pady=(0, 14))
            source.columnconfigure(1, weight=1)
            ttk.Label(source, text="Dossier de sortie SOLIDWORKS").grid(row=0, column=0, sticky="w", padx=(0, 10))
            ttk.Entry(source, textvariable=self.folder_var).grid(row=0, column=1, sticky="ew", padx=(0, 8))
            ttk.Button(source, text="Parcourir…", command=self._choose_folder).grid(row=0, column=2, padx=(0, 8))
            ttk.Button(source, text="Analyser le lot", command=self._load_batch).grid(row=0, column=3)
            ttk.Label(source, textvariable=self.status_var, foreground="#53657a").grid(
                row=1, column=0, columnspan=4, sticky="w", pady=(9, 0)
            )

            metrics = ttk.Frame(root, style="App.TFrame")
            metrics.pack(fill="x", pady=(0, 14))
            cards = [
                ("Dessins analysés", self.metric_vars["drawings"]),
                ("Cotes", self.metric_vars["dimensions"]),
                ("Constats à examiner", self.metric_vars["findings"]),
                ("Cadres GTol", self.metric_vars["gtol"]),
                ("Liens feature exacts", self.metric_vars["feature_links"]),
            ]
            for column, (label, variable) in enumerate(cards):
                metrics.columnconfigure(column, weight=1, uniform="metric")
                card = ttk.Frame(metrics, style="Card.TFrame", padding=(13, 10))
                card.grid(row=0, column=column, sticky="nsew", padx=(0 if column == 0 else 7, 0 if column == 4 else 7))
                ttk.Label(card, text=label, style="MetricName.TLabel").pack(anchor="w")
                ttk.Label(card, textvariable=variable, style="MetricValue.TLabel").pack(anchor="w", pady=(4, 0))

            body = ttk.Panedwindow(root, orient="horizontal")
            body.pack(fill="both", expand=True, pady=(0, 12))
            left = ttk.Frame(body, style="App.TFrame", padding=(0, 0, 8, 0))
            right = ttk.Frame(body, style="App.TFrame", padding=(8, 0, 0, 0))
            body.add(left, weight=1)
            body.add(right, weight=2)

            ttk.Label(left, text="Dessins", style="Section.TLabel").pack(anchor="w", pady=(0, 6))
            self.report_tree = ttk.Treeview(
                left,
                columns=("dimensions", "findings", "feature_links"),
                show="tree headings",
                selectmode="browse",
            )
            self.report_tree.heading("#0", text="Fichier / dessin")
            self.report_tree.heading("dimensions", text="Cotes")
            self.report_tree.heading("findings", text="Constats")
            self.report_tree.heading("feature_links", text="Liens exacts")
            self.report_tree.column("#0", width=220, minwidth=150)
            self.report_tree.column("dimensions", width=65, anchor="center")
            self.report_tree.column("findings", width=75, anchor="center")
            self.report_tree.column("feature_links", width=85, anchor="center")
            self.report_tree.pack(fill="both", expand=True)
            self.report_tree.bind("<<TreeviewSelect>>", self._on_report_select)

            ttk.Label(right, text="Constats déterministes", style="Section.TLabel").pack(anchor="w", pady=(0, 6))
            self.finding_tree = ttk.Treeview(
                right,
                columns=("severity", "annotation", "title", "status"),
                show="headings",
                selectmode="browse",
                height=10,
            )
            for column, title, width in (
                ("severity", "Niveau", 75),
                ("annotation", "Annotation", 175),
                ("title", "Constat", 330),
                ("status", "Statut", 115),
            ):
                self.finding_tree.heading(column, text=title)
                self.finding_tree.column(column, width=width, minwidth=70, anchor="w")
            self.finding_tree.pack(fill="both", expand=True)
            self.finding_tree.bind("<<TreeviewSelect>>", self._on_finding_select)

            detail_frame = ttk.LabelFrame(right, text="Preuves et limites", padding=(9, 7))
            detail_frame.pack(fill="both", expand=True, pady=(10, 0))
            self.detail_text = tk.Text(
                detail_frame,
                height=10,
                wrap="word",
                font=("Consolas", 9),
                background="#ffffff",
                foreground="#1f2937",
                relief="flat",
                padx=9,
                pady=8,
            )
            detail_scroll = ttk.Scrollbar(detail_frame, command=self.detail_text.yview)
            self.detail_text.configure(yscrollcommand=detail_scroll.set, state="disabled")
            self.detail_text.pack(side="left", fill="both", expand=True)
            detail_scroll.pack(side="right", fill="y")

            ai = ttk.LabelFrame(root, text="Assistant IA local — Ollama", padding=(12, 9))
            ai.pack(fill="x")
            ai.columnconfigure(1, weight=1)
            ttk.Label(ai, text="Modèle").grid(row=0, column=0, sticky="w", padx=(0, 7))
            ttk.Entry(ai, textvariable=self.model_var, width=20).grid(row=0, column=1, sticky="w", padx=(0, 12))
            ttk.Label(ai, text="Question sur le dessin sélectionné").grid(row=0, column=2, sticky="w", padx=(0, 7))
            ttk.Entry(ai, textvariable=self.question_var).grid(row=0, column=3, sticky="ew", padx=(0, 8))
            self.ai_button = ttk.Button(ai, text="Demander à Ollama", command=self._ask_ai)
            self.ai_button.grid(row=0, column=4)
            ai.columnconfigure(3, weight=1)
            self.ai_text = tk.Text(
                ai,
                height=4,
                wrap="word",
                font=("Segoe UI", 9),
                background="#ffffff",
                foreground="#1f2937",
                relief="flat",
                padx=8,
                pady=7,
            )
            self.ai_text.grid(row=1, column=0, columnspan=5, sticky="ew", pady=(9, 0))
            self.ai_text.insert(
                "1.0",
                "Ollama doit tourner en local sur 127.0.0.1:11434. L'IA explique les preuves existantes; elle ne crée pas de verdict.",
            )
            self.ai_text.configure(state="disabled")

            footer = ttk.Frame(root, style="App.TFrame")
            footer.pack(fill="x", pady=(9, 0))
            ttk.Label(
                footer,
                text="Aucun dessin n'est modifié. Les JSON ne quittent pas ce poste via cette application.",
                style="Subheader.TLabel",
            ).pack(side="left")
            ttk.Button(footer, text="Exporter la revue JSON…", command=self._export_review).pack(side="right")

        def _choose_folder(self) -> None:
            selected = self._filedialog.askdirectory(title="Choisir le dossier de sortie des rapports SOLIDWORKS")
            if selected:
                self.folder_var.set(selected)

        def _clear_results(self) -> None:
            self.review = None
            self._selected_report = None
            self._source_report_paths = []
            self._source_manifest_path = None
            for variable in self.metric_vars.values():
                variable.set("—")
            for tree in (self.report_tree, self.finding_tree):
                for item in tree.get_children():
                    tree.delete(item)
            self.report_by_id.clear()
            self.finding_by_id.clear()
            self._set_detail("")
            self._set_ai_text("Aucun lot chargé.")

        def _load_batch(self) -> None:
            if self._ai_request_active:
                self._messagebox.showwarning(_APP_TITLE, "Attends la réponse Ollama locale avant de charger un autre lot.")
                return
            folder_value = self.folder_var.get().strip()
            if not folder_value:
                self._messagebox.showwarning(_APP_TITLE, "Choisis d'abord le dossier contenant les JSON du lot.")
                return
            self._clear_results()
            self.status_var.set("Aucun lot chargé.")
            folder = Path(folder_value).expanduser()
            if not folder.is_dir():
                self.status_var.set("Échec du chargement : dossier introuvable.")
                self._messagebox.showerror(_APP_TITLE, f"Dossier introuvable : {folder}")
                return
            manifest_path = folder / _MANIFEST_NAME
            if not manifest_path.is_file():
                manifest_path = None
            report_paths = _batch_report_paths(folder, manifest_path)
            self.status_var.set("Vérification des empreintes et analyse déterministe en cours…")
            self.update_idletasks()
            try:
                review = analyze_batch(report_paths, manifest_path=manifest_path)
            except BatchReviewError as exc:
                self.status_var.set("Échec du chargement.")
                self._messagebox.showerror(_APP_TITLE, str(exc))
                return
            self.review = review
            self._source_report_paths = [path.resolve() for path in report_paths]
            self._source_manifest_path = manifest_path.resolve() if manifest_path is not None else None
            self._refresh_view()

        def _refresh_view(self) -> None:
            assert self.review is not None
            summary = self.review["summary"]
            self.metric_vars["drawings"].set(
                f"{summary['drawings_analyzed']}/{self.review.get('manifest', {}).get('requested_count') or summary['drawings_analyzed']}"
            )
            self.metric_vars["dimensions"].set(str(summary["dimensions"]))
            self.metric_vars["findings"].set(str(summary["findings"]))
            self.metric_vars["gtol"].set(str(summary["gtol_frames"]))
            self.metric_vars["feature_links"].set(str(summary["exact_dimension_feature_refs"]))
            integrity = self.review.get("manifest_verification_status", "not_checked")
            self.status_var.set(
                f"Intégrité du manifeste : {integrity} · {summary['drawings_analyzed']} rapport(s) analysé(s) · "
                f"{summary['findings']} constat(s) à examiner"
            )

            for item in self.report_tree.get_children():
                self.report_tree.delete(item)
            self.report_by_id.clear()
            for index, report in enumerate(self.review.get("reports", [])):
                item_id = f"report-{index}"
                report_summary = report["summary"]
                self.report_tree.insert(
                    "",
                    "end",
                    iid=item_id,
                    text=report["drawing_file_name"],
                    values=(
                        report_summary["dimensions"],
                        report_summary["finding_count"],
                        report_summary["exact_dimension_feature_refs"],
                    ),
                )
                self.report_by_id[item_id] = report
            if self.report_by_id:
                first = next(iter(self.report_by_id))
                self.report_tree.selection_set(first)
                self.report_tree.focus(first)
                self._on_report_select()
            if self.review.get("analysis_errors"):
                errors = self.review["analysis_errors"]
                self.status_var.set(self.status_var.get() + f" · {len(errors)} erreur(s) à ouvrir dans l'export JSON")

        def _on_report_select(self, _event: Any = None) -> None:
            selection = self.report_tree.selection()
            if not selection:
                return
            report = self.report_by_id.get(selection[0])
            if report is None:
                return
            self._selected_report = report
            for item in self.finding_tree.get_children():
                self.finding_tree.delete(item)
            self.finding_by_id.clear()
            for index, finding in enumerate(report["analysis"].get("findings", [])):
                item_id = f"finding-{index}"
                evidence = finding.get("evidence", {})
                dimension = evidence.get("dimension", {}) if isinstance(evidence, dict) else {}
                annotation = dimension.get("annotation_id") or "—"
                self.finding_tree.insert(
                    "",
                    "end",
                    iid=item_id,
                    values=(
                        finding.get("severity", "—"),
                        annotation,
                        finding.get("title", "Constat"),
                        finding.get("status", "—"),
                    ),
                )
                self.finding_by_id[item_id] = finding
            if not report["analysis"].get("findings"):
                readonly_evidence = report.get("opened_readonly_by_extractor")
                readonly_label = "oui" if readonly_evidence is True else "non" if readonly_evidence is False else "inconnu"
                self._set_detail(
                    "\n".join(
                        [
                            f"Dessin : {report.get('drawing_file_name', '—')}",
                            f"JSON chargé : {report.get('input_file_name', '—')}",
                            f"SHA-256 du rapport : {report.get('report_sha256', '—')}",
                            f"Ouverture en lecture seule (preuve rapport) : {readonly_label}",
                            "",
                            "Aucun constat déterministe pour ce dessin.",
                            "Cela ne prouve pas que le dessin est complet ou conforme.",
                        ]
                    )
                )
            else:
                first = next(iter(self.finding_by_id))
                self.finding_tree.selection_set(first)
                self.finding_tree.focus(first)
                self._on_finding_select()

        def _on_finding_select(self, _event: Any = None) -> None:
            selection = self.finding_tree.selection()
            if not selection:
                return
            finding = self.finding_by_id.get(selection[0])
            if finding is None:
                return
            report = getattr(self, "_selected_report", {})
            readonly_evidence = report.get("opened_readonly_by_extractor")
            readonly_label = "oui" if readonly_evidence is True else "non" if readonly_evidence is False else "inconnu"
            parts = [
                f"Dessin : {report.get('drawing_file_name', '—')}",
                f"JSON chargé : {report.get('input_file_name', '—')}",
                f"SHA-256 du rapport : {report.get('report_sha256', '—')}",
                f"Ouverture en lecture seule (preuve rapport) : {readonly_label}",
                "",
                f"{finding.get('title', 'Constat')} [{finding.get('severity', '—')} / {finding.get('status', '—')} ]",
                f"ID : {finding.get('finding_id', '—')}",
                f"Règle : {finding.get('rule_id', '—')}",
                "",
                str(finding.get("message", "")),
                "",
                f"Suggestion : {finding.get('suggestion', '—')}",
                "",
                "Référence normative :",
                json.dumps(finding.get("norm_reference", {}), ensure_ascii=False, indent=2),
                "",
                "Preuves :",
                json.dumps(finding.get("evidence", {}), ensure_ascii=False, indent=2),
            ]
            self._set_detail("\n".join(parts))

        def _set_detail(self, value: str) -> None:
            self.detail_text.configure(state="normal")
            self.detail_text.delete("1.0", "end")
            self.detail_text.insert("1.0", value[:30000])
            self.detail_text.configure(state="disabled")

        def _set_ai_text(self, value: str) -> None:
            self.ai_text.configure(state="normal")
            self.ai_text.delete("1.0", "end")
            self.ai_text.insert("1.0", value[:20000])
            self.ai_text.configure(state="disabled")

        def _ask_ai(self) -> None:
            if self.review is None:
                self._messagebox.showwarning(_APP_TITLE, "Charge d'abord un lot de rapports.")
                return
            if self._ai_request_active:
                return
            question = self.question_var.get().strip()
            if not question:
                self._messagebox.showwarning(_APP_TITLE, "Écris une question avant de solliciter Ollama.")
                return
            selected_report = getattr(self, "_selected_report", None)
            if selected_report is None:
                self._messagebox.showwarning(_APP_TITLE, "Sélectionne un dessin avant de solliciter Ollama.")
                return
            model = self.model_var.get().strip()
            self._ai_request_active = True
            self.ai_button.configure(state="disabled")
            self._set_ai_text("Interrogation d'Ollama local en cours…")
            worker = threading.Thread(
                target=self._ask_ai_worker,
                args=(
                    self.review,
                    question,
                    model,
                    selected_report.get("drawing_file_name"),
                    selected_report.get("report_sha256"),
                ),
                daemon=True,
            )
            try:
                worker.start()
            except RuntimeError as exc:
                self._ai_request_active = False
                self.ai_button.configure(state="normal")
                self._set_ai_text(f"Impossible de démarrer la requête locale : {exc}")

        def _ask_ai_worker(
            self,
            review: dict[str, Any],
            question: str,
            model: str,
            drawing_name: str | None,
            report_hash: str | None,
        ) -> None:
            try:
                answer = ask_local_ollama(
                    review,
                    question,
                    model=model,
                    drawing_file_name=drawing_name,
                    report_sha256=report_hash,
                )
            except LocalAIError as exc:
                self._ai_queue.put(("error", str(exc)))
                return
            except Exception as exc:
                self._ai_queue.put(("error", f"Erreur inattendue {type(exc).__name__}: {exc}"[:1000]))
                return
            self._ai_queue.put(("answer", f"Dessin : {drawing_name or 'inconnu'}\n\n{answer}"))

        def _poll_ai_queue(self) -> None:
            try:
                status, message = self._ai_queue.get_nowait()
            except queue.Empty:
                pass
            else:
                self._ai_request_active = False
                self.ai_button.configure(state="normal")
                if status == "error":
                    self._set_ai_text(f"IA locale indisponible : {message}")
                else:
                    self._set_ai_text(message)
            self.after(100, self._poll_ai_queue)

        def _export_review(self) -> None:
            if self.review is None:
                self._messagebox.showwarning(_APP_TITLE, "Charge un lot avant l'export.")
                return
            target = self._filedialog.asksaveasfilename(
                title="Exporter la revue déterministe",
                defaultextension=".json",
                filetypes=[("Rapport JSON", "*.json")],
                initialfile="solidworks-review-batch.json",
            )
            if not target:
                return
            path = Path(target).expanduser()
            protected_paths = list(getattr(self, "_source_report_paths", []))
            manifest_source = getattr(self, "_source_manifest_path", None)
            if manifest_source is not None:
                protected_paths.append(manifest_source)
            if any(_same_file_path(path, source_path) for source_path in protected_paths):
                self._messagebox.showerror(
                    _APP_TITLE,
                    "La revue ne peut pas remplacer un JSON source ni le manifeste du lot.",
                )
                return
            overwrite = path.exists()
            if overwrite and not self._messagebox.askyesno(_APP_TITLE, "Ce fichier existe. Le remplacer ?"):
                return
            try:
                _write_review_export(path, self.review, overwrite=overwrite)
            except OSError as exc:
                self._messagebox.showerror(_APP_TITLE, f"Échec de l'export : {exc}")
                return
            self.status_var.set(f"Revue exportée : {path.name}")

    app = ReviewDesktopApp()
    app.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
