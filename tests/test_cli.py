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
            self.assertAlmostEqual(digest["dimensions"][0]["individual_tolerance"]["lower_deviation"], -0.2)
            self.assertEqual(report["coverage"]["notes_total"], 1)
            self.assertEqual(report["coverage"]["dimensions_with_individual_tolerance"], 1)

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
