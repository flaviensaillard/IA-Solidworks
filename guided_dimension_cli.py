"""Console entry point for the guided, no-save SolidWorks drawing workflow."""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any

from guided_dimension import (
    inspect_guided_selection,
    parse_indices,
    run_guided_dimensioning,
)


def _print_selection(selection: list[dict[str, Any]]) -> None:
    print("Sélection relue au moment du run (indices commençant à 1) :", file=sys.stderr)
    for record in selection:
        print(
            f"  {record['index']}: {record['type']} | marque={record.get('mark')} | "
            f"vue={record.get('view_name') or '?'} | objet={record.get('object_name') or '?'} | "
            f"point={record.get('point')}",
            file=sys.stderr,
        )
        for error in record.get("errors") or []:
            print(f"      erreur de lecture: {error}", file=sys.stderr)
        for warning in record.get("warnings") or []:
            print(f"      information: {warning}", file=sys.stderr)


def _prompt_roles(selection: list[dict[str, Any]]) -> dict[str, list[int]]:
    print(
        "Dans SolidWorks, la sélection doit contenir exactement une vue, les entités "
        "à coter et les datums. Attribuez les indices ci-dessous.",
        file=sys.stderr,
    )
    print(
        "Pour un datum origine, laissez les datums horizontal et vertical vides.",
        file=sys.stderr,
    )
    return {
        "entities": parse_indices(input("Entités à coter (ex. 2,3) : ")),
        "horizontal_datum": parse_indices(input("Datum horizontal (vide si origine) : ")),
        "vertical_datum": parse_indices(input("Datum vertical (vide si origine) : ")),
        "origin_datum": parse_indices(input("Datum origine (vide sinon) : ")),
    }


def _confirm(plan: dict[str, Any]) -> bool:
    print("\nPlan guidé validé pour l’aperçu :", file=sys.stderr)
    print(f"  Vue : {plan['view_name']}", file=sys.stderr)
    print(f"  Entités : {plan['entities']}", file=sys.stderr)
    print(f"  Datum horizontal : {plan['horizontal_datum']}", file=sys.stderr)
    print(f"  Datum vertical : {plan['vertical_datum']}", file=sys.stderr)
    print(f"  Datum origine : {plan['origin_datum']}", file=sys.stderr)
    answer = input(
        "Modifier le document en mémoire et lancer AutoDimension ? [o/N] "
    ).strip().lower()
    return answer in {"o", "oui", "y", "yes"}


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Cotation guidée SolidWorks 2023 : sélection explicite des entités et des datums, "
            "aperçu en mémoire sans sauvegarde automatique."
        )
    )
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("inspect", help="Lire la sélection active sans la modifier")
    run = commands.add_parser("run", help="Lancer un aperçu guidé en mémoire")
    run.add_argument(
        "--scheme", choices=("baseline", "ordinate", "chain"), default="baseline"
    )
    run.add_argument("--entities", help="Indices des entités à coter, ex. 2,3")
    run.add_argument("--horizontal-datum", help="Indices du datum horizontal")
    run.add_argument("--vertical-datum", help="Indices du datum vertical")
    run.add_argument("--origin-datum", help="Index du datum origine")
    run.add_argument(
        "--yes",
        action="store_true",
        help="Confirmer explicitement la modification en mémoire (toujours sans sauvegarde)",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        if args.command == "inspect":
            result = inspect_guided_selection()
            print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
            return 0

        role_arguments = {
            "entities": args.entities,
            "horizontal_datum": args.horizontal_datum,
            "vertical_datum": args.vertical_datum,
            "origin_datum": args.origin_datum,
        }
        supplied_roles = None
        if any(value is not None for value in role_arguments.values()):
            supplied_roles = {
                key: parse_indices(value) if value is not None else []
                for key, value in role_arguments.items()
            }

        def role_provider(selection: list[dict[str, Any]]) -> dict[str, list[int]]:
            # Always show the selection read by this run, even when indices
            # came from a previous inspect command.  A changed selection is
            # visible before any mark is changed.
            _print_selection(selection)
            if supplied_roles is not None:
                return supplied_roles
            return _prompt_roles(selection)

        report = run_guided_dimensioning(
            scheme=args.scheme,
            roles=None,
            role_provider=role_provider,
            confirm=None if args.yes else _confirm,
            assume_yes=args.yes,
        )
        summary = {
            key: report.get(key)
            for key in (
                "status",
                "mode",
                "input",
                "output",
                "report",
                "save_performed",
                "document_may_be_modified",
                "dimensions_before",
                "dimensions_after",
                "source_unchanged",
                "view",
                "warnings",
                "message",
            )
            if key in report
        }
        if report.get("quality"):
            summary["quality_counts"] = report["quality"].get("counts")
        print(json.dumps(summary, ensure_ascii=False, indent=2, default=str))
        status = str(report.get("status", ""))
        if status == "apercu_a_verifier":
            return 0
        if status == "apercu_surcote_a_verifier":
            return 2
        return 1
    except Exception as exc:
        print(f"Erreur : {exc}", file=sys.stderr)
        report = getattr(exc, "report", None)
        if isinstance(report, dict) and report.get("report"):
            print(f"Rapport : {report['report']}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
