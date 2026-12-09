import math

from shapely.geometry import Polygon

from kicad_scene_reference.geometry import (
    arc_length_mm,
    board_to_local,
    dict_to_geometry,
    geometry_to_dict,
    local_to_board,
    normalize_angle,
)


def test_top_and_bottom_pose_round_trip():
    origin = (10.0, 20.0)
    local = (2.0, -3.0)
    top = local_to_board(local, origin, 90.0, False)
    assert top == (7.0, 18.0)
    assert board_to_local(top, origin, 90.0, False) == local

    bottom = local_to_board(local, origin, 90.0, True)
    assert bottom == (13.0, 18.0)
    assert board_to_local(bottom, origin, 90.0, True) == local


def test_normalize_angle():
    assert normalize_angle(-90) == 270.0
    assert normalize_angle(720) == 0.0
    assert normalize_angle(359.999) == 359.999


def test_arc_length_quarter_circle():
    length = arc_length_mm((1.0, 0.0), (math.sqrt(0.5), math.sqrt(0.5)), (0.0, 1.0))
    assert abs(length - math.pi / 2.0) < 1e-4


def test_geometry_dict_round_trip():
    polygon = Polygon([(0, 0), (4, 0), (4, 3), (0, 3)], [[(1, 1), (2, 1), (2, 2), (1, 2)]])
    payload = geometry_to_dict(polygon)
    assert payload["kind"] == "polygon"
    assert len(payload["holes"]) == 1
    restored = dict_to_geometry(payload)
    assert restored is not None
    assert abs(restored.area - polygon.area) < 1e-6
