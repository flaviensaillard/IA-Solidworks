"""Hash-verified batch import and deterministic review of native drawing reports.

Source report files are read-only inputs. Manifest report paths are never used
as local paths: report identity is matched by SHA-256 so copied/renamed uploads
can still be verified without trusting a filename.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from pathlib import Path
from typing import Any, Sequence

from .analyzer import DigestValidationError, analyze_digest, validate_digest
from .probe_import import SolidWorksProbeImportError, import_solidworks_probe_report
from .standards import resolve_general_tolerances

BATCH_REVIEW_VERSION = "0.1.0"
_MANIFEST_FORMAT = "solidworks_native_extractor_batch_manifest"
_SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$", re.IGNORECASE)


class BatchReviewError(ValueError):
    """Raised when a batch cannot be safely loaded or verified."""


def _read_json(path: Path) -> tuple[dict[str, Any], bytes]:
    try:
        raw = path.read_bytes()
        payload = json.loads(raw.decode("utf-8-sig"))
    except OSError as exc:
        raise BatchReviewError(f"Fichier illisible: {path.name} ({exc})") from exc
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise BatchReviewError(f"JSON invalide: {path.name} ({exc})") from exc
    if not isinstance(payload, dict):
        raise BatchReviewError(f"Le JSON doit contenir un objet: {path.name}")
    return payload, raw


def _count_unresolved_angular_sides(source_report: dict[str, Any]) -> int:
    dimensions = source_report.get("dimensions")
    if not isinstance(dimensions, list):
        return 0
    return sum(
        isinstance(dimension, dict)
        and isinstance(dimension.get("angular_shorter_side_measurement_evidence"), dict)
        and dimension["angular_shorter_side_measurement_evidence"].get("status") == "unresolved"
        for dimension in dimensions
    )


def _report_summary(source_report: dict[str, Any], analysis: dict[str, Any]) -> dict[str, Any]:
    coverage = analysis.get("coverage", {})
    if not isinstance(coverage, dict):
        coverage = {}
    findings = analysis.get("findings", [])
    if not isinstance(findings, list):
        findings = []
    dimensions = source_report.get("dimensions")
    notes = source_report.get("notes")
    by_severity: Counter[str] = Counter()
    for finding in findings:
        severity = finding.get("severity")
        if isinstance(severity, str):
            by_severity[severity] += 1
    return {
        "dimensions": int(coverage.get("dimensions_total", len(dimensions) if isinstance(dimensions, list) else 0) or 0),
        "notes": int(coverage.get("notes_total", len(notes) if isinstance(notes, list) else 0) or 0),
        "gtol_frames": int(coverage.get("geometric_tolerance_frames_total", 0) or 0),
        "exact_dimension_feature_refs": int(coverage.get("dimensions_with_exact_feature_ref", 0) or 0),
        "direct_annotation_feature_links": len(source_report.get("annotation_feature_links", []))
        if isinstance(source_report.get("annotation_feature_links"), list)
        else 0,
        "unresolved_angular_short_sides": _count_unresolved_angular_sides(source_report),
        "finding_count": len(findings),
        "findings_by_severity": dict(sorted(by_severity.items())),
        "general_tolerance_profile_status": coverage.get("general_tolerance_profile_status"),
        "geometric_tolerance_review_status": coverage.get("geometric_tolerance_review_status"),
    }


def analyze_batch(
    report_paths: Sequence[str | Path],
    *,
    manifest_path: str | Path | None = None,
) -> dict[str, Any]:
    """Analyze report JSONs; with a manifest, match reports only by SHA-256.

    The original reports and manifest are never modified. A manifest may contain
    absolute paths from another computer; only its counts, statuses, drawing
    names, and report digests are used here.
    """
    paths = [Path(item).expanduser().resolve() for item in report_paths]
    if not paths:
        raise BatchReviewError("Sélectionne au moins un rapport JSON.")
    normalized = [str(path).casefold() for path in paths]
    if len(normalized) != len(set(normalized)):
        raise BatchReviewError("Un même fichier JSON a été sélectionné plusieurs fois.")

    manifest: dict[str, Any] | None = None
    manifest_file: Path | None = None
    manifest_file_name: str | None = None
    expected_by_hash: dict[str, dict[str, Any]] = {}
    manifest_entries: list[dict[str, Any]] = []
    completed_entries_count = 0
    failed_entries_count = 0
    invalid_status_entries_count = 0
    if manifest_path is not None:
        manifest_file = Path(manifest_path).expanduser().resolve()
        if str(manifest_file).casefold() in normalized:
            raise BatchReviewError("Le manifeste ne peut pas aussi être traité comme un rapport.")
        manifest, _ = _read_json(manifest_file)
        manifest_file_name = manifest_file.name
        if manifest.get("format") != _MANIFEST_FORMAT:
            raise BatchReviewError(
                f"Format de manifeste non pris en charge: {manifest.get('format')!r}."
            )
        entries = manifest.get("entries")
        if not isinstance(entries, list) or any(not isinstance(entry, dict) for entry in entries):
            raise BatchReviewError("Le manifeste ne contient pas une liste d'entrées valide.")
        manifest_entries = entries
        for entry in entries:
            status = entry.get("status")
            if status == "failed":
                failed_entries_count += 1
                continue
            if status != "completed":
                invalid_status_entries_count += 1
                continue
            completed_entries_count += 1
            report_hash = entry.get("report_sha256")
            if not isinstance(report_hash, str) or not _SHA256_PATTERN.fullmatch(report_hash):
                continue
            normalized_hash = report_hash.lower()
            if normalized_hash in expected_by_hash:
                raise BatchReviewError("Le manifeste réutilise une empreinte de rapport.")
            expected_by_hash[normalized_hash] = entry

    matched_hashes: set[str] = set()
    seen_input_hashes: dict[str, str] = {}
    unmatched_input_files: list[str] = []
    duplicate_input_files: list[str] = []
    analysis_errors: list[dict[str, str]] = []
    reports: list[dict[str, Any]] = []

    for path in paths:
        try:
            source_report, raw = _read_json(path)
        except BatchReviewError as exc:
            analysis_errors.append({"file_name": path.name, "error": str(exc)})
            continue
        report_hash = hashlib.sha256(raw).hexdigest()
        previous_file = seen_input_hashes.get(report_hash)
        if previous_file is not None:
            duplicate_input_files.append(path.name)
            analysis_errors.append(
                {
                    "file_name": path.name,
                    "error": f"Le contenu est identique au rapport déjà chargé {previous_file!r}; doublon ignoré.",
                }
            )
            continue
        seen_input_hashes[report_hash] = path.name
        manifest_entry = expected_by_hash.get(report_hash) if manifest is not None else None
        if manifest is not None and manifest_entry is None:
            unmatched_input_files.append(path.name)
            continue
        if manifest_entry is not None:
            expected_drawing = manifest_entry.get("drawing_file_name")
            actual_drawing = source_report.get("drawing_file_name")
            if expected_drawing and actual_drawing != expected_drawing:
                analysis_errors.append(
                    {
                        "file_name": path.name,
                        "error": (
                            "Le nom du dessin dans le rapport ne correspond pas à l'entrée du manifeste "
                            f"({actual_drawing!r} != {expected_drawing!r})."
                        ),
                    }
                )
                continue
            matched_hashes.add(report_hash)

        try:
            digest = import_solidworks_probe_report(source_report)
            digest = resolve_general_tolerances(digest)
            validate_digest(digest)
            analysis = analyze_digest(digest)
        except (DigestValidationError, SolidWorksProbeImportError, ValueError, TypeError) as exc:
            analysis_errors.append({"file_name": path.name, "error": str(exc)})
            continue

        drawing_file_name = source_report.get("drawing_file_name")
        if not isinstance(drawing_file_name, str) or not drawing_file_name.strip():
            drawing_file_name = path.stem
        reports.append(
            {
                "drawing_file_name": drawing_file_name,
                "input_file_name": path.name,
                "report_sha256": report_hash,
                "manifest_status": manifest_entry.get("status") if manifest_entry else None,
                "opened_readonly_by_extractor": source_report.get("opened_readonly_by_extractor"),
                "summary": _report_summary(source_report, analysis),
                "analysis": analysis,
            }
        )

    missing_manifest_reports: list[str] = []
    integrity_status = "not_checked"
    manifest_summary: dict[str, Any] | None = None
    if manifest is not None:
        missing_manifest_reports = sorted(
            str(entry.get("drawing_file_name") or entry.get("index") or "unknown")
            for report_hash, entry in expected_by_hash.items()
            if report_hash not in matched_hashes
        )
        requested_count = manifest.get("requested_count")
        completed_count = manifest.get("completed_count")
        failed_count = manifest.get("failed_count")
        all_expected_matched = not missing_manifest_reports
        manifest_counts_consistent = (
            type(requested_count) is int
            and type(completed_count) is int
            and type(failed_count) is int
            and requested_count == len(manifest_entries)
            and completed_count == completed_entries_count
            and failed_count == failed_entries_count
            and invalid_status_entries_count == 0
            and len(expected_by_hash) == completed_entries_count
            and completed_count + failed_count == requested_count
        )
        integrity_status = (
            "verified"
            if all_expected_matched
            and not unmatched_input_files
            and not analysis_errors
            and manifest_counts_consistent
            and failed_count == 0
            and completed_count == requested_count
            else "partial_or_mismatched"
        )
        manifest_summary = {
            "file_name": manifest_file_name,
            "extractor_name": manifest.get("extractor_name"),
            "extractor_version": manifest.get("extractor_version"),
            "requested_count": requested_count,
            "completed_count": completed_count,
            "failed_count": failed_count,
            "read_only": manifest.get("read_only"),
            "matched_reports_by_sha256": len(matched_hashes),
            "missing_reports": missing_manifest_reports,
            "unmatched_input_files": sorted(unmatched_input_files),
            "duplicate_input_files": sorted(duplicate_input_files),
        }

    totals: Counter[str] = Counter()
    findings_by_rule: Counter[str] = Counter()
    findings_by_severity: Counter[str] = Counter()
    for item in reports:
        for key, value in item["summary"].items():
            if isinstance(value, int) and not isinstance(value, bool):
                totals[key] += value
        for finding in item["analysis"].get("findings", []):
            rule_id = finding.get("rule_id")
            severity = finding.get("severity")
            if isinstance(rule_id, str):
                findings_by_rule[rule_id] += 1
            if isinstance(severity, str):
                findings_by_severity[severity] += 1

    return {
        "format": "solidworks_review_batch",
        "schema_version": BATCH_REVIEW_VERSION,
        "manifest_verification_status": integrity_status,
        "manifest": manifest_summary,
        "summary": {
            "drawings_analyzed": len(reports),
            "drawings_with_analysis_errors": len(analysis_errors),
            "dimensions": totals["dimensions"],
            "notes": totals["notes"],
            "gtol_frames": totals["gtol_frames"],
            "exact_dimension_feature_refs": totals["exact_dimension_feature_refs"],
            "direct_annotation_feature_links": totals["direct_annotation_feature_links"],
            "unresolved_angular_short_sides": totals["unresolved_angular_short_sides"],
            "findings": totals["finding_count"],
            "findings_by_severity": dict(sorted(findings_by_severity.items())),
            "findings_by_rule": dict(sorted(findings_by_rule.items())),
        },
        "reports": reports,
        "analysis_errors": analysis_errors,
        "limitations": [
            "Les sorties sont une revue déterministe des données fournies, pas une certification de conformité.",
            "L'absence de constat n'est pas une preuve que le dessin est complet ou sans défaut.",
            "Une cote manquante ne peut être confirmée sans exigence attendue, couverture géométrique ou intention BE explicite.",
            "Les liens aux caractéristiques physiques ne sont pas inférés depuis une simple face ou entité attachée.",
            "L'assistant IA local peut expliquer les constats existants mais ne doit pas créer de preuve ou de verdict normatif.",
        ],
    }


__all__ = ["BATCH_REVIEW_VERSION", "BatchReviewError", "analyze_batch"]
