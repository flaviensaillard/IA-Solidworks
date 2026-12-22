"""Command-line entry point for DrawingDigest and SolidWorks probe JSON files."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Sequence

from .analyzer import DigestValidationError, analyze_digest, validate_digest
from .feature_links import FeatureLinkInputError, apply_provided_feature_links
from .probe_import import (
    SolidWorksProbeImportError,
    apply_angular_shorter_side_inputs,
    apply_provided_dimension_interpretations,
    apply_provided_dimension_role_interpretations,
    apply_provided_standard_note,
    import_solidworks_probe_report,
)
from .standards import resolve_general_tolerances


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
    parser.add_argument(
        "--angular-shorter-side-lengths",
        type=Path,
        help="sidecar JSON de mesures explicites, rattachées par annotation_id, pour les cotes angulaires",
    )
    parser.add_argument(
        "--standard-note-input",
        type=Path,
        help="sidecar JSON d'une désignation générale explicite (par exemple une exception au défaut projet), avec provenance",
    )
    parser.add_argument(
        "--dimension-interpretation-input",
        type=Path,
        help="sidecar JSON d'interprétations de mesure explicitement fournies par annotation_id, avec provenance",
    )
    parser.add_argument(
        "--dimension-role-input",
        type=Path,
        help="sidecar JSON d'interprétations de rôle spécifiques au dessin, rattachées par annotation_id, avec provenance",
    )
    parser.add_argument(
        "--feature-link-input",
        type=Path,
        help="sidecar JSON de liens humains exacts entre cotes/cadres GTol et caractéristiques du modèle",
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
    input_sidecars = [
        path
        for path in (
            args.angular_shorter_side_lengths,
            args.standard_note_input,
            args.dimension_interpretation_input,
            args.dimension_role_input,
            args.feature_link_input,
        )
        if path is not None
    ]
    if any(_same_path(sidecar, args.input) for sidecar in input_sidecars):
        print("Erreur: le rapport d'entrée et les sidecars doivent être des fichiers distincts", file=sys.stderr)
        return 2
    for index, sidecar in enumerate(input_sidecars):
        if any(_same_path(sidecar, other) for other in input_sidecars[index + 1 :]):
            print("Erreur: les sidecars d'entrée doivent être des fichiers différents", file=sys.stderr)
            return 2
    for output_path in (args.output, args.digest_output):
        if output_path is not None and _same_path(output_path, args.input):
            print(
                "Erreur: un fichier de sortie ne peut pas remplacer le fichier d'entrée en lecture seule",
                file=sys.stderr,
            )
            return 2
        if output_path is not None and any(_same_path(output_path, sidecar) for sidecar in input_sidecars):
            print("Erreur: un fichier de sortie ne peut pas remplacer un sidecar en lecture seule", file=sys.stderr)
            return 2
    if args.output is not None and args.digest_output is not None and _same_path(args.output, args.digest_output):
        print("Erreur: --output et --digest-output doivent désigner deux fichiers différents", file=sys.stderr)
        return 2

    try:
        with args.input.open("r", encoding="utf-8") as stream:
            payload = json.load(stream)
        digest = _load_digest(payload)
        if args.standard_note_input is not None:
            with args.standard_note_input.open("r", encoding="utf-8") as stream:
                standard_note_payload = json.load(stream)
            digest = apply_provided_standard_note(digest, standard_note_payload)
        if args.dimension_interpretation_input is not None:
            with args.dimension_interpretation_input.open("r", encoding="utf-8") as stream:
                interpretation_payload = json.load(stream)
            digest = apply_provided_dimension_interpretations(digest, interpretation_payload)
        if args.dimension_role_input is not None:
            with args.dimension_role_input.open("r", encoding="utf-8") as stream:
                role_payload = json.load(stream)
            digest = apply_provided_dimension_role_interpretations(digest, role_payload)
        if args.angular_shorter_side_lengths is not None:
            with args.angular_shorter_side_lengths.open("r", encoding="utf-8") as stream:
                sidecar_payload = json.load(stream)
            digest = apply_angular_shorter_side_inputs(digest, sidecar_payload)
        if args.feature_link_input is not None:
            with args.feature_link_input.open("r", encoding="utf-8") as stream:
                feature_link_payload = json.load(stream)
            digest = apply_provided_feature_links(digest, feature_link_payload)
        validate_digest(digest)
        digest = resolve_general_tolerances(digest)
        validate_digest(digest)
        report = analyze_digest(digest)
    except (
        OSError,
        UnicodeDecodeError,
        json.JSONDecodeError,
        DigestValidationError,
        FeatureLinkInputError,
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
