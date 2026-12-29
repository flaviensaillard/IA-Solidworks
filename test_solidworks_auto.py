from __future__ import annotations

import io
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import auto_dimension_cli
import solidworks_auto as auto
from solidworks_auto import SolidWorksSession
from solidworks_auto import (
    SolidWorksAutoError,
    _apply_drawing,
    _apply_part,
    _default_output,
    _same_path,
    run_automatic_dimensioning,
)


class _ByRefInt:
    def __init__(self, _kind: int, _value: int) -> None:
        self.value = 0


class _ActivationApi:
    def __init__(self, document: object, active: object) -> None:
        self.document = document
        self.ActiveDoc = active
        self.open_arguments = None
        self.activate_arguments = None

    def GetOpenDocumentByName(self, _path: str) -> None:
        return None

    def OpenDoc6(self, *args: object) -> object:
        self.open_arguments = args
        return self.document

    def ActivateDoc3(self, *args: object) -> object:
        self.activate_arguments = args
        return self.document


class _ActivationDocument:
    def __init__(self, path: str) -> None:
        self.path = path

    def GetPathName(self) -> str:
        return self.path

    def GetTitle(self) -> str:
        # SolidWorks can expose a window title rather than the file name.
        return f"{Path(self.path).stem} - Feuille1"


class ActivationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_directory = tempfile.TemporaryDirectory()
        self.path = Path(self.temp_directory.name) / "copie.SLDDRW"
        self.path.write_bytes(b"copy")
        self.document = _ActivationDocument(str(self.path))
        self.api = _ActivationApi(self.document, self.document)
        self.session = SolidWorksSession()
        self.session.api = self.api
        self.session.pythoncom = SimpleNamespace(
            VT_BYREF=0x4000, VT_I4=3
        )

    def tearDown(self) -> None:
        self.temp_directory.cleanup()

    def test_open_activates_the_copy_with_byref_error_holder(self) -> None:
        fake_variant = lambda kind, value: _ByRefInt(kind, value)
        fake_client = types.SimpleNamespace(VARIANT=fake_variant)
        with patch.dict(sys.modules, {"win32com": types.SimpleNamespace(client=fake_client), "win32com.client": fake_client}):
            document = self.session.open_document(self.path, 3)
        self.assertIs(document, self.document)
        self.assertEqual(self.api.open_arguments[1:4], (3, 1, ""))
        self.assertEqual(self.api.open_arguments[4:], (0, 0))
        self.assertEqual(self.api.activate_arguments[:3], (self.document.GetTitle(), False, 2))
        self.assertIsInstance(self.api.activate_arguments[3], _ByRefInt)

    def test_activation_queries_idispatch_before_late_binding(self) -> None:
        unknown_application = object()
        self.session.sw = unknown_application
        fake_client = types.SimpleNamespace(
            VARIANT=lambda kind, value: _ByRefInt(kind, value)
        )
        with (
            patch("solidworks_auto._as_idispatch", return_value="raw-dispatch") as as_dispatch,
            patch.object(self.session, "dynamic_dispatch", return_value=self.api) as dynamic,
            patch.dict(sys.modules, {"win32com": types.SimpleNamespace(client=fake_client), "win32com.client": fake_client}),
        ):
            self.session.activate_document(self.document, self.path)
        as_dispatch.assert_called_once_with(unknown_application, self.session.pythoncom)
        dynamic.assert_called_once_with("raw-dispatch")
        self.assertEqual(self.api.activate_arguments[0], self.document.GetTitle())

    def test_activation_does_not_fall_back_to_raw_unknown(self) -> None:
        unknown_application = object()
        self.session.sw = unknown_application
        fake_client = types.SimpleNamespace(
            VARIANT=lambda kind, value: _ByRefInt(kind, value)
        )
        with (
            patch("solidworks_auto._as_idispatch", side_effect=RuntimeError("no dispatch")),
            patch.object(self.session, "dynamic_dispatch") as dynamic,
            patch.dict(sys.modules, {"win32com": types.SimpleNamespace(client=fake_client), "win32com.client": fake_client}),
        ):
            active = self.session.activate_document(self.document, self.path)
        self.assertIs(active, self.document)
        dynamic.assert_not_called()

    def test_activation_retries_byref_zero_for_generated_wrapper(self) -> None:
        class StrictApi(_ActivationApi):
            def ActivateDoc3(self, *args: object) -> object:
                if isinstance(args[-1], _ByRefInt):
                    raise TypeError("generated wrapper expects an integer ByRef placeholder")
                return super().ActivateDoc3(*args)

        self.api = StrictApi(self.document, self.document)
        self.session.api = self.api
        fake_client = types.SimpleNamespace(
            VARIANT=lambda kind, value: _ByRefInt(kind, value)
        )
        with patch.dict(sys.modules, {"win32com": types.SimpleNamespace(client=fake_client), "win32com.client": fake_client}):
            active = self.session.activate_document(self.document, self.path)
        self.assertIs(active, self.document)
        self.assertEqual(self.api.activate_arguments[-1], 0)

    def test_activation_falls_back_to_filename_when_title_is_rejected(self) -> None:
        class TitleRejectingApi(_ActivationApi):
            def ActivateDoc3(self, *args: object) -> object:
                if args[0] == self.document.GetTitle():
                    raise TypeError("title rejected")
                return super().ActivateDoc3(*args)

        self.api = TitleRejectingApi(self.document, self.document)
        self.session.api = self.api
        fake_client = types.SimpleNamespace(
            VARIANT=lambda kind, value: _ByRefInt(kind, value)
        )
        with patch.dict(sys.modules, {"win32com": types.SimpleNamespace(client=fake_client), "win32com.client": fake_client}):
            active = self.session.activate_document(self.document, self.path)
        self.assertIs(active, self.document)
        self.assertEqual(self.api.activate_arguments[0], self.path.name)

    def test_activation_refuses_a_different_active_document(self) -> None:
        other = _ActivationDocument(str(self.path.with_name("autre.SLDDRW")))
        self.api.ActiveDoc = other
        fake_client = types.SimpleNamespace(
            VARIANT=lambda kind, value: _ByRefInt(kind, value)
        )
        with patch.dict(sys.modules, {"win32com": types.SimpleNamespace(client=fake_client), "win32com.client": fake_client}):
            with self.assertRaisesRegex(SolidWorksAutoError, "document attendu"):
                self.session.activate_document(self.document, self.path)


class PathTests(unittest.TestCase):
    def test_default_output_does_not_overwrite(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "piece.SLDPRT"
            source.write_bytes(b"source")
            first = _default_output(source)
            self.assertNotEqual(first, source)
            first.write_bytes(b"existing")
            second = _default_output(source)
            self.assertNotEqual(second, first)
            self.assertNotEqual(second, source)

    def test_same_path_detects_source_destination(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "piece.SLDPRT"
            source.write_bytes(b"source")
            self.assertTrue(_same_path(source, source))

    def test_invalid_extension_is_rejected_without_editing(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "notes.txt"
            source.write_bytes(b"source")
            with self.assertRaises(SolidWorksAutoError):
                run_automatic_dimensioning(source)
            self.assertEqual(source.read_bytes(), b"source")

    @unittest.skipIf(os.name == "nt", "Linux-only guard test")
    def test_non_windows_run_does_not_create_a_document_copy(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "piece.SLDPRT"
            source.write_bytes(b"source")
            destination = Path(directory) / "sortie.SLDPRT"
            with self.assertRaises(SolidWorksAutoError):
                run_automatic_dimensioning(source, destination)
            self.assertEqual(source.read_bytes(), b"source")
            self.assertFalse(destination.exists())


class _FakeView:
    def __init__(self, name: str, dimension_count: int = 0) -> None:
        self.name = name
        self.dimension_count = dimension_count

    def GetName2(self) -> str:
        return self.name

    def GetDisplayDimensionCount(self) -> int:
        return self.dimension_count


class _FakeDrawing:
    def __init__(
        self,
        views: list[_FakeView],
        status: int = 0,
        added_dimensions: int = 0,
    ) -> None:
        self.views = views
        self.status = status
        self.added_dimensions = added_dimensions
        self.calls: list[tuple] = []

    def GetViews(self) -> list[list[_FakeView]]:
        return [[_FakeView("Feuille 1"), *self.views]]

    def ActivateView(self, name: str) -> bool:
        return True

    def AutoDimension(self, *args: int) -> int:
        self.calls.append(args)
        if self.views:
            self.views[0].dimension_count += self.added_dimensions
        return self.status


class _FakeExtension:
    def SelectByID2(self, *args: object) -> bool:
        return True


class _CalloutSensitiveExtension:
    def __init__(self) -> None:
        self.calls: list[tuple] = []

    def SelectByID2(self, *args: object) -> bool:
        self.calls.append(args)
        if args[7] is not None:
            raise TypeError("The Python instance can not be converted to a COM object")
        return True


class _FakeSelectionManager:
    def GetSelectedObjectCount2(self, _index: int) -> int:
        return 1


class _FakeModel:
    def __init__(self) -> None:
        self.Extension = _FakeExtension()
        self.SelectionManager = _FakeSelectionManager()
        self.activated_sheets: list[str] = []

    def ActivateSheet(self, name: str) -> bool:
        self.activated_sheets.append(name)
        return True

    def ClearSelection2(self, _all: bool) -> None:
        return None

    def EditRebuild3(self) -> bool:
        return True


class _FakeSession:
    def __init__(self) -> None:
        self.constants = SimpleNamespace(
            swAutodimSchemeBaseline=1,
            swAutodimSchemeOrdinate=2,
            swAutodimSchemeChain=3,
            swAutodimEntitiesAll=1,
            swAutodimEntitiesBasedOnPreselect=0,
            swAutodimHorizontalPlacementAbove=1,
            swAutodimVerticalPlacementRight=1,
            swAutodimStatusSuccess=0,
        )
        self.no_callout = None
        self.dynamic_calls: list[object] = []

    def typed(self, obj: object, _interface: str) -> object:
        return obj

    def dynamic_dispatch(self, obj: object) -> object:
        self.dynamic_calls.append(obj)
        return obj


class FakeComOrchestrationTests(unittest.TestCase):
    def test_revision_must_be_exact_2023_sp5(self) -> None:
        for revision in ("31.5.0", "2023 SP5.0", "2023 SP05"):
            with self.subTest(revision=revision):
                session = auto.SolidWorksSession()
                session.revision = revision
                session._validate_revision()
        for revision in ("", "31.0.0", "31.5.1", "31.4.0", "32.0.0", "2024 SP5.0"):
            with self.subTest(revision=revision):
                session = auto.SolidWorksSession()
                session.revision = revision
                with self.assertRaises(SolidWorksAutoError):
                    session._validate_revision()

    def test_drawing_calls_five_argument_autodimension(self) -> None:
        drawing = _FakeDrawing([_FakeView("Vue 1")], added_dimensions=1)
        model = _FakeModel()
        # The fake model is also the drawing for this small orchestration test.
        model.GetViews = drawing.GetViews
        model.ActivateView = drawing.ActivateView
        model.AutoDimension = drawing.AutoDimension
        session = _FakeSession()
        reports = _apply_drawing(session, model, "baseline", lambda _m, _p: None)
        self.assertEqual(len(drawing.calls), 1)
        self.assertEqual(drawing.calls[0], (1, 1, 1, 1, 1))
        self.assertEqual(session.dynamic_calls, [model])
        self.assertEqual(model.activated_sheets, ["Feuille 1"])
        self.assertEqual(reports[0]["status"], "success")

    def test_drawing_baseline_count_is_taken_after_view_activation(self) -> None:
        drawing = _FakeDrawing([_FakeView("Vue 1")], added_dimensions=1)
        view = drawing.views[0]
        view.dimension_count = 2
        active = {"value": False}

        def count_after_activation() -> int:
            return view.dimension_count if active["value"] else 0

        def activate_view(_name: str) -> bool:
            active["value"] = True
            return True

        view.GetDisplayDimensionCount = count_after_activation
        model = _FakeModel()
        model.GetViews = drawing.GetViews
        model.ActivateView = activate_view
        model.AutoDimension = drawing.AutoDimension
        reports = _apply_drawing(_FakeSession(), model, "baseline", lambda _m, _p: None)
        self.assertEqual(reports[0]["dimensions_before"], 2)
        self.assertEqual(reports[0]["dimensions_after"], 3)
        self.assertEqual(reports[0]["dimensions_added"], 1)

    def test_drawing_rejects_wrong_active_view_before_autodimension(self) -> None:
        drawing = _FakeDrawing([_FakeView("Vue 1")])
        model = _FakeModel()
        model.ActiveDrawingView = _FakeView("Autre vue")
        model.GetViews = drawing.GetViews
        model.ActivateView = drawing.ActivateView
        model.AutoDimension = drawing.AutoDimension
        with self.assertRaisesRegex(SolidWorksAutoError, "au lieu de 'Vue 1'"):
            _apply_drawing(_FakeSession(), model, "baseline", lambda _m, _p: None)
        self.assertEqual(drawing.calls, [])

    def test_drawing_rejects_wrong_selected_object(self) -> None:
        drawing = _FakeDrawing([_FakeView("Vue 1")])
        model = _FakeModel()
        model.SelectionManager = SimpleNamespace(
            GetSelectedObjectsDrawingView2=lambda _index, _mark: _FakeView("Autre vue")
        )
        model.GetViews = drawing.GetViews
        model.ActivateView = drawing.ActivateView
        model.AutoDimension = drawing.AutoDimension
        with self.assertRaisesRegex(SolidWorksAutoError, "objet sélectionné"):
            _apply_drawing(_FakeSession(), model, "baseline", lambda _m, _p: None)
        self.assertEqual(drawing.calls, [])

    def test_drawing_selection_uses_none_for_early_bound_callout(self) -> None:
        drawing = _FakeDrawing([_FakeView("Vue 1")], added_dimensions=1)
        model = _FakeModel()
        extension = _CalloutSensitiveExtension()
        model.Extension = extension
        model.GetViews = drawing.GetViews
        model.ActivateView = drawing.ActivateView
        model.AutoDimension = drawing.AutoDimension
        session = _FakeSession()
        session.no_callout = object()
        reports = _apply_drawing(session, model, "baseline", lambda _m, _p: None)
        self.assertEqual(len(extension.calls), 1)
        self.assertIsNone(extension.calls[0][7])
        self.assertEqual(reports[0]["status"], "success")

    def test_drawing_selection_retries_typed_null_after_none_marshalling_error(self) -> None:
        class LateBoundCalloutExtension(_CalloutSensitiveExtension):
            def SelectByID2(self, *args: object) -> bool:
                self.calls.append(args)
                if args[7] is None:
                    raise TypeError("Type mismatch")
                return True

        drawing = _FakeDrawing([_FakeView("Vue 1")], added_dimensions=1)
        model = _FakeModel()
        extension = LateBoundCalloutExtension()
        model.Extension = extension
        model.GetViews = drawing.GetViews
        model.ActivateView = drawing.ActivateView
        model.AutoDimension = drawing.AutoDimension
        session = _FakeSession()
        session.no_callout = object()
        reports = _apply_drawing(session, model, "baseline", lambda _m, _p: None)
        self.assertEqual(len(extension.calls), 2)
        self.assertIsNone(extension.calls[0][7])
        self.assertIs(extension.calls[1][7], session.no_callout)
        self.assertEqual(reports[0]["status"], "success")

    def test_drawing_error_status_is_not_accepted(self) -> None:
        drawing = _FakeDrawing([_FakeView("Vue 1")], status=1)
        model = _FakeModel()
        model.GetViews = drawing.GetViews
        model.ActivateView = drawing.ActivateView
        model.AutoDimension = drawing.AutoDimension
        with self.assertRaises(SolidWorksAutoError) as raised:
            _apply_drawing(_FakeSession(), model, "baseline", lambda _m, _p: None)
        self.assertIn("option invalide", str(raised.exception))
        self.assertIn("(1, 1, 1, 1, 1)", str(raised.exception))
        self.assertIn("cotes avant/après=0/0", str(raised.exception))
        self.assertEqual(len(drawing.calls), 1)

    def test_drawing_status_one_with_added_dimensions_is_accepted_with_warning(self) -> None:
        drawing = _FakeDrawing(
            [_FakeView("Vue 1")], status=1, added_dimensions=2
        )
        model = _FakeModel()
        model.GetViews = drawing.GetViews
        model.ActivateView = drawing.ActivateView
        model.AutoDimension = drawing.AutoDimension
        reports = _apply_drawing(_FakeSession(), model, "baseline", lambda _m, _p: None)
        self.assertEqual(reports[0]["status"], "success_with_warning")
        self.assertEqual(reports[0]["dimensions_added"], 2)
        self.assertEqual(reports[0]["status_code"], 1)
        self.assertIn("statut 1", reports[0]["warning"])
        self.assertEqual(len(drawing.calls), 1)

    def test_drawing_other_error_status_is_blocking_even_with_added_dimensions(self) -> None:
        drawing = _FakeDrawing(
            [_FakeView("Vue 1")], status=9, added_dimensions=2
        )
        model = _FakeModel()
        model.GetViews = drawing.GetViews
        model.ActivateView = drawing.ActivateView
        model.AutoDimension = drawing.AutoDimension
        with self.assertRaises(SolidWorksAutoError):
            _apply_drawing(_FakeSession(), model, "baseline", lambda _m, _p: None)
        self.assertEqual(len(drawing.calls), 1)

    def test_drawing_status_zero_without_initial_or_new_dimensions_blocks(self) -> None:
        drawing = _FakeDrawing([_FakeView("Vue 1")], status=0)
        model = _FakeModel()
        model.GetViews = drawing.GetViews
        model.ActivateView = drawing.ActivateView
        model.AutoDimension = drawing.AutoDimension
        with self.assertRaisesRegex(SolidWorksAutoError, "sans créer de cote"):
            _apply_drawing(_FakeSession(), model, "baseline", lambda _m, _p: None)
        self.assertEqual(len(drawing.calls), 1)

    def test_drawing_status_zero_on_existing_dimensions_is_a_warning(self) -> None:
        drawing = _FakeDrawing([_FakeView("Vue 1", dimension_count=2)], status=0)
        model = _FakeModel()
        model.GetViews = drawing.GetViews
        model.ActivateView = drawing.ActivateView
        model.AutoDimension = drawing.AutoDimension
        reports = _apply_drawing(_FakeSession(), model, "baseline", lambda _m, _p: None)
        self.assertEqual(reports[0]["status"], "success_with_warning")
        self.assertEqual(reports[0]["dimensions_added"], 0)
        self.assertIn("déjà cotée", reports[0]["warning"])

    def test_drawing_does_not_retry_when_dimension_count_is_unknown(self) -> None:
        class NoCountView(_FakeView):
            def GetDisplayDimensionCount(self) -> int:
                raise RuntimeError("count unavailable")

        drawing = _FakeDrawing([NoCountView("Vue 1")], status=1)
        model = _FakeModel()
        model.GetViews = drawing.GetViews
        model.ActivateView = drawing.ActivateView
        model.AutoDimension = drawing.AutoDimension
        with self.assertRaises(SolidWorksAutoError):
            _apply_drawing(_FakeSession(), model, "baseline", lambda _m, _p: None)
        self.assertEqual(len(drawing.calls), 1)

    def test_part_uses_documented_all_feature_filter(self) -> None:
        options = SimpleNamespace(ScopeAllFeature=False, FeatureFilters=0)

        class Part:
            ShowToleranceStatus = False

            def GetAutoDimSchemeOption(self) -> object:
                return options

            def AutoDimensionScheme(self, received: object) -> bool:
                self.received = received
                return True

        part = Part()
        model = _FakeModel()
        with patch("solidworks_auto._dimxpert_part", return_value=(part, [])):
            warnings, report = _apply_part(_FakeSession(), model, lambda _m, _p: None)
        self.assertTrue(options.ScopeAllFeature)
        self.assertEqual(options.FeatureFilters, 8191)
        self.assertIs(part.received, options)
        self.assertTrue(part.ShowToleranceStatus)
        self.assertEqual(report["FeatureFilters"], 8191)
        self.assertEqual(warnings, [])


class _FakeRunSession:
    def __init__(self) -> None:
        self.constants = SimpleNamespace(swDocPART=1, swDocDRAWING=3, swOpenDocOptions_Silent=1)
        self.revision = "2023 SP5.0"
        self.warnings: list[str] = []
        self.model = object()

    def connect(self) -> None:
        return None

    def ensure_not_open(self, _path: Path) -> None:
        return None

    def open_document(self, _path: Path, _document_type: int) -> object:
        return self.model

    def typed(self, obj: object, _interface: str) -> object:
        return obj

    def close_document(self, _model: object) -> None:
        return None

    def discard_document(self, _model: object) -> list[str]:
        return []

    def shutdown(self) -> None:
        return None


def _run_dim(annotation_id: str, value: float = 10.0, entity: str = "edge") -> dict:
    return {
        "annotation_id": annotation_id,
        "sheet": "Feuille 1",
        "view": "Vue 1",
        "view_context_id": "S001/V001",
        "system_value": value / 1000.0,
        "dimension_type_code": 0,
        "model_dimension_type_code": 0,
        "diametric": False,
        "reference_dimension_evidence": {},
        "display_text_parts": {},
        "attached_entities": [
            {"reference_fingerprint_sha256": entity},
            {"reference_fingerprint_sha256": entity + "-other"},
        ],
    }


class FullRunWithFakeSessionTests(unittest.TestCase):
    def _run(self, dimensions: list[dict], *, apply_error: bool = False):
        temporary = tempfile.TemporaryDirectory()
        directory = Path(temporary.name)
        source = directory / "piece.SLDPRT"
        source.write_bytes(b"source")
        destination = directory / "sortie.SLDPRT"
        session = _FakeRunSession()
        snapshots = [
            {"dimensions": [], "features": [], "dimxpert_annotations": [], "warnings": []},
            {"dimensions": dimensions, "features": [], "dimxpert_annotations": [], "warnings": []},
        ]

        def apply_part(*_args, **_kwargs):
            if apply_error:
                raise SolidWorksAutoError("erreur simulée")
            return [], {"ScopeAllFeature": True}

        with (
            patch.object(auto, "SolidWorksSession", return_value=session),
            patch.object(auto, "_snapshot", side_effect=snapshots),
            patch.object(auto, "_apply_part", side_effect=apply_part),
            patch.object(auto, "_save_document", return_value=[]),
        ):
            try:
                report = auto.run_automatic_dimensioning(source, destination)
            except SolidWorksAutoError as exc:
                report = exc.report
            return temporary, source, destination, report

    def test_success_writes_copy_and_report(self) -> None:
        temporary, source, destination, report = self._run([_run_dim("A")])
        self.addCleanup(temporary.cleanup)
        self.assertEqual(report["status"], "copie_creee_a_verifier")
        self.assertTrue(destination.exists())
        self.assertTrue(Path(report["report"]).exists())
        self.assertEqual(source.read_bytes(), b"source")
        self.assertTrue(report["source_unchanged"])

    def test_duplicate_blocks_and_removes_copy(self) -> None:
        temporary, source, destination, report = self._run([_run_dim("A"), _run_dim("B")])
        self.addCleanup(temporary.cleanup)
        self.assertEqual(report["status"], "bloque_doublons")
        self.assertFalse(destination.exists())
        self.assertTrue(Path(report["report"]).exists())
        self.assertEqual(source.read_bytes(), b"source")

    def test_api_error_removes_copy_and_keeps_error_report(self) -> None:
        temporary, source, destination, report = self._run([], apply_error=True)
        self.addCleanup(temporary.cleanup)
        self.assertEqual(report["status"], "erreur")
        self.assertFalse(destination.exists())
        self.assertTrue(Path(report["report"]).exists())
        self.assertEqual(source.read_bytes(), b"source")

    def _run_direct(self, dimensions: list[dict], *, apply_error: bool = False):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        source = Path(temporary.name) / "pièce test 3.SLDDRW"
        source.write_bytes(b"original-source")
        session = _FakeRunSession()
        snapshots = [
            {"dimensions": [], "features": [], "dimxpert_annotations": [], "warnings": []},
            {"dimensions": dimensions, "features": [], "dimxpert_annotations": [], "warnings": []},
        ]
        save_calls: list[bool] = []

        def apply_drawing(*_args, **_kwargs):
            if apply_error:
                raise SolidWorksAutoError("erreur simulée")
            return []

        def save_document(_model):
            save_calls.append(True)
            source.write_bytes(b"saved-source")
            return []

        with (
            patch.object(auto, "SolidWorksSession", return_value=session),
            patch.object(auto, "_snapshot", side_effect=snapshots),
            patch.object(auto, "_apply_drawing", side_effect=apply_drawing),
            patch.object(auto, "_save_document", side_effect=save_document),
            patch.object(Path, "unlink", side_effect=AssertionError("Le mode direct ne doit jamais supprimer un fichier")),
        ):
            try:
                report = run_automatic_dimensioning(
                    source,
                    strict_duplicates=True,
                    in_place=True,
                )
            except SolidWorksAutoError as exc:
                report = exc.report
                if report is None:
                    raise
        return source, report, save_calls

    def test_in_place_success_keeps_source_and_marks_it_modified(self) -> None:
        source, report, save_calls = self._run_direct([_run_dim("A")])
        self.assertEqual(report["status"], "document_modifie_a_verifier")
        self.assertEqual(report["mode"], "in_place")
        self.assertEqual(report["output"], str(source))
        self.assertEqual(save_calls, [True])
        self.assertTrue(source.is_file())
        self.assertEqual(source.read_bytes(), b"saved-source")
        self.assertFalse(report["source_unchanged"])
        self.assertTrue(Path(report["report"]).is_file())
        self.assertFalse(list(source.parent.glob("*_cote_auto.SLDDRW")))

    def test_in_place_duplicate_never_unlinks_or_saves_source(self) -> None:
        source, report, save_calls = self._run_direct([_run_dim("A"), _run_dim("B")])
        self.assertEqual(report["status"], "bloque_doublons")
        self.assertIsNone(report["output"])
        self.assertEqual(save_calls, [])
        self.assertTrue(source.is_file(), "Le source ne doit jamais être supprimé en mode direct")
        self.assertEqual(source.read_bytes(), b"original-source")
        self.assertTrue(report["source_unchanged"])
        self.assertTrue(Path(report["report"]).is_file())

    def test_in_place_api_error_never_unlinks_source(self) -> None:
        source, report, save_calls = self._run_direct([], apply_error=True)
        self.assertEqual(report["status"], "erreur")
        self.assertEqual(save_calls, [])
        self.assertTrue(source.is_file(), "Une erreur API ne doit pas supprimer le source")
        self.assertEqual(source.read_bytes(), b"original-source")
        self.assertIsNone(report["output"])
        self.assertTrue(Path(report["report"]).is_file())

    def test_in_place_rejects_a_separate_output_before_connecting(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "piece.SLDPRT"
            source.write_bytes(b"source")
            with self.assertRaisesRegex(SolidWorksAutoError, "ne prend pas de fichier de sortie"):
                run_automatic_dimensioning(source, Path(directory) / "sortie.SLDPRT", in_place=True)
            self.assertEqual(source.read_bytes(), b"source")


class CommandLineTests(unittest.TestCase):
    def test_direct_mode_flags_are_forwarded_to_the_engine(self) -> None:
        for flag, expected in (([], False), (["--in-place"], True), (["--direct"], True)):
            with self.subTest(flag=flag):
                with (
                    patch.object(
                        auto_dimension_cli,
                        "run_automatic_dimensioning",
                        return_value={"status": "document_modifie_a_verifier"},
                    ) as run,
                    patch("sys.stdout", new=io.StringIO()),
                ):
                    result = auto_dimension_cli.main(["pièce test 3.SLDDRW", *flag])
                self.assertEqual(result, 0)
                self.assertIs(run.call_args.kwargs["in_place"], expected)


if __name__ == "__main__":
    unittest.main()
