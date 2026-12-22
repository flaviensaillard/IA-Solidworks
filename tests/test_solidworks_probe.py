from __future__ import annotations

import contextlib
import hashlib
import io
import json
import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools.solidworks_extractor import main as extractor_main
from tools.solidworks_probe import (
    _document_units_evidence,
    _file_identity,
    _open_drawing_readonly,
    _close_drawing_checked,
    ProbeError,
    _entity_documented_interfaces,
    _entity_selection_enum_name,
    _entity_type_name,
    _face_point_proximity_evidence,
    _hidden_line_style_preferences,
    _sampled_geometry_pair_deviation_components,
    _silhouette_curve_model_face_proximity_evidence,
    _transform_point_coordinates,
    _typed_factory,
    PROBE_VERSION,
    extract_probe,
    main,
)


class FakeExtension:
    def __init__(self) -> None:
        self.corresponding_entity_calls = []
        self.persist_reference_calls = []
        self.identity_comparison_calls = []

    def GetCorrespondingEntity2(self, entity):
        self.corresponding_entity_calls.append(entity)
        return getattr(entity, "corresponding_entity", entity)

    def GetPersistReference3(self, entity):
        self.persist_reference_calls.append(entity)
        return entity.reference

    def IsSamePersistentID(self, left, right):
        self.identity_comparison_calls.append((left, right))
        return 1 if bytes(left) == bytes(right) else 0


class UnsupportedFakeExtension(FakeExtension):
    def IsSamePersistentID(self, _left, _right):
        return 2


class LogicalIdentityFakeExtension(FakeExtension):
    def IsSamePersistentID(self, left, right):
        return 1 if bytes(left).split(b":", 1)[0] == bytes(right).split(b":", 1)[0] else 0


class FakeFeature:
    def __init__(self, name: str = "Boss-Extrude1", type_name: str = "Boss") -> None:
        self.Name = name
        self.type_name = type_name
        self.reference = f"feature:{name}".encode()

    def GetTypeName2(self):
        return self.type_name


class FakeSurface:
    def __init__(self, *, cylindrical: bool, radius_mm: float = 3.65) -> None:
        self.cylindrical = cylindrical
        self.CylinderParams = (0.01, 0.02, 0.03, 0.0, 0.0, 1.0, radius_mm / 1000)

    def IsCylinder(self):
        return self.cylindrical


class FakeMathPoint:
    def __init__(self, coordinates: tuple[float, float, float]) -> None:
        self.ArrayData = coordinates

    def MultiplyTransform(self, transform):
        return transform.apply(self.ArrayData)


class FakeMathTransform:
    def __init__(
        self,
        matrix=((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)),
        translation=(0.0, 0.0, 0.0),
    ) -> None:
        self.matrix = tuple(tuple(float(value) for value in row) for row in matrix)
        self.translation = tuple(float(value) for value in translation)
        self.ArrayData = tuple(value for row in self.matrix for value in row) + self.translation + (1.0,)

    def Inverse(self):
        inverse_matrix = tuple(tuple(self.matrix[column][row] for column in range(3)) for row in range(3))
        inverse_translation = tuple(
            -sum(inverse_matrix[row][column] * self.translation[column] for column in range(3))
            for row in range(3)
        )
        return FakeMathTransform(inverse_matrix, inverse_translation)

    def apply(self, point):
        rotated = tuple(
            sum(self.matrix[row][column] * point[column] for column in range(3))
            for row in range(3)
        )
        return FakeMathPoint(tuple(rotated[index] + self.translation[index] for index in range(3)))


class FakeMathUtility:
    def CreatePoint(self, coordinates):
        return FakeMathPoint(tuple(coordinates))


class FakeBody:
    def __init__(self, edges=(), edges_error: Exception | None = None) -> None:
        self.edges = tuple(edges)
        self.edges_error = edges_error
        self.edge_reads = 0

    def GetEdges(self):
        self.edge_reads += 1
        if self.edges_error is not None:
            raise self.edges_error
        return self.edges


class FakeFace:
    def __init__(
        self,
        reference: bytes,
        surface: FakeSurface,
        corresponding_entity=None,
        edges=(),
        edges_error: Exception | None = None,
        body: FakeBody | None = None,
        body_error: Exception | None = None,
        closest_point_fn=None,
        feature: FakeFeature | None = None,
    ) -> None:
        self.reference = reference
        self.surface = surface
        self.corresponding_entity = corresponding_entity if corresponding_entity is not None else self
        self.edges = tuple(edges)
        self.edges_error = edges_error
        self.body = body
        self.body_error = body_error
        self.closest_point_fn = closest_point_fn
        self.feature = feature
        self.closest_point_calls = []

    def GetSurface(self):
        return self.surface

    def GetFeature(self):
        return self.feature

    def GetClosestPointOn(self, x: float, y: float, z: float):
        self.closest_point_calls.append((x, y, z))
        if self.closest_point_fn is not None:
            return self.closest_point_fn(x, y, z)
        return (x, y, z, 0.0, 0.0)

    def GetEdges(self):
        if self.edges_error is not None:
            raise self.edges_error
        return self.edges

    def GetBody(self):
        if self.body_error is not None:
            raise self.body_error
        return self.body


class FakeCurve:
    def __init__(
        self,
        identity_code: int = 2,
        identity_error: Exception | None = None,
        start: tuple[float, float, float] = (0.0, 0.0, 0.0),
        end: tuple[float, float, float] = (1.0, 0.0, 0.0),
        parameter_range: tuple[float, float] = (0.0, 1.0),
    ) -> None:
        self.identity_code = identity_code
        self.identity_error = identity_error
        self.start = start
        self.end = end
        self.parameter_range = parameter_range
        self.identity_reads = 0

    def Identity(self):
        self.identity_reads += 1
        if self.identity_error is not None:
            raise self.identity_error
        return self.identity_code

    def GetClosestPointOn(self, x: float, y: float, z: float):
        direction = tuple(end - start for start, end in zip(self.start, self.end))
        denominator = sum(component * component for component in direction)
        point = (x, y, z)
        if denominator <= 0:
            return (*self.start, self.parameter_range[0], 0.0)
        fraction = sum((coordinate - start) * delta for coordinate, start, delta in zip(point, self.start, direction)) / denominator
        closest = tuple(start + fraction * delta for start, delta in zip(self.start, direction))
        parameter = self.parameter_range[0] + fraction * (self.parameter_range[1] - self.parameter_range[0])
        return (*closest, parameter, 0.0)

    def Evaluate2(self, parameter: float, _derivatives: int):
        fraction = (parameter - self.parameter_range[0]) / (self.parameter_range[1] - self.parameter_range[0])
        point = tuple(start + fraction * (end - start) for start, end in zip(self.start, self.end))
        packed_success = struct.unpack("<d", struct.pack("<ii", 1, 0))[0]
        return (*point, packed_success)

    def GetEndParams(self):
        return (True, self.parameter_range[0], self.parameter_range[1], False, False)


class FakeCurveParamData:
    def __init__(self, interval: tuple[float, float]) -> None:
        self.UMinValue, self.UMaxValue = interval


class FakeComponent:
    def __init__(self, name: str) -> None:
        self.Name2 = name


class FakeEdge:
    def __init__(
        self,
        reference: bytes,
        *faces: FakeFace,
        component: FakeComponent | None = None,
        corresponding_entity=None,
        entity_type_code: int = 1,
        silhouette_view=None,
        silhouette_face=None,
        silhouette_curve=None,
        silhouette_face_error: Exception | None = None,
        silhouette_curve_error: Exception | None = None,
        start_point: tuple[float, float, float] | None = None,
        end_point: tuple[float, float, float] | None = None,
        edge_curve: FakeCurve | None = None,
        curve_params_error: Exception | None = None,
    ) -> None:
        self.reference = reference
        self.faces = faces
        self.component = component
        self.corresponding_entity = corresponding_entity or self
        self.entity_type_code = entity_type_code
        self.silhouette_view = silhouette_view
        self.silhouette_face = silhouette_face
        self.silhouette_curve = silhouette_curve
        self.silhouette_face_error = silhouette_face_error
        self.silhouette_curve_error = silhouette_curve_error
        self.start_point = start_point
        self.end_point = end_point
        self.edge_curve = edge_curve
        self.curve_params_error = curve_params_error
        self.silhouette_view_reads = 0
        self.silhouette_face_reads = 0
        self.silhouette_curve_reads = 0
        self.silhouette_start_point_reads = 0
        self.silhouette_end_point_reads = 0
        self.edge_curve_reads = 0
        self.curve_params_reads = 0
        self.component_get_calls = 0

    def GetTwoAdjacentFaces2(self):
        return self.faces

    def GetView(self):
        self.silhouette_view_reads += 1
        return self.silhouette_view

    def GetFace(self):
        self.silhouette_face_reads += 1
        if self.silhouette_face_error is not None:
            raise self.silhouette_face_error
        return self.silhouette_face

    def GetCurve(self):
        self.silhouette_curve_reads += 1
        self.edge_curve_reads += 1
        if self.silhouette_curve_error is not None:
            raise self.silhouette_curve_error
        return self.edge_curve if self.edge_curve is not None else self.silhouette_curve

    def GetStartPoint(self):
        self.silhouette_start_point_reads += 1
        point = self.start_point
        if point is None and self.silhouette_curve is not None:
            point = self.silhouette_curve.start
        return None if point is None else FakeMathPoint(point)

    def GetEndPoint(self):
        self.silhouette_end_point_reads += 1
        point = self.end_point
        if point is None and self.silhouette_curve is not None:
            point = self.silhouette_curve.end
        return None if point is None else FakeMathPoint(point)

    def GetCurveParams3(self):
        self.curve_params_reads += 1
        if self.curve_params_error is not None:
            raise self.curve_params_error
        if self.edge_curve is None:
            return None
        return FakeCurveParamData(self.edge_curve.parameter_range)


class FakeTypeInfo:
    def GetDocumentation(self, _member_id: int):
        return ("FakeIEdge", "", 0, "")


class FakeDispatch:
    def __init__(self, type_info_count: int = 1) -> None:
        self.type_info_count = type_info_count

    def GetTypeInfoCount(self):
        return self.type_info_count

    def GetTypeInfo(self):
        return FakeTypeInfo()


class FakeEntity:
    def __init__(self, edge: FakeEdge, *, type_info_count: int = 1) -> None:
        self.edge = edge
        self._oleobj_ = FakeDispatch(type_info_count)

    def GetType(self):
        return self.edge.entity_type_code

    def GetComponent(self):
        self.edge.component_get_calls += 1
        return self.edge.component


def fake_typed(obj, interface: str):
    return FakeEntity(obj) if interface == "IEntity" else obj


class FakeAnnotation:
    def __init__(
        self,
        name: str,
        attached_types: list[int],
        attached_entities: list[object | None],
        *,
        specific_annotation=None,
        specific_annotation_error: Exception | None = None,
        annotation_type_code: int = 1,
    ) -> None:
        self.name = name
        self.attached_types = attached_types
        self.attached_entities = attached_entities
        self.specific_annotation = specific_annotation
        self.specific_annotation_error = specific_annotation_error
        self.annotation_type_code = annotation_type_code
        self.specific_annotation_reads = 0
        self.visibility_reads = 0

    def GetName(self):
        return self.name

    def GetType(self):
        return self.annotation_type_code

    def GetSpecificAnnotation(self):
        self.specific_annotation_reads += 1
        if self.specific_annotation_error is not None:
            raise self.specific_annotation_error
        return self.specific_annotation

    @property
    def Visible(self):
        self.visibility_reads += 1
        raise AssertionError("Annotation visibility is not exposed without a validated getter")

    def GetPosition(self):
        return (0.1, 0.2, 0.0)

    def GetAttachedEntityTypes(self):
        return tuple(self.attached_types)

    def GetAttachedEntities3(self):
        return tuple(self.attached_entities)


class FakeTolerance:
    def __init__(
        self,
        type_code: int,
        minimum: float | None,
        maximum: float | None,
        *,
        minimum_status: int = 0,
        maximum_status: int = 0,
        hole_fit_value: str | None = None,
        shaft_fit_value: str | None = None,
        hole_fit_error: Exception | None = None,
        shaft_fit_error: Exception | None = None,
    ) -> None:
        self.Type = type_code
        self.minimum = minimum
        self.maximum = maximum
        self.minimum_status = minimum_status
        self.maximum_status = maximum_status
        self.hole_fit_value = hole_fit_value
        self.shaft_fit_value = shaft_fit_value
        self.hole_fit_error = hole_fit_error
        self.shaft_fit_error = shaft_fit_error
        self.fit_reads: list[str] = []

    def GetMinValue2(self):
        return (self.minimum_status, self.minimum)

    def GetMaxValue2(self):
        return (self.maximum_status, self.maximum)

    def GetHoleFitValue(self):
        self.fit_reads.append("hole")
        if self.hole_fit_error is not None:
            raise self.hole_fit_error
        return self.hole_fit_value

    def GetShaftFitValue(self):
        self.fit_reads.append("shaft")
        if self.shaft_fit_error is not None:
            raise self.shaft_fit_error
        return self.shaft_fit_value


class FakeDimension:
    def __init__(
        self,
        name: str,
        value: float,
        *,
        parameter_type: int = 1,
        tolerance: FakeTolerance | None = None,
        is_reference: bool = False,
    ) -> None:
        self.FullName = name
        self.value = value
        self.parameter_type = parameter_type
        self.Tolerance = tolerance
        self.DrivenState = 0
        self.is_reference = is_reference

    def GetSystemValue2(self, _configuration: str):
        return self.value

    def GetType(self):
        return self.parameter_type

    def IsReference(self):
        return self.is_reference


class FakeDisplayDimension:
    def __init__(
        self,
        annotation: FakeAnnotation,
        model_dimension: FakeDimension,
        *,
        next_display=None,
        display_type: int = 2,
        diametric: bool | None = True,
        is_reference_dim: bool = False,
        show_parenthesis: bool = False,
        text_values: dict[int, str | None] | None = None,
        hole_callout=None,
        hole_callout_error: Exception | None = None,
    ) -> None:
        self.annotation = annotation
        self.model_dimension = model_dimension
        self.next_display = next_display
        self.display_type = display_type
        self.Diametric = diametric
        self.is_reference_dim = is_reference_dim
        self.show_parenthesis = show_parenthesis
        self.show_parenthesis_reads = 0
        self.text_values = text_values or {}
        self.hole_callout = hole_callout
        self.hole_callout_error = hole_callout_error
        self.hole_callout_reads = 0
        self.text_calls: list[int] = []

    def GetAnnotation(self):
        return self.annotation

    def GetDimension2(self, _index: int):
        return self.model_dimension

    def GetType(self):
        return self.display_type

    def IsReferenceDim(self):
        return self.is_reference_dim

    @property
    def ShowParenthesis(self):
        self.show_parenthesis_reads += 1
        return self.show_parenthesis

    def GetText(self, part: int):
        self.text_calls.append(part)
        return self.text_values.get(part)

    def GetHoleCallout(self):
        self.hole_callout_reads += 1
        if self.hole_callout_error is not None:
            raise self.hole_callout_error
        return self.hole_callout

    def GetNext5(self):
        return self.next_display


class FakeModelDocument:
    def __init__(self, path: str = r"C:\models\part.sldprt", *, save_flag: bool = False) -> None:
        self.path = path
        self.save_flag = save_flag
        self.Extension = FakeExtension()

    def GetPathName(self):
        return self.path

    def GetSaveFlag(self):
        return self.save_flag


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


class FakeNote:
    def __init__(
        self,
        name: str,
        text: str | None,
        *,
        next_note=None,
        text_error: Exception | None = None,
        next_error: Exception | None = None,
    ) -> None:
        self.name = name
        self.text = text
        self.next_note = next_note
        self.text_error = text_error
        self.next_error = next_error

    def GetName(self):
        return self.name

    def GetText(self):
        if self.text_error is not None:
            raise self.text_error
        return self.text

    def GetNext(self):
        if self.next_error is not None:
            raise self.next_error
        return self.next_note

    def GetNext3(self):
        if self.next_error is not None:
            raise self.next_error
        return self.next_note


class FakeTitleBlock:
    def __init__(
        self,
        notes=(),
        notes_error: Exception | None = None,
        first_note_error: Exception | None = None,
    ) -> None:
        self.notes = tuple(notes)
        self.notes_error = notes_error
        self.first_note_error = first_note_error
        self.get_notes_calls = 0

    def GetNotes(self):
        self.get_notes_calls += 1
        if self.notes_error is not None:
            raise self.notes_error
        return self.notes

    def GetFirstNote(self):
        if self.first_note_error is not None:
            raise self.first_note_error
        return self.notes[0] if self.notes else None


class FakeSheet:
    def __init__(self, title_block: FakeTitleBlock | None = None) -> None:
        self.TitleBlock = title_block
        self.get_title_block_calls = 0

    def GetTitleBlock(self):
        self.get_title_block_calls += 1
        return self.TitleBlock


class FakeView:
    def __init__(
        self,
        name: str,
        model=None,
        configuration: str | None = None,
        display=None,
        *,
        notes=(),
        notes_error: Exception | None = None,
        first_note_error: Exception | None = None,
        annotations=(),
        annotations_error: Exception | None = None,
        first_annotation=None,
        first_annotation_error: Exception | None = None,
        projected_polylines=None,
        display_mode: int = 1,
        xform=(0.1, 0.2, 2.0),
        view_xform=(1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0),
        model_to_view_transform=None,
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
        visible_components=(),
        visible_entities_by_component=None,
        visible_components_error: Exception | None = None,
        visible_entities_error: Exception | None = None,
    ) -> None:
        self.name = name
        self.ReferencedDocument = model
        self.ReferencedConfiguration = configuration
        self.display = display
        self.display_dimension_reads = 0
        self.notes = tuple(notes)
        self.notes_error = notes_error
        self.first_note_error = first_note_error
        self.note_reads = 0
        self.annotations = tuple(annotations) if annotations is not None else None
        self.annotations_error = annotations_error
        self.first_annotation = first_annotation
        self.first_annotation_error = first_annotation_error
        self.annotation_reads = 0
        self.projected_polylines = projected_polylines
        self.visible_components = visible_components
        self.visible_entities_by_component = visible_entities_by_component or {}
        self.visible_components_error = visible_components_error
        self.visible_entities_error = visible_entities_error
        self.visible_component_reads = 0
        self.visible_entity_calls = []
        self.display_mode = display_mode
        self.xform = xform
        self.view_xform = view_xform
        self.ModelToViewTransform = model_to_view_transform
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
        self.display_dimension_reads += 1
        return self.display

    def GetNotes(self):
        self.note_reads += 1
        if self.notes_error is not None:
            raise self.notes_error
        return self.notes

    def GetFirstNote(self):
        if self.first_note_error is not None:
            raise self.first_note_error
        return self.notes[0] if self.notes else None

    def GetAnnotations(self):
        self.annotation_reads += 1
        if self.annotations_error is not None:
            raise self.annotations_error
        return self.annotations

    def GetFirstAnnotation3(self):
        if self.first_annotation_error is not None:
            raise self.first_annotation_error
        if self.first_annotation is not None:
            return self.first_annotation
        return self.annotations[0] if self.annotations else None

    def GetDisplayMode2(self):
        return self.display_mode

    def GetVisibleComponents(self):
        self.visible_component_reads += 1
        if self.visible_components_error is not None:
            raise self.visible_components_error
        return self.visible_components

    def GetVisibleEntities2(self, component, entity_type: int):
        self.visible_entity_calls.append((component, entity_type))
        if self.visible_entities_error is not None:
            raise self.visible_entities_error
        return self.visible_entities_by_component.get(component.Name2, ())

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
        self.sheet_lookups: list[str] = []
        self.sheets = {
            views[0].name: FakeSheet(FakeTitleBlock())
            for views in views_by_sheet
            if views
        }

    def Sheet(self, name: str):
        self.sheet_lookups.append(name)
        return self.sheets.get(name)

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
    def test_windows_batch_launcher_python_preflight_is_compatible_with_powershell_51(self) -> None:
        launcher_path = (
            Path(__file__).resolve().parents[1]
            / "tools"
            / "Invoke-SolidWorksExtractorUploaded19.ps1"
        )
        launcher = launcher_path.read_text(encoding="utf-8")

        self.assertIn("struct.calcsize(chr(80))", launcher)
        self.assertNotIn('struct.calcsize("P")', launcher)
        self.assertIn("$ErrorActionPreference = 'Continue'", launcher)

    def test_supported_extractor_entrypoint_reports_its_product_version(self) -> None:
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            with self.assertRaises(SystemExit) as exit_context:
                extractor_main(["--version"])

        self.assertEqual(exit_context.exception.code, 0)
        self.assertEqual(stdout.getvalue().strip(), f"solidworks_extractor {PROBE_VERSION}")

    def test_readonly_open_uses_silent_readonly_flags_and_closes_the_exact_drawing(self) -> None:
        class ModelDocument:
            def GetTitle(self):
                return "drawing.SLDDRW"

        class Application:
            def __init__(self) -> None:
                self.document = ModelDocument()
                self.open_calls = []
                self.close_calls = []

            def GetOpenDocumentByName(self, _path):
                return None

            def OpenDoc6(self, *args):
                self.open_calls.append(args)
                return (self.document, 0, 0)

            def CloseDoc(self, title):
                self.close_calls.append(title)

        with tempfile.TemporaryDirectory() as temporary_directory:
            drawing_path = Path(temporary_directory) / "drawing.SLDDRW"
            app = Application()
            opened = _open_drawing_readonly(app, drawing_path, lambda obj, _interface: obj)
            close_evidence = _close_drawing_checked(app, opened, drawing_path)

        self.assertIs(opened, app.document)
        self.assertEqual(app.open_calls[0][1:3], (3, 3))
        self.assertEqual(app.open_calls[0][3:], ("", 0, 0))
        self.assertEqual(app.close_calls, ["drawing.SLDDRW"])
        self.assertEqual(close_evidence["status"], "closed_and_absence_verified")

    def test_readonly_open_refuses_to_reuse_previously_open_document(self) -> None:
        class Application:
            def GetOpenDocumentByName(self, _path):
                return object()

            def OpenDoc6(self, *_args):
                raise AssertionError("OpenDoc6 must not be called for an already-open drawing")

        with tempfile.TemporaryDirectory() as temporary_directory:
            drawing_path = Path(temporary_directory) / "drawing.SLDDRW"
            with self.assertRaisesRegex(ProbeError, "déjà ouvert"):
                _open_drawing_readonly(Application(), drawing_path, lambda obj, _interface: obj)

    def test_file_identity_hashes_content_without_serializing_the_path(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            source = Path(temporary_directory) / "part.SLDPRT"
            payload = b"native-source-for-identity-test"
            source.write_bytes(payload)

            identity = _file_identity(source)

        self.assertEqual(identity["status"], "hashed")
        self.assertEqual(identity["file_name"], "part.SLDPRT")
        self.assertEqual(identity["file_size_bytes"], len(payload))
        self.assertEqual(identity["sha256"], hashlib.sha256(payload).hexdigest())
        self.assertRegex(identity["path_scope_sha256"], r"^[0-9a-f]{64}$")
        self.assertNotIn("path", identity)
        self.assertNotIn("/tmp/", json.dumps(identity))

    def test_attached_face_feature_link_has_direct_api_provenance_and_model_identity(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            model_path = Path(temporary_directory) / "part.SLDPRT"
            model_path.write_bytes(b"checked-part-revision")
            feature = FakeFeature("Cut-Extrude7", "Cut")
            face = FakeFace(
                b"attached-face-ref",
                FakeSurface(cylindrical=False),
                feature=feature,
            )
            annotation = FakeAnnotation("D1", [2], [face])
            dimension = FakeDimension("D1@Sketch", 0.01)
            display = FakeDisplayDimension(annotation, dimension)
            drawing = FakeDrawingDocument(
                [[FakeView("Sheet1"), FakeView("View1", FakeModelDocument(str(model_path)), "Default", display)]]
            )

            result = extract_probe(drawing, typed=lambda obj, _interface: obj, drawing_name="drawing.SLDDRW")

        identity = result["model_identity_evidence"][0]
        link = result["annotation_feature_links"][0]
        self.assertEqual(identity["model_file_name"], "part.SLDPRT")
        self.assertEqual(identity["configuration"], "Default")
        self.assertEqual(identity["file_identity"]["sha256"], hashlib.sha256(b"checked-part-revision").hexdigest())
        self.assertEqual(identity["identity_status"], "source_hash_configuration_and_clean_state_available")
        self.assertEqual(link["annotation_id"], result["dimensions"][0]["annotation_id"])
        self.assertEqual(link["source_entity_index"], 0)
        self.assertEqual(link["source_entity_type"], "face")
        self.assertEqual(link["feature_name"], "Cut-Extrude7")
        self.assertEqual(link["feature_type_name"], "Cut")
        self.assertEqual(link["relation"], "annotation_attached_face_to_IFace2.GetFeature")
        self.assertEqual(link["api_relation_status"], "direct_api_relation_with_persistent_feature_reference")
        self.assertEqual(link["provenance_status"], "source_hash_configuration_and_clean_state_available")
        self.assertIsNotNone(link["feature_persistent_reference_base64"])
        self.assertEqual(result["dimensions"][0]["annotation_feature_link_ids"], [link["link_id"]])
        self.assertNotIn("physical_feature_ref", result["dimensions"][0])

    def test_adjacent_face_owner_is_not_promoted_to_direct_annotation_feature_link(self) -> None:
        adjacent_face = FakeFace(
            b"adjacent-face-ref",
            FakeSurface(cylindrical=False),
            feature=FakeFeature("Boss-Extrude2", "Boss"),
        )
        edge = FakeEdge(b"attached-edge-ref", adjacent_face)
        annotation = FakeAnnotation("D-edge", [1], [edge])
        display = FakeDisplayDimension(annotation, FakeDimension("D-edge@Sketch", 0.01))
        drawing = FakeDrawingDocument(
            [[FakeView("Sheet1"), FakeView("View1", FakeModelDocument(), "Default", display)]]
        )

        result = extract_probe(drawing, typed=lambda obj, _interface: obj)

        self.assertEqual(result["annotation_feature_links"], [])
        adjacent_evidence = result["dimensions"][0]["attached_entities"][0]["adjacent_faces"][0]
        self.assertNotIn("feature_link_evidence", adjacent_evidence)

    def test_angular_shorter_side_remains_unknown_without_an_exact_measurement(self) -> None:
        annotation = FakeAnnotation("A1", [0], [None])
        dimension = FakeDimension("A1@Sketch", 0.2, parameter_type=1)
        display = FakeDisplayDimension(annotation, dimension)
        drawing = FakeDrawingDocument([[FakeView("Sheet1"), FakeView("View1", FakeModelDocument(), "Default", display)]])

        result = extract_probe(drawing, typed=lambda obj, _interface: obj)

        raw_dimension = result["dimensions"][0]
        self.assertIsNone(raw_dimension["angular_shorter_side_length"])
        evidence = raw_dimension["angular_shorter_side_measurement_evidence"]
        self.assertEqual(evidence["status"], "unresolved")
        self.assertIsNone(evidence["value"])
        self.assertIsNone(evidence["method"])
        self.assertIn("aucune longueur n'est calculée", evidence["reason"])

    def test_document_units_evidence_keeps_display_unit_codes_without_conversion(self) -> None:
        class UnitDocument:
            def GetUnits(self):
                return (0, 3, 2, 3, 1)

        evidence = _document_units_evidence(UnitDocument())

        self.assertEqual(evidence["method"], "IModelDoc2.GetUnits")
        self.assertEqual(evidence["status"], "returned")
        self.assertEqual(evidence["raw_values"], [0, 3, 2, 3, 1])
        self.assertEqual(evidence["length_unit_code"], 0)
        self.assertEqual(evidence["length_unit_name"], "swMM")
        self.assertEqual(evidence["length_unit_symbol"], "mm")
        self.assertEqual(evidence["fraction_base_code"], 3)
        self.assertEqual(evidence["fraction_value_code"], 2)
        self.assertEqual(evidence["significant_digits"], 3)
        self.assertEqual(evidence["round_to_fraction_code"], 1)
        self.assertTrue(evidence["display_units_only"])

    def test_document_units_evidence_marks_bad_or_unavailable_getunits_results(self) -> None:
        class ShortUnitsDocument:
            def GetUnits(self):
                return (0, 0, 0)

        class InvalidUnitsDocument:
            def GetUnits(self):
                return (0, 0, 0, "unknown", 0)

        self.assertEqual(_document_units_evidence(ShortUnitsDocument())["status"], "invalid_return_count")
        self.assertEqual(_document_units_evidence(InvalidUnitsDocument())["status"], "invalid_return_value")
        self.assertEqual(_document_units_evidence(object())["status"], "method_unavailable")

        class UnknownLengthUnitDocument:
            def GetUnits(self):
                return (99, 0, 0, 2, 0)

        unknown_unit = _document_units_evidence(UnknownLengthUnitDocument())
        self.assertEqual(unknown_unit["status"], "returned")
        self.assertEqual(unknown_unit["length_unit_code"], 99)
        self.assertIsNone(unknown_unit["length_unit_symbol"])

    def _unmapped_silhouette_comparison(self, source_edge: FakeEdge, model_extension: FakeExtension):
        component = FakeComponent("Part-1")
        visible_edge = FakeEdge(b"visible-edge", component=component)
        model = FakeModelDocument()
        model.Extension = model_extension
        model_view = FakeView(
            "ViewHLV",
            model,
            "Default",
            projected_polylines=((source_edge,), (0, 0, -1, 0, -1, 0, 0, 0, 2, 0.01, 0.0, 0.0, 0.02, 0.0, 0.0)),
            display_mode=1,
            visible_components=(component,),
            visible_entities_by_component={"Part-1": (visible_edge,)},
        )
        source_edge.silhouette_view = model_view
        result = extract_probe(
            FakeDrawingDocument([[FakeView("Sheet1"), model_view]]),
            typed=fake_typed,
            view_edge_visibility_only=True,
        )
        return result["view_line_evidence"][0]["edge_visibility_comparison"], model

    def test_view_and_title_block_notes_are_extracted_as_read_only_text(self) -> None:
        sheet_note = FakeNote("sheet-note", "Note générale de feuille")
        model_note = FakeNote("view-note", "M6 x 1")
        title_note = FakeNote("title-note", "ISO 2768-mK")
        model = FakeModelDocument()
        sheet_view = FakeView("Sheet1", notes=(sheet_note,))
        model_view = FakeView("View1", model, "Default", notes=(model_note,))
        drawing = FakeDrawingDocument([[sheet_view, model_view]])
        drawing.GetUnits = lambda: (0, 0, 0, 2, 0)
        title_block = FakeTitleBlock((title_note,))
        drawing.sheets["Sheet1"].TitleBlock = title_block

        result = extract_probe(drawing, typed=fake_typed)

        self.assertEqual(result["document_units_evidence"]["length_unit_symbol"], "mm")
        self.assertTrue(result["read_only"])
        self.assertTrue(result["notes_requested"])
        self.assertEqual(result["note_scan_status"], "returned")
        self.assertEqual(
            [note["text"] for note in result["notes"]],
            ["ISO 2768-mK", "Note générale de feuille", "M6 x 1"],
        )
        self.assertEqual(result["notes"][0]["view_kind"], "title_block")
        self.assertEqual(
            result["notes"][0]["source_method"],
            "ISheet.TitleBlock.GetNotes -> INote.GetText",
        )
        self.assertEqual(len({note["note_id"] for note in result["notes"]}), 3)
        self.assertEqual(drawing.sheet_lookups, ["Sheet1"])
        self.assertEqual(title_block.get_notes_calls, 1)
        self.assertEqual(result["note_view_evidence"][0]["status"], "returned")

    def test_callout_text_sources_and_literal_indicators_are_preserved_without_numeric_limits(self) -> None:
        annotation_note = FakeNote("callout-note", "M5 x 0.8 - 6H <HOLE-DEPTH> 10")
        annotation = FakeAnnotation(
            "D1",
            [0],
            [None],
            specific_annotation=annotation_note,
        )
        tolerance = FakeTolerance(7, 0.0, 0.0, minimum_status=1, maximum_status=1)
        dimension = FakeDimension("D1@Sketch", 0.005, parameter_type=0, tolerance=tolerance)
        display = FakeDisplayDimension(
            annotation,
            dimension,
            display_type=2,
            diametric=False,
            text_values={1: "", 2: "", 3: "2×<MOD-DIAM> 4 H7 FIT", 4: ""},
            hole_callout="M5 x 0.8 - 6H <HOLE-DEPTH> 10",
        )
        view = FakeView("View1", FakeModelDocument(), "Default", display)
        constants = type("FakeSwconst", (), {"swTolFIT": 7, "swTolMETRIC": 7})()

        result = extract_probe(
            FakeDrawingDocument([[FakeView("Sheet1"), view]]),
            typed=fake_typed,
            constants=constants,
        )

        raw = result["dimensions"][0]
        callout = raw["callout_text_evidence"]
        characterization = callout["text_characterization"]
        self.assertEqual(raw["system_value"], 0.005)
        self.assertEqual(raw["display_text_parts"]["callout_above"], "2×<MOD-DIAM> 4 H7 FIT")
        self.assertEqual(callout["api_evidence"]["status"], "text_returned")
        self.assertEqual(
            characterization["thread_designation_matches"][0]["text"],
            "M5",
        )
        self.assertEqual(characterization["h7_designation_matches"][0]["text"], "H7")
        self.assertEqual(characterization["fit_text_matches"][0]["text"], "FIT")
        self.assertTrue(characterization["depth_marker_matches"])
        self.assertEqual(characterization["multiplicity_marker_matches"][0]["text"], "2×")
        self.assertIn("<HOLE-DEPTH>", [item["text"] for item in characterization["hole_markup_matches"]])
        self.assertEqual(characterization["tolerance_type_code"], 7)
        self.assertEqual(characterization["fit_tolerance_type_code"], 7)
        self.assertEqual(characterization["fit_tolerance_type_names"], ["swTolFIT", "swTolMETRIC"])
        self.assertFalse(characterization["numeric_limits_inferred"])
        self.assertFalse(raw["dimension_tolerance_evidence"]["minimum"]["valid"])
        self.assertFalse(raw["dimension_tolerance_evidence"]["maximum"]["valid"])
        self.assertEqual(display.text_calls, [1, 2, 3, 4])
        self.assertEqual(display.hole_callout_reads, 1)

    def test_specific_annotation_text_property_fallback_captures_literal_text(self) -> None:
        class SpecificAnnotation:
            def __init__(self) -> None:
                self._oleobj_ = FakeDispatch()

            @property
            def GetText(self):
                return "Annotation lue via propriété GetText"

        annotation = FakeAnnotation(
            "N1",
            [0],
            [None],
            specific_annotation=SpecificAnnotation(),
        )
        view = FakeView(
            "View1",
            FakeModelDocument(),
            "Default",
            annotations=(annotation,),
        )
        result = extract_probe(
            FakeDrawingDocument([[FakeView("Sheet1"), view]]),
            typed=fake_typed,
        )

        view_evidence = next(
            item for item in result["annotation_view_evidence"] if item["view"] == "View1"
        )
        record = view_evidence["annotations"][0]
        get_text = next(
            read for read in record["text_reads"]
            if read["source"] == "IAnnotation.GetSpecificAnnotation.GetText"
        )
        self.assertEqual(get_text["access_mode"], "property_fallback")
        self.assertEqual(get_text["read_status"], "returned")
        self.assertEqual(get_text["text"], "Annotation lue via propriété GetText")
        self.assertEqual(
            record["specific_annotation_dispatch_type_info"]["status"],
            "read",
        )
        self.assertEqual(
            record["specific_annotation_dispatch_type_info"]["name"],
            "FakeIEdge",
        )
        self.assertEqual(record["status"], "returned_text")
        self.assertEqual(view_evidence["status"], "returned")
        self.assertEqual(view_evidence["model_file_name"], "part.sldprt")
        self.assertEqual(view_evidence["configuration"], "Default")
        self.assertIsInstance(view_evidence["model_scope"], str)
        self.assertEqual(result["annotation_scan_status"], "returned")

    def test_specific_annotation_text_getter_requiring_arguments_is_explicit(self) -> None:
        class SpecificAnnotation:
            def GetText(self, _text_part: int):
                return "fragment"

        annotation = FakeAnnotation(
            "D1",
            [0],
            [None],
            specific_annotation=SpecificAnnotation(),
        )
        dimension = FakeDimension("D1@Sketch", 0.005, parameter_type=0)
        display = FakeDisplayDimension(
            annotation,
            dimension,
            display_type=2,
            diametric=False,
        )
        view = FakeView(
            "View1",
            FakeModelDocument(),
            "Default",
            display,
            annotations=(annotation,),
        )
        result = extract_probe(
            FakeDrawingDocument([[FakeView("Sheet1"), view]]),
            typed=fake_typed,
        )

        dimension_callout = result["dimensions"][0]["callout_text_evidence"]
        self.assertEqual(dimension_callout["api_evidence"]["status"], "partial")
        self.assertEqual(dimension_callout["text_characterization"]["status"], "partial")
        specific_source = dimension_callout["api_evidence"]["sources"][1]
        get_text = next(
            read for read in specific_source["text_reads"]
            if read["source"].endswith(".GetText")
        )
        self.assertEqual(get_text["read_status"], "requires_arguments")
        self.assertIn("required positional argument", get_text["error"])

        view_evidence = next(
            item for item in result["annotation_view_evidence"] if item["view"] == "View1"
        )
        self.assertEqual(view_evidence["status"], "partial")
        self.assertEqual(view_evidence["annotations"][0]["status"], "partial")
        self.assertEqual(result["annotation_scan_status"], "partial")

    def test_display_dimension_specific_annotation_reads_enum_parts_and_definitions(self) -> None:
        class SpecificDisplayDimension:
            def __init__(self) -> None:
                self.text_calls: list[int] = []

            def GetText(self, which_text: int):
                self.text_calls.append(which_text)
                return {
                    1: "PREFIX",
                    2: "SUFFIX",
                    3: "ABOVE",
                    4: "BELOW",
                    5: "PREFIX_DEFINITION",
                    6: "SUFFIX_DEFINITION",
                    7: "ABOVE_DEFINITION",
                    8: "BELOW_DEFINITION",
                }[which_text]

        specific = SpecificDisplayDimension()
        annotation = FakeAnnotation(
            "D1",
            [0],
            [None],
            specific_annotation=specific,
            annotation_type_code=4,
        )
        display = FakeDisplayDimension(
            annotation,
            FakeDimension("D1@Sketch", 0.012),
            text_values={1: "PREFIX", 2: "SUFFIX", 3: "ABOVE", 4: "BELOW"},
        )
        view = FakeView(
            "View1",
            FakeModelDocument(),
            "Default",
            display,
            annotations=(annotation,),
        )
        typed_interfaces: list[str] = []

        def typed(obj, interface: str):
            typed_interfaces.append(interface)
            return obj

        result = extract_probe(
            FakeDrawingDocument([[FakeView("Sheet1"), view]]),
            typed=typed,
        )

        annotation_view = next(
            item for item in result["annotation_view_evidence"] if item["view"] == "View1"
        )
        record = annotation_view["annotations"][0]
        evidence = record["specific_annotation_text_evidence"]
        self.assertEqual(evidence["interface"], "IDisplayDimension")
        self.assertEqual(evidence["status"], "returned")
        parts = evidence["get_text_parts"]
        self.assertEqual([part["enum_value"] for part in parts], list(range(1, 9)))
        self.assertEqual(parts[0]["enum_name"], "swDimensionTextParts_e.swDimensionTextPrefix")
        self.assertEqual(parts[3]["text"], "BELOW")
        self.assertEqual(
            parts[4]["enum_name"],
            "swDimensionTextParts_e.swDimensionTextPrefixDefinition",
        )
        self.assertEqual(specific.text_calls, list(range(1, 9)) * 2)
        self.assertIn("IDisplayDimension", typed_interfaces)
        self.assertEqual(record["status"], "returned_text")
        self.assertEqual(annotation_view["status"], "returned")
        self.assertEqual(result["annotation_scan_status"], "returned")

        dimension_api = result["dimensions"][0]["callout_text_evidence"]["api_evidence"]
        self.assertEqual(dimension_api["status"], "text_returned")
        dimension_specific = dimension_api["sources"][1]["specific_annotation_text_evidence"]
        self.assertEqual(dimension_specific["get_text_parts"][0]["text"], "PREFIX")
        text_sources = result["dimensions"][0]["callout_text_evidence"]["text_characterization"][
            "text_sources"
        ]
        self.assertTrue(any(source.get("text") == "BELOW_DEFINITION" for source in text_sources))
        self.assertEqual(result["dimensions"][0]["display_text_parts"]["callout_below"], "BELOW")

    def test_gtol_specific_annotation_reads_text_lines_and_format_appropriate_frames(self) -> None:
        class FakeGtolFrame:
            def __init__(self, index: int) -> None:
                self.index = index

            def GetSymbolXml(self):
                return f"<GtolFrame><PrimaryToleranceValue>{self.index}.1</PrimaryToleranceValue></GtolFrame>"

        class SpecificGtol:
            def __init__(self) -> None:
                self.get_text_calls: list[int] = []
                self.indexed_text_calls: list[int] = []
                self.below_text_calls: list[int] = []
                self.frame_calls: list[int] = []

            def GetText(self, which_text: int):
                self.get_text_calls.append(which_text)
                return {1: "PFX", 3: "ABOVE", 4: "BELOW"}.get(which_text, "")

            def GetTextCount(self):
                return 2

            def GetTextAtIndex(self, index: int):
                self.indexed_text_calls.append(index)
                return ("Datum note", "Second item")[index]

            def GetBelowFrameTextLineCount(self):
                return 2

            def GetBelowFrameTextAt(self, index: int):
                self.below_text_calls.append(index)
                return {1: "FROM A", 2: "TO B"}[index]

            def GetFormat(self):
                return 2

            def GetFrameCount(self):
                return 2

            def GetFrame(self, index: int):
                self.frame_calls.append(index)
                return FakeGtolFrame(index)

            def GetFrameSymbols3(self, _index: int):
                raise AssertionError("Legacy-only GetFrameSymbols3 must not read 2022 frames")

            def GetFrameValues(self, _index: int):
                raise AssertionError("Legacy-only GetFrameValues must not read 2022 frames")

        specific = SpecificGtol()
        annotation = FakeAnnotation(
            "GTol1",
            [0],
            [None],
            specific_annotation=specific,
            annotation_type_code=5,
        )
        view = FakeView(
            "View1",
            FakeModelDocument(),
            "Default",
            annotations=(annotation,),
        )
        typed_interfaces: list[str] = []

        def typed(obj, interface: str):
            typed_interfaces.append(interface)
            return obj

        result = extract_probe(
            FakeDrawingDocument([[FakeView("Sheet1"), view]]),
            typed=typed,
        )
        annotation_view = next(
            item for item in result["annotation_view_evidence"] if item["view"] == "View1"
        )
        record = annotation_view["annotations"][0]
        evidence = record["specific_annotation_text_evidence"]
        self.assertEqual(evidence["interface"], "IGtol")
        self.assertEqual(evidence["status"], "returned")
        self.assertEqual(specific.get_text_calls, [1, 2, 3, 4])
        self.assertEqual(evidence["text_items"]["reported_count"], 2)
        self.assertEqual(evidence["text_items"]["index_base"], 0)
        self.assertEqual(
            [item["text"] for item in evidence["text_items"]["items"]],
            ["Datum note", "Second item"],
        )
        self.assertEqual(specific.indexed_text_calls, [0, 1])
        self.assertEqual(evidence["below_frame_text_lines"]["reported_count"], 2)
        self.assertEqual(evidence["below_frame_text_lines"]["index_base"], 1)
        self.assertEqual(
            [line["text"] for line in evidence["below_frame_text_lines"]["items"]],
            ["FROM A", "TO B"],
        )
        self.assertEqual(specific.below_text_calls, [1, 2])
        frame_evidence = evidence["frame_evidence"]
        self.assertEqual(frame_evidence["format_code"], 2)
        self.assertEqual(frame_evidence["format_name"], "GTOL_SW2022")
        self.assertEqual(frame_evidence["reported_frame_count"], 2)
        self.assertEqual(frame_evidence["index_base"], 1)
        self.assertEqual(specific.frame_calls, [1, 2])
        self.assertIn(
            "<PrimaryToleranceValue>1.1</PrimaryToleranceValue>",
            frame_evidence["frames"][0]["symbol_xml"],
        )
        self.assertIn("IGtolFrame", typed_interfaces)
        self.assertEqual(record["status"], "returned_text")
        self.assertEqual(annotation_view["status"], "returned")
        self.assertEqual(result["annotation_scan_status"], "returned")

        class LegacyGtol(SpecificGtol):
            def __init__(self) -> None:
                super().__init__()
                self.legacy_symbol_calls: list[int] = []
                self.legacy_value_calls: list[int] = []

            def GetFormat(self):
                return 1

            def GetFrameCount(self):
                return 1

            def GetFrame(self, _index: int):
                raise AssertionError("Legacy frames must not use IGtolFrame.GetSymbolXml")

            def GetFrameSymbols3(self, index: int):
                self.legacy_symbol_calls.append(index)
                return ("<GTOL-ANGULAR>", "MMC", "", "A", "", "")

            def GetFrameValues(self, index: int):
                self.legacy_value_calls.append(index)
                return ("0.1", "A", "", "")

        legacy = LegacyGtol()
        legacy_annotation = FakeAnnotation(
            "GTolLegacy",
            [0],
            [None],
            specific_annotation=legacy,
            annotation_type_code=5,
        )
        legacy_view = FakeView(
            "LegacyView",
            FakeModelDocument(),
            "Default",
            annotations=(legacy_annotation,),
        )
        legacy_result = extract_probe(
            FakeDrawingDocument([[FakeView("Sheet1"), legacy_view]]),
            typed=typed,
        )
        legacy_evidence = next(
            item for item in legacy_result["annotation_view_evidence"] if item["view"] == "LegacyView"
        )["annotations"][0]["specific_annotation_text_evidence"]["frame_evidence"]
        self.assertEqual(legacy_evidence["format_name"], "GTOL_SW2021")
        self.assertEqual(legacy_evidence["status"], "returned")
        self.assertEqual(legacy_evidence["frames"][0]["symbols"][0], "<GTOL-ANGULAR>")
        self.assertEqual(legacy.legacy_symbol_calls, [1])
        self.assertEqual(legacy.legacy_value_calls, [1])
        self.assertEqual(legacy.frame_calls, [])

    def test_surface_finish_symbol_reads_all_enum_parts_and_zero_based_text_items(self) -> None:
        class SpecificSurfaceFinishSymbol:
            def __init__(self) -> None:
                self.calls: list[tuple[str, int | None]] = []

            def GetTextCount(self):
                self.calls.append(("GetTextCount", None))
                return 2

            def GetText(self, which_one: int):
                self.calls.append(("GetText", which_one))
                return {5: "Rz 6.3", 8: "Ra 3.2"}.get(which_one, "")

            def GetTextAtIndex(self, index: int):
                self.calls.append(("GetTextAtIndex", index))
                return ("Rz 6.3", "Ra 3.2")[index]

        specific = SpecificSurfaceFinishSymbol()
        annotation = FakeAnnotation(
            "SF1",
            [0],
            [None],
            specific_annotation=specific,
            annotation_type_code=7,
        )
        view = FakeView(
            "View1",
            FakeModelDocument(),
            "Default",
            annotations=(annotation,),
        )
        result = extract_probe(
            FakeDrawingDocument([[FakeView("Sheet1"), view]]),
            typed=fake_typed,
        )

        annotation_view = next(
            item for item in result["annotation_view_evidence"] if item["view"] == "View1"
        )
        record = annotation_view["annotations"][0]
        evidence = record["specific_annotation_text_evidence"]
        self.assertEqual(evidence["interface"], "ISFSymbol")
        self.assertEqual(evidence["status"], "returned")
        self.assertEqual([part["enum_value"] for part in evidence["get_text_parts"]], list(range(1, 11)))
        enum_parts = {part["enum_value"]: part["enum_name"] for part in evidence["get_text_parts"]}
        self.assertEqual(
            enum_parts[1],
            "swSurfaceFinishSymbolText_e.swSFSymbolMaterialRemovalAllowance",
        )
        self.assertEqual(enum_parts[5], "swSurfaceFinishSymbolText_e.swSFSymbolMaximumRoughness")
        self.assertEqual(enum_parts[8], "swSurfaceFinishSymbolText_e.swSFSymbolRoughnessValue1")
        self.assertEqual(enum_parts[10], "swSurfaceFinishSymbolText_e.swSFSymbolRoughnessValue3")
        self.assertEqual(evidence["get_text_parts"][4]["text"], "Rz 6.3")
        self.assertEqual(evidence["get_text_parts"][7]["text"], "Ra 3.2")
        self.assertEqual(evidence["text_items"]["reported_count"], 2)
        self.assertEqual(evidence["text_items"]["index_base"], 0)
        self.assertEqual(
            [item["text"] for item in evidence["text_items"]["items"]],
            ["Rz 6.3", "Ra 3.2"],
        )
        self.assertEqual(specific.calls[0], ("GetTextCount", None))
        self.assertLess(specific.calls.index(("GetTextCount", None)), specific.calls.index(("GetTextAtIndex", 0)))
        self.assertLess(specific.calls.index(("GetTextCount", None)), specific.calls.index(("GetText", 1)))
        self.assertEqual(record["status"], "returned_text")
        self.assertEqual(annotation_view["status"], "returned")
        self.assertEqual(result["annotation_scan_status"], "returned")

    def test_specific_annotation_text_read_errors_are_explicit_and_mark_scan_partial(self) -> None:
        class SpecificSurfaceFinishSymbol:
            def GetTextCount(self):
                return 0

            def GetText(self, which_one: int):
                if which_one == 4:
                    raise RuntimeError("roughness field unavailable")
                return ""

            def GetTextAtIndex(self, _index: int):
                raise AssertionError("An empty text collection has no indexed items")

        annotation = FakeAnnotation(
            "SFPartial",
            [0],
            [None],
            specific_annotation=SpecificSurfaceFinishSymbol(),
            annotation_type_code=7,
        )
        view = FakeView(
            "View1",
            FakeModelDocument(),
            "Default",
            annotations=(annotation,),
        )
        result = extract_probe(
            FakeDrawingDocument([[FakeView("Sheet1"), view]]),
            typed=fake_typed,
        )

        annotation_view = next(
            item for item in result["annotation_view_evidence"] if item["view"] == "View1"
        )
        record = annotation_view["annotations"][0]
        evidence = record["specific_annotation_text_evidence"]
        self.assertEqual(evidence["status"], "partial")
        self.assertEqual(evidence["get_text_parts"][3]["read_status"], "error")
        self.assertIn("roughness field unavailable", evidence["get_text_parts"][3]["error"])
        self.assertEqual(record["status"], "partial")
        self.assertEqual(annotation_view["status"], "partial")
        self.assertEqual(result["annotation_scan_status"], "partial")

    def test_non_fit_tolerance_type_code_is_not_labeled_as_fit(self) -> None:
        annotation = FakeAnnotation("D1", [0], [None])
        tolerance = FakeTolerance(1, 0.0, 0.0, minimum_status=1, maximum_status=1)
        dimension = FakeDimension("D1@Sketch", 0.005, parameter_type=0, tolerance=tolerance)
        display = FakeDisplayDimension(annotation, dimension, display_type=2, diametric=False)
        result = extract_probe(
            FakeDrawingDocument(
                [[FakeView("Sheet1"), FakeView("View1", FakeModelDocument(), "Default", display)]]
            ),
            typed=fake_typed,
        )

        characterization = result["dimensions"][0]["callout_text_evidence"]["text_characterization"]
        self.assertEqual(characterization["tolerance_type_code"], 1)
        self.assertIsNone(characterization["fit_tolerance_type_code"])
        self.assertEqual(characterization["fit_tolerance_type_names"], [])
        self.assertFalse(characterization["numeric_limits_inferred"])

    def test_multiplicity_at_end_of_gettext_fragment_is_preserved(self) -> None:
        annotation = FakeAnnotation("D1", [0], [None])
        dimension = FakeDimension("D1@Sketch", 0.003, parameter_type=0)
        display = FakeDisplayDimension(
            annotation,
            dimension,
            display_type=2,
            diametric=False,
            text_values={1: "3×", 2: "", 3: "", 4: ""},
        )
        result = extract_probe(
            FakeDrawingDocument(
                [[FakeView("Sheet1"), FakeView("View1", FakeModelDocument(), "Default", display)]]
            ),
            typed=fake_typed,
        )

        matches = result["dimensions"][0]["callout_text_evidence"]["text_characterization"][
            "multiplicity_marker_matches"
        ]
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0]["text"], "3×")
        self.assertEqual(matches[0]["fragment"], "prefix")
        self.assertFalse(
            result["dimensions"][0]["callout_text_evidence"]["text_characterization"][
                "numeric_limits_inferred"
            ]
        )

    def test_multiplicity_marker_before_quantity_is_preserved(self) -> None:
        annotation = FakeAnnotation("D1", [0], [None])
        dimension = FakeDimension("D1@Sketch", 0.003, parameter_type=0)
        display = FakeDisplayDimension(
            annotation,
            dimension,
            display_type=2,
            diametric=False,
            text_values={1: "", 2: "", 3: "", 4: "(×3 à 120°) (×4)"},
        )
        result = extract_probe(
            FakeDrawingDocument(
                [[FakeView("Sheet1"), FakeView("View1", FakeModelDocument(), "Default", display)]]
            ),
            typed=fake_typed,
        )

        characterization = result["dimensions"][0]["callout_text_evidence"]["text_characterization"]
        matches = characterization["multiplicity_marker_matches"]
        self.assertEqual([match["text"] for match in matches], ["×3", "×4"])
        self.assertTrue(all(match["fragment"] == "callout_below" for match in matches))
        self.assertFalse(characterization["numeric_limits_inferred"])

    def test_optional_callout_api_errors_and_absent_values_are_explicit(self) -> None:
        annotation = FakeAnnotation(
            "D1",
            [0],
            [None],
            specific_annotation_error=RuntimeError("specific annotation unavailable"),
        )
        dimension = FakeDimension("D1@Sketch", 0.005, parameter_type=0)
        display = FakeDisplayDimension(
            annotation,
            dimension,
            display_type=2,
            diametric=False,
            hole_callout_error=RuntimeError("hole callout failed"),
        )
        result = extract_probe(
            FakeDrawingDocument(
                [[FakeView("Sheet1"), FakeView("View1", FakeModelDocument(), "Default", display)]]
            ),
            typed=fake_typed,
        )

        callout = result["dimensions"][0]["callout_text_evidence"]
        self.assertEqual(callout["api_evidence"]["status"], "partial")
        self.assertEqual(
            [source["read_status"] for source in callout["api_evidence"]["sources"]],
            ["error", "error"],
        )
        self.assertTrue(all("error" in source for source in callout["api_evidence"]["sources"]))
        self.assertEqual(callout["text_characterization"]["status"], "partial")
        self.assertEqual(callout["text_characterization"]["text_sources"], [])
        self.assertFalse(callout["text_characterization"]["numeric_limits_inferred"])
        self.assertEqual(result["dimensions"][0]["dimension_tolerance_evidence"]["status"], "null_return")
        self.assertIsNone(result["dimensions"][0]["dimension_tolerance_evidence"]["minimum"])

        absent = FakeDisplayDimension(
            FakeAnnotation("D2", [0], [None]),
            FakeDimension("D2@Sketch", 0.005, parameter_type=0),
            display_type=2,
            diametric=False,
        )
        absent_result = extract_probe(
            FakeDrawingDocument(
                [[FakeView("Sheet1"), FakeView("View2", FakeModelDocument(), "Default", absent)]]
            ),
            typed=fake_typed,
        )
        absent_callout = absent_result["dimensions"][0]["callout_text_evidence"]
        self.assertEqual(absent_callout["api_evidence"]["status"], "no_callout_returned")
        self.assertEqual(absent_callout["text_characterization"]["status"], "no_text_returned")

    def test_title_block_linked_fallback_and_view_annotation_text_keep_execution_note(self) -> None:
        execution_note = FakeNote("execution-note", "Non-valable pour exécution")
        extra_note = FakeNote("cartouche-note", "Repère de cartouche", next_note=execution_note)
        title_block = FakeTitleBlock(
            (extra_note, execution_note),
            notes_error=RuntimeError("GetNotes unavailable"),
        )
        model = FakeModelDocument()
        dimension_annotation = FakeAnnotation("D1", [0], [None])
        sheet_view = FakeView("Sheet1", notes=(execution_note,), annotations=(execution_note,))
        model_view = FakeView(
            "View1",
            model,
            "Default",
            annotations=(extra_note, dimension_annotation),
        )
        drawing = FakeDrawingDocument([[sheet_view, model_view]])
        drawing.sheets["Sheet1"].TitleBlock = title_block

        result = extract_probe(drawing, typed=fake_typed)

        self.assertIn("Non-valable pour exécution", [note["text"] for note in result["notes"]])
        title_record = result["note_view_evidence"][0]
        self.assertEqual(title_record["status"], "fallback_returned")
        self.assertEqual(title_record["extracted_note_count"], 2)
        self.assertEqual(result["note_scan_status"], "partial")
        self.assertEqual(result["annotation_scan_status"], "returned")
        sheet_annotations = result["annotation_view_evidence"][0]["annotations"]
        self.assertEqual(sheet_annotations[0]["specific_annotation_read_status"], "method_unavailable")
        self.assertEqual(sheet_annotations[0]["text_reads"][0]["text"], "Non-valable pour exécution")
        view_annotations = next(
            item["annotations"] for item in result["annotation_view_evidence"] if item["view"] == "View1"
        )
        self.assertEqual(len(view_annotations), 2)
        self.assertEqual(dimension_annotation.visibility_reads, 0)
        self.assertNotIn("visibility", view_annotations[1])

    def test_title_block_method_fallback_reads_notes_when_title_block_property_is_empty(self) -> None:
        title_note = FakeNote("title-fallback", "Note de cartouche via getter alternatif")
        title_block = FakeTitleBlock((title_note,))
        drawing = FakeDrawingDocument([[FakeView("Sheet1")]])
        sheet = drawing.sheets["Sheet1"]
        sheet.TitleBlock = None
        sheet.GetTitleBlock = lambda: title_block

        result = extract_probe(drawing, typed=fake_typed)

        self.assertIn("Note de cartouche via getter alternatif", [note["text"] for note in result["notes"]])
        self.assertEqual(result["note_view_evidence"][0]["title_block_accessor"], "ISheet.GetTitleBlock")
        self.assertEqual(result["note_view_evidence"][0]["status"], "returned")

    def test_view_annotation_linked_list_fallback_reads_all_notes_without_positions(self) -> None:
        second = FakeNote("second-annotation", "Deuxième note")
        first = FakeNote("first-annotation", "Première note", next_note=second)
        model_view = FakeView(
            "View1",
            FakeModelDocument(),
            "Default",
            notes=(first, second),
            annotations=None,
            first_annotation=first,
        )
        result = extract_probe(
            FakeDrawingDocument([[FakeView("Sheet1"), model_view]]),
            typed=fake_typed,
        )

        evidence = next(
            item for item in result["annotation_view_evidence"] if item["view"] == "View1"
        )
        self.assertEqual(evidence["method"], "IView.GetFirstAnnotation3 -> IAnnotation.GetNext3")
        self.assertEqual(evidence["extracted_annotation_count"], 2)
        self.assertEqual(
            [item["text_reads"][0]["text"] for item in evidence["annotations"]],
            ["Première note", "Deuxième note"],
        )
        self.assertFalse(any("position" in item for item in evidence["annotations"]))

    def test_view_annotation_collection_errors_are_localized_as_partial(self) -> None:
        model_view = FakeView(
            "View1",
            FakeModelDocument(),
            "Default",
            annotations_error=RuntimeError("GetAnnotations failed"),
            first_annotation_error=RuntimeError("GetFirstAnnotation3 failed"),
        )
        result = extract_probe(
            FakeDrawingDocument([[FakeView("Sheet1"), model_view]]),
            typed=fake_typed,
        )

        evidence = next(
            item for item in result["annotation_view_evidence"] if item["view"] == "View1"
        )
        self.assertEqual(evidence["status"], "partial")
        self.assertEqual(result["annotation_scan_status"], "partial")
        self.assertTrue(any("GetAnnotations failed" in warning for warning in evidence["warnings"]))
        self.assertTrue(any("GetFirstAnnotation3 failed" in warning for warning in evidence["warnings"]))

    def test_dimension_position_provenance_and_view_context_do_not_assume_pdf_coordinates(self) -> None:
        annotation = FakeAnnotation("D1", [0], [None])
        dimension = FakeDimension("D1@Sketch", 0.015, parameter_type=0)
        display = FakeDisplayDimension(annotation, dimension, display_type=2, diametric=False)
        view = FakeView(
            "Detail B",
            FakeModelDocument(),
            "Default",
            display,
            xform=(0.15, 0.25, 2.5),
            view_xform=(1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0, 0.01, 0.02, 0.03, 2.5),
        )

        result = extract_probe(
            FakeDrawingDocument([[FakeView("Sheet1"), view]]),
            typed=fake_typed,
        )

        context = next(item for item in result["view_context_evidence"] if item["view"] == "Detail B")
        transform = context["view_to_sheet_transform_evidence"]
        self.assertEqual(transform["method"], "IView.GetXform")
        self.assertEqual(transform["read_status"], "returned")
        self.assertEqual(transform["data"]["origin_sheet_mm"], [150.0, 250.0])
        self.assertEqual(transform["data"]["scale"], 2.5)
        self.assertEqual(context["model_to_view_transform_evidence"]["read_status"], "returned")

        extracted = result["dimensions"][0]
        self.assertEqual(extracted["view_context_id"], context["view_context_id"])
        self.assertEqual(extracted["position_mm"], [100.0, 200.0, 0.0])
        self.assertEqual(extracted["position_evidence"]["method"], "IAnnotation.GetPosition")
        self.assertEqual(extracted["position_evidence"]["read_status"], "returned")
        self.assertEqual(extracted["position_evidence"]["raw_system_values_m"], [0.1, 0.2, 0.0])
        self.assertFalse(extracted["position_evidence"]["transformation_applied"])
        self.assertEqual(extracted["position_evidence"]["coordinate_frame_status"], "not_determined_by_probe")

    def test_note_linked_list_fallback_preserves_partial_read_warning(self) -> None:
        second = FakeNote("second", "deuxième")
        first = FakeNote("first", "première", next_note=second)
        model = FakeModelDocument()
        model_view = FakeView(
            "View1",
            model,
            "Default",
            notes=(first, second),
            notes_error=RuntimeError("GetNotes unavailable"),
        )
        result = extract_probe(
            FakeDrawingDocument([[FakeView("Sheet1"), model_view]]),
            typed=fake_typed,
        )

        fallback = next(item for item in result["note_view_evidence"] if item.get("view") == "View1")
        self.assertEqual(fallback["status"], "fallback_returned")
        self.assertEqual(fallback["extracted_note_count"], 2)
        self.assertEqual(result["note_scan_status"], "partial")
        self.assertEqual([note["text"] for note in result["notes"]], ["première", "deuxième"])
        self.assertTrue(any("GetNotes unavailable" in warning for warning in result["warnings"]))

    def test_individual_dimension_tolerance_is_read_with_bound_status_and_enum_names(self) -> None:
        annotation = FakeAnnotation("D1", [0], [None])
        tolerance = FakeTolerance(2, -0.0002, 0.0002)
        dimension = FakeDimension("D1@Sketch", 0.01, parameter_type=0, tolerance=tolerance)
        display = FakeDisplayDimension(annotation, dimension, display_type=2, diametric=False)
        drawing = FakeDrawingDocument(
            [[FakeView("Sheet1"), FakeView("View1", FakeModelDocument(), "Default", display)]]
        )
        constants = type("FakeSwconst", (), {"swTolBILAT": 2})()

        result = extract_probe(drawing, typed=fake_typed, constants=constants)

        evidence = result["dimensions"][0]["dimension_tolerance_evidence"]
        self.assertEqual(evidence["status"], "returned")
        self.assertEqual(evidence["type_code"], 2)
        self.assertEqual(evidence["type_names"], ["swTolBILAT"])
        self.assertEqual(evidence["type_name_mapping_status"], "matched")
        self.assertEqual(evidence["minimum"]["validity_status"], "valid")
        self.assertEqual(evidence["bounds_value_semantics"], "signed_deviation_from_nominal")
        self.assertEqual(evidence["minimum"]["system_value"], -0.0002)
        self.assertEqual(evidence["maximum"]["system_value"], 0.0002)
        self.assertEqual(display.text_calls, [1, 2, 3, 4])

    def test_fit_designation_getters_preserve_text_without_inventing_numeric_limits(self) -> None:
        annotation = FakeAnnotation("D-FIT", [], [])
        tolerance = FakeTolerance(
            7,
            0.0,
            0.0,
            minimum_status=1,
            maximum_status=1,
            hole_fit_value="FIT-HOLE-EXAMPLE",
            shaft_fit_value="FIT-SHAFT-EXAMPLE",
        )
        dimension = FakeDimension("D-FIT@Sketch", 0.012, parameter_type=0, tolerance=tolerance)
        display = FakeDisplayDimension(annotation, dimension, display_type=2, diametric=False)
        drawing = FakeDrawingDocument(
            [[FakeView("Sheet1"), FakeView("View1", FakeModelDocument(), "Default", display)]]
        )
        constants = type("FakeSwconst", (), {"swTolFIT": 7, "swTolMETRIC": 7})()

        result = extract_probe(drawing, typed=fake_typed, constants=constants)

        evidence = result["dimensions"][0]["dimension_tolerance_evidence"]
        fit = evidence["fit_designation_evidence"]
        self.assertEqual(evidence["type_names"], ["swTolFIT", "swTolMETRIC"])
        self.assertEqual(fit["status"], "returned")
        self.assertEqual(fit["hole_fit"]["method"], "IDimensionTolerance.GetHoleFitValue")
        self.assertEqual(fit["hole_fit"]["designation"], "FIT-HOLE-EXAMPLE")
        self.assertEqual(fit["shaft_fit"]["method"], "IDimensionTolerance.GetShaftFitValue")
        self.assertEqual(fit["shaft_fit"]["designation"], "FIT-SHAFT-EXAMPLE")
        self.assertFalse(fit["numeric_limits_inferred"])
        self.assertEqual(tolerance.fit_reads, ["hole", "shaft"])
        self.assertFalse(evidence["minimum"]["valid"])
        self.assertFalse(evidence["maximum"]["valid"])
        self.assertEqual(evidence["minimum"]["system_value"], 0.0)
        self.assertEqual(evidence["maximum"]["system_value"], 0.0)

    def test_fit_designation_read_errors_are_preserved_as_partial_evidence(self) -> None:
        annotation = FakeAnnotation("D-FIT", [], [])
        tolerance = FakeTolerance(
            7,
            0.0,
            0.0,
            minimum_status=1,
            maximum_status=1,
            hole_fit_error=RuntimeError("hole fit unavailable"),
            shaft_fit_value="FIT-SHAFT-EXAMPLE",
        )
        dimension = FakeDimension("D-FIT@Sketch", 0.012, parameter_type=0, tolerance=tolerance)
        display = FakeDisplayDimension(annotation, dimension, display_type=2, diametric=False)
        drawing = FakeDrawingDocument(
            [[FakeView("Sheet1"), FakeView("View1", FakeModelDocument(), "Default", display)]]
        )

        result = extract_probe(drawing, typed=fake_typed)

        evidence = result["dimensions"][0]["dimension_tolerance_evidence"]
        self.assertEqual(evidence["status"], "partial")
        self.assertEqual(evidence["fit_designation_evidence"]["status"], "partial")
        self.assertEqual(evidence["fit_designation_evidence"]["hole_fit"]["read_status"], "error")
        self.assertEqual(
            evidence["fit_designation_evidence"]["shaft_fit"]["designation"],
            "FIT-SHAFT-EXAMPLE",
        )
        self.assertTrue(any("hole fit unavailable" in item for item in result["dimensions"][0]["warnings"]))

    def test_reference_dimension_flags_are_read_with_getters_only(self) -> None:
        annotation = FakeAnnotation("REF1", [0], [None])
        dimension = FakeDimension(
            "REF1@Sketch",
            0.015,
            parameter_type=0,
            is_reference=True,
        )
        display = FakeDisplayDimension(
            annotation,
            dimension,
            display_type=2,
            diametric=False,
            is_reference_dim=True,
            show_parenthesis=True,
        )
        drawing = FakeDrawingDocument(
            [[FakeView("Sheet1"), FakeView("View1", FakeModelDocument(), "Default", display)]]
        )

        result = extract_probe(drawing, typed=fake_typed)
        evidence = result["dimensions"][0]["reference_dimension_evidence"]

        self.assertEqual(result["extractor_version"], PROBE_VERSION)
        self.assertEqual(evidence["status"], "returned")
        self.assertEqual(evidence["display_dimension_is_reference"]["value"], True)
        self.assertEqual(evidence["dimension_is_reference"]["value"], True)
        self.assertEqual(evidence["show_parenthesis"]["value"], True)
        self.assertEqual(display.show_parenthesis_reads, 1)

    def test_symmetric_tolerance_keeps_valid_maximum_without_false_partial_warning(self) -> None:
        annotation = FakeAnnotation("D1", [0], [None])
        tolerance = FakeTolerance(4, 0.0, 0.00004, minimum_status=1, maximum_status=0)
        dimension = FakeDimension("D1@Sketch", 0.01, parameter_type=0, tolerance=tolerance)
        display = FakeDisplayDimension(annotation, dimension, display_type=2, diametric=False)
        drawing = FakeDrawingDocument(
            [[FakeView("Sheet1"), FakeView("View1", FakeModelDocument(), "Default", display)]]
        )
        constants = type("FakeSwconst", (), {"swTolSYMMETRIC": 4})()

        result = extract_probe(drawing, typed=fake_typed, constants=constants)

        evidence = result["dimensions"][0]["dimension_tolerance_evidence"]
        self.assertEqual(evidence["type_names"], ["swTolSYMMETRIC"])
        self.assertFalse(evidence["minimum"]["valid"])
        self.assertTrue(evidence["maximum"]["valid"])
        self.assertEqual(evidence["maximum"]["system_value"], 0.00004)
        self.assertFalse(
            any("les deux bornes numériques" in warning for warning in result["dimensions"][0]["warnings"])
        )

    def test_hidden_line_style_preferences_are_read_only_and_report_their_scopes(self) -> None:
        constants = type(
            "FakeSwconst",
            (),
            {
                "swEdgesHiddenEdgeDisplay": 10,
                "swEdgesHiddenEdgeDisplaySolid": 20,
                "swEdgesHiddenEdgeDisplayDashed": 21,
                "swLineFontHiddenEdgesStyle": 11,
                "swLineFontVisibleEdgesStyle": 12,
                "swDetailingNoOptionSpecified": 0,
                "swLineCONTINUOUS": 0,
                "swLineHIDDEN": 1,
                "swLinePHANTOM": 2,
                "swLineCHAIN": 3,
                "swLineCENTER": 4,
                "swLineSTITCH": 5,
                "swLineCHAINTHICK": 6,
                "swLineDEFAULT": 7,
            },
        )()

        class Application:
            def __init__(self) -> None:
                self.preference_reads = []

            def GetUserPreferenceIntegerValue(self, preference: int):
                self.preference_reads.append(preference)
                return 21

            def SetUserPreferenceIntegerValue(self, *_args):
                raise AssertionError("System preferences must only be read")

        class DocumentExtension:
            def __init__(self) -> None:
                self.preference_reads = []

            def GetUserPreferenceInteger(self, preference: int, option: int):
                self.preference_reads.append((preference, option))
                return {11: 1, 12: 0}[preference]

            def SetUserPreferenceInteger(self, *_args):
                raise AssertionError("Document preferences must only be read")

        app = Application()
        extension = DocumentExtension()
        drawing = type("Drawing", (), {"Extension": extension})()

        evidence = _hidden_line_style_preferences(
            app,
            drawing,
            constants=constants,
            typed=lambda obj, _interface: obj,
        )

        self.assertEqual(evidence["status"], "returned")
        self.assertTrue(evidence["read_only"])
        self.assertEqual(app.preference_reads, [10])
        self.assertEqual(extension.preference_reads, [(11, 0), (12, 0)])
        self.assertEqual(
            evidence["application_system_option"]["value_name"],
            "swEdgesHiddenEdgeDisplayDashed",
        )
        self.assertIn(
            "not asserted to control drawing-view HLV rendering",
            evidence["application_system_option"]["scope"],
        )
        document_defaults = evidence["drawing_document_defaults"]
        self.assertEqual(document_defaults["hidden_edges_style"]["value_name"], "swLineHIDDEN")
        self.assertEqual(document_defaults["visible_edges_style"]["value_name"], "swLineCONTINUOUS")
        self.assertIn("overrides", document_defaults["scope"])

    def test_math_transform_array_data_is_applied_directly_with_scale(self) -> None:
        class Transform:
            ArrayData = (
                0.0, -1.0, 0.0,
                1.0, 0.0, 0.0,
                0.0, 0.0, 1.0,
                10.0, 20.0, 30.0,
                2.0, 0.0, 0.0, 0.0,
            )

        class UnusedMathUtility:
            def CreatePoint(self, _coordinates):
                raise AssertionError("ArrayData path should not create an IMathPoint")

        transformed, error = _transform_point_coordinates(
            (2.0, 3.0, 4.0),
            Transform(),
            UnusedMathUtility(),
            fake_typed,
        )

        self.assertIsNone(error)
        self.assertEqual(transformed, (4.0, 24.0, 38.0))

        class ComOnlyTransform:
            def apply(self, coordinates):
                return FakeMathPoint(tuple(value + 1.0 for value in coordinates))

        fallback, fallback_error = _transform_point_coordinates(
            (1.0, 2.0, 3.0),
            ComOnlyTransform(),
            FakeMathUtility(),
            fake_typed,
        )

        self.assertIsNone(fallback_error)
        self.assertEqual(fallback, (2.0, 3.0, 4.0))

        class FailedMathUtility:
            def CreatePoint(self, _coordinates):
                raise RuntimeError("point creation failed")

        failed_point, point_error = _transform_point_coordinates(
            (1.0, 2.0, 3.0),
            ComOnlyTransform(),
            FailedMathUtility(),
            fake_typed,
        )

        self.assertIsNone(failed_point)
        self.assertEqual(point_error, "RuntimeError: point creation failed")

    def test_generated_wrapper_queries_idispatch_from_pyiunknown(self) -> None:
        dispatch_pointer = FakeDispatchPointer()
        unknown_pointer = FakeUnknownPointer(dispatch_pointer)
        typed = _typed_factory(FakeTypeLibrary(), FakePythonCom)

        model = typed(unknown_pointer, "IModelDoc2")

        self.assertEqual(unknown_pointer.requested_iid, FakePythonCom.IID_IDispatch)
        self.assertIs(model._oleobj_, dispatch_pointer)

    def test_documented_attached_entity_types_include_sketches_threads_and_centerlines(self) -> None:
        cases = {
            0: ("nothing", "swSelNOTHING", []),
            1: ("edge", "swSelEDGES", ["IEdge"]),
            2: ("face", "swSelFACES", ["IFace2"]),
            3: ("vertex", "swSelVERTICES", ["IVertex"]),
            10: ("sketch_segment", "swSelSKETCHSEGS", ["ISketchSegment"]),
            24: ("external_sketch_segment", "swSelEXTSKETCHSEGS", ["ISketchSegment"]),
            39: ("cosmetic_thread", "swSelCTHREADS", ["ICThread", "IFeature"]),
            46: ("silhouette_edge", "swSelSILHOUETTES", ["ISilhouetteEdge"]),
            103: ("centerline", "swSelCENTERLINES", ["ICenterLine"]),
        }
        for code, (name, enum_name, interfaces) in cases.items():
            with self.subTest(code=code):
                self.assertEqual(_entity_type_name(code), name)
                self.assertEqual(_entity_selection_enum_name(code), enum_name)
                self.assertEqual(_entity_documented_interfaces(code), interfaces)

        self.assertEqual(_entity_type_name(987), "other_or_unknown")
        self.assertIsNone(_entity_selection_enum_name(987))
        self.assertEqual(_entity_documented_interfaces(987), [])

    def test_attached_entity_records_preserve_type_and_keep_null_nothing_ambiguous(self) -> None:
        entities = [
            type("AnonymousEntity", (), {"reference": f"entity-{index}".encode()})()
            for index in range(4)
        ] + [None]
        annotation = FakeAnnotation("D1", [10, 24, 39, 103, 0], entities)
        display = FakeDisplayDimension(annotation, FakeDimension("D1@Sketch", 0.01))
        drawing = FakeDrawingDocument(
            [[FakeView("Sheet1"), FakeView("View1", FakeModelDocument(), "Default", display)]]
        )

        result = extract_probe(drawing, typed=fake_typed)

        records = result["dimensions"][0]["attached_entities"]
        self.assertEqual(
            [item["type_name"] for item in records],
            [
                "sketch_segment",
                "external_sketch_segment",
                "cosmetic_thread",
                "centerline",
                "nothing",
            ],
        )
        self.assertEqual(
            [item["selection_enum_name"] for item in records],
            [
                "swSelSKETCHSEGS",
                "swSelEXTSKETCHSEGS",
                "swSelCTHREADS",
                "swSelCENTERLINES",
                "swSelNOTHING",
            ],
        )
        self.assertEqual(
            [item["documented_interfaces"] for item in records],
            [
                ["ISketchSegment"],
                ["ISketchSegment"],
                ["ICThread", "IFeature"],
                ["ICenterLine"],
                [],
            ],
        )
        self.assertEqual(records[-1]["type_code"], 0)
        self.assertTrue(records[-1]["is_null"])
        self.assertEqual(records[-1]["resolution_status"], "ambiguous_null_entity")
        self.assertFalse(records[-1]["persistent_reference_available"])
        self.assertIn("détachée ou non prise en charge", " ".join(result["dimensions"][0]["warnings"]))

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
        association = evidence["source_entity_association"]
        self.assertEqual(association["status"], "documented_positional_alignment")
        self.assertEqual(association["null_source_entity_entry_count"], 1)
        self.assertEqual(evidence["polylines"][0]["source_entity_index"], 0)
        self.assertEqual(evidence["polylines"][0]["source_entity_entry_status"], "entity_returned_at_index")
        self.assertEqual(evidence["polylines"][1]["source_entity_index"], 1)
        self.assertEqual(evidence["polylines"][1]["source_entity_entry_status"], "null_source_array_entry")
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

    def test_hlv_comparison_uses_persistent_id_api_even_when_reference_bytes_differ(self) -> None:
        component = FakeComponent("Part-1")
        source_edge = FakeEdge(b"same-entity:source", component=component)
        visible_edge = FakeEdge(b"same-entity:visible", component=component)
        model = FakeModelDocument()
        model.Extension = LogicalIdentityFakeExtension()
        model_view = FakeView(
            "ViewHLV",
            model,
            "Default",
            projected_polylines=((source_edge,), (0, 0, -1, 0, -1, 0, 0, 0, 2, 0.01, 0.0, 0.0, 0.02, 0.0, 0.0)),
            display_mode=1,
            visible_components=(component,),
            visible_entities_by_component={"Part-1": (visible_edge,)},
        )

        result = extract_probe(
            FakeDrawingDocument([[FakeView("Sheet1"), model_view]]),
            typed=fake_typed,
            view_edge_visibility_only=True,
        )

        comparison = result["view_line_evidence"][0]["edge_visibility_comparison"]
        self.assertEqual(comparison["records"][0]["classification"], "matched_visible_entity")
        self.assertEqual(comparison["candidate_not_returned_by_GetVisibleEntities2_count"], 0)
        self.assertEqual(comparison["persistent_identity_comparison_count"], 2)
        self.assertEqual(comparison["positive_control"]["status"], "passed")

    def test_hlv_part_view_maps_both_edges_into_one_model_context_and_runs_positive_control(self) -> None:
        component = FakeComponent("Part-1")
        model_edge = FakeEdge(b"same-model-edge")
        source_edge = FakeEdge(b"source-view-proxy", corresponding_entity=model_edge)
        visible_edge = FakeEdge(b"visible-view-proxy", component=component, corresponding_entity=model_edge)
        model = FakeModelDocument(path=r"C:\models\part.sldprt")
        model_view = FakeView(
            "ViewHLV",
            model,
            "Default",
            projected_polylines=((source_edge,), (0, 0, -1, 0, -1, 0, 0, 0, 2, 0.01, 0.0, 0.0, 0.02, 0.0, 0.0)),
            display_mode=1,
            visible_components=(component,),
            visible_entities_by_component={"Part-1": (visible_edge,)},
        )
        typed_interfaces = []

        def typed(obj, interface: str):
            typed_interfaces.append(interface)
            return FakeEntity(obj) if interface == "IEntity" else obj

        result = extract_probe(
            FakeDrawingDocument([[FakeView("Sheet1"), model_view]]),
            typed=typed,
            view_edge_visibility_only=True,
        )

        comparison = result["view_line_evidence"][0]["edge_visibility_comparison"]
        record = comparison["records"][0]
        self.assertIn("IEntity", typed_interfaces)  # Needed for IEntity.GetType.
        self.assertNotIn("ISilhouetteEdge", typed_interfaces)  # Only unmapped sources get this extra probe.
        self.assertEqual(source_edge.component_get_calls, 0)  # No GetComponent fallback for part views.
        self.assertEqual(comparison["referenced_model_kind"], "part")
        self.assertEqual(comparison["identity_reference_context"], "referenced_part_model_extension")
        self.assertEqual(comparison["entity_mapping_method"], "IModelDocExtension.GetCorrespondingEntity2")
        self.assertEqual(comparison["source_model_entity_count"], 1)
        self.assertEqual(comparison["visible_model_entity_count"], 1)
        self.assertEqual(comparison["positive_control"]["status"], "passed")
        self.assertEqual(comparison["persistent_identity_comparison_count"], 2)
        self.assertEqual(record["source_component_name"], None)
        self.assertEqual(record["component_mapping"], "single_referenced_part_fallback")
        self.assertEqual(record["model_entity_mapping_status"], "mapped")
        self.assertEqual(record["classification"], "matched_visible_entity")
        self.assertEqual(model_view.visible_entity_calls, [(component, 1)])
        self.assertEqual(model.Extension.corresponding_entity_calls, [visible_edge, source_edge])
        self.assertEqual(model.Extension.persist_reference_calls, [model_edge, model_edge, model_edge])

    def test_hlv_identity_control_failure_prevents_negative_candidates(self) -> None:
        component = FakeComponent("Part-1")
        source_edge = FakeEdge(b"source-edge")
        visible_edge = FakeEdge(b"visible-edge", component=component)
        model = FakeModelDocument()
        model.Extension = UnsupportedFakeExtension()
        model_view = FakeView(
            "ViewHLV",
            model,
            "Default",
            projected_polylines=((source_edge,), (0, 0, -1, 0, -1, 0, 0, 0, 2, 0.01, 0.0, 0.0, 0.02, 0.0, 0.0)),
            display_mode=1,
            visible_components=(component,),
            visible_entities_by_component={"Part-1": (visible_edge,)},
        )

        result = extract_probe(
            FakeDrawingDocument([[FakeView("Sheet1"), model_view]]),
            typed=fake_typed,
            view_edge_visibility_only=True,
        )

        comparison = result["view_line_evidence"][0]["edge_visibility_comparison"]
        self.assertEqual(comparison["positive_control"]["status"], "unsupported")
        self.assertEqual(comparison["candidate_not_returned_as_visible_count"], 0)
        self.assertEqual(comparison["records"][0]["classification"], "persistent_identity_control_unverified")

    def test_hlv_all_negative_pairs_remain_unresolved_without_cross_list_positive(self) -> None:
        component = FakeComponent("Part-1")
        source_edge = FakeEdge(b"source-edge")
        visible_edge = FakeEdge(b"visible-edge", component=component)
        model_view = FakeView(
            "ViewHLV",
            FakeModelDocument(path=r"C:\models\part.sldprt"),
            "Default",
            projected_polylines=((source_edge,), (0, 0, -1, 0, -1, 0, 0, 0, 2, 0.01, 0.0, 0.0, 0.02, 0.0, 0.0)),
            display_mode=1,
            visible_components=(component,),
            visible_entities_by_component={"Part-1": (visible_edge,)},
        )

        result = extract_probe(
            FakeDrawingDocument([[FakeView("Sheet1"), model_view]]),
            typed=fake_typed,
            view_edge_visibility_only=True,
        )

        comparison = result["view_line_evidence"][0]["edge_visibility_comparison"]
        record = comparison["records"][0]
        self.assertEqual(comparison["positive_control"]["reference_api_check"]["status"], "passed")
        self.assertEqual(comparison["positive_control"]["known_visible_edge_match"]["status"], "not_found")
        self.assertEqual(comparison["positive_control"]["status"], "cross_list_match_not_found")
        self.assertEqual(record["classification"], "persistent_identity_control_unverified")
        self.assertFalse(record.get("candidate_not_returned_as_visible", False))
        self.assertEqual(comparison["candidate_not_returned_as_visible_count"], 0)

    def test_hlv_failed_model_mapping_stays_unresolved(self) -> None:
        component = FakeComponent("Part-1")
        source_edge = FakeEdge(b"source-view-proxy", entity_type_code=46)
        visible_edge = FakeEdge(b"visible-edge", component=component)

        class MissingSourceMappingExtension(FakeExtension):
            def GetCorrespondingEntity2(self, entity):
                if entity is source_edge:
                    self.corresponding_entity_calls.append(entity)
                    return None
                return super().GetCorrespondingEntity2(entity)

        model = FakeModelDocument(path=r"C:\models\part.sldprt")
        model.Extension = MissingSourceMappingExtension()
        model_view = FakeView(
            "ViewHLV",
            model,
            "Default",
            projected_polylines=((source_edge,), (0, 0, -1, 0, -1, 0, 0, 0, 2, 0.01, 0.0, 0.0, 0.02, 0.0, 0.0)),
            display_mode=1,
            visible_components=(component,),
            visible_entities_by_component={"Part-1": (visible_edge,)},
        )

        result = extract_probe(
            FakeDrawingDocument([[FakeView("Sheet1"), model_view]]),
            typed=fake_typed,
            view_edge_visibility_only=True,
        )

        comparison = result["view_line_evidence"][0]["edge_visibility_comparison"]
        self.assertEqual(comparison["positive_control"]["reference_api_check"]["status"], "passed")
        self.assertEqual(comparison["positive_control"]["known_visible_edge_match"]["status"], "not_found")
        self.assertEqual(comparison["records"][0]["source_entity_index"], 0)
        self.assertEqual(comparison["records"][0]["source_entity_association_status"], "documented_positional_alignment")
        self.assertEqual(comparison["records"][0]["source_entity_entry_status"], "entity_returned_at_index")
        self.assertEqual(comparison["records"][0]["source_entity_type_code"], 46)
        self.assertEqual(comparison["records"][0]["source_entity_type_name"], "silhouette_edge")
        self.assertEqual(
            result["view_line_evidence"][0]["source_entity_association"]["silhouette_edge_entity_count_for_decoded_polylines"],
            1,
        )
        self.assertNotIn("source_entity_type_read_error", comparison["records"][0])
        self.assertEqual(comparison["records"][0]["source_dispatch_typeinfo_status"], "read")
        self.assertEqual(comparison["records"][0]["source_dispatch_typeinfo_count"], 1)
        self.assertEqual(comparison["records"][0]["source_dispatch_typeinfo_name"], "FakeIEdge")
        self.assertEqual(comparison["records"][0]["model_entity_mapping_status"], "not_found")
        self.assertEqual(comparison["records"][0]["model_entity_mapping_error"], "GetCorrespondingEntity2 a retourné None")
        self.assertEqual(comparison["records"][0]["source_adjacent_face_query_status"], "empty")
        self.assertEqual(comparison["records"][0]["source_adjacent_face_count"], 0)
        self.assertEqual(comparison["records"][0]["classification"], "source_model_entity_unavailable")
        self.assertEqual(comparison["candidate_not_returned_as_visible_count"], 0)
        self.assertEqual(comparison["records"][0]["source_silhouette_view_probe_status"], "get_view_none")
        self.assertEqual(comparison["records"][0]["source_silhouette_face_probe_status"], "not_attempted_view_unverified")
        self.assertEqual(comparison["records"][0]["source_silhouette_face_model_mapping_status"], "not_attempted_view_unverified")
        self.assertEqual(comparison["records"][0]["source_silhouette_curve_probe_status"], "not_attempted_view_unverified")
        self.assertEqual(source_edge.silhouette_face_reads, 0)
        self.assertEqual(source_edge.silhouette_curve_reads, 0)

    def test_hlv_unmapped_source_probes_silhouette_face_and_curve_without_reclassification(self) -> None:
        component = FakeComponent("Part-1")
        model_face_edge = FakeEdge(b"model-face-edge", edge_curve=FakeCurve(identity_code=7))
        body_only_edge = FakeEdge(b"body-only-edge", edge_curve=FakeCurve(identity_code=8))
        model_body = FakeBody((model_face_edge, body_only_edge))
        model_face = FakeFace(
            b"model-face",
            FakeSurface(cylindrical=True),
            edges=(model_face_edge,),
            body=model_body,
        )
        source_face = FakeFace(b"view-face", FakeSurface(cylindrical=True), corresponding_entity=model_face)
        source_curve = FakeCurve(identity_code=5)
        source_edge = FakeEdge(
            b"source-view-proxy",
            entity_type_code=46,
            silhouette_face=source_face,
            silhouette_curve=source_curve,
        )
        visible_edge = FakeEdge(b"visible-edge", component=component)

        class MissingSourceMappingExtension(FakeExtension):
            def GetCorrespondingEntity2(self, entity):
                if entity is source_edge:
                    self.corresponding_entity_calls.append(entity)
                    return None
                return super().GetCorrespondingEntity2(entity)

        model = FakeModelDocument()
        model.Extension = MissingSourceMappingExtension()
        model_view = FakeView(
            "ViewHLV",
            model,
            "Default",
            projected_polylines=((source_edge,), (0, 0, -1, 0, -1, 0, 0, 0, 2, 0.01, 0.0, 0.0, 0.02, 0.0, 0.0)),
            display_mode=1,
            visible_components=(component,),
            visible_entities_by_component={"Part-1": (visible_edge,)},
        )
        source_edge.silhouette_view = model_view
        typed_interfaces = []

        def typed(obj, interface: str):
            typed_interfaces.append(interface)
            return FakeEntity(obj, type_info_count=0) if interface == "IEntity" else obj

        result = extract_probe(
            FakeDrawingDocument([[FakeView("Sheet1"), model_view]]),
            typed=typed,
            view_edge_visibility_only=True,
        )

        comparison = result["view_line_evidence"][0]["edge_visibility_comparison"]
        record = comparison["records"][0]
        self.assertTrue(record["source_entity_available"])
        self.assertEqual(record["source_dispatch_typeinfo_status"], "no_type_info")
        self.assertEqual(record["source_dispatch_typeinfo_count"], 0)
        self.assertIn("ISilhouetteEdge", typed_interfaces)
        self.assertEqual(source_edge.silhouette_view_reads, 1)
        self.assertEqual(record["source_silhouette_view_probe_status"], "view_name_matches_source")
        self.assertEqual(record["source_silhouette_view_name"], "ViewHLV")
        self.assertTrue(record["source_silhouette_view_name_matches_source"])
        self.assertEqual(record["source_silhouette_face_probe_status"], "returned")
        self.assertEqual(record["source_silhouette_face_model_mapping_status"], "mapped")
        self.assertEqual(record["source_silhouette_curve_probe_status"], "returned")
        self.assertEqual(record["source_silhouette_curve_identity_status"], "returned")
        self.assertEqual(record["source_silhouette_curve_identity_code"], 5)
        self.assertEqual(record["source_silhouette_model_face_edge_probe_status"], "returned")
        self.assertEqual(record["source_silhouette_model_face_edge_count"], 1)
        self.assertEqual(record["source_silhouette_curve_face_edge_match_count"], 1)
        self.assertEqual(
            record["source_silhouette_curve_face_edge_match_status"],
            "unique_raw_sample_candidate_unverified_frame_tolerance",
        )
        self.assertEqual(record["source_silhouette_curve_face_edge_match_indices"], [0])
        self.assertEqual(record["source_silhouette_curve_face_edge_match_details"][0]["curve_identity_code"], 7)
        self.assertEqual(record["source_silhouette_curve_face_edge_match_details"][0]["status"], "raw_sample_candidate")
        self.assertEqual(record["source_silhouette_curve_face_edge_match_sample_count"], 9)
        self.assertEqual(record["source_silhouette_curve_face_edge_match_method"], "bidirectional_uniform_parameter_sampling")
        self.assertEqual(record["source_silhouette_curve_coordinate_frame_status"], "unverified_raw_coordinates")
        self.assertEqual(record["source_silhouette_curve_face_edge_match_tolerance_status"], "provisional_not_validated_by_native_probe")
        self.assertFalse(record["source_silhouette_curve_face_edge_match_accepted"])
        self.assertEqual(record["source_silhouette_curve_face_edge_view_transform_probe_status"], "math_utility_unavailable")
        self.assertEqual(record["source_silhouette_curve_face_edge_view_transform_match_count"], 0)
        self.assertFalse(record["source_silhouette_curve_face_edge_view_transform_match_accepted"])
        self.assertTrue(comparison["silhouette_body_edge_candidate_scan_requested"])
        body_scan = record["source_silhouette_body_edge_candidate_scan"]
        self.assertEqual(body_scan["status"], "sampled_geometric_candidates_found")
        self.assertEqual(body_scan["scope"], "all edges in the body owning the mapped model face")
        self.assertEqual(body_scan["body_edge_count"], 2)
        self.assertEqual(body_scan["processed_body_edge_count"], 2)
        self.assertEqual(body_scan["geometric_candidate_count"], 2)
        self.assertEqual([item["body_edge_index"] for item in body_scan["candidate_details"]], [0, 1])
        self.assertEqual(len(body_scan["candidate_details"][1]["candidate_sample_points_m"]), 9)
        self.assertEqual(body_scan["candidate_details"][1]["candidate_sample_points_m"][0], [0.0, 0.0, 0.0])
        self.assertEqual(body_scan["candidate_details"][1]["candidate_sample_points_m"][-1], [1.0, 0.0, 0.0])
        self.assertTrue(all(item["model_edge_persistent_reference_status"] == "returned" for item in body_scan["candidate_details"]))
        self.assertEqual(
            body_scan["candidate_details"][0]["supporting_face_boundary_identity_status"],
            "same_as_supporting_face_boundary_edge",
        )
        self.assertEqual(
            body_scan["candidate_details"][1]["supporting_face_boundary_identity_status"],
            "different_from_all_supporting_face_boundary_edges",
        )
        self.assertEqual(body_scan["supporting_face_boundary_identity_comparison_count"], 2)
        self.assertEqual(body_scan["supporting_face_boundary_edge_identity_match_count"], 1)
        self.assertEqual(body_scan["supporting_face_boundary_edge_identity_different_count"], 1)
        self.assertFalse(body_scan["source_to_candidate_topological_identity_established"])
        self.assertEqual(body_scan["classification_effect"], "none")
        self.assertEqual(source_edge.silhouette_face_reads, 1)
        self.assertEqual(source_edge.silhouette_curve_reads, 2)
        self.assertEqual(source_curve.identity_reads, 2)
        proximity = record["source_silhouette_curve_model_face_proximity"]
        self.assertEqual(proximity["classification_effect"], "none")
        self.assertFalse(proximity["topological_identity_established"])
        self.assertEqual(
            proximity["variants"]["raw_GetCurve_as_model_space"]["status"],
            "returned",
        )
        repeatability = record["source_silhouette_curve_sampling_repeatability"]
        self.assertEqual(repeatability["status"], "compared")
        self.assertEqual(repeatability["same_order_max_sample_delta_m"], 0.0)
        self.assertIn(source_face, model.Extension.corresponding_entity_calls)
        self.assertEqual(record["classification"], "source_model_entity_unavailable")
        self.assertEqual(comparison["candidate_not_returned_as_visible_count"], 0)

    def test_sampled_directional_deviations_identify_partial_polyline_coverage(self) -> None:
        curve_samples = [(0.0, 0.0, 0.0), (0.5, 0.0, 0.0), (1.0, 0.0, 0.0)]
        polyline_segment = [(0.25, 0.0, 0.0), (0.75, 0.0, 0.0)]

        curve_to_polyline, polyline_to_curve, symmetric = _sampled_geometry_pair_deviation_components(
            curve_samples,
            polyline_segment,
        )

        self.assertAlmostEqual(curve_to_polyline, 0.25)
        self.assertAlmostEqual(polyline_to_curve, 0.0)
        self.assertAlmostEqual(symmetric, 0.25)

    def test_face_point_proximity_reports_xyzuv_distances_without_acceptance(self) -> None:
        face = FakeFace(
            b"face",
            FakeSurface(cylindrical=False),
            closest_point_fn=lambda x, y, z: (0.0, y, z, x, 0.0),
        )
        samples = [(0.001, 0.0, 0.0), (0.003, 0.0, 0.0), (0.005, 0.0, 0.0)]

        evidence = _face_point_proximity_evidence(face, samples)

        self.assertEqual(evidence["status"], "returned")
        self.assertEqual(evidence["sample_count"], 3)
        self.assertEqual(evidence["compared_sample_count"], 3)
        self.assertEqual(evidence["distance_summary_m"]["minimum"], 0.001)
        self.assertEqual(evidence["distance_summary_m"]["median"], 0.003)
        self.assertEqual(evidence["distance_summary_m"]["maximum"], 0.005)
        self.assertEqual(evidence["distance_summary_mm"]["maximum"], 5.0)
        self.assertEqual(evidence["details"][0]["face_uv"], [0.001, 0.0])
        self.assertFalse(evidence["accepted"])
        self.assertEqual(evidence["classification_effect"], "none")
        self.assertEqual(len(face.closest_point_calls), 3)

    def test_face_proximity_keeps_coordinate_frames_as_unaccepted_hypotheses(self) -> None:
        face = FakeFace(
            b"face",
            FakeSurface(cylindrical=False),
            closest_point_fn=lambda x, y, z: (0.0, y, z, 0.0, 0.0),
        )
        evidence = _silhouette_curve_model_face_proximity_evidence(
            face,
            [(1.0, 0.0, 0.0), (1.0, 1.0, 0.0)],
            view_to_model=FakeMathTransform(),
            math_utility=FakeMathUtility(),
            typed=fake_typed,
            view_to_sheet_transform={"origin_sheet_mm": [1000.0, 0.0], "scale": 1.0},
        )

        variants = evidence["variants"]
        self.assertEqual(
            variants["raw_GetCurve_as_model_space"]["distance_summary_m"]["maximum"],
            1.0,
        )
        self.assertEqual(
            variants["inverse_ModelToViewTransform"]["distance_summary_m"]["maximum"],
            1.0,
        )
        self.assertEqual(
            variants["inverse_GetXform_then_inverse_ModelToViewTransform"]["distance_summary_m"]["maximum"],
            0.0,
        )
        self.assertFalse(evidence["accepted"])
        self.assertFalse(evidence["topological_identity_established"])
        self.assertEqual(evidence["classification_effect"], "none")

    def test_hlv_known_visible_model_edge_calibrates_transform_against_its_polyline(self) -> None:
        component = FakeComponent("Part-1")
        model_edge = FakeEdge(
            b"known-visible-edge",
            component=component,
            edge_curve=FakeCurve(start=(0.0, 0.0, 0.0), end=(1.0, 0.0, 0.0)),
        )
        rotation = ((0.0, -1.0, 0.0), (1.0, 0.0, 0.0), (0.0, 0.0, 1.0))
        model_to_view = FakeMathTransform(rotation, (2.0, 3.0, 0.0))
        model_view = FakeView(
            "ViewHLV",
            FakeModelDocument(),
            "Default",
            projected_polylines=(
                (model_edge,),
                (0, 0, -1, 0, -1, 0, 0, 0, 2, 2.0, 3.0, 0.0, 2.0, 4.0, 0.0),
            ),
            display_mode=1,
            visible_components=(component,),
            visible_entities_by_component={"Part-1": (model_edge,)},
            model_to_view_transform=model_to_view,
        )

        result = extract_probe(
            FakeDrawingDocument([[FakeView("Sheet1"), model_view]]),
            typed=fake_typed,
            view_edge_visibility_only=True,
            math_utility=FakeMathUtility(),
        )

        comparison = result["view_line_evidence"][0]["edge_visibility_comparison"]
        self.assertEqual(comparison["positive_control"]["status"], "passed")
        calibration = comparison["model_to_view_polyline_calibration"]
        self.assertEqual(calibration["status"], "returned")
        self.assertEqual(calibration["control_edge_count"], 1)
        self.assertEqual(calibration["model_to_view_transform_array_data_status"], "returned")
        self.assertTrue(
            calibration["coordinate_transform_application_method"].startswith("IMathTransform.ArrayData")
        )
        detail = calibration["details"][0]
        self.assertEqual(detail["curve_sample_count"], 9)
        self.assertEqual(detail["polyline_point_count"], 2)
        coordinate_samples = detail["curve_sample_points_by_frame_m"]
        self.assertEqual(len(coordinate_samples["raw_GetCurve"]), 9)
        self.assertEqual(coordinate_samples["raw_GetCurve"][0], [0.0, 0.0, 0.0])
        self.assertEqual(coordinate_samples["ModelToViewTransform"][0], [2.0, 3.0, 0.0])
        self.assertEqual(
            coordinate_samples["ModelToViewTransform_then_inverse_GetXform"][0],
            [0.95, 1.4, 0.0],
        )
        self.assertGreater(detail["raw_model_curve_vs_getpolylines7_max_deviation_m"], 1.0)
        self.assertAlmostEqual(detail["model_to_view_vs_getpolylines7_max_deviation_m"], 0.0)
        model_to_view_directions = detail["directional_max_deviations_m"]["model_to_view_vs_getpolylines7"]
        self.assertAlmostEqual(model_to_view_directions["curve_samples_to_polyline_max_deviation_m"], 0.0)
        self.assertAlmostEqual(model_to_view_directions["polyline_points_to_curve_samples_max_deviation_m"], 0.0)
        self.assertGreater(
            detail["model_to_view_then_inverse_getxform_vs_getpolylines7_max_deviation_m"],
            0.1,
        )

    def test_hlv_silhouette_curve_frame_diagnostics_compare_own_source_polyline(self) -> None:
        model_to_view = FakeMathTransform(translation=(0.12, 0.24, 0.0))
        silhouette_curve = FakeCurve(start=(0.0, 0.0, 0.0), end=(0.02, 0.0, 0.0))
        source_edge = FakeEdge(
            b"source-view-proxy",
            entity_type_code=46,
            silhouette_curve=silhouette_curve,
        )
        component = FakeComponent("Part-1")
        model_face_edge = FakeEdge(
            b"model-face-edge",
            component=component,
            edge_curve=FakeCurve(start=(0.0, 0.0, 0.0), end=(0.02, 0.0, 0.0)),
        )
        model_face = FakeFace(
            b"model-face",
            FakeSurface(cylindrical=True),
            edges=(model_face_edge,),
        )
        source_face = FakeFace(
            b"view-face",
            FakeSurface(cylindrical=True),
            corresponding_entity=model_face,
        )
        source_edge.silhouette_face = source_face

        class MissingSourceMappingExtension(FakeExtension):
            def GetCorrespondingEntity2(self, entity):
                if entity is source_edge:
                    self.corresponding_entity_calls.append(entity)
                    return None
                return super().GetCorrespondingEntity2(entity)

        model = FakeModelDocument()
        model.Extension = MissingSourceMappingExtension()
        model_view = FakeView(
            "ViewHLV",
            model,
            "Default",
            projected_polylines=(
                (source_edge,),
                (0, 0, -1, 0, -1, 0, 0, 0, 2, 0.01, 0.02, 0.0, 0.02, 0.02, 0.0),
            ),
            display_mode=1,
            xform=(0.1, 0.2, 2.0),
            visible_components=(component,),
            visible_entities_by_component={"Part-1": (model_face_edge,)},
            model_to_view_transform=model_to_view,
        )
        source_edge.silhouette_view = model_view

        result = extract_probe(
            FakeDrawingDocument([[FakeView("Sheet1"), model_view]]),
            typed=fake_typed,
            view_edge_visibility_only=True,
            math_utility=FakeMathUtility(),
        )

        record = result["view_line_evidence"][0]["edge_visibility_comparison"]["records"][0]
        frame_details = record["source_silhouette_curve_polyline_frame_details"]
        self.assertEqual(record["source_silhouette_curve_polyline_frame_status"], "reported_frame_hypotheses")
        self.assertTrue(
            frame_details["coordinate_transform_application_method"].startswith("IMathTransform.ArrayData")
        )
        self.assertGreater(frame_details["raw_GetCurve_vs_GetPolylines7_max_deviation_m"], 0.01)
        self.assertEqual(frame_details["curve_sample_count"], 9)
        self.assertEqual(frame_details["polyline_point_count"], 2)
        coordinate_samples = frame_details["curve_sample_points_by_frame_m"]
        self.assertEqual(len(coordinate_samples["raw_GetCurve"]), 9)
        self.assertEqual(coordinate_samples["raw_GetCurve"][0], [0.0, 0.0, 0.0])
        self.assertEqual(coordinate_samples["ModelToViewTransform"][0], [0.12, 0.24, 0.0])
        self.assertEqual(
            coordinate_samples["ModelToViewTransform_then_inverse_GetXform"][0],
            [0.01, 0.02, 0.0],
        )
        self.assertGreater(frame_details["ModelToViewTransform_vs_GetPolylines7_max_deviation_m"], 0.1)
        self.assertAlmostEqual(
            frame_details[
                "ModelToViewTransform_then_inverse_GetXform_vs_GetPolylines7_max_deviation_m"
            ],
            0.0,
        )
        combined_directions = frame_details["directional_max_deviations_m"][
            "ModelToViewTransform_then_inverse_GetXform_vs_GetPolylines7"
        ]
        self.assertAlmostEqual(combined_directions["curve_samples_to_polyline_max_deviation_m"], 0.0)
        self.assertAlmostEqual(combined_directions["polyline_points_to_curve_samples_max_deviation_m"], 0.0)
        self.assertEqual(record["classification"], "source_model_entity_unavailable")
        self.assertFalse(record["source_silhouette_curve_face_edge_polyline_match_accepted"])

    def test_hlv_silhouette_face_edge_transform_hypothesis_finds_only_a_diagnostic_candidate(self) -> None:
        rotation = ((0.0, -1.0, 0.0), (1.0, 0.0, 0.0), (0.0, 0.0, 1.0))
        model_to_view = FakeMathTransform(rotation, (2.0, 3.0, 0.0))
        model_face_edge = FakeEdge(b"model-face-edge", edge_curve=FakeCurve(identity_code=7))
        model_face = FakeFace(b"model-face", FakeSurface(cylindrical=True), edges=(model_face_edge,))
        source_face = FakeFace(b"view-face", FakeSurface(cylindrical=True), corresponding_entity=model_face)
        source_curve = FakeCurve(identity_code=5, start=(2.0, 3.0, 0.0), end=(2.0, 4.0, 0.0))
        source_edge = FakeEdge(
            b"source-view-proxy",
            entity_type_code=46,
            silhouette_face=source_face,
            silhouette_curve=source_curve,
        )
        component = FakeComponent("Part-1")
        visible_edge = FakeEdge(b"visible-edge", component=component)

        class MissingSourceMappingExtension(FakeExtension):
            def GetCorrespondingEntity2(self, entity):
                if entity is source_edge:
                    self.corresponding_entity_calls.append(entity)
                    return None
                return super().GetCorrespondingEntity2(entity)

        model = FakeModelDocument()
        model.Extension = MissingSourceMappingExtension()
        model_view = FakeView(
            "ViewHLV",
            model,
            "Default",
            projected_polylines=((source_edge,), (0, 0, -1, 0, -1, 0, 0, 0, 2, 0.01, 0.0, 0.0, 0.02, 0.0, 0.0)),
            display_mode=1,
            visible_components=(component,),
            visible_entities_by_component={"Part-1": (visible_edge,)},
            model_to_view_transform=model_to_view,
        )
        source_edge.silhouette_view = model_view

        result = extract_probe(
            FakeDrawingDocument([[FakeView("Sheet1"), model_view]]),
            typed=fake_typed,
            view_edge_visibility_only=True,
            math_utility=FakeMathUtility(),
        )

        record = result["view_line_evidence"][0]["edge_visibility_comparison"]["records"][0]
        self.assertEqual(record["source_silhouette_curve_face_edge_match_count"], 0)
        self.assertEqual(record["source_silhouette_curve_face_edge_view_transform_probe_status"], "available")
        self.assertEqual(
            record["source_silhouette_curve_face_edge_view_transform_match_status"],
            "unique_model_to_view_sample_candidate_unverified_frame_tolerance",
        )
        self.assertEqual(record["source_silhouette_curve_face_edge_view_transform_match_indices"], [0])
        self.assertAlmostEqual(
            record["source_silhouette_curve_face_edge_view_transform_match_details"][0]["max_sample_deviation_m"],
            0.0,
        )
        self.assertEqual(
            record["source_silhouette_curve_face_edge_view_transform_frame_status"],
            "unverified_view_space_hypothesis",
        )
        self.assertFalse(record["source_silhouette_curve_face_edge_view_transform_match_accepted"])
        self.assertEqual(record["source_silhouette_curve_polyline_frame_status"], "reported_frame_hypotheses")
        self.assertEqual(
            record["source_silhouette_curve_face_edge_polyline_match_status"],
            "diagnostic_variants_reported",
        )
        self.assertEqual(
            set(record["source_silhouette_curve_face_edge_polyline_match_variants"]),
            {"raw_model_curve", "model_to_view_transform", "model_to_view_then_inverse_getxform"},
        )
        self.assertFalse(record["source_silhouette_curve_face_edge_polyline_match_accepted"])
        self.assertEqual(record["classification"], "source_model_entity_unavailable")

    def test_hlv_silhouette_face_edge_match_remains_ambiguous_for_duplicate_curves(self) -> None:
        model_face_edges = (
            FakeEdge(b"model-face-edge-1", edge_curve=FakeCurve(identity_code=5)),
            FakeEdge(b"model-face-edge-2", edge_curve=FakeCurve(identity_code=5)),
        )
        model_face = FakeFace(b"model-face", FakeSurface(cylindrical=True), edges=model_face_edges)
        source_face = FakeFace(b"view-face", FakeSurface(cylindrical=True), corresponding_entity=model_face)
        source_edge = FakeEdge(
            b"source-view-proxy",
            entity_type_code=46,
            silhouette_face=source_face,
            silhouette_curve=FakeCurve(identity_code=5),
        )

        class MissingSourceMappingExtension(FakeExtension):
            def GetCorrespondingEntity2(self, entity):
                if entity is source_edge:
                    self.corresponding_entity_calls.append(entity)
                    return None
                return super().GetCorrespondingEntity2(entity)

        comparison, _model = self._unmapped_silhouette_comparison(
            source_edge,
            MissingSourceMappingExtension(),
        )
        record = comparison["records"][0]

        self.assertEqual(record["source_silhouette_curve_face_edge_match_count"], 2)
        self.assertEqual(
            record["source_silhouette_curve_face_edge_match_status"],
            "ambiguous_multiple_raw_sample_candidates_unverified_frame_tolerance",
        )
        self.assertEqual(record["source_silhouette_curve_face_edge_match_indices"], [0, 1])
        self.assertFalse(record["source_silhouette_curve_face_edge_match_accepted"])
        self.assertEqual(record["classification"], "source_model_entity_unavailable")

    def test_hlv_silhouette_face_edge_match_rejects_same_curve_type_at_other_location(self) -> None:
        model_face_edge = FakeEdge(
            b"model-face-edge-offset",
            edge_curve=FakeCurve(identity_code=5, start=(0.0, 0.01, 0.0), end=(1.0, 0.01, 0.0)),
        )
        model_face = FakeFace(b"model-face", FakeSurface(cylindrical=True), edges=(model_face_edge,))
        source_face = FakeFace(b"view-face", FakeSurface(cylindrical=True), corresponding_entity=model_face)
        source_edge = FakeEdge(
            b"source-view-proxy",
            entity_type_code=46,
            silhouette_face=source_face,
            silhouette_curve=FakeCurve(identity_code=5),
        )

        class MissingSourceMappingExtension(FakeExtension):
            def GetCorrespondingEntity2(self, entity):
                if entity is source_edge:
                    self.corresponding_entity_calls.append(entity)
                    return None
                return super().GetCorrespondingEntity2(entity)

        comparison, _model = self._unmapped_silhouette_comparison(
            source_edge,
            MissingSourceMappingExtension(),
        )
        record = comparison["records"][0]

        self.assertEqual(record["source_silhouette_curve_face_edge_match_count"], 0)
        self.assertEqual(
            record["source_silhouette_curve_face_edge_match_status"],
            "no_raw_sample_candidate_unverified_frame_tolerance",
        )
        self.assertEqual(
            record["source_silhouette_curve_face_edge_match_details"][0]["status"],
            "different_curve_or_trim_in_raw_coordinates",
        )
        self.assertFalse(record["source_silhouette_curve_face_edge_match_accepted"])
        self.assertEqual(record["classification"], "source_model_entity_unavailable")

    def test_hlv_silhouette_face_edge_match_is_inconclusive_if_any_edge_fails(self) -> None:
        model_face_edges = (
            FakeEdge(b"model-face-edge-match", edge_curve=FakeCurve(identity_code=5)),
            FakeEdge(b"model-face-edge-unreadable"),
        )
        model_face = FakeFace(b"model-face", FakeSurface(cylindrical=True), edges=model_face_edges)
        source_face = FakeFace(b"view-face", FakeSurface(cylindrical=True), corresponding_entity=model_face)
        source_edge = FakeEdge(
            b"source-view-proxy",
            entity_type_code=46,
            silhouette_face=source_face,
            silhouette_curve=FakeCurve(identity_code=5),
        )

        class MissingSourceMappingExtension(FakeExtension):
            def GetCorrespondingEntity2(self, entity):
                if entity is source_edge:
                    self.corresponding_entity_calls.append(entity)
                    return None
                return super().GetCorrespondingEntity2(entity)

        comparison, _model = self._unmapped_silhouette_comparison(
            source_edge,
            MissingSourceMappingExtension(),
        )
        record = comparison["records"][0]

        self.assertEqual(record["source_silhouette_curve_face_edge_match_count"], 1)
        self.assertEqual(
            record["source_silhouette_curve_face_edge_match_status"],
            "inconclusive_raw_sample_comparison_errors",
        )
        self.assertFalse(record["source_silhouette_curve_face_edge_match_accepted"])
        self.assertEqual(record["classification"], "source_model_entity_unavailable")

    def test_hlv_body_edge_scan_marks_edge_limit_as_partial_not_a_negative_result(self) -> None:
        face_edge = FakeEdge(
            b"face-edge",
            edge_curve=FakeCurve(identity_code=8, start=(0.0, 0.01, 0.0), end=(1.0, 0.01, 0.0)),
        )
        beyond_face_candidate = FakeEdge(b"beyond-face", edge_curve=FakeCurve(identity_code=9))
        model_face = FakeFace(
            b"model-face",
            FakeSurface(cylindrical=True),
            edges=(face_edge,),
            body=FakeBody((face_edge, beyond_face_candidate)),
        )
        source_face = FakeFace(b"view-face", FakeSurface(cylindrical=True), corresponding_entity=model_face)
        source_edge = FakeEdge(
            b"source-view-proxy",
            entity_type_code=46,
            silhouette_face=source_face,
            silhouette_curve=FakeCurve(identity_code=5),
        )

        class MissingSourceMappingExtension(FakeExtension):
            def GetCorrespondingEntity2(self, entity):
                if entity is source_edge:
                    self.corresponding_entity_calls.append(entity)
                    return None
                return super().GetCorrespondingEntity2(entity)

        with patch("tools.solidworks_probe._MAX_SILHOUETTE_BODY_EDGE_SCAN", 1):
            comparison, _model = self._unmapped_silhouette_comparison(
                source_edge,
                MissingSourceMappingExtension(),
            )
        record = comparison["records"][0]
        body_scan = record["source_silhouette_body_edge_candidate_scan"]

        self.assertEqual(body_scan["status"], "partial")
        self.assertTrue(body_scan["enumeration_truncated"])
        self.assertEqual(body_scan["body_edge_count"], 2)
        self.assertEqual(body_scan["processed_body_edge_count"], 1)
        self.assertEqual(body_scan["geometric_candidate_count"], 0)
        self.assertEqual(record["classification"], "source_model_entity_unavailable")

    def test_hlv_body_edge_scan_runs_when_supporting_face_edge_list_is_unavailable(self) -> None:
        body_edge = FakeEdge(b"body-edge", edge_curve=FakeCurve(identity_code=8))
        model_face = FakeFace(
            b"model-face",
            FakeSurface(cylindrical=True),
            edges_error=RuntimeError("simulated face-edge enumeration failure"),
            body=FakeBody((body_edge,)),
        )
        source_face = FakeFace(b"view-face", FakeSurface(cylindrical=True), corresponding_entity=model_face)
        source_edge = FakeEdge(
            b"source-view-proxy",
            entity_type_code=46,
            silhouette_face=source_face,
            silhouette_curve=FakeCurve(identity_code=5),
        )

        class MissingSourceMappingExtension(FakeExtension):
            def GetCorrespondingEntity2(self, entity):
                if entity is source_edge:
                    self.corresponding_entity_calls.append(entity)
                    return None
                return super().GetCorrespondingEntity2(entity)

        comparison, _model = self._unmapped_silhouette_comparison(
            source_edge,
            MissingSourceMappingExtension(),
        )
        record = comparison["records"][0]
        body_scan = record["source_silhouette_body_edge_candidate_scan"]

        self.assertEqual(record["source_silhouette_model_face_edge_probe_status"], "error")
        self.assertEqual(body_scan["status"], "sampled_geometric_candidates_found")
        self.assertEqual(body_scan["geometric_candidate_count"], 1)
        self.assertEqual(body_scan["supporting_face_boundary_edge_scan_status"], "unavailable")
        self.assertEqual(
            body_scan["candidate_details"][0]["supporting_face_boundary_identity_status"],
            "supporting_face_boundary_edges_unavailable",
        )
        self.assertFalse(body_scan["source_to_candidate_topological_identity_established"])
        self.assertEqual(record["classification"], "source_model_entity_unavailable")

    def test_hlv_unmapped_source_records_none_silhouette_face_and_curve(self) -> None:
        source_edge = FakeEdge(b"source-view-proxy", entity_type_code=46)

        class MissingSourceMappingExtension(FakeExtension):
            def GetCorrespondingEntity2(self, entity):
                if entity is source_edge:
                    self.corresponding_entity_calls.append(entity)
                    return None
                return super().GetCorrespondingEntity2(entity)

        comparison, _model = self._unmapped_silhouette_comparison(
            source_edge,
            MissingSourceMappingExtension(),
        )
        record = comparison["records"][0]

        self.assertEqual(record["source_silhouette_face_probe_status"], "none")
        self.assertEqual(record["source_silhouette_face_model_mapping_status"], "not_attempted")
        self.assertEqual(record["source_silhouette_curve_probe_status"], "none")
        self.assertEqual(record["source_silhouette_curve_identity_status"], "not_attempted")
        self.assertEqual(source_edge.silhouette_face_reads, 1)
        self.assertEqual(source_edge.silhouette_curve_reads, 1)
        self.assertEqual(record["classification"], "source_model_entity_unavailable")
        self.assertEqual(comparison["candidate_not_returned_as_visible_count"], 0)

    def test_hlv_unmapped_source_records_none_face_mapping(self) -> None:
        source_face = FakeFace(b"silhouette-face", FakeSurface(cylindrical=True))
        source_edge = FakeEdge(b"source-view-proxy", entity_type_code=46, silhouette_face=source_face)

        class MissingSourceAndFaceMappingExtension(FakeExtension):
            def GetCorrespondingEntity2(self, entity):
                if entity is source_edge or entity is source_face:
                    self.corresponding_entity_calls.append(entity)
                    return None
                return super().GetCorrespondingEntity2(entity)

        extension = MissingSourceAndFaceMappingExtension()
        comparison, _model = self._unmapped_silhouette_comparison(source_edge, extension)
        record = comparison["records"][0]

        self.assertEqual(record["source_silhouette_face_probe_status"], "returned")
        self.assertEqual(record["source_silhouette_face_model_mapping_status"], "not_found")
        self.assertEqual(record["source_silhouette_curve_probe_status"], "none")
        self.assertIn(source_face, extension.corresponding_entity_calls)
        self.assertEqual(record["classification"], "source_model_entity_unavailable")
        self.assertEqual(comparison["candidate_not_returned_as_visible_count"], 0)

    def test_hlv_unmapped_source_records_silhouette_api_errors(self) -> None:
        source_edge = FakeEdge(
            b"source-view-proxy",
            entity_type_code=46,
            silhouette_face_error=RuntimeError("simulated GetFace failure"),
            silhouette_curve_error=RuntimeError("simulated GetCurve failure"),
        )

        class MissingSourceMappingExtension(FakeExtension):
            def GetCorrespondingEntity2(self, entity):
                if entity is source_edge:
                    self.corresponding_entity_calls.append(entity)
                    return None
                return super().GetCorrespondingEntity2(entity)

        comparison, _model = self._unmapped_silhouette_comparison(
            source_edge,
            MissingSourceMappingExtension(),
        )
        record = comparison["records"][0]

        self.assertEqual(record["source_silhouette_face_probe_status"], "error")
        self.assertIn("simulated GetFace failure", record["source_silhouette_face_probe_error"])
        self.assertEqual(record["source_silhouette_curve_probe_status"], "error")
        self.assertIn("simulated GetCurve failure", record["source_silhouette_curve_probe_error"])
        self.assertEqual(record["classification"], "source_model_entity_unavailable")
        self.assertEqual(comparison["candidate_not_returned_as_visible_count"], 0)

    def test_hlv_unmapped_source_records_face_mapping_and_curve_identity_errors(self) -> None:
        source_face = FakeFace(b"silhouette-face", FakeSurface(cylindrical=True))
        source_curve = FakeCurve(identity_error=RuntimeError("simulated Identity failure"))
        source_edge = FakeEdge(
            b"source-view-proxy",
            entity_type_code=46,
            silhouette_face=source_face,
            silhouette_curve=source_curve,
        )

        class FailingFaceMappingExtension(FakeExtension):
            def GetCorrespondingEntity2(self, entity):
                if entity is source_edge:
                    self.corresponding_entity_calls.append(entity)
                    return None
                if entity is source_face:
                    self.corresponding_entity_calls.append(entity)
                    raise RuntimeError("simulated face mapping failure")
                return super().GetCorrespondingEntity2(entity)

        comparison, _model = self._unmapped_silhouette_comparison(
            source_edge,
            FailingFaceMappingExtension(),
        )
        record = comparison["records"][0]

        self.assertEqual(record["source_silhouette_face_probe_status"], "returned")
        self.assertEqual(record["source_silhouette_face_model_mapping_status"], "error")
        self.assertIn("simulated face mapping failure", record["source_silhouette_face_model_mapping_error"])
        self.assertEqual(record["source_silhouette_curve_probe_status"], "returned")
        self.assertEqual(record["source_silhouette_curve_identity_status"], "error")
        self.assertIn("simulated Identity failure", record["source_silhouette_curve_identity_error"])
        self.assertEqual(record["source_silhouette_curve_identity_code"], None)
        self.assertEqual(record["classification"], "source_model_entity_unavailable")
        self.assertEqual(comparison["candidate_not_returned_as_visible_count"], 0)

    def test_hlv_unmapped_source_records_adjacent_faces_without_reclassification(self) -> None:
        component = FakeComponent("Part-1")
        adjacent_face = FakeFace(b"adjacent-face", FakeSurface(cylindrical=True))
        source_edge = FakeEdge(b"source-proxy", adjacent_face, entity_type_code=1)
        visible_edge = FakeEdge(b"visible-edge", component=component)

        class MissingSourceMappingExtension(FakeExtension):
            def GetCorrespondingEntity2(self, entity):
                if entity is source_edge:
                    self.corresponding_entity_calls.append(entity)
                    return None
                return super().GetCorrespondingEntity2(entity)

        model = FakeModelDocument(path=r"C:\models\part.sldprt")
        model.Extension = MissingSourceMappingExtension()
        model_view = FakeView(
            "ViewHLV",
            model,
            "Default",
            projected_polylines=((source_edge,), (0, 0, -1, 0, -1, 0, 0, 0, 2, 0.01, 0.0, 0.0, 0.02, 0.0, 0.0)),
            display_mode=1,
            visible_components=(component,),
            visible_entities_by_component={"Part-1": (visible_edge,)},
        )

        result = extract_probe(
            FakeDrawingDocument([[FakeView("Sheet1"), model_view]]),
            typed=fake_typed,
            view_edge_visibility_only=True,
        )

        comparison = result["view_line_evidence"][0]["edge_visibility_comparison"]
        record = comparison["records"][0]
        self.assertEqual(record["source_adjacent_face_query_status"], "returned")
        self.assertEqual(record["source_adjacent_face_count"], 1)
        self.assertEqual(record["model_entity_mapping_status"], "not_found")
        self.assertEqual(record["classification"], "source_model_entity_unavailable")
        self.assertEqual(comparison["candidate_not_returned_as_visible_count"], 0)

    def test_hlv_part_mapping_is_retained_when_source_reference_fails(self) -> None:
        component = FakeComponent("Part-1")
        source_edge = FakeEdge(b"source-edge")
        visible_edge = FakeEdge(b"visible-edge", component=component)

        class SourceReferenceFailure(FakeExtension):
            def GetPersistReference3(self, entity):
                if entity is source_edge:
                    raise RuntimeError("simulated source reference failure")
                return super().GetPersistReference3(entity)

        model = FakeModelDocument()
        model.Extension = SourceReferenceFailure()
        model_view = FakeView(
            "ViewHLV",
            model,
            "Default",
            projected_polylines=((source_edge,), (0, 0, -1, 0, -1, 0, 0, 0, 2, 0.01, 0.0, 0.0, 0.02, 0.0, 0.0)),
            display_mode=1,
            visible_components=(component,),
            visible_entities_by_component={"Part-1": (visible_edge,)},
        )

        result = extract_probe(
            FakeDrawingDocument([[FakeView("Sheet1"), model_view]]),
            typed=fake_typed,
            view_edge_visibility_only=True,
        )

        comparison = result["view_line_evidence"][0]["edge_visibility_comparison"]
        record = comparison["records"][0]
        self.assertEqual(comparison["status"], "partial")
        self.assertEqual(record["classification"], "source_reference_unavailable")
        self.assertEqual(record["component_mapping"], "single_referenced_part_fallback")
        self.assertNotIn("owner_component_read_error", record)
        self.assertEqual(comparison["candidate_not_returned_as_visible_count"], 0)

    def test_hlv_assembly_view_does_not_fallback_when_entity_has_no_component(self) -> None:
        component = FakeComponent("Part-1")
        source_edge = FakeEdge(b"source-edge")
        visible_edge = FakeEdge(b"source-edge", component=component)
        model_view = FakeView(
            "ViewHLV",
            FakeModelDocument(path=r"C:\models\assembly.sldasm"),
            "Default",
            projected_polylines=((source_edge,), (0, 0, -1, 0, -1, 0, 0, 0, 2, 0.01, 0.0, 0.0, 0.02, 0.0, 0.0)),
            display_mode=1,
            visible_components=(component,),
            visible_entities_by_component={"Part-1": (visible_edge,)},
        )

        result = extract_probe(
            FakeDrawingDocument([[FakeView("Sheet1"), model_view]]),
            typed=fake_typed,
            view_edge_visibility_only=True,
        )

        record = result["view_line_evidence"][0]["edge_visibility_comparison"]["records"][0]
        self.assertEqual(record["source_component_name"], None)
        self.assertIsNone(record["component_mapping"])
        self.assertEqual(record["classification"], "source_component_unresolved")

    def test_hlv_comparison_leaves_comparison_budget_overflow_unresolved(self) -> None:
        component = FakeComponent("Part-1")
        source_edge = FakeEdge(b"source", component=component)
        visible_edges = (
            FakeEdge(b"visible-a", component=component),
            FakeEdge(b"visible-b", component=component),
        )
        model_view = FakeView(
            "ViewHLV",
            FakeModelDocument(),
            "Default",
            projected_polylines=((source_edge,), (0, 0, -1, 0, -1, 0, 0, 0, 2, 0.01, 0.0, 0.0, 0.02, 0.0, 0.0)),
            display_mode=1,
            visible_components=(component,),
            visible_entities_by_component={"Part-1": visible_edges},
        )

        with patch("tools.solidworks_probe._MAX_PERSISTENT_EDGE_ID_COMPARISONS_PER_VIEW", 1):
            result = extract_probe(
                FakeDrawingDocument([[FakeView("Sheet1"), model_view]]),
                typed=fake_typed,
                view_edge_visibility_only=True,
            )

        comparison = result["view_line_evidence"][0]["edge_visibility_comparison"]
        self.assertEqual(comparison["status"], "partial")
        self.assertEqual(comparison["persistent_identity_comparison_count"], 1)
        self.assertEqual(
            comparison["records"][0]["classification"],
            "persistent_identity_comparison_limit_reached",
        )
        self.assertEqual(comparison["candidate_not_returned_as_visible_count"], 0)
        self.assertTrue(any("Plafond" in warning for warning in comparison["warnings"]))

    def test_cli_version_flag_reports_the_downloadable_extractor_version(self) -> None:
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            with self.assertRaises(SystemExit) as exit_context:
                main(["--version"])

        self.assertEqual(exit_context.exception.code, 0)
        self.assertIn(PROBE_VERSION, stdout.getvalue())

    def test_cli_refuses_to_overwrite_solidworks_documents(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            directory = Path(temporary_directory)
            drawing_path = directory / "input.SLDDRW"
            drawing_path.write_bytes(b"CAD-DRAWING")
            protected_part_path = directory / "part.SLDPRT"

            for output_path in (drawing_path, protected_part_path):
                with self.subTest(output=str(output_path)):
                    stderr = io.StringIO()
                    with patch("tools.solidworks_probe.run_probe") as run:
                        with contextlib.redirect_stderr(stderr):
                            exit_code = main(
                                [str(drawing_path), "--out", str(output_path)]
                            )

                    self.assertEqual(exit_code, 2)
                    self.assertIn("Erreur:", stderr.getvalue())
                    run.assert_not_called()
                    self.assertEqual(drawing_path.read_bytes(), b"CAD-DRAWING")

    def test_cli_refuses_to_overwrite_existing_json_output(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            directory = Path(temporary_directory)
            drawing_path = directory / "input.SLDDRW"
            drawing_path.write_bytes(b"CAD-DRAWING")
            output_path = directory / "existing.json"
            output_path.write_text("previous result", encoding="utf-8")
            stderr = io.StringIO()

            with patch("tools.solidworks_probe.run_probe") as run:
                with contextlib.redirect_stderr(stderr):
                    exit_code = main([str(drawing_path), "--out", str(output_path)])

            self.assertEqual(exit_code, 2)
            self.assertIn("existe déjà", stderr.getvalue())
            run.assert_not_called()
            self.assertEqual(output_path.read_text(encoding="utf-8"), "previous result")

    def test_batch_cli_writes_reports_and_a_manifest_with_absolute_source_paths(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            directory = Path(temporary_directory)
            drawings = [directory / "24-019-4111.SLDDRW", directory / "24-019-4155.SLDDRW"]
            for drawing in drawings:
                drawing.write_bytes(b"READ-ONLY-TEST-DRAWING")
            batch_list = directory / "drawings.txt"
            batch_list.write_text(
                "# Exact paths are kept as one line per drawing.\n"
                f"{drawings[0]}\n'{drawings[1]}'\n",
                encoding="utf-8",
            )
            output_directory = directory / "reports"

            def fake_probe(drawing_path, **_kwargs):
                return {
                    "drawing_file_name": Path(drawing_path).name,
                    "read_only": True,
                    "opened_by_probe": True,
                    "opened_readonly_by_probe": True,
                }

            stdout = io.StringIO()
            with patch("tools.solidworks_probe.run_probe", side_effect=fake_probe) as run:
                with contextlib.redirect_stdout(stdout):
                    exit_code = main(
                        [
                            "--batch-list",
                            str(batch_list),
                            "--batch-out-dir",
                            str(output_directory),
                        ]
                    )

            self.assertEqual(exit_code, 0)
            self.assertEqual(run.call_count, 2)
            self.assertTrue(all(call.kwargs["keep_application_open"] for call in run.call_args_list))
            self.assertIn("2/2 rapports", stdout.getvalue())
            manifest_path = output_directory / "solidworks-extractor-batch-manifest.json"
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            self.assertEqual(manifest["extractor_version"], PROBE_VERSION)
            self.assertEqual(manifest["extractor_name"], "solidworks_extractor")
            self.assertEqual(manifest["format"], "solidworks_native_extractor_batch_manifest")
            self.assertTrue(manifest["read_only"])
            self.assertEqual(
                manifest["solidworks_session_policy"],
                "active_instance_reused; extractor_started_instance_left_open",
            )
            self.assertEqual(manifest["requested_count"], 2)
            self.assertEqual(manifest["completed_count"], 2)
            self.assertEqual(manifest["failed_count"], 0)
            for index, drawing in enumerate(drawings, start=1):
                entry = manifest["entries"][index - 1]
                self.assertEqual(entry["index"], index)
                self.assertEqual(entry["drawing_path"], str(drawing.resolve()))
                self.assertEqual(entry["drawing_source_identity"]["status"], "hashed")
                self.assertEqual(
                    entry["drawing_source_identity"]["sha256"],
                    hashlib.sha256(drawing.read_bytes()).hexdigest(),
                )
                self.assertEqual(entry["model_identity_count"], 0)
                self.assertEqual(entry["annotation_feature_link_count"], 0)
                self.assertEqual(entry["status"], "completed")
                self.assertTrue(entry["opened_by_probe"])
                self.assertTrue(entry["opened_readonly_by_probe"])
                report_path = Path(entry["report_path"])
                self.assertTrue(report_path.is_file())
                self.assertEqual(
                    entry["report_sha256"],
                    hashlib.sha256(report_path.read_bytes()).hexdigest(),
                )

            stderr = io.StringIO()
            with patch("tools.solidworks_probe.run_probe") as second_run:
                with contextlib.redirect_stderr(stderr):
                    repeated_exit_code = main(
                        [
                            "--batch-list",
                            str(batch_list),
                            "--batch-out-dir",
                            str(output_directory),
                        ]
                    )
            self.assertEqual(repeated_exit_code, 2)
            self.assertIn("Le manifeste existe déjà", stderr.getvalue())
            second_run.assert_not_called()

    def test_batch_cli_continues_after_a_drawing_error_and_records_it(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            directory = Path(temporary_directory)
            drawings = [directory / "good.SLDDRW", directory / "bad.SLDDRW"]
            for drawing in drawings:
                drawing.write_bytes(b"READ-ONLY-TEST-DRAWING")
            batch_list = directory / "drawings.txt"
            batch_list.write_text("\n".join(str(drawing) for drawing in drawings), encoding="utf-8")
            output_directory = directory / "reports"

            def fake_probe(drawing_path, **_kwargs):
                if Path(drawing_path).stem == "bad":
                    raise RuntimeError("simulated COM open failure")
                return {"read_only": True}

            with patch("tools.solidworks_probe.run_probe", side_effect=fake_probe) as run:
                with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                    exit_code = main(
                        [
                            "--batch-list",
                            str(batch_list),
                            "--batch-out-dir",
                            str(output_directory),
                        ]
                    )

            self.assertEqual(exit_code, 1)
            self.assertEqual(run.call_count, 2)
            manifest = json.loads(
                (output_directory / "solidworks-extractor-batch-manifest.json").read_text(encoding="utf-8")
            )
            self.assertEqual(manifest["completed_count"], 1)
            self.assertEqual(manifest["failed_count"], 1)
            self.assertEqual([entry["status"] for entry in manifest["entries"]], ["completed", "failed"])
            self.assertIn("simulated COM open failure", manifest["entries"][1]["error"])
            self.assertTrue((output_directory / "good.json").is_file())
            self.assertFalse((output_directory / "bad.json").exists())

    def test_batch_preflight_rejects_duplicate_basenames_before_opening_any_drawing(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            directory = Path(temporary_directory)
            drawings = [directory / "first" / "same.SLDDRW", directory / "second" / "same.SLDDRW"]
            for drawing in drawings:
                drawing.parent.mkdir(parents=True)
                drawing.write_bytes(b"READ-ONLY-TEST-DRAWING")
            batch_list = directory / "drawings.txt"
            batch_list.write_text("\n".join(str(drawing) for drawing in drawings), encoding="utf-8")
            output_directory = directory / "reports"
            stderr = io.StringIO()

            with patch("tools.solidworks_probe.run_probe") as run:
                with contextlib.redirect_stderr(stderr):
                    exit_code = main(
                        [
                            "--batch-list",
                            str(batch_list),
                            "--batch-out-dir",
                            str(output_directory),
                        ]
                    )

            self.assertEqual(exit_code, 2)
            self.assertIn("même nom de fichier", stderr.getvalue())
            run.assert_not_called()
            self.assertFalse(output_directory.exists())

    def test_targeted_cli_uses_the_readonly_comparison_mode(self) -> None:
        with patch("tools.solidworks_probe.run_probe", return_value={"read_only": True}) as run:
            with contextlib.redirect_stdout(io.StringIO()):
                exit_code = main(["plan.SLDDRW", "--view-edge-visibility-only"])

        self.assertEqual(exit_code, 0)
        run.assert_called_once_with(
            "plan.SLDDRW",
            include_view_lines=False,
            view_edge_visibility_only=True,
        )

    def test_hlv_edge_visibility_diagnostic_is_view_only_and_reports_candidates(self) -> None:
        def polyline(style: int, x: float) -> list[float]:
            return [0, 0, -1, style, -1, 0, 0, 0, 2, x, 0.0, 0.0, x + 0.01, 0.0, 0.0]

        component = FakeComponent("Part-1")
        visible_edge = FakeEdge(b"visible-edge", component=component)
        obscured_candidate = FakeEdge(b"obscured-candidate", component=component)
        model = FakeModelDocument()
        display = FakeDisplayDimension(
            FakeAnnotation("D1", [0], []),
            FakeDimension("D1@Sketch", 0.01),
        )
        model_view = FakeView(
            "ViewHLV",
            model,
            "Default",
            display,
            projected_polylines=((visible_edge, obscured_candidate), tuple(polyline(0, 0.01) + polyline(1, 0.03))),
            display_mode=1,
            visible_components=(component,),
            visible_entities_by_component={"Part-1": (visible_edge,)},
        )
        drawing = FakeDrawingDocument([[FakeView("Sheet1"), model_view]])

        result = extract_probe(
            drawing,
            typed=fake_typed,
            view_edge_visibility_only=True,
        )

        self.assertEqual(result["probe_kind"], "solidworks_drawing_view_edge_visibility_diagnostic")
        self.assertEqual(result["probe_scope"], "view_geometry_only")
        self.assertFalse(result["dimensions_requested"])
        self.assertEqual(result["dimensions"], [])
        self.assertFalse(result["notes_requested"])
        self.assertEqual(result["note_scan_status"], "not_requested")
        self.assertEqual(result["notes"], [])
        self.assertEqual(model_view.note_reads, 0)
        self.assertTrue(result["view_edge_visibility_only"])
        self.assertEqual(model_view.display_dimension_reads, 0)

        evidence = result["view_line_evidence"][0]
        self.assertTrue(evidence["edge_comparison_only"])
        self.assertEqual(evidence["hidden_edges"]["status"], "empty")
        comparison = evidence["edge_visibility_comparison"]
        self.assertEqual(comparison["status"], "compared")
        self.assertEqual(comparison["visible_component_count"], 1)
        self.assertEqual(comparison["visible_edge_count"], 1)
        self.assertEqual(comparison["candidate_not_returned_as_visible_count"], 1)
        self.assertEqual(comparison["candidate_not_returned_by_GetVisibleEntities2_count"], 1)
        self.assertEqual(comparison["owner_component_not_listed_as_visible_count"], 0)
        self.assertEqual(
            comparison["classification_counts"],
            {"matched_visible_entity": 1, "not_returned_by_GetVisibleEntities2": 1},
        )
        candidate = next(
            record
            for record in comparison["records"]
            if record["classification"] == "not_returned_by_GetVisibleEntities2"
        )
        self.assertEqual(candidate["line_font_name"], "Hidden")
        self.assertEqual(candidate["visibility_evidence_source"], "IView.GetVisibleEntities2")
        self.assertTrue(candidate["candidate_not_returned_as_visible"])
        self.assertEqual(model_view.visible_component_reads, 1)
        self.assertEqual(model_view.visible_entity_calls, [(component, 1)])
        self.assertEqual(model_view.hidden_edge_reads, 1)
        self.assertEqual(model_view.hidden_edge_writes, 0)

    def test_hlv_comparison_distinguishes_missing_visible_component_from_edge_candidate(self) -> None:
        visible_component = FakeComponent("VisiblePart-1")
        source_component = FakeComponent("UnlistedPart-1")
        source_edge = FakeEdge(b"source-edge", component=source_component)
        model_view = FakeView(
            "ViewHLV",
            FakeModelDocument(path=r"C:\models\assembly.sldasm"),
            "Default",
            projected_polylines=((source_edge,), (0, 0, -1, 0, -1, 0, 0, 0, 2, 0.01, 0.0, 0.0, 0.02, 0.0, 0.0)),
            display_mode=1,
            visible_components=(visible_component,),
            visible_entities_by_component={"VisiblePart-1": ()},
        )

        result = extract_probe(
            FakeDrawingDocument([[FakeView("Sheet1"), model_view]]),
            typed=fake_typed,
            view_edge_visibility_only=True,
        )

        comparison = result["view_line_evidence"][0]["edge_visibility_comparison"]
        candidate = comparison["records"][0]
        self.assertEqual(comparison["status"], "partial")
        self.assertEqual(comparison["positive_control"]["status"], "no_mapped_visible_reference")
        self.assertEqual(candidate["classification"], "owner_component_not_listed_as_visible")
        self.assertEqual(candidate["visibility_evidence_source"], "IView.GetVisibleComponents")
        self.assertEqual(comparison["candidate_not_returned_by_GetVisibleEntities2_count"], 0)
        self.assertEqual(comparison["owner_component_not_listed_as_visible_count"], 1)
        self.assertEqual(model_view.visible_entity_calls, [(visible_component, 1)])

    def test_hlv_comparison_does_not_match_polylines_when_entity_counts_differ(self) -> None:
        def polyline(style: int, x: float) -> list[float]:
            return [0, 0, -1, style, -1, 0, 0, 0, 2, x, 0.0, 0.0, x + 0.01, 0.0, 0.0]

        component = FakeComponent("Part-1")
        edge = FakeEdge(b"edge", component=component)
        model_view = FakeView(
            "ViewHLV",
            FakeModelDocument(),
            "Default",
            projected_polylines=((edge,), tuple(polyline(0, 0.01) + polyline(1, 0.03))),
            display_mode=1,
            visible_components=(component,),
            visible_entities_by_component={"Part-1": (edge,)},
        )

        result = extract_probe(
            FakeDrawingDocument([[FakeView("Sheet1"), model_view]]),
            typed=lambda obj, _interface: obj,
            view_edge_visibility_only=True,
        )

        view_evidence = result["view_line_evidence"][0]
        comparison = view_evidence["edge_visibility_comparison"]
        self.assertEqual(
            view_evidence["source_entity_association"]["status"],
            "not_proven_array_count_mismatch",
        )
        self.assertEqual(
            [line["source_entity_association_status"] for line in view_evidence["polylines"]],
            ["not_proven_array_count_mismatch", "not_proven_array_count_mismatch"],
        )
        self.assertEqual(comparison["status"], "partial")
        self.assertEqual(comparison["candidate_not_returned_as_visible_count"], 0)
        self.assertEqual(
            comparison["classification_counts"],
            {"source_polyline_entity_mapping_incomplete": 2},
        )
        self.assertEqual(model_view.visible_component_reads, 0)
        self.assertEqual(model_view.visible_entity_calls, [])

    def test_hlv_edge_visibility_diagnostic_skips_non_hlv_views(self) -> None:
        component = FakeComponent("Part-1")
        edge = FakeEdge(b"view-edge", component=component)
        line_data = (0, 0, -1, 0, -1, 0, 0, 0, 2, 0.01, 0.0, 0.0, 0.02, 0.0, 0.0)
        model_view = FakeView(
            "ViewHLR",
            FakeModelDocument(),
            "Default",
            projected_polylines=((edge,), tuple(line_data)),
            display_mode=2,
            visible_components=(component,),
            visible_entities_by_component={"Part-1": (edge,)},
        )

        result = extract_probe(
            FakeDrawingDocument([[FakeView("Sheet1"), model_view]]),
            typed=lambda obj, _interface: obj,
            compare_visible_edges=True,
        )

        self.assertTrue(result["view_line_evidence_requested"])
        comparison = result["view_line_evidence"][0]["edge_visibility_comparison"]
        self.assertEqual(comparison["status"], "skipped_not_hlv")
        self.assertEqual(model_view.visible_component_reads, 0)
        self.assertEqual(model_view.visible_entity_calls, [])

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
