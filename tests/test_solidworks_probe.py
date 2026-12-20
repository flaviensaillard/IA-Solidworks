from __future__ import annotations

import unittest

from tools.solidworks_probe import _typed_factory, extract_probe


class FakeExtension:
    def GetPersistReference3(self, entity):
        return entity.reference

    def IsSamePersistentID(self, left, right):
        return 1 if bytes(left) == bytes(right) else 0


class UnsupportedFakeExtension(FakeExtension):
    def IsSamePersistentID(self, _left, _right):
        return 2


class FakeSurface:
    def __init__(self, *, cylindrical: bool, radius_mm: float = 3.65) -> None:
        self.cylindrical = cylindrical
        self.CylinderParams = (0.01, 0.02, 0.03, 0.0, 0.0, 1.0, radius_mm / 1000)

    def IsCylinder(self):
        return self.cylindrical


class FakeFace:
    def __init__(self, reference: bytes, surface: FakeSurface) -> None:
        self.reference = reference
        self.surface = surface

    def GetSurface(self):
        return self.surface


class FakeEdge:
    def __init__(self, reference: bytes, *faces: FakeFace) -> None:
        self.reference = reference
        self.faces = faces

    def GetTwoAdjacentFaces2(self):
        return self.faces


class FakeAnnotation:
    def __init__(self, name: str, attached_types: list[int], attached_entities: list[object | None]) -> None:
        self.name = name
        self.attached_types = attached_types
        self.attached_entities = attached_entities

    def GetName(self):
        return self.name

    def GetPosition(self):
        return (0.1, 0.2, 0.0)

    def GetAttachedEntityTypes(self):
        return tuple(self.attached_types)

    def GetAttachedEntities3(self):
        return tuple(self.attached_entities)


class FakeDimension:
    def __init__(self, name: str, value: float) -> None:
        self.FullName = name
        self.value = value
        self.DrivenState = 0

    def GetSystemValue2(self, _configuration: str):
        return self.value

    def GetType(self):
        return 1


class FakeDisplayDimension:
    def __init__(self, annotation: FakeAnnotation, model_dimension: FakeDimension, *, next_display=None) -> None:
        self.annotation = annotation
        self.model_dimension = model_dimension
        self.next_display = next_display
        self.Diametric = True

    def GetAnnotation(self):
        return self.annotation

    def GetDimension2(self, _index: int):
        return self.model_dimension

    def GetType(self):
        return 2

    def GetText(self, _part: int):
        return None

    def GetNext5(self):
        return self.next_display


class FakeModelDocument:
    def __init__(self, path: str = r"C:\models\part.sldprt") -> None:
        self.path = path
        self.Extension = FakeExtension()

    def GetPathName(self):
        return self.path


class FakeDisplayData:
    def __init__(self, lines: list[tuple[float, ...]]) -> None:
        self.lines = lines

    def GetLineCount(self):
        return len(self.lines)

    def GetLineAtIndex3(self, index: int):
        return self.lines[index]


class FakeAxisAnnotation:
    def __init__(self, name: str, display_data: FakeDisplayData, type_code: int = 7) -> None:
        self.name = name
        self.display_data = display_data
        self.type_code = type_code

    def GetName(self):
        return self.name

    def GetType(self):
        return self.type_code

    def GetDisplayData(self):
        return self.display_data


class FakeCenterLine:
    def __init__(self, annotation: FakeAxisAnnotation) -> None:
        self.annotation = annotation

    def GetAnnotation(self):
        return self.annotation


class FakeCenterMark:
    def __init__(self, annotation: FakeAxisAnnotation) -> None:
        self.annotation = annotation

    def GetAnnotation(self):
        return self.annotation


class FakeView:
    def __init__(
        self,
        name: str,
        model=None,
        configuration: str | None = None,
        display=None,
        *,
        projected_polylines=None,
        display_mode: int = 1,
        xform=(0.1, 0.2, 2.0),
        view_xform=(1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0),
        polyline_error: Exception | None = None,
        hidden_edges=(),
        hidden_edges_error: Exception | None = None,
        centerlines=(),
        centerline_error: Exception | None = None,
        center_marks=(),
        center_marks_error: Exception | None = None,
        sketch_line_data=(),
        sketch_line_count: int | None = None,
        sketch_line_error: Exception | None = None,
        line_count_error: Exception | None = None,
        sketch_arc_data=(),
        sketch_arc_count: int | None = None,
        sketch_arc_error: Exception | None = None,
        arc_count_error: Exception | None = None,
    ) -> None:
        self.name = name
        self.ReferencedDocument = model
        self.ReferencedConfiguration = configuration
        self.display = display
        self.projected_polylines = projected_polylines
        self.display_mode = display_mode
        self.xform = xform
        self.view_xform = view_xform
        self.polyline_error = polyline_error
        self.polyline_options = []
        self._hidden_edges = hidden_edges
        self._hidden_edges_error = hidden_edges_error
        self.hidden_edge_reads = 0
        self.hidden_edge_writes = 0
        self.centerlines = centerlines
        self.centerline_error = centerline_error
        self.center_marks = center_marks
        self.center_marks_error = center_marks_error
        self.sketch_line_data = sketch_line_data
        self.sketch_line_count = sketch_line_count
        self.sketch_line_error = sketch_line_error
        self.line_count_error = line_count_error
        self.sketch_arc_data = sketch_arc_data
        self.sketch_arc_count = sketch_arc_count
        self.sketch_arc_error = sketch_arc_error
        self.arc_count_error = arc_count_error
        self.line_options = []
        self.arc_reads = 0

    @property
    def HiddenEdges(self):
        self.hidden_edge_reads += 1
        if self._hidden_edges_error is not None:
            raise self._hidden_edges_error
        return self._hidden_edges

    @HiddenEdges.setter
    def HiddenEdges(self, _value):
        self.hidden_edge_writes += 1
        raise AssertionError("HiddenEdges must only be read by the probe")

    def GetName2(self):
        return self.name

    def GetBaseView(self):
        return None

    def GetFirstDisplayDimension5(self):
        return self.display

    def GetDisplayMode2(self):
        return self.display_mode

    def GetXform(self):
        return self.xform

    def GetViewXform(self):
        return self.view_xform

    def GetCenterLines(self):
        if self.centerline_error is not None:
            raise self.centerline_error
        return self.centerlines

    def GetCenterMarks(self):
        if self.center_marks_error is not None:
            raise self.center_marks_error
        return self.center_marks

    def GetLineCount2(self, crosshatch_option: int):
        self.line_options.append(crosshatch_option)
        if self.line_count_error is not None:
            raise self.line_count_error
        if self.sketch_line_count is not None:
            return self.sketch_line_count
        return len(self.sketch_line_data or ()) // 12

    def GetLines4(self, crosshatch_option: int):
        self.line_options.append(crosshatch_option)
        if self.sketch_line_error is not None:
            raise self.sketch_line_error
        return self.sketch_line_data

    def GetArcCount(self):
        if self.arc_count_error is not None:
            raise self.arc_count_error
        if self.sketch_arc_count is not None:
            return self.sketch_arc_count
        return len(self.sketch_arc_data or ()) // 16

    def GetArcs4(self):
        self.arc_reads += 1
        if self.sketch_arc_error is not None:
            raise self.sketch_arc_error
        return self.sketch_arc_data

    def GetPolylines7(self, crosshatch_option: int):
        self.polyline_options.append(crosshatch_option)
        if self.polyline_error is not None:
            raise self.polyline_error
        return self.projected_polylines


class FakeDrawingDocument:
    def __init__(self, views_by_sheet: list[list[FakeView]]) -> None:
        self.views_by_sheet = views_by_sheet
        self.line_font_calls: list[tuple[str, int]] = []

    def GetViews(self):
        return tuple(tuple(views) for views in self.views_by_sheet)

    def GetLineFontName(self, index: int):
        self.line_font_calls.append(("GetLineFontName", index))
        return {0: "Visible", 1: "Hidden"}.get(index)

    def GetLineFontName2(self, index: int):
        self.line_font_calls.append(("GetLineFontName2", index))
        return {0: "Visible", 1: "Hidden"}.get(index)


class FakeDispatchPointer:
    def InvokeTypes(self, *_args):
        return None


class FakeUnknownPointer:
    def __init__(self, dispatch_pointer):
        self.dispatch_pointer = dispatch_pointer
        self.requested_iid = None

    def QueryInterface(self, iid):
        self.requested_iid = iid
        return self.dispatch_pointer


class FakeGeneratedInterface:
    def __init__(self, ole_object):
        self._oleobj_ = ole_object


class FakeTypeLibrary:
    IModelDoc2 = FakeGeneratedInterface


class FakePythonCom:
    IID_IDispatch = "IID_IDispatch"


def fake_drawing(attachments: list[tuple[str, FakeEdge | None, str]], *, values: list[float] | None = None):
    """Build one view per annotation; each attachment tuple is name, edge, configuration."""
    model = FakeModelDocument()
    sheets = []
    measured_values = values if values is not None else [0.0059 + 0.0018 * index for index in range(len(attachments))]
    for index, (name, edge, configuration) in enumerate(attachments, start=1):
        annotation = FakeAnnotation(name, [1] if edge is not None else [0], [edge])
        dimension = FakeDimension(f"D{index}@Sketch", measured_values[index - 1])
        display = FakeDisplayDimension(annotation, dimension)
        sheet_name = f"Sheet{index}"
        sheets.append([FakeView(sheet_name), FakeView(f"View{index}", model, configuration, display)])
    return FakeDrawingDocument(sheets)


class SolidWorksProbeTests(unittest.TestCase):
    def test_generated_wrapper_queries_idispatch_from_pyiunknown(self) -> None:
        dispatch_pointer = FakeDispatchPointer()
        unknown_pointer = FakeUnknownPointer(dispatch_pointer)
        typed = _typed_factory(FakeTypeLibrary(), FakePythonCom)

        model = typed(unknown_pointer, "IModelDoc2")

        self.assertEqual(unknown_pointer.requested_iid, FakePythonCom.IID_IDispatch)
        self.assertIs(model._oleobj_, dispatch_pointer)

    def test_returned_annotation_is_typed_before_reading_its_entities(self) -> None:
        surface = FakeSurface(cylindrical=True, radius_mm=4.05)
        edge = FakeEdge(b"edge", FakeFace(b"bore", surface))
        raw_annotation = object()
        resolved_annotation = FakeAnnotation("D1", [1], [edge])
        display = FakeDisplayDimension(raw_annotation, FakeDimension("D1@Sketch", 0.0081))
        drawing = FakeDrawingDocument(
            [[
                FakeView("Sheet1"),
                FakeView("View1", FakeModelDocument(), "Default", display),
            ]]
        )

        typed_interfaces = []

        def typed(obj, interface):
            typed_interfaces.append(interface)
            if interface == "IAnnotation" and obj is raw_annotation:
                return resolved_annotation
            return obj

        result = extract_probe(drawing, typed=typed)

        dimension = result["dimensions"][0]
        self.assertIn("IDisplayDimension", typed_interfaces)
        self.assertIn("IAnnotation", typed_interfaces)
        self.assertIn("IDimension", typed_interfaces)
        self.assertEqual(dimension["annotation_name"], "D1")
        self.assertEqual(dimension["attachment_status"], "entities_returned")
        self.assertEqual(dimension["attached_entities"][0]["type_name"], "edge")
        self.assertTrue(dimension["attached_entities"][0]["adjacent_faces"][0]["is_cylindrical"])

    def test_attachment_api_exception_is_not_reported_as_empty_array(self) -> None:
        class BrokenAnnotation(FakeAnnotation):
            def GetAttachedEntities3(self):
                raise RuntimeError("simulated COM read error")

        edge = FakeEdge(b"edge", FakeFace(b"bore", FakeSurface(cylindrical=True)))
        annotation = BrokenAnnotation("D1", [1], [edge])
        drawing = fake_drawing([("D1", edge, "Default")])
        drawing.views_by_sheet[0][1].display.annotation = annotation

        result = extract_probe(drawing, typed=lambda obj, _interface: obj)

        dimension = result["dimensions"][0]
        self.assertEqual(dimension["attachment_status"], "read_error")
        self.assertTrue(any("simulated COM read error" in warning for warning in dimension["warnings"]))
        self.assertFalse(any("tableau vide" in warning for warning in dimension["warnings"]))

    def test_same_persistent_cylindrical_face_is_reported_as_shared(self) -> None:
        surface = FakeSurface(cylindrical=True, radius_mm=3.7)
        left_edge = FakeEdge(b"left-edge", FakeFace(b"same-bore-wall", surface))
        right_edge = FakeEdge(b"right-edge", FakeFace(b"same-bore-wall", surface))

        result = extract_probe(
            fake_drawing(
                [("D1", left_edge, "Default"), ("D2", right_edge, "Default")],
                values=[0.0074, 0.0078],
            ),
            typed=lambda obj, _interface: obj,
            drawing_name="synthetic-test.slddrw",
            solidworks_revision="31.5.0",
        )

        self.assertEqual(len(result["dimensions"]), 2)
        self.assertEqual([item["system_value"] for item in result["dimensions"]], [0.0074, 0.0078])
        self.assertEqual(len(result["cylindrical_face_comparisons"]), 1)
        comparison = result["cylindrical_face_comparisons"][0]
        self.assertEqual(comparison["status"], "same_persistent_face")
        candidates = [
            face
            for dimension in result["dimensions"]
            for entity in dimension["attached_entities"]
            for face in entity["adjacent_faces"]
        ]
        self.assertEqual([face["radius_mm"] for face in candidates], [3.7, 3.7])
        self.assertTrue(all(face["is_cylindrical"] for face in candidates))
        self.assertTrue(result["read_only"])

    def test_equal_radii_on_distinct_faces_are_not_called_the_same(self) -> None:
        surface = FakeSurface(cylindrical=True, radius_mm=2.85)
        left_edge = FakeEdge(b"left-edge", FakeFace(b"hole-A", surface))
        right_edge = FakeEdge(b"right-edge", FakeFace(b"hole-B", surface))

        result = extract_probe(
            fake_drawing(
                [("D1", left_edge, "Default"), ("D2", right_edge, "Default")],
                values=[0.0057, 0.0057],
            ),
            typed=lambda obj, _interface: obj,
        )

        self.assertEqual(result["cylindrical_face_comparisons"][0]["status"], "different_persistent_faces")

    def test_api_unsupported_identity_comparison_remains_uncertain(self) -> None:
        surface = FakeSurface(cylindrical=True, radius_mm=4.25)
        left_edge = FakeEdge(b"left-edge", FakeFace(b"same-face", surface))
        right_edge = FakeEdge(b"right-edge", FakeFace(b"same-face", surface))
        drawing = fake_drawing([("D1", left_edge, "Default"), ("D2", right_edge, "Default")])
        drawing.views_by_sheet[0][1].ReferencedDocument.Extension = UnsupportedFakeExtension()

        result = extract_probe(drawing, typed=lambda obj, _interface: obj)

        self.assertEqual(result["cylindrical_face_comparisons"][0]["status"], "unsupported_comparison")

    def test_persistent_refs_are_not_compared_across_configurations(self) -> None:
        surface = FakeSurface(cylindrical=True, radius_mm=5.15)
        left_edge = FakeEdge(b"left-edge", FakeFace(b"same-bytes", surface))
        right_edge = FakeEdge(b"right-edge", FakeFace(b"same-bytes", surface))

        result = extract_probe(
            fake_drawing(
                [("D1", left_edge, "Default"), ("D2", right_edge, "Alternate")],
                values=[0.0103, 0.0103],
            ),
            typed=lambda obj, _interface: obj,
        )

        self.assertEqual(result["cylindrical_face_comparisons"], [])
        scopes = {dimension["model_scope"] for dimension in result["dimensions"]}
        self.assertEqual(len(scopes), 2)

    def test_missing_configuration_keeps_identity_unresolved(self) -> None:
        surface = FakeSurface(cylindrical=True, radius_mm=6.1)
        left_edge = FakeEdge(b"left-edge", FakeFace(b"same-face", surface))
        right_edge = FakeEdge(b"right-edge", FakeFace(b"same-face", surface))

        result = extract_probe(
            fake_drawing(
                [("D1", left_edge, ""), ("D2", right_edge, "")],
                values=[0.0122, 0.0122],
            ),
            typed=lambda obj, _interface: obj,
        )

        self.assertTrue(all(dimension["model_scope"] is None for dimension in result["dimensions"]))
        self.assertEqual(result["cylindrical_face_comparisons"], [])

    def test_null_attachment_is_kept_as_uncertain_evidence(self) -> None:
        drawing = FakeDrawingDocument(
            [[
                FakeView("Sheet1"),
                FakeView(
                    "View1",
                    FakeModelDocument(),
                    "Default",
                    FakeDisplayDimension(
                        FakeAnnotation("D1", [0], [None]),
                        FakeDimension("D1@Sketch", 0.0093),
                    ),
                ),
            ]]
        )

        result = extract_probe(drawing, typed=lambda obj, _interface: obj)

        dimension = result["dimensions"][0]
        self.assertTrue(dimension["warnings"])
        self.assertTrue(dimension["attached_entities"][0]["is_null"])
        self.assertEqual(result["cylindrical_face_comparisons"], [])

    def test_non_cylindrical_face_is_not_added_to_comparison_candidates(self) -> None:
        edge = FakeEdge(b"edge", FakeFace(b"plane", FakeSurface(cylindrical=False)))
        result = extract_probe(
            fake_drawing([("D1", edge, "Default")]),
            typed=lambda obj, _interface: obj,
        )

        evidence = result["dimensions"][0]["attached_entities"][0]["adjacent_faces"][0]
        self.assertFalse(evidence["is_cylindrical"])
        self.assertEqual(result["cylindrical_face_comparisons"], [])

    def test_optional_view_line_evidence_extracts_dashed_polylines_and_transform(self) -> None:
        def polyline(style: int, start: tuple[float, float, float], end: tuple[float, float, float]) -> list[float]:
            return [0, 0, -1, style, -1, 0, 0, 0, 2, *start, *end]

        source_edge = FakeEdge(b"view-edge")
        line_data = polyline(1, (0.01, 0.02, 0.0), (0.03, 0.02, 0.0))
        line_data.extend(polyline(0, (0.01, 0.03, 0.0), (0.03, 0.03, 0.0)))
        model = FakeModelDocument()
        sheet_view = FakeView("Sheet1")
        model_view = FakeView(
            "View1",
            model,
            "Default",
            projected_polylines=((source_edge, None), tuple(line_data)),
            display_mode=1,
            xform=(0.1, 0.2, 2.0),
        )
        drawing = FakeDrawingDocument([[sheet_view, model_view]])

        result = extract_probe(drawing, typed=lambda obj, _interface: obj, include_view_lines=True)

        self.assertTrue(result["view_line_evidence_requested"])
        self.assertEqual(len(result["view_line_evidence"]), 1)
        evidence = result["view_line_evidence"][0]
        self.assertEqual(evidence["polyline_status"], "returned")
        self.assertEqual(evidence["display_mode_code"], 1)
        self.assertEqual(evidence["polyline_count"], 2)
        self.assertEqual(evidence["line_style_index_counts"], {"0": 1, "1": 1})
        self.assertEqual(evidence["line_font_name_counts"], {"Hidden": 1, "Visible": 1})
        self.assertEqual(evidence["line_font_lookup_error_count"], 0)
        self.assertEqual(drawing.line_font_calls, [("GetLineFontName", 1), ("GetLineFontName", 0)])
        self.assertEqual(evidence["view_to_sheet_transform"]["origin_sheet_mm"], [100.0, 200.0])
        self.assertEqual(evidence["view_to_sheet_transform"]["scale"], 2.0)
        self.assertEqual(
            evidence["model_to_view_transform"]["rotation_3x3"],
            [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]],
        )
        self.assertEqual(evidence["model_to_view_transform"]["translation_mm"], [0.0, 0.0, 0.0])
        self.assertEqual(evidence["model_to_view_transform"]["scale"], 1.0)
        self.assertEqual(len(evidence["polylines"]), 2)
        dashed = next(line for line in evidence["polylines"] if line["line_font_name"] == "Hidden")
        self.assertEqual(dashed["points_view_mm"], [[10.0, 20.0, 0.0], [30.0, 20.0, 0.0]])
        self.assertEqual(dashed["line_font_name_api"], "GetLineFontName")
        self.assertNotIn("line_style_name", dashed)
        self.assertTrue(dashed["source_entity_available"])
        self.assertEqual(model_view.polyline_options, [1])
        self.assertEqual(sheet_view.polyline_options, [])

    def test_view_line_evidence_keeps_hidden_edges_axes_and_view_sketch_separate(self) -> None:
        hidden_edge = FakeEdge(b"explicit-hidden-edge")
        centerline = FakeCenterLine(
            FakeAxisAnnotation(
                "Centerline1",
                FakeDisplayData([(16711680, 3, 4, 1, 0.001, 0.002, 0.0, 0.031, 0.002, 0.0)]),
            )
        )
        center_mark = FakeCenterMark(
            FakeAxisAnnotation(
                "CenterMark1",
                FakeDisplayData([(255, 3, 4, 1, 0.01, 0.02, 0.0, 0.011, 0.02, 0.0)]),
            )
        )
        view_line_data = (
            0, 3, 6, 1, 0, 3,
            0.001, 0.002, 0.0, 0.031, 0.002, 0.0,
        )
        view_arc_data = (
            16711680, 3, 5, 1, 0, 1,
            0.01, 0.0, 0.0, 0.0, 0.01, 0.0, 0.0, 0.0, 0.0, 1,
        )
        model = FakeModelDocument()
        sheet_view = FakeView("Sheet1")
        model_view = FakeView(
            "View1",
            model,
            "Default",
            hidden_edges=(hidden_edge,),
            centerlines=(centerline,),
            center_marks=(center_mark,),
            sketch_line_data=view_line_data,
            sketch_arc_data=view_arc_data,
        )

        result = extract_probe(
            FakeDrawingDocument([[sheet_view, model_view]]),
            typed=lambda obj, _interface: obj,
            include_view_lines=True,
        )

        evidence = result["view_line_evidence"][0]
        self.assertEqual(evidence["hidden_edges"]["status"], "returned")
        self.assertEqual(evidence["hidden_edges"]["access"], "getter_only")
        self.assertEqual(evidence["hidden_edges"]["edge_count"], 1)
        self.assertTrue(evidence["hidden_edges"]["edges"][0]["persistent_reference_available"])
        self.assertEqual(evidence["centerlines"]["annotation_count"], 1)
        axis = evidence["centerlines"]["annotations"][0]
        self.assertEqual(axis["annotation_name"], "Centerline1")
        self.assertEqual(axis["display_data_status"], "returned")
        self.assertEqual(axis["lines"][0]["color_rgb"], [0, 0, 255])
        self.assertEqual(axis["lines"][0]["line_style_name"], "swLineCENTER")
        self.assertEqual(axis["lines"][0]["line_weight_name"], "swLW_NORMAL")
        self.assertEqual(axis["lines"][0]["start_point_mm"], [1.0, 2.0, 0.0])
        self.assertEqual(evidence["center_marks"]["annotation_count"], 1)

        sketched_line = evidence["view_sketch_lines"]["records"][0]
        self.assertEqual(evidence["view_sketch_lines"]["status"], "returned")
        self.assertEqual(sketched_line["line_style_index"], 6)
        self.assertEqual(sketched_line["line_style_name"], "swLineCHAINTHICK")
        self.assertTrue(sketched_line["color_is_default"])
        self.assertEqual(sketched_line["start_point_view_mm"], [1.0, 2.0, 0.0])
        sketched_arc = evidence["view_sketch_arcs"]["records"][0]
        self.assertEqual(evidence["view_sketch_arcs"]["status"], "returned")
        self.assertEqual(sketched_arc["color_rgb"], [0, 0, 255])
        self.assertEqual(sketched_arc["center_point_view_mm"], [0.0, 0.0, 0.0])
        self.assertEqual(sketched_arc["rotation_direction_code"], 1)

        self.assertEqual(model_view.hidden_edge_reads, 1)
        self.assertEqual(model_view.hidden_edge_writes, 0)
        self.assertEqual(sheet_view.hidden_edge_reads, 0)
        self.assertEqual(model_view.line_options, [1, 1])
        self.assertEqual(model_view.arc_reads, 1)

    def test_view_sketch_count_mismatch_and_hidden_edge_getter_error_are_reported(self) -> None:
        model_view = FakeView(
            "View1",
            FakeModelDocument(),
            "Default",
            hidden_edges_error=RuntimeError("simulated HiddenEdges getter failure"),
            sketch_line_data=(0, 3, 6, 1, 0, 0, 0.0, 0.0, 0.0, 0.01, 0.0, 0.0, 99),
            sketch_line_count=2,
        )
        result = extract_probe(
            FakeDrawingDocument([[FakeView("Sheet1"), model_view]]),
            typed=lambda obj, _interface: obj,
            include_view_lines=True,
        )

        evidence = result["view_line_evidence"][0]
        self.assertEqual(evidence["hidden_edges"]["status"], "read_error")
        self.assertTrue(any("simulated HiddenEdges getter failure" in item for item in evidence["hidden_edges"]["warnings"]))
        self.assertEqual(evidence["view_sketch_lines"]["status"], "partial")
        self.assertEqual(evidence["view_sketch_lines"]["reported_count"], 2)
        self.assertEqual(evidence["view_sketch_lines"]["record_count"], 1)
        self.assertEqual(evidence["view_sketch_lines"]["records"][0]["start_point_view_mm"], [0.0, 0.0, 0.0])
        self.assertEqual(model_view.hidden_edge_writes, 0)

    def test_unresolved_line_font_name_is_preserved_without_guessing(self) -> None:
        line_data = (0, 0, -1, 99, -1, 0, 0, 0, 2, 0.01, 0.02, 0.0, 0.03, 0.02, 0.0)
        model_view = FakeView(
            "View1",
            FakeModelDocument(),
            "Default",
            projected_polylines=((FakeEdge(b"view-edge"),), tuple(line_data)),
        )
        result = extract_probe(
            FakeDrawingDocument([[FakeView("Sheet1"), model_view]]),
            typed=lambda obj, _interface: obj,
            include_view_lines=True,
        )

        line = result["view_line_evidence"][0]["polylines"][0]
        self.assertIsNone(line["line_font_name"])
        self.assertEqual(line["line_font_name_api"], "GetLineFontName")
        self.assertEqual(line["line_font_lookup_status"], "name_unresolved")
        self.assertEqual(line["line_font_lookup_index"], 99)

    def test_manually_overridden_line_font_uses_line_font_index_lookup(self) -> None:
        line_data = (1, 0, -1, -1, 1, 2, 0, 0, 2, 0.01, 0.02, 0.0, 0.03, 0.02, 0.0)
        source_edge = FakeEdge(b"view-edge")
        model_view = FakeView(
            "View1",
            FakeModelDocument(),
            "Default",
            projected_polylines=((source_edge,), tuple(line_data)),
        )
        drawing = FakeDrawingDocument([[FakeView("Sheet1"), model_view]])

        result = extract_probe(
            drawing,
            typed=lambda obj, _interface: obj,
            include_view_lines=True,
        )

        line = result["view_line_evidence"][0]["polylines"][0]
        self.assertEqual(line["line_style_code"], -1)
        self.assertEqual(line["line_font_code"], 1)
        self.assertEqual(line["line_font_lookup_index"], 1)
        self.assertEqual(line["line_font_name_api"], "GetLineFontName2")
        self.assertEqual(line["line_font_name"], "Hidden")
        self.assertEqual(drawing.line_font_calls, [("GetLineFontName2", 1)])

    def test_view_line_evidence_accepts_numeric_out_array_first(self) -> None:
        line_data = (0, 0, -1, 1, -1, 0, 0, 0, 2, 0.01, 0.02, 0.0, 0.03, 0.02, 0.0)
        source_edge = FakeEdge(b"view-edge")
        model = FakeModelDocument()
        model_view = FakeView(
            "View1",
            model,
            "Default",
            projected_polylines=(line_data, (source_edge,)),
        )
        result = extract_probe(
            FakeDrawingDocument([[FakeView("Sheet1"), model_view]]),
            typed=lambda obj, _interface: obj,
            include_view_lines=True,
        )

        evidence = result["view_line_evidence"][0]
        self.assertEqual(evidence["polyline_status"], "returned")
        self.assertEqual(evidence["polyline_count"], 1)
        self.assertTrue(evidence["polylines"][0]["source_entity_available"])

    def test_view_line_evidence_is_opt_in_and_malformed_data_is_reported(self) -> None:
        model = FakeModelDocument()
        model_view = FakeView(
            "View1",
            model,
            "Default",
            projected_polylines=((FakeEdge(b"view-edge"),), (0, 0, -1, 1)),
        )
        drawing = FakeDrawingDocument([[FakeView("Sheet1"), model_view]])

        default_result = extract_probe(drawing, typed=lambda obj, _interface: obj)
        self.assertFalse(default_result["view_line_evidence_requested"])
        self.assertEqual(default_result["view_line_evidence"], [])
        self.assertEqual(model_view.polyline_options, [])
        self.assertEqual(model_view.hidden_edge_reads, 0)
        self.assertEqual(model_view.line_options, [])
        self.assertEqual(model_view.arc_reads, 0)

        result = extract_probe(drawing, typed=lambda obj, _interface: obj, include_view_lines=True)
        evidence = result["view_line_evidence"][0]
        self.assertEqual(evidence["polyline_status"], "partial")
        self.assertEqual(evidence["polylines"], [])
        self.assertTrue(any("tronqué" in warning for warning in evidence["warnings"]))
        self.assertEqual(model_view.polyline_options, [1])

    def test_view_line_api_failure_is_localized_to_view_evidence(self) -> None:
        model = FakeModelDocument()
        model_view = FakeView(
            "View1",
            model,
            "Default",
            polyline_error=RuntimeError("simulated GetPolylines7 failure"),
        )
        result = extract_probe(
            FakeDrawingDocument([[FakeView("Sheet1"), model_view]]),
            typed=lambda obj, _interface: obj,
            include_view_lines=True,
        )

        evidence = result["view_line_evidence"][0]
        self.assertEqual(evidence["polyline_status"], "read_error")
        self.assertTrue(any("simulated GetPolylines7 failure" in warning for warning in evidence["warnings"]))
        self.assertTrue(result["read_only"])


if __name__ == "__main__":
    unittest.main()
