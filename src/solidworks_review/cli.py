"""Command-line entry point for DrawingDigest and SolidWorks probe JSON files."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Sequence

from .analyzer import DigestValidationError, analyze_digest, validate_digest
from .probe_import import SolidWorksProbeImportError, import_solidworks_probe_report


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="solidworks-review",
        description="Normalise un rapport de sonde SolidWorks si nécessaire, puis exécute les règles déterministes.",
    )
    parser.add_argument(
        "input",
        type=Path,
        help="DrawingDigest v0.1 JSON ou rapport natif JSON pris en charge",
    )
    parser.add_argument("-o", "--output", type=Path, help="écrire le rapport d'analyse JSON dans ce fichier")
    parser.add_argument(
        "--digest-output",
        type=Path,
        help="écrire le DrawingDigest normalisé (utile avec un rapport natif)",
    )
    return parser


def _same_path(left: Path, right: Path) -> bool:
    return left.expanduser().resolve() == right.expanduser().resolve()


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _load_digest(payload: Any) -> dict[str, Any]:
    if isinstance(payload, dict) and "schema_version" in payload:
        return payload
    return import_solidworks_probe_report(payload)


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    for output_path in (args.output, args.digest_output):
        if output_path is not None and _same_path(output_path, args.input):
            print(
                "Erreur: un fichier de sortie ne peut pas remplacer le fichier d'entrée en lecture seule",
                file=sys.stderr,
            )
            return 2
    if args.output is not None and args.digest_output is not None and _same_path(args.output, args.digest_output):
        print("Erreur: --output et --digest-output doivent désigner deux fichiers différents", file=sys.stderr)
        return 2

    try:
        with args.input.open("r", encoding="utf-8") as stream:
            payload = json.load(stream)
        digest = _load_digest(payload)
        validate_digest(digest)
        report = analyze_digest(digest)
    except (
        OSError,
        UnicodeDecodeError,
        json.JSONDecodeError,
        DigestValidationError,
        SolidWorksProbeImportError,
    ) as exc:
        print(f"Erreur: {exc}", file=sys.stderr)
        return 2

    if args.digest_output is not None:
        try:
            _write_json(args.digest_output, digest)
        except OSError as exc:
            print(f"Erreur d'écriture du digest: {exc}", file=sys.stderr)
            return 2
        print(f"Digest normalisé: {args.digest_output}", file=sys.stderr)

    output = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if args.output is None:
        sys.stdout.write(output)
        return 0

    try:
        _write_json(args.output, report)
    except OSError as exc:
        print(f"Erreur d'écriture du rapport: {exc}", file=sys.stderr)
        return 2
    print(args.output)
    return 0
