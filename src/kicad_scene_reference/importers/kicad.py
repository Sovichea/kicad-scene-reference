"""Native KiCad PCB import and legacy-tree normalization.

The reference corpus needs to read old KiCad 5 ``(module ...)`` boards and
current KiCad 6-10 ``(footprint ...)`` boards through the same canonical model.
``kicad_scene.pcb_model`` already owns pad, track, via, zone and outline
geometry. This adapter normalizes the few legacy tags that parser does not
recognize, then enriches the result with body/courtyard and assembly data.
"""

from __future__ import annotations

import re
from pathlib import Path

from kicad_scene import pcb, pcb_model, sexpr

from ..geometry import (
    bbox_of_points,
    board_to_local,
    bounds_of,
    distance_mm,
    mm,
    normalize_angle,
    point_mm,
)
from ..model import BoardData, PadData, PartData, TrackData, ViaData, ZoneData

LAYER_ALIASES = {
    "Top": "F.Cu",
    "Bottom": "B.Cu",
    "F.Cu": "F.Cu",
    "B.Cu": "B.Cu",
}


def _replace_tag(node: list, old: str, new: str) -> int:
    count = 0
    if node and node[0] == old:
        node[0] = new
        count += 1
    for child in node:
        if isinstance(child, list):
            count += _replace_tag(child, old, new)
    return count


def normalize_legacy_tree(tree: list) -> dict:
    """Normalize old KiCad/Eagle-imported boards in memory.

    Returns a small report describing the transformations. The source file is
    never modified. Unsupported differences are left for the caller to record.
    """
    module_count = _replace_tag(tree, "module", "footprint")
    tstamp_count = _replace_tag(tree, "tstamp", "uuid")
    fp_text_count = 0
    layer_renames = 0

    def walk(node):
        nonlocal fp_text_count, layer_renames
        if not isinstance(node, list):
            return
        if node and node[0] == "fp_text" and len(node) >= 3 and node[1] in ("reference", "value"):
            node[0] = "property"
            node[1] = "Reference" if node[1] == "reference" else "Value"
            fp_text_count += 1
        if node and node[0] == "layer" and len(node) >= 2:
            name = str(node[1])
            if name in LAYER_ALIASES and LAYER_ALIASES[name] != name:
                node[1] = LAYER_ALIASES[name]
                layer_renames += 1
        if node and node[0] == "layers":
            for index, item in enumerate(node):
                if isinstance(item, str) and item in LAYER_ALIASES and LAYER_ALIASES[item] != item:
                    node[index] = LAYER_ALIASES[item]
                    layer_renames += 1
        # Legacy layer tables: (0 Top signal hide) -> (0 F.Cu signal hide)
        if len(node) >= 2 and isinstance(node[0], str) and node[0].isdigit():
            item = node[1]
            if isinstance(item, str) and item in LAYER_ALIASES and LAYER_ALIASES[item] != item:
                node[1] = LAYER_ALIASES[item]
                layer_renames += 1
        for child in node:
            walk(child)

    walk(tree)
    version_node = sexpr.child(tree, "version")
    version = str(version_node[1]) if version_node is not None and len(version_node) > 1 else ""
    return {
        "legacy_modules": module_count,
        "legacy_fp_text": fp_text_count,
        "tstamp_uuids": tstamp_count,
        "layer_renames": layer_renames,
        "file_version": version,
        "legacy": bool(module_count or fp_text_count or layer_renames or tstamp_count),
    }


def _property_map(node: list) -> dict[str, str]:
    result = {}
    for prop in sexpr.child_all(node, "property"):
        if len(prop) >= 3:
            result[str(prop[1])] = str(prop[2])
    return result


def _net_map(tree: list) -> dict[str, str]:
    result = {}
    for node in sexpr.child_all(tree, "net"):
        if len(node) >= 3:
            result[str(node[1])] = str(node[2])
    return result


def _normalize_net(value: str | None) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    if text in ("", "0", "$NONE$"):
        return None
    if re.fullmatch(r"[PH]\$\d+", text):
        return None
    return text


def _net_name(node: list, nets: dict[str, str]) -> str | None:
    child = sexpr.child(node, "net")
    if child is None or len(child) < 2:
        return None
    return _normalize_net(nets.get(str(child[1]), str(child[1])))


def _footprint_nodes(tree: list) -> dict[str, list]:
    result = {}
    for node in tree[1:]:
        if not isinstance(node, list) or not node or node[0] != "footprint":
            continue
        reference = _property_map(node).get("Reference") or str(sexpr.value(node, "reference", ""))
        if reference:
            result[reference] = node
        uid = str(sexpr.value(node, "uuid", ""))
        if uid:
            result[f"uuid:{uid}"] = node
    return result


def _canonical_layer(name: str) -> tuple[str, str | None]:
    """Strip old functional suffixes while preserving the original label."""
    text = str(name)
    match = re.match(r"(In\d+)\(([^)]+)\)\.Cu$", text, re.IGNORECASE)
    if match:
        return f"{match.group(1).title()}.Cu", match.group(2)
    match = re.match(r"(In\d+)[_-]([^.]+)\.Cu$", text, re.IGNORECASE)
    if match:
        return f"{match.group(1).title()}.Cu", match.group(2)
    return text, None


def _shape_prims(node: list, origin: tuple[float, float], angle: float) -> list:
    try:
        return pcb._shape_prims(node, origin[0], origin[1], angle)
    except Exception:  # noqa: BLE001 - malformed footprint graphic
        return []


def _prim_to_local(prim, origin, angle, mirrored) -> dict | None:
    if isinstance(prim, pcb.Seg):
        a = board_to_local(prim.a, origin, angle, mirrored)
        b = board_to_local(prim.b, origin, angle, mirrored)
        return {
            "kind": "segment",
            "a": point_mm(a),
            "b": point_mm(b),
            "width_mm": mm(prim.width),
        }
    if isinstance(prim, pcb.Poly):
        points = [board_to_local(item, origin, angle, mirrored) for item in prim.points]
        return {
            "kind": "polygon" if prim.closed else "polyline",
            "points": [point_mm(item) for item in points],
            "closed": bool(prim.closed),
            "width_mm": mm(prim.width),
        }
    return None


def _prim_points(prim) -> list[list[float]]:
    if isinstance(prim, pcb.Seg):
        return [point_mm(prim.a), point_mm(prim.b)]
    if isinstance(prim, pcb.Poly):
        return [point_mm(item) for item in prim.points]
    return []


def _collect_body(part_node: list, origin, angle, mirrored) -> tuple[list[dict], list[dict], list[float] | None, list[float] | None, list[float] | None, list[float] | None]:
    body_raw = []
    courtyard_raw = []
    for child in part_node[1:]:
        if not isinstance(child, list) or not child:
            continue
        if child[0] not in ("fp_line", "fp_rect", "fp_circle", "fp_arc", "fp_poly", "fp_curve"):
            continue
        layer = str(sexpr.value(child, "layer", ""))
        if layer in ("F.CrtYd", "B.CrtYd"):
            courtyard_raw.extend(_shape_prims(child, origin, angle))
        elif layer in ("F.Fab", "B.Fab"):
            body_raw.extend(_shape_prims(child, origin, angle))
    body = [entry for entry in (_prim_to_local(prim, origin, angle, mirrored) for prim in body_raw) if entry]
    courtyard = [entry for entry in (_prim_to_local(prim, origin, angle, mirrored) for prim in courtyard_raw) if entry]
    body_points = [point for prim in body_raw for point in _prim_points(prim)]
    courtyard_points = [point for prim in courtyard_raw for point in _prim_points(prim)]
    local_body_points = [point for prim in body for point in (prim.get("points") or [prim.get("a"), prim.get("b")]) if point]
    local_courtyard_points = [point for prim in courtyard for point in (prim.get("points") or [prim.get("a"), prim.get("b")]) if point]
    return (
        body,
        courtyard,
        bbox_of_points(local_body_points) if local_body_points else None,
        bbox_of_points(local_courtyard_points) if local_courtyard_points else None,
        bbox_of_points(body_points) if body_points else None,
        bbox_of_points(courtyard_points) if courtyard_points else None,
    )


def _assembly_centroid(pads: list[PadData], board_pads: dict[str, object], body_bbox: list[float] | None) -> tuple[list[float] | None, str]:
    weighted = []
    total_area = 0.0
    for pad in pads:
        geometry = getattr(board_pads.get(pad.source_id), "geometry", None)
        if geometry is not None and not geometry.is_empty and geometry.area > 0:
            centroid = geometry.centroid
            weighted.append((centroid.x, centroid.y, geometry.area))
            total_area += geometry.area
    if weighted and total_area > 0:
        x = sum(item[0] * item[2] for item in weighted) / total_area
        y = sum(item[1] * item[2] for item in weighted) / total_area
        return [mm(x), mm(y)], "pad_copper_centroid"
    if pads:
        x = sum(pad.at_mm[0] for pad in pads) / len(pads)
        y = sum(pad.at_mm[1] for pad in pads) / len(pads)
        return [mm(x), mm(y)], "pad_origin_average"
    if body_bbox:
        return [mm((body_bbox[0] + body_bbox[2]) / 2.0), mm((body_bbox[1] + body_bbox[3]) / 2.0)], "body_bbox_center"
    return None, "unknown"


def _track_length(track: TrackData) -> float:
    from ..geometry import arc_length_mm, segment_length_mm

    if track.arc and track.mid_mm is not None:
        return arc_length_mm(track.start_mm, track.mid_mm, track.end_mm)
    return segment_length_mm(track.start_mm, track.end_mm)


def _outline_from_tree(tree: list) -> tuple[object | None, bool]:
    """Best-effort outline if pcb_model did not produce one."""
    segments = []
    for node in tree[1:]:
        if not isinstance(node, list) or not node:
            continue
        if (node[0] in ("gr_line", "gr_rect", "gr_circle", "gr_arc", "gr_poly", "gr_curve")
                and str(sexpr.value(node, "layer", "")) == "Edge.Cuts"):
            segments.extend(pcb._shape_prims(node, 0.0, 0.0, 0.0))
    if not segments:
        return None, False
    try:
        tolerance = 0.01
        loops, closed = pcb._outline_loops(segments, tolerance)
        if not loops:
            return None, False
        from shapely.geometry import Polygon
        from shapely.ops import unary_union
        polygons = []
        for loop in loops:
            try:
                polygon = Polygon(loop)
                if polygon.is_valid and polygon.area > 0:
                    polygons.append(polygon)
            except Exception:  # noqa: BLE001, S112 - skip malformed outline primitive
                continue
        if not polygons:
            return None, False
        return unary_union(polygons), bool(closed)
    except Exception:  # noqa: BLE001 - outline recovery is best effort
        return None, False


def load_kicad_board(path: str | Path) -> BoardData:
    path = Path(path)
    tree = sexpr.parse_file(path)
    normalization = normalize_legacy_tree(tree)
    try:
        board = pcb_model._from_kicad(tree, path)
    except AttributeError as error:  # pragma: no cover - dependency contract guard
        raise RuntimeError(
            "installed kicad-scene does not expose pcb_model._from_kicad; "
            "install a compatible kicad-scene revision"
        ) from error

    footprint_nodes = _footprint_nodes(tree)
    board_pads = {pad.id: pad for pad in board.pads}
    parts: list[PartData] = []
    unsupported = list(board.unsupported)
    approximations = list(board.approximations)
    used_references: set[str] = set()
    for part_index, source in enumerate(board.parts):
        source_reference = source.get("reference") or ""
        footprint_name = str(source.get("library", ""))
        reference = source_reference.strip()
        if not reference or reference.startswith("Ref**"):
            if "MOUNTINGHOLE" in footprint_name.upper() or "MOUNTING_HOLE" in footprint_name.upper():
                reference = "MH"
            elif "FIDUCIAL" in footprint_name.upper():
                reference = "FID"
            else:
                reference = "UNNAMED"
            approximations.append(f"unnamed component {part_index} ({footprint_name}) assigned reference {reference}")
        if reference in used_references:
            suffix = 2
            while f"{reference}-{suffix}" in used_references:
                suffix += 1
            reference = f"{reference}-{suffix}"
            approximations.append(f"duplicate source reference {source_reference!r} renamed to {reference}")
        used_references.add(reference)
        origin = tuple(float(value) for value in source.get("at", [0.0, 0.0]))
        angle = normalize_angle(float(source.get("angle", 0.0)))
        side = "B" if str(source.get("layer", "")).endswith("B.Cu") else "F"
        mirrored = side == "B"
        node = footprint_nodes.get(source_reference) or footprint_nodes.get(f"uuid:{source.get('uuid', '')}") or []
        properties = _property_map(node) if node else {}
        body, courtyard, body_bbox, courtyard_bbox, body_board_bbox, courtyard_board_bbox = (
            _collect_body(node, origin, angle, mirrored) if node else ([], [], None, None, None, None)
        )
        pads: list[PadData] = []
        for pad in (item for item in board.pads if item.part == source_reference):
            pads.append(PadData(
                number=pad.number,
                at_mm=(mm(pad.at[0]), mm(pad.at[1])),
                net=_normalize_net(pad.net),
                name=pad.number,
                angle_deg=normalize_angle(pad.angle),
                shape=pad.shape,
                size_mm=(mm(pad.size[0]), mm(pad.size[1])),
                layers=tuple(pad.layers),
                drill_mm=mm(pad.drill_mm),
                drill_size_mm=(mm(pad.drill_size_mm[0]), mm(pad.drill_size_mm[1])),
                plated=pad.plated,
                pad_type=pad.pad_type,
                pinfunction=pad.pinfunction,
                pintype=pad.pintype,
                status=pad.status,
                source_id=pad.id,
            ))
        centroid, centroid_source = _assembly_centroid(pads, board_pads, body_bbox)
        population = "unknown"
        if source.get("dnp"):
            population = "dnp"
        elif source.get("on_board", True):
            population = "populated"
        parts.append(PartData(
            reference=reference,
            origin_mm=(mm(origin[0]), mm(origin[1])),
            side=side,
            rotation_deg=angle,
            footprint=str(source.get("library", "")),
            value=str(source.get("value", "")),
            uuid=str(source.get("uuid", "")),
            mirrored=mirrored,
            dnp=bool(source.get("dnp")),
            on_board=bool(source.get("on_board", True)),
            attributes=tuple(str(item) for item in source.get("attrs", [])),
            properties=properties,
            pads=pads,
            body_prims=body,
            courtyard_prims=courtyard,
            body_bbox_mm=body_bbox,
            courtyard_bbox_mm=courtyard_bbox,
            body_board_bbox_mm=body_board_bbox,
            courtyard_board_bbox_mm=courtyard_board_bbox,
            assembly_centroid_mm=centroid,
            centroid_source=centroid_source,
            population=population,
        ))

    nets = _net_map(tree)
    tracks: list[TrackData] = []
    for index, node in enumerate(tree[1:]):
        if not isinstance(node, list) or not node:
            continue
        if node[0] not in ("segment", "arc"):
            continue
        start = sexpr.floats(node, "start")
        end = sexpr.floats(node, "end")
        width = sexpr.floats(node, "width")
        layer = str(sexpr.value(node, "layer", ""))
        if len(start) < 2 or len(end) < 2 or not width:
            unsupported.append(f"track {index} has incomplete geometry")
            continue
        mid = sexpr.floats(node, "mid") if node[0] == "arc" else []
        track = TrackData(
            id=str(sexpr.value(node, "uuid", "")) or f"track-{index}",
            net=_net_name(node, nets),
            layer=layer,
            start_mm=(mm(start[0]), mm(start[1])),
            end_mm=(mm(end[0]), mm(end[1])),
            width_mm=mm(width[0]),
            mid_mm=(mm(mid[0]), mm(mid[1])) if len(mid) >= 2 else None,
            arc=node[0] == "arc",
            status="bounded" if node[0] == "arc" else "exact",
        )
        tracks.append(track)
    if not tracks and board.tracks:
        # Geometry-only fallback. This is not expected for supported native files.
        approximations.append("track centerlines fell back to pcb_model geometry envelopes")
        for track in board.tracks:
            bounds = bounds_of(track.geometry)
            if not bounds:
                continue
            tracks.append(TrackData(
                id=track.id,
                net=track.net,
                layer=track.layer,
                start_mm=(bounds[0], (bounds[1] + bounds[3]) / 2.0),
                end_mm=(bounds[2], (bounds[1] + bounds[3]) / 2.0),
                width_mm=mm(track.width),
                arc=track.arc,
                status="bounded",
            ))

    vias = [
        ViaData(
            id=via.id,
            at_mm=(mm(via.at[0]), mm(via.at[1])),
            net=_normalize_net(via.net),
            diameter_mm=mm(via.diameter),
            drill_mm=mm(via.drill),
            layers=tuple(via.layers),
            status=via.status,
        )
        for via in board.vias
    ]
    zones = [
        ZoneData(
            id=zone.id,
            layers=tuple(zone.layers),
            outline=zone.outline,
            net=_normalize_net(zone.net),
            name=zone.name,
            priority=zone.priority,
            keepout=zone.is_keepout,
            fills=list(zip(zone.fill_layers, zone.fills)),
            status=zone.status,
        )
        for zone in board.zones
    ]

    outline = board.outline
    outline_closed = board.outline_closed
    if outline is None or outline.is_empty:
        outline, outline_closed = _outline_from_tree(tree)
        if outline is not None:
            approximations.append("outline recovered from Edge.Cuts primitives")
    if outline is None or outline.is_empty:
        points = [pad.at_mm for part in parts for pad in part.pads]
        points.extend(track.start_mm for track in tracks)
        points.extend(track.end_mm for track in tracks)
        bounds = bbox_of_points(points)
        if bounds:
            from shapely.geometry import box as shapely_box
            outline = shapely_box(*bounds)
            outline_closed = False
            approximations.append("board outline unavailable; pad/track bounds used as conservative boundary")

    for part in parts:
        if part.body_bbox_mm is None and part.pads:
            local_points = [
                board_to_local(pad.at_mm, part.origin_mm, part.rotation_deg, part.mirrored)
                for pad in part.pads
            ]
            part.body_bbox_mm = bbox_of_points(local_points)
        if part.body_board_bbox_mm is None and part.pads:
            part.body_board_bbox_mm = bbox_of_points([pad.at_mm for pad in part.pads])
        if part.courtyard_bbox_mm is None and part.courtyard_prims:
            points = [point for prim in part.courtyard_prims for point in (prim.get("points") or [prim.get("a"), prim.get("b")]) if point]
            part.courtyard_bbox_mm = bbox_of_points(points)
        if part.body_board_bbox_mm and outline is not None:
            from shapely.geometry import box as shapely_box
            part.edge_distance_mm = distance_mm(shapely_box(*part.body_board_bbox_mm), outline)

    layers_node = sexpr.child(tree, "layers")
    layers = []
    if layers_node is not None:
        for entry in layers_node[1:]:
            if isinstance(entry, list) and len(entry) >= 2:
                name = str(entry[1])
                canonical, _ = _canonical_layer(name)
                if name.endswith(".Cu") and canonical not in layers:
                    layers.append(canonical)
    if not layers:
        layers = [(_canonical_layer(name)[0]) for name in board.copper_layers]
    layer_aliases = {}
    for name in board.copper_layers:
        canonical, _ = _canonical_layer(name)
        layer_aliases[name] = canonical
    canonical_copper = list(dict.fromkeys(layer_aliases.get(name, name) for name in board.copper_layers))
    for part in parts:
        for pad in part.pads:
            pad.layers = tuple(dict.fromkeys(layer_aliases.get(layer, layer) for layer in pad.layers))
    for track in tracks:
        track.layer = layer_aliases.get(track.layer, track.layer)
    for via in vias:
        via.layers = tuple(dict.fromkeys(layer_aliases.get(layer, layer) for layer in via.layers))
    for zone in zones:
        zone.layers = tuple(dict.fromkeys(layer_aliases.get(layer, layer) for layer in zone.layers))
        zone.fills = [(layer_aliases.get(layer, layer), geometry) for layer, geometry in zone.fills]
    normalized_stackup = []
    for entry in board.stackup:
        source_name = str(entry.get("name", ""))
        canonical, role = _canonical_layer(source_name)
        normalized_stackup.append({**entry, "name": canonical, "source_name": source_name, "role": role or entry.get("role", "")})
    if layer_aliases:
        normalization["layer_aliases"] = layer_aliases

    return BoardData(
        path=path,
        source_format="kicad",
        layers=tuple(layers),
        copper_layers=tuple(canonical_copper),
        parts=parts,
        tracks=tracks,
        vias=vias,
        zones=zones,
        outline=outline,
        outline_closed=bool(outline_closed),
        stackup=normalized_stackup,
        thickness_mm=mm(board.thickness_mm),
        material=board.material,
        unsupported=list(dict.fromkeys(unsupported)),
        approximations=list(dict.fromkeys(approximations)),
        normalization=normalization,
        source_frame="kicad_screen",
    )
