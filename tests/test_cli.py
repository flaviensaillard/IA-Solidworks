from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from solidworks_review.cli import main


ROOT = Path(__file__).parents[1]
NATIVE_REPORT = ROOT / "reports" / "solidworks-probe-24-019-5298-2026-12-20-v4-line-sources-extended.json"
SYNTHETIC_DIGEST = ROOT / "examples" / "digest-synthetic.json"
DIMENSION_INTERPRETATION_SIDECAR = ROOT / "examples" / "24-019-5298-dimension-interpretations.json"


class CommandLineTests(unittest.TestCase):
    def test_native_report_runs_through_importer_and_analyzer(self) -> None:
        original_bytes = NATIVE_REPORT.read_bytes()
        with tempfile.TemporaryDirectory() as temporary_directory:
            directory = Path(temporary_directory)
            analysis_path = directory / "analysis.json"
            digest_path = directory / "drawing-digest.json"
            stderr = io.StringIO()
            stdout = io.StringIO()
            with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                status = main(
                    [
                        str(NATIVE_REPORT),
                        "--output",
                        str(analysis_path),
                        "--digest-output",
                        str(digest_path),
                    ]
                )

            self.assertEqual(status, 0)
            self.assertIn("Digest normalisé:", stderr.getvalue())
            report = json.loads(analysis_path.read_text(encoding="utf-8"))
            digest = json.loads(digest_path.read_text(encoding="utf-8"))
            self.assertEqual(report["coverage"]["dimensions_total"], 31)
            self.assertEqual(report["coverage"]["dimensions_without_exact_feature_ref"], 31)
            self.assertEqual(report["drawing"]["standard_note"], "ISO 2768 mK")
            self.assertEqual(report["drawing"]["standard_note_source"], "project_default")
            self.assertEqual(report["drawing"]["general_tolerance_profile"]["status"], "resolved")
            self.assertEqual(report["coverage"]["dimensions_with_resolved_general_tolerance_reference"], 0)
            self.assertEqual(report["findings"], [])
            self.assertEqual(digest["origin"], "solidworks_extractor")
            self.assertEqual(NATIVE_REPORT.read_bytes(), original_bytes)

    def test_native_notes_and_valid_tolerance_survive_digest_output(self) -> None:
        source = json.loads(NATIVE_REPORT.read_text(encoding="utf-8"))
        source["notes_requested"] = True
        source["note_scan_status"] = "returned"
        source["notes"] = [
            {
                "note_id": "N00001",
                "sheet": "Feuille1",
                "view": None,
                "view_kind": "title_block",
                "name": "ToleranceNote",
                "text": "ISO 2768-mK:1989",
                "source_method": "ISheet.TitleBlock.GetNotes -> INote.GetText",
                "status": "returned",
                "warnings": [],
            }
        ]
        source["note_view_evidence"] = [{"sheet": "Feuille1", "status": "returned"}]
        dimension = source["dimensions"][0]
        dimension["driven_state"] = 2
        dimension["model_dimension_type_code"] = 0
        dimension["dimension_tolerance_evidence"] = {
            "status": "returned",
            "type_code": 2,
            "bounds_value_semantics": "signed_deviation_from_nominal",
            "minimum": {
                "read_status": "returned",
                "validity_code": 0,
                "system_value": -0.0002,
                "value_semantics": "signed_deviation_from_nominal",
                "valid": True,
            },
            "maximum": {
                "read_status": "returned",
                "validity_code": 0,
                "system_value": 0.0002,
                "value_semantics": "signed_deviation_from_nominal",
                "valid": True,
            },
        }
        with tempfile.TemporaryDirectory() as temporary_directory:
            directory = Path(temporary_directory)
            source_path = directory / "native.json"
            digest_path = directory / "digest.json"
            report_path = directory / "analysis.json"
            source_path.write_text(json.dumps(source), encoding="utf-8")
            with contextlib.redirect_stderr(io.StringIO()):
                status = main(
                    [
                        str(source_path),
                        "--digest-output",
                        str(digest_path),
                        "--output",
                        str(report_path),
                    ]
                )

            self.assertEqual(status, 0)
            digest = json.loads(digest_path.read_text(encoding="utf-8"))
            report = json.loads(report_path.read_text(encoding="utf-8"))
            self.assertEqual(digest["notes"][0]["text"], "ISO 2768-mK:1989")
            self.assertEqual(digest["drawing"]["standard_note_source"], "detected_notes")
            self.assertEqual(digest["drawing"]["general_tolerance_profile"]["status"], "resolved")
            self.assertAlmostEqual(digest["dimensions"][0]["individual_tolerance"]["lower_deviation"], -0.2)
            self.assertEqual(digest["dimensions"][0]["general_tolerance_reference"]["status"], "resolved")
            self.assertFalse(digest["dimensions"][0]["general_tolerance_reference"]["applies_to_dimension"])
            self.assertEqual(report["coverage"]["notes_total"], 1)
            self.assertEqual(report["coverage"]["dimensions_with_individual_tolerance"], 1)

    def test_role_sidecar_is_applied_by_cli_and_keeps_native_evidence(self) -> None:
        source = json.loads(NATIVE_REPORT.read_text(encoding="utf-8"))
        annotation_id = "Feuille1/Vue de mise en plan1/RD19"
        sidecar = {
            "schema_version": "0.1.0",
            "drawing_file_name": source["drawing_file_name"],
            "role_interpretations": [
                {
                    "annotation_id": annotation_id,
                    "role": "driving",
                    "source": "PDF fourni, page 1: annotation visible sans parenthèses.",
                }
            ],
        }
        with tempfile.TemporaryDirectory() as temporary_directory:
            directory = Path(temporary_directory)
            source_path = directory / "native.json"
            sidecar_path = directory / "roles.json"
            digest_path = directory / "digest.json"
            report_path = directory / "analysis.json"
            source_path.write_text(json.dumps(source), encoding="utf-8")
            sidecar_path.write_text(json.dumps(sidecar), encoding="utf-8")
            with contextlib.redirect_stderr(io.StringIO()):
                status = main(
                    [
                        str(source_path),
                        "--dimension-role-input",
                        str(sidecar_path),
                        "--digest-output",
                        str(digest_path),
                        "--output",
                        str(report_path),
                    ]
                )

            self.assertEqual(status, 0)
            digest = json.loads(digest_path.read_text(encoding="utf-8"))
            report = json.loads(report_path.read_text(encoding="utf-8"))
            interpreted = next(d for d in digest["dimensions"] if d["annotation_id"] == annotation_id)
            self.assertEqual(interpreted["role"], "driving")
            self.assertEqual(interpreted["role_interpretation_evidence"]["source"], sidecar["role_interpretations"][0]["source"])
            self.assertEqual(interpreted["role_evidence"]["status"], "unresolved")
            self.assertEqual(interpreted["role_evidence"]["method"], "no_explicit_drawing_reference_marker")
            reported = next(
                item for item in report["general_tolerance_references"]
                if item["annotation_id"] == annotation_id
            )
            self.assertEqual(
                reported["role_interpretation_evidence"]["source"],
                sidecar["role_interpretations"][0]["source"],
            )
            self.assertEqual(report["origin"], "solidworks_extractor")
            self.assertEqual(report["coverage"]["dimensions_total"], 31)

    def test_feature_link_sidecar_is_applied_by_cli_with_provenance(self) -> None:
        source = json.loads(NATIVE_REPORT.read_text(encoding="utf-8"))
        raw_dimension = source["dimensions"][0]
        sidecar = {
            "schema_version": "0.1.0",
            "drawing_file_name": source["drawing_file_name"],
            "links": [
                {
                    "target": "dimension",
                    "annotation_id": raw_dimension["annotation_id"],
                    "feature_id": "24-019-5298.SLDPRT@Default::Feature1",
                    "model_file_name": raw_dimension["model_file_name"],
                    "configuration": raw_dimension["configuration"],
                    "source": "Lien vérifié manuellement dans le modèle CAO de test.",
                }
            ],
        }
        with tempfile.TemporaryDirectory() as temporary_directory:
            directory = Path(temporary_directory)
            source_path = directory / "native.json"
            sidecar_path = directory / "feature-links.json"
            digest_path = directory / "digest.json"
            report_path = directory / "analysis.json"
            source_path.write_text(json.dumps(source), encoding="utf-8")
            sidecar_path.write_text(json.dumps(sidecar), encoding="utf-8")
            with contextlib.redirect_stderr(io.StringIO()):
                status = main(
                    [
                        str(source_path),
                        "--feature-link-input",
                        str(sidecar_path),
                        "--digest-output",
                        str(digest_path),
                        "--output",
                        str(report_path),
                    ]
                )

            self.assertEqual(status, 0)
            digest = json.loads(digest_path.read_text(encoding="utf-8"))
            report = json.loads(report_path.read_text(encoding="utf-8"))
            linked = next(item for item in digest["dimensions"] if item["annotation_id"] == raw_dimension["annotation_id"])
            self.assertEqual(linked["physical_feature_ref"]["id"], sidecar["links"][0]["feature_id"])
            self.assertEqual(linked["physical_feature_ref"]["resolution_method"], "external_sidecar")
            self.assertEqual(report["coverage"]["dimensions_with_exact_feature_ref"], 1)

    def test_angular_sidecar_resolves_by_annotation_id_without_mutating_inputs(self) -> None:
        import math

        source = json.loads(NATIVE_REPORT.read_text(encoding="utf-8"))
        source["notes_requested"] = True
        source["note_scan_status"] = "returned"
        source["note_view_evidence"] = [
            {
                "sheet": "Feuille1",
                "view_kind": "title_block",
                "method": "IDrawingDoc.Sheet -> ISheet.TitleBlock.GetNotes",
                "status": "no_title_block",
                "reported_note_count": 0,
                "extracted_note_count": 0,
            }
        ]
        source["notes"] = [
            {
                "note_id": "N00001",
                "sheet": "Feuille1",
                "view_kind": "sheet",
                "text": "NOT FOR MANUFACTURING",
                "status": "returned",
            },
            {
                "note_id": "N00002",
                "sheet": "Feuille1",
                "view_kind": "sheet",
                "text": "No sharp edges",
                "status": "returned",
            },
            {
                "note_id": "N00003",
                "sheet": "Feuille1",
                "view_kind": "model_view",
                "text": "",
                "status": "returned",
            },
        ]
        raw_dimension = source["dimensions"][0]
        raw_dimension["model_dimension_type_code"] = 1
        raw_dimension["dimension_type_code"] = 3
        raw_dimension["system_value"] = math.radians(135.0)
        raw_dimension["driven_state"] = 2
        raw_dimension["dimension_tolerance_evidence"] = {
            "status": "returned",
            "type_code": 0,
            "type_names": ["swTolNONE"],
            "type_read_status": "returned",
        }
        sidecar = {
            "schema_version": "0.1.0",
            "angular_shorter_side_lengths": [
                {
                    "annotation_id": raw_dimension["annotation_id"],
                    "value": 40.0,
                    "unit": "mm",
                    "source": "mesure vérifiée sur feuille 1, vue A",
                }
            ],
        }
        note_sidecar = {
            "schema_version": "0.1.0",
            "standard_note": "ISO 2768 mK",
            "source": (
                "L'utilisateur confirme la mention dans le cartouche; "
                "l'API a retourné no_title_block pour Feuille1."
            ),
        }

        with tempfile.TemporaryDirectory() as temporary_directory:
            directory = Path(temporary_directory)
            source_path = directory / "native.json"
            sidecar_path = directory / "angular-side-lengths.json"
            note_sidecar_path = directory / "standard-note.json"
            digest_path = directory / "digest.json"
            report_path = directory / "analysis.json"
            source_bytes = json.dumps(source).encode("utf-8")
            sidecar_bytes = json.dumps(sidecar).encode("utf-8")
            note_sidecar_bytes = json.dumps(note_sidecar).encode("utf-8")
            source_path.write_bytes(source_bytes)
            sidecar_path.write_bytes(sidecar_bytes)
            note_sidecar_path.write_bytes(note_sidecar_bytes)
            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr):
                status = main(
                    [
                        str(source_path),
                        "--standard-note-input",
                        str(note_sidecar_path),
                        "--angular-shorter-side-lengths",
                        str(sidecar_path),
                        "--digest-output",
                        str(digest_path),
                        "--output",
                        str(report_path),
                    ]
                )

            self.assertEqual(status, 0, stderr.getvalue())
            digest = json.loads(digest_path.read_text(encoding="utf-8"))
            report = json.loads(report_path.read_text(encoding="utf-8"))
            self.assertEqual(report["drawing"]["standard_note"], "ISO 2768 mK")
            self.assertEqual(report["drawing"]["standard_note_source"], "provided")
            self.assertEqual(
                report["drawing"]["standard_note_provenance"],
                note_sidecar["source"],
            )
            self.assertEqual(report["drawing"]["general_tolerance_profile"]["status"], "resolved")
            dimension = digest["dimensions"][0]
            reference = dimension["general_tolerance_reference"]
            self.assertEqual(reference["status"], "resolved")
            self.assertEqual(reference["tolerance_notation"], "±30′")
            self.assertEqual(reference["angular_shorter_side_length_source"], sidecar["angular_shorter_side_lengths"][0]["source"])
            self.assertEqual(reference["angular_shorter_side_length_input_method"], "external_sidecar")
            self.assertEqual(
                dimension["source_evidence"]["angular_shorter_side_length_input_method"],
                "external_sidecar",
            )
            self.assertEqual(
                report["general_tolerance_references"][0]["angular_shorter_side_length_source"],
                sidecar["angular_shorter_side_lengths"][0]["source"],
            )
            self.assertEqual(
                report["general_tolerance_references"][0]["angular_shorter_side_length_input_method"],
                "external_sidecar",
            )
            self.assertEqual(source_path.read_bytes(), source_bytes)
            self.assertEqual(sidecar_path.read_bytes(), sidecar_bytes)
            self.assertEqual(note_sidecar_path.read_bytes(), note_sidecar_bytes)

    def test_dimension_interpretation_sidecar_corrects_rd2_in_cli_and_preserves_raw_evidence(self) -> None:
        source = json.loads(NATIVE_REPORT.read_text(encoding="utf-8"))
        source["drawing_file_name"] = "24-019-5298-copie.SLDDRW"
        raw_dimension = next(
            item
            for item in source["dimensions"]
            if item.get("annotation_id") == "Feuille1/Vue de mise en plan3/RD2"
        )
        raw_dimension.update(
            {
                "system_value": 2.356194490192346,
                "model_dimension_type_code": 1,
                "dimension_type_code": -1,
                "position_mm": [25.989575, 21.831551, 0.0],
                "driven_state": 1,
                "dimension_tolerance_evidence": {
                    "status": "returned",
                    "type_code": 0,
                    "type_read_status": "returned",
                },
                "reference_dimension_evidence": {
                    "display_dimension_is_reference": {"read_status": "returned", "value": True},
                    "dimension_is_reference": {"read_status": "returned", "value": True},
                    "show_parenthesis": {"read_status": "returned", "value": False},
                },
                "display_text_parts": {
                    "prefix": None,
                    "suffix": None,
                    "callout_above": None,
                    "callout_below": None,
                },
                "display_text_part_evidence": {
                    name: {"read_status": "null_return"}
                    for name in ("prefix", "suffix", "callout_above", "callout_below")
                },
            }
        )
        note_sidecar = {
            "schema_version": "0.1.0",
            "standard_note": "ISO 2768 mK",
            "source": "Mention ISO 2768 mK confirmée par l'utilisateur.",
        }

        with tempfile.TemporaryDirectory() as temporary_directory:
            directory = Path(temporary_directory)
            source_path = directory / "native.json"
            note_sidecar_path = directory / "standard-note.json"
            digest_path = directory / "digest.json"
            report_path = directory / "analysis.json"
            source_bytes = json.dumps(source).encode("utf-8")
            interpretation_bytes = DIMENSION_INTERPRETATION_SIDECAR.read_bytes()
            note_bytes = json.dumps(note_sidecar).encode("utf-8")
            source_path.write_bytes(source_bytes)
            note_sidecar_path.write_bytes(note_bytes)
            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr):
                status = main(
                    [
                        str(source_path),
                        "--standard-note-input",
                        str(note_sidecar_path),
                        "--dimension-interpretation-input",
                        str(DIMENSION_INTERPRETATION_SIDECAR),
                        "--digest-output",
                        str(digest_path),
                        "--output",
                        str(report_path),
                    ]
                )

            self.assertEqual(status, 0, stderr.getvalue())
            digest = json.loads(digest_path.read_text(encoding="utf-8"))
            report = json.loads(report_path.read_text(encoding="utf-8"))
            dimension = next(
                item
                for item in digest["dimensions"]
                if item["annotation_id"] == "Feuille1/Vue de mise en plan3/RD2"
            )
            reference = next(
                item
                for item in report["general_tolerance_references"]
                if item["annotation_id"] == "Feuille1/Vue de mise en plan3/RD2"
            )
            self.assertEqual(dimension["measurement_kind"], "linear")
            self.assertEqual(dimension["value"], 135.0)
            self.assertEqual(dimension["unit"], "mm")
            self.assertEqual(dimension["role"], "driving")
            self.assertEqual(dimension["role_evidence"]["status"], "explicit_non_reference")
            self.assertEqual(
                dimension["role_evidence"]["method"],
                "reference_consensus_with_parentheses_disabled",
            )
            self.assertEqual(dimension["source_evidence"]["system_value"], 2.356194490192346)
            self.assertEqual(dimension["source_evidence"]["system_value_unit"], "rad")
            self.assertEqual(
                dimension["measurement_interpretation_evidence"]["method"],
                "external_sidecar",
            )
            self.assertEqual(reference["measurement_kind"], "linear")
            self.assertEqual(reference["value"], 135.0)
            self.assertEqual(reference["unit"], "mm")
            self.assertEqual(reference["role"], "driving")
            self.assertEqual(reference["status"], "resolved")
            self.assertEqual(reference["tolerance_notation"], "±0.5 mm")
            self.assertEqual(
                reference["measurement_interpretation_evidence"]["source"],
                "Cote 135 mm confirmée par l'utilisateur sur le PDF 24-019-5298-copie.pdf; les codes API de la dimension associée sont en conflit avec l'affichage.",
            )
            self.assertEqual(DIMENSION_INTERPRETATION_SIDECAR.read_bytes(), interpretation_bytes)
            self.assertEqual(source_path.read_bytes(), source_bytes)

    def test_synthetic_digest_remains_supported(self) -> None:
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            status = main([str(SYNTHETIC_DIGEST)])
        self.assertEqual(status, 0)
        report = json.loads(stdout.getvalue())
        self.assertEqual(report["origin"], "synthetic_fixture")
        self.assertEqual(report["coverage"]["dimensions_total"], 4)
        self.assertGreater(report["summary"]["finding_count"], 0)

    def test_outputs_cannot_overwrite_the_input_or_each_other(self) -> None:
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            status = main([str(SYNTHETIC_DIGEST), "--output", str(SYNTHETIC_DIGEST)])
        self.assertEqual(status, 2)
        self.assertIn("ne peut pas remplacer", stderr.getvalue())

        with tempfile.TemporaryDirectory() as temporary_directory:
            same_output = Path(temporary_directory) / "same.json"
            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr):
                status = main(
                    [
                        str(SYNTHETIC_DIGEST),
                        "--output",
                        str(same_output),
                        "--digest-output",
                        str(same_output),
                    ]
                )
            self.assertEqual(status, 2)
            self.assertIn("doivent désigner deux fichiers différents", stderr.getvalue())

            sidecar_path = Path(temporary_directory) / "sidecar.json"
            sidecar_path.write_text("{}", encoding="utf-8")
            sidecar_bytes = sidecar_path.read_bytes()
            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr):
                status = main(
                    [
                        str(SYNTHETIC_DIGEST),
                        "--angular-shorter-side-lengths",
                        str(sidecar_path),
                        "--output",
                        str(sidecar_path),
                    ]
                )
            self.assertEqual(status, 2)
            self.assertIn("ne peut pas remplacer un sidecar", stderr.getvalue())
            self.assertEqual(sidecar_path.read_bytes(), sidecar_bytes)

            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr):
                status = main(
                    [
                        str(SYNTHETIC_DIGEST),
                        "--angular-shorter-side-lengths",
                        str(sidecar_path),
                        "--dimension-interpretation-input",
                        str(sidecar_path),
                    ]
                )
            self.assertEqual(status, 2)
            self.assertIn("sidecars d'entrée doivent être des fichiers différents", stderr.getvalue())

    def test_bad_native_report_returns_error_without_writing_outputs(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            directory = Path(temporary_directory)
            bad_report = directory / "bad.json"
            output_path = directory / "analysis.json"
            bad_report.write_text(json.dumps({"probe_kind": "unsupported"}), encoding="utf-8")
            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr):
                status = main([str(bad_report), "--output", str(output_path)])
            self.assertEqual(status, 2)
            self.assertIn("probe_schema_version non pris en charge", stderr.getvalue())
            self.assertFalse(output_path.exists())


if __name__ == "__main__":
    unittest.main()
