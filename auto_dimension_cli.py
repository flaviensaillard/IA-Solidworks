"""Command-line entry point for Windows users who prefer a terminal."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from solidworks_auto import SolidWorksAutoError, run_automatic_dimensioning


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Cotation automatique SolidWorks 2023 SP5 sur une copie .SLDDRW/.SLDPRT"
    )
    parser.add_argument("input", type=Path, help="Document source .SLDDRW ou .SLDPRT")
    parser.add_argument("--output", type=Path, help="Copie de sortie (nom automatique si omis)")
    parser.add_argument(
        "--scheme",
        choices=("baseline", "ordinate", "chain"),
        default="baseline",
        help="Schéma utilisé pour les vues d’un plan (par défaut: baseline)",
    )
    parser.add_argument(
        "--allow-duplicates",
        action="store_true",
        help="Ne pas bloquer l’enregistrement sur un candidat de doublon (inspection reste obligatoire)",
    )
    args = parser.parse_args(argv)

    def progress(message: str, percent: int) -> None:
        print(f"[{percent:3d}%] {message}", file=sys.stderr)

    try:
        report = run_automatic_dimensioning(
            args.input,
            args.output,
            scheme=args.scheme,
            strict_duplicates=not args.allow_duplicates,
            progress=progress,
        )
    except Exception as exc:
        print(f"Erreur : {exc}", file=sys.stderr)
        report = getattr(exc, "report", None)
        if isinstance(report, dict) and report.get("report"):
            print(f"Rapport : {report['report']}", file=sys.stderr)
        return 1
    summary = {
        key: report.get(key)
        for key in (
            "status",
            "input",
            "output",
            "report",
            "dimensions_before",
            "dimensions_after",
            "source_unchanged",
            "message",
        )
        if key in report
    }
    if report.get("quality"):
        summary["quality_counts"] = report["quality"].get("counts")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 2 if report.get("status") == "bloque_doublons" else 0


if __name__ == "__main__":
    raise SystemExit(main())
