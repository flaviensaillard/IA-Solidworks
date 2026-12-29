"""Command-line entry point for Windows users who prefer a terminal."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from solidworks_auto import SolidWorksAutoError, run_automatic_dimensioning


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Cotation DimXpert automatique d’une pièce SolidWorks 2023 SP5. "
            "Pour un plan, utilisez guided_dimension_cli.py (aperçu guidé sans sauvegarde)."
        )
    )
    parser.add_argument("input", type=Path, help="Pièce source .SLDPRT (.SLDDRW est refusé)")
    parser.add_argument("--output", type=Path, help="Copie de sortie (nom automatique si omis)")
    parser.add_argument(
        "--in-place",
        "--direct",
        action="store_true",
        help="Modifier directement le fichier source, sans copie ni sauvegarde de secours (test jetable uniquement)",
    )
    parser.add_argument(
        "--scheme",
        choices=("baseline", "ordinate", "chain"),
        default="baseline",
        help="Option conservée pour compatibilité ; les plans utilisent guided_dimension_cli.py",
    )
    parser.add_argument(
        "--allow-duplicates",
        action="store_true",
        help="Ne pas bloquer l’enregistrement sur un candidat de doublon (inspection reste obligatoire)",
    )
    args = parser.parse_args(argv)
    if args.input.suffix.lower() == ".slddrw":
        print(
            "Erreur : le mode automatique All=1 des plans est désactivé. "
            "Utilisez guided_dimension_cli.py inspect puis guided_dimension_cli.py run.",
            file=sys.stderr,
        )
        return 2

    def progress(message: str, percent: int) -> None:
        print(f"[{percent:3d}%] {message}", file=sys.stderr)

    try:
        report = run_automatic_dimensioning(
            args.input,
            args.output,
            scheme=args.scheme,
            strict_duplicates=not args.allow_duplicates,
            progress=progress,
            in_place=args.in_place,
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
            "mode",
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
