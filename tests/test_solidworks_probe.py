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


class FakeView:
    def __init__(self, name: str, model=None, configuration: str | None = None, display=None) -> None:
        self.name = name
        self.ReferencedDocument = model
        self.ReferencedConfiguration = configuration
        self.display = display

    def GetName2(self):
        return self.name

    def GetBaseView(self):
        return None

    def GetFirstDisplayDimension5(self):
        return self.display


class FakeDrawingDocument:
    def __init__(self, views_by_sheet: list[list[FakeView]]) -> None:
        self.views_by_sheet = views_by_sheet

    def GetViews(self):
        return tuple(tuple(views) for views in self.views_by_sheet)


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


if __name__ == "__main__":
    unittest.main()
