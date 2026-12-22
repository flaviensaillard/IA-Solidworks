"""Command-line batch runner for SolidWorks Review."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Sequence

from .batch_review import BatchReviewError, analyze_batch


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="solidworks-review-batch",
        description="Vérifie un manifeste d'extraction, importe les JSON natifs et produit une revue déterministe du lot.",
    )
    parser.add_argument("reports_dir", type=Path, help="dossier contenant les JSON de rapports natifs")
    parser.add_argument("--manifest", type=Path, help="manifeste du lot; ses empreintes SHA-256 vérifient les rapports")
    parser.add_argument("-o", "--output", type=Path, required=True, help="nouveau JSON de revue de lot à créer")
    return parser


def _is_batch_review_output(path: Path) -> bool:
    try:
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return False
    return isinstance(payload, dict) and payload.get("format") == "solidworks_review_batch"


def _write_json_new(path: Path, payload: object) -> None:
    """Create a new JSON result exclusively; never replace an existing file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    serialized = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    created = False
    try:
        with path.open("x", encoding="utf-8", newline="\n") as stream:
            created = True
            stream.write(serialized)
            stream.flush()
    except FileExistsError as exc:
        raise FileExistsError(f"Le rapport de sortie existe déjà : {path}") from exc
    except OSError:
        if created:
            path.unlink(missing_ok=True)
        raise


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    reports_dir = args.reports_dir.expanduser().resolve()
    if not reports_dir.is_dir():
        print(f"Erreur: dossier de rapports introuvable : {reports_dir}", file=sys.stderr)
        return 2
    manifest_path = args.manifest.expanduser().resolve() if args.manifest else None
    if manifest_path is None:
        candidate = reports_dir / "solidworks-extractor-batch-manifest.json"
        if candidate.is_file():
            manifest_path = candidate.resolve()
    output_path = args.output.expanduser().resolve()
    if output_path.exists():
        print(f"Erreur: le rapport de sortie existe déjà : {output_path}", file=sys.stderr)
        return 2
    report_paths = sorted(
        (
            path
            for path in reports_dir.iterdir()
            if path.is_file()
            and path.suffix.casefold() == ".json"
            and (manifest_path is None or path.resolve() != manifest_path)
            and path.resolve() != output_path
            and not _is_batch_review_output(path)
        ),
        key=lambda path: path.name.casefold(),
    )
    try:
        review = analyze_batch(report_paths, manifest_path=manifest_path)
        _write_json_new(output_path, review)
    except (BatchReviewError, OSError) as exc:
        print(f"Erreur: {exc}", file=sys.stderr)
        return 2

    summary = review["summary"]
    print(
        "Revue écrite: {path} | dessins={drawings} | cotes={dimensions} | constats={findings} | intégrité={integrity}".format(
            path=args.output,
            drawings=summary["drawings_analyzed"],
            dimensions=summary["dimensions"],
            findings=summary["findings"],
            integrity=review["manifest_verification_status"],
        )
    )
    return 0 if not review.get("analysis_errors") and review.get("manifest_verification_status") != "partial_or_mismatched" else 1


if __name__ == "__main__":
    raise SystemExit(main())
