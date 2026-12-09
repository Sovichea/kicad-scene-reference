"""Deterministic geometry helpers shared by import, patterns and metrics.

All board coordinates are millimetres in KiCad screen space (x right, y down).
Positive rotations are counter-clockwise in the top view. A back-side component
is mirrored across the board plane, which is represented by mirroring local Y
before applying the placement rotation.
"""

from __future__ import annotations

import math
from collections.abc import Iterable

from kicad_scene.geom import rotate as _kicad_rotate
from shapely.geometry import (
    GeometryCollection,
    LineString,
    MultiPolygon,
    Point,
    Polygon,
)
from shapely.geometry import (
    box as shapely_box,
)
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union

COORD_DIGITS = 6
AREA_DIGITS = 4
LENGTH_DIGITS = 4


def mm(value: float) -> float:
    return round(float(value), COORD_DIGITS)


def point_mm(point: Iterable[float]) -> list[float]:
    values = list(point)
    return [mm(values[0]), mm(values[1])]


def normalize_angle(angle: float) -> float:
    value = round(float(angle) % 360.0, COORD_DIGITS)
    if value >= 360.0:
        value = 0.0
    return value


def rotate(point: tuple[float, float], angle_deg: float) -> tuple[float, float]:
    return _kicad_rotate(point, angle_deg)


def local_to_board(
    local: tuple[float, float],
    origin: tuple[float, float],
    angle_deg: float,
    mirrored: bool = False,
) -> tuple[float, float]:
    """Transform a canonical top-side local point into board coordinates."""
    x, y = local
    if mirrored:
        y = -y
    x, y = rotate((x, y), angle_deg)
    return (mm(origin[0] + x), mm(origin[1] + y))


def board_to_local(
    point: tuple[float, float],
    origin: tuple[float, float],
    angle_deg: float,
    mirrored: bool = False,
) -> tuple[float, float]:
    """Inverse of :func:`local_to_board`."""
    dx, dy = point[0] - origin[0], point[1] - origin[1]
    x, y = rotate((dx, dy), -angle_deg)
    if mirrored:
        y = -y
    return (mm(x), mm(y))


def relative_pose(
    point: tuple[float, float],
    origin: tuple[float, float],
    anchor_angle_deg: float,
    *,
    mirror: bool = False,
) -> tuple[float, float]:
    """Return a point in an anchor-local frame aligned with the anchor pose."""
    dx, dy = point[0] - origin[0], point[1] - origin[1]
    x, y = rotate((dx, dy), -anchor_angle_deg)
    if mirror:
        y = -y
    return (mm(x), mm(y))


def bbox_polygon(bounds: tuple[float, float, float, float] | list[float]) -> Polygon:
    return shapely_box(*[float(value) for value in bounds])


def bbox_center(bounds: tuple[float, float, float, float] | list[float]) -> tuple[float, float]:
    return ((float(bounds[0]) + float(bounds[2])) / 2.0,
            (float(bounds[1]) + float(bounds[3])) / 2.0)


def bounds_of(geometry: BaseGeometry | None) -> list[float] | None:
    if geometry is None or geometry.is_empty:
        return None
    x0, y0, x1, y1 = geometry.bounds
    return [mm(x0), mm(y0), mm(x1), mm(y1)]


def _ring(coords) -> list[list[float]]:
    points = [point_mm(item[:2]) for item in coords]
    if len(points) > 1 and points[0] == points[-1]:
        points.pop()
    return points


def polygon_to_dict(polygon: Polygon) -> dict:
    return {
        "kind": "polygon",
        "outer": _ring(polygon.exterior.coords),
        "holes": [_ring(interior.coords) for interior in polygon.interiors],
    }


def geometry_to_dict(geometry: BaseGeometry | None) -> dict | None:
    """Convert a Shapely geometry to a compact, canonical JSON record."""
    if geometry is None or geometry.is_empty:
        return None
    if isinstance(geometry, Polygon):
        return polygon_to_dict(geometry)
    if isinstance(geometry, MultiPolygon):
        return {
            "kind": "multipolygon",
            "polygons": [polygon_to_dict(polygon) for polygon in geometry.geoms],
        }
    if isinstance(geometry, LineString):
        return {"kind": "line", "points": [point_mm(item[:2]) for item in geometry.coords]}
    if isinstance(geometry, Point):
        return {"kind": "point", "point": point_mm(geometry.coords[0][:2])}
    if isinstance(geometry, GeometryCollection):
        return {
            "kind": "collection",
            "geometries": [entry for entry in (geometry_to_dict(item) for item in geometry.geoms) if entry],
        }
    return None


def dict_to_geometry(payload: dict | None) -> BaseGeometry | None:
    if not payload:
        return None
    kind = payload.get("kind")
    if kind == "polygon":
        return _safe_polygon(payload.get("outer", []), payload.get("holes", []))
    if kind == "multipolygon":
        values = [_safe_polygon(item.get("outer", []), item.get("holes", [])) for item in payload.get("polygons", [])]
        values = [value for value in values if value is not None]
        return unary_union(values) if values else None
    if kind == "line":
        points = payload.get("points", [])
        return LineString(points) if len(points) >= 2 else None
    if kind == "point":
        values = payload.get("point", [])
        return Point(values) if len(values) >= 2 else None
    if kind == "collection":
        values = [dict_to_geometry(item) for item in payload.get("geometries", [])]
        values = [value for value in values if value is not None]
        return unary_union(values) if values else None
    return None


def _safe_polygon(outer, holes) -> Polygon | None:
    if len(outer) < 3:
        return None
    try:
        polygon = Polygon(outer, holes)
        if not polygon.is_valid:
            from shapely import make_valid
            polygon = make_valid(polygon)
        return polygon if not polygon.is_empty else None
    except Exception:  # noqa: BLE001 - invalid user geometry
        return None


def area_mm2(geometry: BaseGeometry | None) -> float:
    if geometry is None or geometry.is_empty:
        return 0.0
    return round(float(geometry.area), AREA_DIGITS)


def length_mm(geometry: BaseGeometry | None) -> float:
    if geometry is None or geometry.is_empty:
        return 0.0
    return round(float(geometry.length), LENGTH_DIGITS)


def distance_mm(geometry: BaseGeometry | None, other: BaseGeometry | None) -> float | None:
    if geometry is None or other is None or geometry.is_empty or other.is_empty:
        return None
    return round(float(geometry.distance(other)), LENGTH_DIGITS)


def point_distance_mm(a: tuple[float, float], b: tuple[float, float]) -> float:
    return round(math.dist(a, b), LENGTH_DIGITS)


def segment_length_mm(a, b) -> float:
    return round(math.dist(tuple(a), tuple(b)), LENGTH_DIGITS)


def polyline_length(points: list[list[float]]) -> float:
    return round(sum(math.dist(points[i], points[i + 1]) for i in range(len(points) - 1)), LENGTH_DIGITS)


def bbox_of_points(points: Iterable[Iterable[float]]) -> list[float] | None:
    values = [(float(item[0]), float(item[1])) for item in points]
    if not values:
        return None
    xs = [item[0] for item in values]
    ys = [item[1] for item in values]
    return [mm(min(xs)), mm(min(ys)), mm(max(xs)), mm(max(ys))]


def union_geometry(values: Iterable[BaseGeometry | None]) -> BaseGeometry | None:
    valid = [value for value in values if value is not None and not value.is_empty]
    return unary_union(valid) if valid else None


def buffer_geometry(geometry: BaseGeometry | None, distance: float) -> BaseGeometry | None:
    if geometry is None or geometry.is_empty:
        return None
    return geometry.buffer(distance, quad_segs=16)


def contains_point(geometry: BaseGeometry | None, point: tuple[float, float], margin: float = 0.0) -> bool:
    if geometry is None or geometry.is_empty:
        return False
    if margin:
        geometry = geometry.buffer(margin, quad_segs=16)
    return bool(geometry.covers(Point(point)))


def segment_direction(a, b) -> tuple[float, float, float]:
    dx, dy = b[0] - a[0], b[1] - a[1]
    length = math.hypot(dx, dy)
    if length <= 1e-12:
        return (0.0, 0.0, 0.0)
    return (dx / length, dy / length, length)


def turn_angle_deg(a, b, c) -> float:
    """Unsigned turn between segments a->b and b->c, in degrees."""
    ux, uy, _ = segment_direction(a, b)
    vx, vy, _ = segment_direction(b, c)
    dot = max(-1.0, min(1.0, ux * vx + uy * vy))
    return round(math.degrees(math.acos(dot)), 3)


def arc_length_mm(start, mid, end) -> float:
    """Length of the circular arc through three points; fallback to a polyline."""
    ax, ay = float(start[0]), float(start[1])
    bx, by = float(mid[0]), float(mid[1])
    cx, cy = float(end[0]), float(end[1])
    d = 2.0 * (ax * (by - cy) + bx * (cy - ay) + cx * (ay - by))
    if abs(d) < 1e-9:
        return round(math.dist(start, mid) + math.dist(mid, end), LENGTH_DIGITS)
    ux = ((ax * ax + ay * ay) * (by - cy) + (bx * bx + by * by) * (cy - ay) + (cx * cx + cy * cy) * (ay - by)) / d
    uy = ((ax * ax + ay * ay) * (cx - bx) + (bx * bx + by * by) * (ax - cx) + (cx * cx + cy * cy) * (bx - ax)) / d
    radius = math.hypot(ax - ux, ay - uy)
    start_angle = math.atan2(ay - uy, ax - ux)
    mid_angle = math.atan2(by - uy, bx - ux)
    end_angle = math.atan2(cy - uy, cx - ux)
    sweep = (end_angle - start_angle) % (2.0 * math.pi)
    mid_sweep = (mid_angle - start_angle) % (2.0 * math.pi)
    if mid_sweep > sweep:
        sweep -= 2.0 * math.pi
    return round(abs(sweep) * radius, LENGTH_DIGITS)


def dominant_direction(a, b) -> str:
    dx, dy = abs(b[0] - a[0]), abs(b[1] - a[1])
    if dx <= 1e-9 and dy <= 1e-9:
        return "point"
    if dy <= dx * 0.41421356237:
        return "horizontal"
    if dx <= dy * 0.41421356237:
        return "vertical"
    return "diagonal"
