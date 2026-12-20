"""Command-line entry point for a DrawingDigest JSON file."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Sequence

from .analyzer import DigestValidationError, analyze_digest


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="solidworks-review",
        description="Exécute les règles déterministes du prototype sur un DrawingDigest JSON.",
    )
    parser.add_argument("digest", type=Path, help="chemin vers un DrawingDigest v0.1 JSON")
    parser.add_argument("-o", "--output", type=Path, help="écrire le rapport JSON dans ce fichier")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        with args.digest.open("r", encoding="utf-8") as stream:
            digest = json.load(stream)
        report = analyze_digest(digest)
    except (OSError, json.JSONDecodeError, DigestValidationError) as exc:
        print(f"Erreur: {exc}", file=sys.stderr)
        return 2

    output = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if args.output is None:
        sys.stdout.write(output)
        return 0

    try:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(output, encoding="utf-8")
    except OSError as exc:
        print(f"Erreur d'écriture: {exc}", file=sys.stderr)
        return 2
    print(args.output)
    return 0
