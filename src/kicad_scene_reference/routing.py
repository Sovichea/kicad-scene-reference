"""Copper, via and plane extraction with canonical board-frame geometry."""

from __future__ import annotations

from collections import Counter, defaultdict

from shapely.affinity import translate as shapely_translate

from .constants import COORDINATE_SYSTEM
from .geometry import (
    arc_length_mm,
    area_mm2,
    geometry_to_dict,
    mm,
    segment_length_mm,
)
from .model import BoardData
from .version import __version__

ROUTING_SCHEMA = "kicad-scene-reference-routing/1"


def _shift_geometry(geometry, offset):
    if geometry is None or geometry.is_empty:
        return None
    if offset == [0.0, 0.0]:
        return geometry
    return shapely_translate(geometry, xoff=offset[0], yoff=offset[1])


def _translate_point(point, offset):
    return [mm(point[0] + offset[0]), mm(point[1] + offset[1])]


def _via_type(layers: tuple[str, ...], copper_layers: tuple[str, ...]) -> str:
    if not layers or not copper_layers:
        return "unknown"
    indices = [index for index, layer in enumerate(copper_layers) if layer in layers]
    if len(indices) >= 2 and indices[0] == 0 and indices[-1] == len(copper_layers) - 1:
        return "through"
    if len(indices) >= 2:
        return "buried" if indices[0] > 0 and indices[-1] < len(copper_layers) - 1 else "blind"
    return "unknown"


def track_length(track) -> float:
    if track.arc and track.mid_mm is not None:
        return arc_length_mm(track.start_mm, track.mid_mm, track.end_mm)
    return segment_length_mm(track.start_mm, track.end_mm)


def routing_document(board: BoardData, board_id: str, source: dict) -> dict:
    from .placement import board_frame_offset

    offset = board_frame_offset(board)

    def track_record(track):
        return {
            "id": track.id,
            "net": track.net,
            "layer": track.layer,
            "start_mm": _translate_point(track.start_mm, offset),
            "end_mm": _translate_point(track.end_mm, offset),
            "mid_mm": _translate_point(track.mid_mm, offset) if track.mid_mm else None,
            "width_mm": mm(track.width_mm),
            "length_mm": track_length(track),
            "arc": bool(track.arc),
            "status": track.status,
        }

    tracks = [track_record(track) for track in board.tracks]
    graphics = [track_record(track) for track in board.graphics]
    vias = []
    for via in board.vias:
        vias.append({
            "id": via.id,
            "net": via.net,
            "at_mm": _translate_point(via.at_mm, offset),
            "diameter_mm": mm(via.diameter_mm),
            "drill_mm": mm(via.drill_mm),
            "layers": list(via.layers),
            "span": max(1, len(via.layers) - 1) if via.layers else 0,
            "type": _via_type(via.layers, board.copper_layers),
            "status": via.status,
        })
    zones = []
    for zone in board.zones:
        outline = _shift_geometry(zone.outline, offset)
        fills = []
        for layer, geometry in zone.fills:
            shifted = _shift_geometry(geometry, offset)
            if shifted is None:
                continue
            fills.append({
                "layer": layer,
                "geometry": geometry_to_dict(shifted),
                "area_mm2": area_mm2(shifted),
            })
        zones.append({
            "id": zone.id,
            "net": zone.net,
            "name": zone.name,
            "layers": list(zone.layers),
            "priority": zone.priority,
            "keepout": bool(zone.keepout),
            "outline": geometry_to_dict(outline),
            "outline_area_mm2": area_mm2(outline),
            "fills": fills,
            "status": zone.status,
        })

    traces_by_layer = Counter(track["layer"] for track in tracks)
    length_by_layer = defaultdict(float)
    for track in tracks:
        length_by_layer[track["layer"]] += track["length_mm"]
    width_counts = Counter(round(track["width_mm"], 6) for track in tracks)
    via_types = Counter(via["type"] for via in vias)
    zone_area_by_net = defaultdict(float)
    zone_area_by_layer = defaultdict(float)
    for zone in zones:
        for fill in zone["fills"]:
            zone_area_by_net[zone["net"] or "$NONE$"] += fill["area_mm2"]
            zone_area_by_layer[fill["layer"]] += fill["area_mm2"]

    summary = {
        "tracks": len(tracks),
        "track_length_mm": round(sum(track["length_mm"] for track in tracks), 4),
        "copper_graphics": len(graphics),
        "copper_graphics_length_mm": round(sum(item["length_mm"] for item in graphics), 4),
        "tracks_by_layer": dict(sorted(traces_by_layer.items())),
        "length_by_layer_mm": {key: round(value, 4) for key, value in sorted(length_by_layer.items())},
        "widths_mm": [[value, count] for value, count in sorted(width_counts.items())],
        "vias": len(vias),
        "via_types": dict(sorted(via_types.items())),
        "zones": len(zones),
        "zone_area_mm2_by_net": {key: round(value, 4) for key, value in sorted(zone_area_by_net.items())},
        "zone_area_mm2_by_layer": {key: round(value, 4) for key, value in sorted(zone_area_by_layer.items())},
    }
    return {
        "schema": ROUTING_SCHEMA,
        "board_id": board_id,
        "tool_version": __version__,
        "source": source,
        "coordinate_system": {
            **COORDINATE_SYSTEM,
            "frame_offset_mm": offset,
        },
        "stackup": board.stackup,
        "copper_layers": list(board.copper_layers),
        "tracks": tracks,
        "graphics": graphics,
        "vias": vias,
        "zones": zones,
        "summary": summary,
    }
