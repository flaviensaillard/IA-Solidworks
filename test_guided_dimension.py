from __future__ import annotations

import io
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import guided_dimension as guided
import guided_dimension_cli as cli
from solidworks_auto import SolidWorksAutoError


CONSTANTS = SimpleNamespace(
    swSelDRAWINGVIEWS=1,
    swSelEDGES=2,
    swSelVERTICES=3,
    swSelFACES=4,
    swSelSKETCHSEGMENTS=5,
    swSelSKETCHPOINTS=6,
    swSelCENTERLINES=7,
    swSelCENTERMARKS=8,
    swSelCENTERMARKSSYMS=9,
    swAutodimMarkEntities=1,
    swAutodimMarkHorizontalDatum=2,
    swAutodimMarkVerticalDatum=4,
    swAutodimMarkOriginDatum=8,
    swSelectionMarkSet=1,
    swAutodimEntitiesAll=1,
    swAutodimEntitiesBasedOnPreselect=0,
    swAutodimEntitiesSelected=2,
    swAutodimSchemeBaseline=1,
    swAutodimSchemeOrdinate=2,
    swAutodimSchemeChain=3,
    swAutodimHorizontalPlacementAbove=1,
    swAutodimVerticalPlacementRight=1,
    swAutodimStatusSuccess=0,
)


def _record(
    index: int,
    selection_type: str,
    *,
    is_view: bool = False,
    view_name: str = "Vue 1",
    mark: int = 0,
    object_name: str | None = None,
    point: list[float] | None = None,
    reference: str | None = None,
) -> dict:
    type_code = getattr(CONSTANTS, selection_type)
    return {
        "index": index,
        "type_code": type_code,
        "selection_type": selection_type,
        "type": selection_type,
        "is_view": is_view,
        "mark": mark,
        "view_name": view_name,
        "object_name": object_name or selection_type,
        "point": point if point is not None else [float(index), 0.0, 0.0],
        "reference": reference or f"ref-{index}",
        "errors": [],
        "warnings": [],
    }


def _valid_selection() -> list[dict]:
    return [
        _record(1, "swSelDRAWINGVIEWS", is_view=True, object_name="Vue 1"),
        _record(2, "swSelEDGES", object_name="Edge to dimension"),
        _record(3, "swSelEDGES", object_name="Horizontal datum"),
        _record(4, "swSelEDGES", object_name="Vertical datum"),
    ]


def _valid_roles() -> dict[str, list[int]]:
    return {
        "entities": [2],
        "horizontal_datum": [3],
        "vertical_datum": [4],
        "origin_datum": [],
    }


class GuidedPlanTests(unittest.TestCase):
    def test_parse_indices_is_one_based_and_unique(self) -> None:
        self.assertEqual(guided.parse_indices("2; 3,4"), [2, 3, 4])
        self.assertEqual(guided.parse_indices(""), [])
        for value in ("0", "2,2", "2,x", "-1"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                guided.parse_indices(value)

    def test_valid_horizontal_vertical_plan_and_marks(self) -> None:
        session = SimpleNamespace(constants=CONSTANTS)
        plan = guided.build_guided_plan(_valid_selection(), _valid_roles())
        self.assertEqual(plan["view_index"], 1)
        self.assertEqual(plan["role_by_index"], {2: "entities", 3: "horizontal_datum", 4: "vertical_datum"})
        self.assertEqual(
            guided.marks_for_plan(session, plan),
            {1: 0, 2: 1, 3: 2, 4: 4},
        )

    def test_origin_plan_does_not_require_horizontal_vertical_pair(self) -> None:
        selection = [
            _record(1, "swSelDRAWINGVIEWS", is_view=True),
            _record(2, "swSelEDGES"),
            _record(3, "swSelVERTICES"),
        ]
        roles = {"entities": [2], "origin_datum": [3]}
        plan = guided.build_guided_plan(selection, roles)
        self.assertEqual(plan["origin_datum"], [3])
        self.assertEqual(
            guided.marks_for_plan(SimpleNamespace(constants=CONSTANTS), plan),
            {1: 0, 2: 1, 3: 8},
        )

    def test_missing_or_ambiguous_roles_are_rejected(self) -> None:
        cases = [
            ({"entities": [2], "horizontal_datum": [3]}, "datum"),
            ({"entities": [2], "horizontal_datum": [3], "vertical_datum": [4], "origin_datum": [3]}, "plusieurs rôles"),
            ({"entities": [2], "horizontal_datum": [3, 4], "vertical_datum": [4]}, "un seul"),
        ]
        for roles, expected in cases:
            with self.subTest(roles=roles), self.assertRaises(ValueError) as raised:
                guided.build_guided_plan(_valid_selection(), roles)
            if expected:
                self.assertIn(expected.lower(), str(raised.exception).lower())
        with self.assertRaises(ValueError):
            guided.build_guided_plan(_valid_selection() + [_record(5, "swSelEDGES")], _valid_roles())

    def test_view_cannot_be_assigned_and_wrong_view_is_rejected(self) -> None:
        roles = _valid_roles()
        roles["entities"] = [1]
        with self.assertRaises(ValueError):
            guided.build_guided_plan(_valid_selection(), roles)
        selection = _valid_selection()
        selection[2]["view_name"] = "Autre vue"
        with self.assertRaises(SolidWorksAutoError):
            guided.build_guided_plan(selection, _valid_roles())

    def test_unsupported_entity_and_origin_face_are_rejected(self) -> None:
        selection = _valid_selection()
        selection[1]["selection_type"] = "swSelFACES"
        # Faces are valid entities, but not an origin datum.
        self.assertIsNotNone(guided.build_guided_plan(selection, _valid_roles()))
        selection[1]["selection_type"] = "swSelUNKNOWN"
        with self.assertRaises(ValueError):
            guided.build_guided_plan(selection, _valid_roles())
        origin_selection = [
            _record(1, "swSelDRAWINGVIEWS", is_view=True),
            _record(2, "swSelEDGES"),
            _record(3, "swSelFACES"),
        ]
        with self.assertRaises(ValueError):
            guided.build_guided_plan(origin_selection, {"entities": [2], "origin_datum": [3]})


class _Entity:
    def __init__(self, name: str, reference: bytes, view: object, point: tuple[float, float, float]) -> None:
        self.name = name
        self.reference = reference
        self.view = view
        self.point = point

    def GetName2(self) -> str:
        return self.name


class _View:
    def __init__(self, name: str = "Vue 1") -> None:
        self.name = name
        self.reference = ("view:" + name).encode()
        self.dimension_count = 4

    def GetName2(self) -> str:
        return self.name

    def GetDisplayDimensionCount(self) -> int:
        return self.dimension_count


class _SelectionManager:
    def __init__(self, objects: list[object], types: list[int], marks: list[int]) -> None:
        self.objects = objects
        self.types = types
        self.marks = marks
        self.set_calls: list[tuple[int, int, int]] = []
        self.mark_reads: list[int] = []
        self.fail_mark_index: int | None = None
        self.replace_on_mark: tuple[int, object] | None = None

    def GetSelectedObjectCount2(self, mark: int) -> int:
        if mark == -1:
            return len(self.objects)
        return sum(value == mark for value in self.marks)

    def GetSelectedObjectType3(self, index: int, _mark: int) -> int:
        return self.types[index - 1]

    def GetSelectedObject6(self, index: int, _mark: int) -> object:
        return self.objects[index - 1]

    def GetSelectedObjectMark(self, index: int) -> int:
        self.mark_reads.append(index)
        return self.marks[index - 1]

    def GetSelectedObjectsDrawingView2(self, index: int, _mark: int) -> object:
        obj = self.objects[index - 1]
        return obj if isinstance(obj, _View) else obj.view

    def GetSelectionPoint2(self, index: int, _mark: int) -> tuple[float, float, float]:
        obj = self.objects[index - 1]
        return obj.point if hasattr(obj, "point") else (0.0, 0.0, 0.0)

    def SetSelectedObjectMark(self, index: int, mark: int, action: int) -> bool:
        self.set_calls.append((index, mark, action))
        if self.fail_mark_index == index:
            return False
        self.marks[index - 1] = mark
        if self.replace_on_mark and self.replace_on_mark[0] == index:
            self.objects[index - 1] = self.replace_on_mark[1]
        return True


class _Extension:
    def GetPersistReference3(self, obj: object) -> bytes:
        return obj.reference

    def IsSamePersistentID(self, left: bytes, right: bytes) -> int:
        return int(left == right)


class _Model:
    def __init__(self, path: Path, manager: _SelectionManager, drawing: object) -> None:
        self.path = path
        self.SelectionManager = manager
        self.Extension = _Extension()
        self.drawing = drawing
        self.rebuild_calls = 0
        self.save_calls = 0
        self.close_calls = 0

    def GetPathName(self) -> str:
        return str(self.path)

    def EditRebuild3(self) -> bool:
        self.rebuild_calls += 1
        return True

    def Save(self) -> bool:
        self.save_calls += 1
        raise AssertionError("Le mode guidé ne doit pas appeler Save")

    def Save2(self, *_args: object) -> bool:
        self.save_calls += 1
        raise AssertionError("Le mode guidé ne doit pas appeler Save2")

    def CloseDoc(self, *_args: object) -> bool:
        self.close_calls += 1
        raise AssertionError("Le mode guidé ne doit pas fermer le document")


class _Drawing:
    def __init__(self, view: _View, status: int = 0, added: int = 2) -> None:
        self.view = view
        self.ActiveDrawingView = view
        self.status = status
        self.added = added
        self.calls: list[tuple[int, ...]] = []

    def AutoDimension(self, *args: int) -> int:
        self.calls.append(args)
        self.view.dimension_count += self.added
        return self.status


class _Api:
    def __init__(self, model: _Model) -> None:
        self.ActiveDoc = model

    def IsSame(self, left: object, right: object) -> int:
        return int(left is right)


class _Session:
    def __init__(self, model: _Model) -> None:
        self.constants = CONSTANTS
        self.api = _Api(model)
        self.pythoncom = None
        self.warnings: list[str] = []
        self.started_by_us = False

    def typed(self, obj: object, interface: str) -> object:
        if interface == "IDrawingDoc":
            return obj.drawing
        return obj

    def dynamic_dispatch(self, obj: object) -> object:
        return obj

    def shutdown(self) -> None:
        return None


class ActiveDocumentReadTests(unittest.TestCase):
    def test_late_bound_active_document_is_used_when_early_bound_is_null(self) -> None:
        document = object()
        late_api = SimpleNamespace(ActiveDoc=document)
        session = SimpleNamespace(
            api=SimpleNamespace(ActiveDoc=None),
            sw=None,
            pythoncom=object(),
            dynamic_dispatch=lambda _obj: late_api,
        )
        self.assertIs(guided._read_active_document(session), document)

    def test_active_document_getter_is_supported(self) -> None:
        document = object()
        session = SimpleNamespace(
            api=SimpleNamespace(get_ActiveDoc=lambda: document),
            sw=None,
            pythoncom=None,
        )
        self.assertIs(guided._read_active_document(session), document)


class GuidedComWorkflowTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.path = Path(self.temporary.name) / "plan test.SLDDRW"
        self.path.write_bytes(b"original drawing")
        self.view = _View()
        self.other_view = _View("Autre vue")
        self.entities = [
            _Entity("Edge to dimension", b"entity-2", self.view, (2.0, 0.0, 0.0)),
            _Entity("Horizontal datum", b"entity-3", self.view, (3.0, 0.0, 0.0)),
            _Entity("Vertical datum", b"entity-4", self.view, (4.0, 0.0, 0.0)),
        ]
        self.manager = _SelectionManager(
            [self.view, *self.entities],
            [CONSTANTS.swSelDRAWINGVIEWS, CONSTANTS.swSelEDGES, CONSTANTS.swSelEDGES, CONSTANTS.swSelEDGES],
            [0, 0, 0, 0],
        )
        self.drawing = _Drawing(self.view)
        self.model = _Model(self.path, self.manager, self.drawing)
        self.session = _Session(self.model)
        self.view_info = {
            "name": "Vue 1",
            "key": "Feuille 1/Vue 1/1/1",
            "sheet": "Feuille 1",
            "view": self.view,
        }
        self.snapshots = [
            {"dimensions": [], "features": [], "warnings": []},
            {"dimensions": [{"annotation_id": "new"}], "features": [], "warnings": []},
        ]
        self.quality = {"warnings": [], "blocking_findings": [], "counts": {}}

    def _run(self, **kwargs: object) -> dict:
        with (
            patch.object(guided, "_snapshot_drawing", side_effect=self.snapshots),
            patch.object(guided, "_drawing_views", return_value=[self.view_info]),
            patch.object(guided, "_refresh_view_info", side_effect=lambda _s, _m, info: info),
            patch.object(guided, "summarize_quality", return_value=self.quality),
        ):
            options: dict[str, object] = {
                "roles": _valid_roles(),
                "assume_yes": True,
                "session": self.session,
            }
            options.update(kwargs)
            return guided.run_guided_dimensioning(**options)

    def test_preview_uses_only_selected_entities_and_never_saves(self) -> None:
        report = self._run()
        self.assertEqual(report["status"], "apercu_a_verifier")
        self.assertEqual(self.drawing.calls, [(2, 1, 1, 1, 1)])
        self.assertNotIn(1, [call[0] for call in self.manager.set_calls])
        self.assertEqual(
            [(call[0], call[1]) for call in self.manager.set_calls[:3]],
            [(2, 1), (3, 2), (4, 4)],
        )
        self.assertTrue(self.manager.mark_reads)
        self.assertFalse(report["save_performed"])
        self.assertIsNone(report["output"])
        self.assertTrue(report["manual_validation_required"])
        self.assertTrue(report["source_unchanged"])
        self.assertEqual(self.model.save_calls, 0)
        self.assertEqual(self.model.close_calls, 0)
        self.assertEqual(self.path.read_bytes(), b"original drawing")
        saved_report = json.loads(Path(report["report"]).read_text(encoding="utf-8"))
        self.assertEqual(saved_report["entities_mode"], "swAutodimEntitiesSelected")
        self.assertFalse(saved_report["based_on_preselect_used"])

    def test_confirmation_is_required_before_marks_or_autodimension(self) -> None:
        with self.assertRaises(SolidWorksAutoError):
            self._run(assume_yes=False)
        self.assertEqual(self.manager.set_calls, [])
        self.assertEqual(self.drawing.calls, [])
        self.assertEqual(self.path.read_bytes(), b"original drawing")

    def test_cancel_does_not_change_marks_or_dimensions(self) -> None:
        report = self._run(assume_yes=False, confirm=lambda _plan: False)
        self.assertEqual(report["status"], "annule")
        self.assertEqual(self.manager.set_calls, [])
        self.assertEqual(self.drawing.calls, [])
        self.assertFalse(report["document_may_be_modified"])

    def test_active_document_change_blocks_marks_and_autodimension(self) -> None:
        other_path = self.path.with_name("autre plan.SLDDRW")
        other_path.write_bytes(b"other drawing")
        other_model = _Model(other_path, self.manager, self.drawing)

        def change_active_document(_plan: dict) -> bool:
            self.session.api.ActiveDoc = other_model
            return True

        with self.assertRaises(SolidWorksAutoError) as raised:
            self._run(assume_yes=False, confirm=change_active_document)
        self.assertEqual(self.manager.set_calls, [])
        self.assertEqual(self.drawing.calls, [])
        self.assertTrue(raised.exception.report["document_may_be_modified"])
        self.assertEqual(self.path.read_bytes(), b"original drawing")

    def test_mark_failure_blocks_autodimension(self) -> None:
        self.manager.fail_mark_index = 2
        with self.assertRaises(SolidWorksAutoError):
            self._run()
        self.assertEqual(self.drawing.calls, [])
        self.assertEqual(self.path.read_bytes(), b"original drawing")

    def test_changed_entity_identity_blocks_autodimension(self) -> None:
        replacement = _Entity("replacement", b"replacement", self.view, (9.0, 0.0, 0.0))
        self.manager.replace_on_mark = (2, replacement)
        with self.assertRaises(SolidWorksAutoError):
            self._run()
        self.assertEqual(self.drawing.calls, [])

    def test_wrong_active_view_blocks_before_marking(self) -> None:
        self.drawing.ActiveDrawingView = self.other_view
        with self.assertRaises(SolidWorksAutoError):
            self._run()
        self.assertEqual(self.manager.set_calls, [])
        self.assertEqual(self.drawing.calls, [])

    def test_null_active_view_uses_the_verified_selected_view(self) -> None:
        self.drawing.ActiveDrawingView = None
        report = self._run()
        self.assertEqual(report["status"], "apercu_a_verifier")
        self.assertIsNone(report["view_checks"]["active_view"])
        self.assertIn("active_view_warning", report["view_checks"])
        self.assertEqual(len(self.drawing.calls), 1)

    def test_status_one_is_not_accepted_even_with_added_dimensions(self) -> None:
        self.drawing.status = 1
        with self.assertRaises(SolidWorksAutoError) as raised:
            self._run()
        self.assertEqual(len(self.drawing.calls), 1)
        self.assertEqual(self.model.save_calls, 0)
        self.assertEqual(self.model.close_calls, 0)
        self.assertEqual(self.path.read_bytes(), b"original drawing")
        self.assertTrue(raised.exception.report["document_may_be_modified"])
        self.assertFalse(raised.exception.report["save_performed"])

    def test_inspect_is_read_only(self) -> None:
        with (
            patch.object(guided, "_drawing_views", return_value=[self.view_info]),
        ):
            result = guided.inspect_guided_selection(session=self.session)
        self.assertEqual(len(result["selection"]), 4)
        self.assertEqual(self.manager.set_calls, [])
        self.assertEqual(self.drawing.calls, [])


class GuidedCommandLineTests(unittest.TestCase):
    def test_run_displays_the_selection_read_by_this_invocation(self) -> None:
        captured: dict[str, object] = {}

        def fake_run(**kwargs: object) -> dict:
            captured.update(kwargs)
            captured["provider_roles"] = kwargs["role_provider"](_valid_selection())
            return {
                "status": "apercu_a_verifier",
                "save_performed": False,
                "output": None,
                "warnings": [],
                "message": "aperçu",
            }

        with (
            patch.object(cli, "run_guided_dimensioning", side_effect=fake_run),
            patch("sys.stdout", new=io.StringIO()),
            patch("sys.stderr", new=io.StringIO()) as stderr,
        ):
            result = cli.main([
                "run", "--entities", "2", "--horizontal-datum", "3",
                "--vertical-datum", "4", "--yes",
            ])
        self.assertEqual(result, 0)
        self.assertEqual(captured["provider_roles"], _valid_roles())
        self.assertIsNone(captured["roles"])
        self.assertTrue(captured["assume_yes"])
        self.assertIsNone(captured["confirm"])
        self.assertIn("Edge to dimension", stderr.getvalue())

    def test_blocking_preview_has_a_distinct_exit_code(self) -> None:
        with (
            patch.object(
                cli,
                "run_guided_dimensioning",
                return_value={"status": "apercu_surcote_a_verifier", "warnings": ["doublon"]},
            ),
            patch("sys.stdout", new=io.StringIO()),
            patch("sys.stderr", new=io.StringIO()),
            patch.object(cli, "_print_selection"),
        ):
            result = cli.main(["run", "--entities", "2", "--yes"])
        self.assertEqual(result, 2)

    def test_inspect_command_is_read_only_from_the_caller_perspective(self) -> None:
        with (
            patch.object(cli, "inspect_guided_selection", return_value={"selection": []}) as inspect,
            patch("sys.stdout", new=io.StringIO()) as stdout,
        ):
            result = cli.main(["inspect"])
        self.assertEqual(result, 0)
        inspect.assert_called_once_with()
        self.assertIn('"selection": []', stdout.getvalue())


if __name__ == "__main__":
    unittest.main()
