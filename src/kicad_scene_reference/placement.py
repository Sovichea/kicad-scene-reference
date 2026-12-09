"""Board-level, functional-block-level and pin-level placement extraction."""

from __future__ import annotations

from .constants import COORDINATE_SYSTEM
from .geometry import mm, normalize_angle, point_mm
from .model import BoardData, PadData, PartData
from .version import __version__

PLACEMENT_SCHEMA = "kicad-scene-reference-placement/1"


def board_frame_offset(board: BoardData) -> list[float]:
    if board.outline is not None and not board.outline.is_empty:
        bounds = board.outline.bounds
        return [mm(-bounds[0]), mm(-bounds[1])]
    return [0.0, 0.0]


def translate_point(point, offset) -> list[float]:
    return [mm(point[0] + offset[0]), mm(point[1] + offset[1])]


def translate_bounds(bounds, offset) -> list[float] | None:
    if not bounds:
        return None
    return [mm(bounds[0] + offset[0]), mm(bounds[1] + offset[1]),
            mm(bounds[2] + offset[0]), mm(bounds[3] + offset[1])]


def _mpn(properties: dict[str, str]) -> str | None:
    for key in (
        "MPN", "mpn", "Manufacturer_Part_Number", "Manufacturer Part Number",
        "Part Number", "PartNumber", "MFR_PN", "Mfr_Part_Number",
    ):
        value = properties.get(key)
        if value and value.strip():
            return value.strip()
    return None


def _pad_record(part: PartData, pad: PadData, offset) -> dict:
    from .geometry import board_to_local

    local = board_to_local(
        (pad.at_mm[0] + offset[0], pad.at_mm[1] + offset[1]),
        (part.origin_mm[0] + offset[0], part.origin_mm[1] + offset[1]),
        part.rotation_deg,
        part.mirrored,
    )
    return {
        "number": pad.number,
        "name": pad.name or pad.number,
        "net": pad.net,
        "at_mm": translate_point(pad.at_mm, offset),
        "local_mm": point_mm(local),
        "angle_deg": normalize_angle(pad.angle_deg),
        "angle_delta_deg": normalize_angle(pad.angle_deg - part.rotation_deg),
        "shape": pad.shape,
        "size_mm": [mm(pad.size_mm[0]), mm(pad.size_mm[1])],
        "layers": list(pad.layers),
        "drill_mm": mm(pad.drill_mm),
        "drill_size_mm": [mm(pad.drill_size_mm[0]), mm(pad.drill_size_mm[1])],
        "plated": bool(pad.plated),
        "pad_type": pad.pad_type,
        "pinfunction": pad.pinfunction,
        "pintype": pad.pintype,
        "status": pad.status,
    }


def component_record(part: PartData, offset) -> dict:
    pads = [_pad_record(part, pad, offset) for pad in part.pads]
    if part.assembly_centroid_mm is None:
        if pads:
            centroid = [
                mm(sum(pad["at_mm"][0] for pad in pads) / len(pads)),
                mm(sum(pad["at_mm"][1] for pad in pads) / len(pads)),
            ]
            centroid_source = "pad_origin_average"
        else:
            centroid = translate_point(part.origin_mm, offset)
            centroid_source = "cad_origin"
    else:
        centroid = translate_point(part.assembly_centroid_mm, offset)
        centroid_source = part.centroid_source
    return {
        "reference": part.reference,
        "uuid": part.uuid,
        "footprint": part.footprint,
        "value": part.value,
        "mpn": _mpn(part.properties),
        "side": part.side,
        "mirrored": bool(part.mirrored),
        "origin_mm": translate_point(part.origin_mm, offset),
        "assembly_centroid_mm": centroid,
        "centroid_source": centroid_source,
        "assembly_rotation_deg": part.assembly_rotation_deg,
        "rotation_deg": normalize_angle(part.rotation_deg),
        "population": part.population,
        "dnp": bool(part.dnp),
        "on_board": bool(part.on_board),
        "attributes": list(part.attributes),
        "properties": dict(sorted(part.properties.items())),
        "body_bbox_local_mm": part.body_bbox_mm,
        "courtyard_bbox_local_mm": part.courtyard_bbox_mm,
        "body_bounds_board_mm": translate_bounds(part.body_board_bbox_mm, offset),
        "courtyard_bounds_board_mm": translate_bounds(part.courtyard_board_bbox_mm, offset),
        "edge_distance_mm": part.edge_distance_mm,
        "body": part.body_prims,
        "courtyard": part.courtyard_prims,
        "pads": pads,
    }


def placement_document(board: BoardData, board_id: str, source: dict) -> dict:
    offset = board_frame_offset(board)
    components = [component_record(part, offset) for part in board.parts]
    components.sort(key=lambda item: (item["reference"], item["side"]))
    return {
        "schema": PLACEMENT_SCHEMA,
        "board_id": board_id,
        "tool_version": __version__,
        "source": source,
        "coordinate_system": {
            **COORDINATE_SYSTEM,
            "board_frame": "outline bounding-box minimum translated to (0, 0)",
            "frame_offset_mm": offset,
        },
        "components": components,
        "counts": {
            "components": len(components),
            "pads": sum(len(component["pads"]) for component in components),
            "front": sum(component["side"] == "F" for component in components),
            "back": sum(component["side"] == "B" for component in components),
            "dnp": sum(component["population"] == "dnp" for component in components),
            "unknown_population": sum(component["population"] == "unknown" for component in components),
        },
    }


def placement_summary(placement: dict) -> dict:
    components = placement["components"]
    return {
        "counts": placement["counts"],
        "components": [
            {
                "reference": item["reference"],
                "footprint": item["footprint"],
                "value": item["value"],
                "mpn": item["mpn"],
                "side": item["side"],
                "origin_mm": item["origin_mm"],
                "assembly_centroid_mm": item["assembly_centroid_mm"],
                "rotation_deg": item["rotation_deg"],
                "population": item["population"],
                "pad_count": len(item["pads"]),
                "body_bbox_local_mm": item["body_bbox_local_mm"],
                "edge_distance_mm": item["edge_distance_mm"],
            }
            for item in components
        ],
    }
