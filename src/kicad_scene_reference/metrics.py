"""Reference-derived layout quality metrics by functional group.

The metrics are descriptive measurements, not a universal score. Power, ground,
plane and intentional-tuning cases are flagged and excluded from stretch and
bend penalties where the geometry is electrically justified or not comparable.
"""

from __future__ import annotations

import math
from collections import defaultdict

from .geometry import (
    bbox_of_points,
    point_distance_mm,
    turn_angle_deg,
)
from .model import BoardData, PartData
from .nets import is_ground_net, is_power_net, net_graph, track_length


def _mst_length(points: list[tuple[float, float]]) -> float:
    if len(points) < 2:
        return 0.0
    remaining = list(points)
    tree = [remaining.pop(0)]
    total = 0.0
    while remaining:
        best = None
        best_distance = math.inf
        for point in remaining:
            for node in tree:
                distance = math.dist(point, node)
                if distance < best_distance:
                    best_distance = distance
                    best = point
        if best is None:
            break
        total += best_distance
        tree.append(best)
        remaining.remove(best)
    return round(total, 4)


def _round_point(point, digits: int = 4) -> tuple[float, float]:
    return (round(float(point[0]), digits), round(float(point[1]), digits))


def _track_topology(board: BoardData, net: str) -> dict:
    tracks = [track for track in board.tracks if track.net == net]
    nodes = defaultdict(list)
    for track in tracks:
        a = _round_point(track.start_mm)
        b = _round_point(track.end_mm)
        nodes[(track.layer, a)].append((track, b))
        nodes[(track.layer, b)].append((track, a))
    bends = 0
    turn_total = 0.0
    for (_, point), edges in nodes.items():
        if len(edges) != 2:
            continue
        first, second = edges
        other_a = first[1]
        other_b = second[1]
        if other_a == other_b:
            continue
        angle = turn_angle_deg(other_a, point, other_b)
        if angle >= 15.0:
            bends += 1
            turn_total += angle
    direction_length = defaultdict(float)
    for track in tracks:
        dx = abs(track.end_mm[0] - track.start_mm[0])
        dy = abs(track.end_mm[1] - track.start_mm[1])
        length = track_length(track)
        if length <= 0:
            continue
        if dy <= dx * 0.41421356237:
            direction = "horizontal"
        elif dx <= dy * 0.41421356237:
            direction = "vertical"
        else:
            direction = "diagonal"
        direction_length[direction] += length
    total_length = sum(direction_length.values())
    dominant = max(direction_length, key=direction_length.get) if direction_length else "none"
    return {
        "bend_count": bends,
        "total_turn_deg": round(turn_total, 3),
        "bends_per_100mm": round(bends * 100.0 / total_length, 3) if total_length else 0.0,
        "bend_density_deg_per_mm": round(turn_total / total_length, 4) if total_length else 0.0,
        "dominant_direction": dominant,
        "direction_consistency": round(direction_length.get(dominant, 0.0) / total_length, 4) if total_length else 0.0,
    }


def _net_metric(board: BoardData, graph: dict, net: str) -> dict:
    row = graph[net]
    pads = row["pads"]
    points = [tuple(item["at_mm"]) for item in pads]
    span = _mst_length(points)
    routed = row["routed_length_mm"]
    topology = _track_topology(board, net)
    excluded_reasons = []
    if row["class"] in ("power", "ground", "plane", "unconnected"):
        excluded_reasons.append(row["class"])
    if row["pad_count"] > 12:
        excluded_reasons.append("high_fanout_bus")
    if topology["bend_count"] >= 4 and span > 0 and routed / span > 1.5:
        excluded_reasons.append("possible_length_tuning")
    return {
        "name": net,
        "class": row["class"],
        "pad_count": row["pad_count"],
        "components": row["components"],
        "pad_span_mm": span,
        "routed_length_mm": routed,
        "route_stretch": round(routed / span, 4) if span > 0.001 and routed > 0 else None,
        "via_count": row["via_count"],
        "vias_per_connection": round(row["via_count"] / max(1, row["pad_count"] - 1), 4),
        "layer_count": len(row["track_layers"]),
        "track_layers": row["track_layers"],
        "zone_area_mm2": row["zone_area_mm2"],
        **topology,
        "excluded_from_stretch": bool(excluded_reasons),
        "exclusion_reasons": sorted(set(excluded_reasons)),
    }


def _board_metrics(board: BoardData, net_rows: dict) -> dict:
    tracks = board.tracks
    vias = board.vias
    total_length = sum(track_length(track) for track in tracks)
    bend_total = sum(row["total_turn_deg"] for row in net_rows.values())
    direction_weighted = sum(
        row["direction_consistency"] * row["routed_length_mm"] for row in net_rows.values()
    )
    signal_connections = sum(max(1, row["pad_count"] - 1) for row in net_rows.values() if row["class"] == "signal")
    bounds = board.outline.bounds if board.outline is not None and not board.outline.is_empty else None
    board_area = (bounds[2] - bounds[0]) * (bounds[3] - bounds[1]) if bounds else 0.0
    return {
        "tracks": len(tracks),
        "routed_length_mm": round(total_length, 4),
        "vias": len(vias),
        "vias_per_100mm": round(len(vias) * 100.0 / total_length, 4) if total_length else 0.0,
        "vias_per_signal_connection": round(
            sum(row["via_count"] for row in net_rows.values() if row["class"] == "signal") / max(1, signal_connections),
            4,
        ),
        "bend_count": sum(row["bend_count"] for row in net_rows.values()),
        "bend_density_deg_per_mm": round(bend_total / total_length, 4) if total_length else 0.0,
        "direction_consistency": round(direction_weighted / total_length, 4) if total_length else 0.0,
        "board_area_mm2": round(board_area, 4),
        "component_density_per_cm2": round(len(board.parts) / (board_area / 100.0), 4) if board_area else 0.0,
        "signal_nets": sum(1 for row in net_rows.values() if row["class"] == "signal"),
        "evaluated_stretch_nets": sum(
            1 for row in net_rows.values()
            if row["class"] == "signal" and not row["excluded_from_stretch"] and row["route_stretch"] is not None
        ),
    }


def _pattern_metrics(board: BoardData, pattern: dict, net_rows: dict, graph: dict) -> dict:
    nets = pattern.get("routing", {}).get("nets") or []
    rows = [net_rows[net] for net in nets if net in net_rows]
    signal_rows = [row for row in rows if row["class"] == "signal" and not row["excluded_from_stretch"]]
    members = pattern.get("members", [])
    member_parts = [board.part(item["reference"]) for item in members]
    member_parts = [item for item in member_parts if item is not None]
    member_points = [(part.origin_mm[0], part.origin_mm[1]) for part in member_parts]
    member_bbox = bbox_of_points(member_points)
    placement_connection = sum(row["pad_span_mm"] for row in rows) / len(rows) if rows else None
    result = {
        "net_count": len(rows),
        "signal_nets_evaluated": len(signal_rows),
        "route_stretch": round(
            sum(row["routed_length_mm"] for row in signal_rows) / sum(row["pad_span_mm"] for row in signal_rows), 4
        ) if signal_rows and sum(row["pad_span_mm"] for row in signal_rows) > 0 else None,
        "routed_length_mm": round(sum(row["routed_length_mm"] for row in rows), 4),
        "via_count": sum(row["via_count"] for row in rows),
        "vias_per_connection": round(
            sum(row["via_count"] for row in rows)
            / max(1, sum(max(1, row["pad_count"] - 1) for row in rows)),
            4,
        ) if rows else None,
        "bend_count": sum(row["bend_count"] for row in rows),
        "bend_density_deg_per_mm": round(
            sum(row["total_turn_deg"] for row in rows) / max(1e-9, sum(row["routed_length_mm"] for row in rows)),
            4,
        ) if rows else None,
        "layer_count": len({layer for row in rows for layer in row["track_layers"]}),
        "placement_connection_mm": round(placement_connection, 4) if placement_connection is not None else None,
        "member_count": len(member_parts),
        "block_bbox_mm": member_bbox,
        "block_area_mm2": round((member_bbox[2] - member_bbox[0]) * (member_bbox[3] - member_bbox[1]), 4) if member_bbox else None,
        "compactness_mm2_per_member": round(
            ((member_bbox[2] - member_bbox[0]) * (member_bbox[3] - member_bbox[1])) / max(1, len(member_parts)),
            4,
        ) if member_bbox else None,
        "excluded_nets": [
            {"name": row["name"], "reasons": row["exclusion_reasons"]}
            for row in rows if row["excluded_from_stretch"]
        ],
    }
    anchor = board.part(pattern["anchor"]["reference"])
    if anchor is not None and ("BGA" in anchor.footprint.upper() or len(anchor.pads) >= 100):
        result["bga_escape"] = _bga_escape(board, anchor, graph)
    if pattern["kind"] in ("decoupling", "bga_backside_decoupling"):
        loops = [
            row["loop_perimeter_mm"] for row in pattern.get("nets", [])
            if row.get("loop_perimeter_mm") is not None
        ]
        result["decoupling_loop_perimeter_mm"] = round(sum(loops) / len(loops), 4) if loops else None
    if pattern["kind"] == "bga_backside_decoupling":
        result["backside_capacitor_count"] = sum(1 for item in members if item.get("side_relation") == "opposite")
    return result


def _bga_escape(board: BoardData, anchor: PartData, graph: dict) -> dict:
    if not anchor.pads:
        return {"pads": 0, "escaped_fraction": None}
    pitch_candidates = []
    xs = sorted({round(pad.at_mm[0], 4) for pad in anchor.pads})
    ys = sorted({round(pad.at_mm[1], 4) for pad in anchor.pads})
    for values in (xs, ys):
        differences = [round(values[i + 1] - values[i], 4) for i in range(len(values) - 1) if values[i + 1] > values[i]]
        pitch_candidates.extend(difference for difference in differences if difference <= 2.0)
    pitch = min(pitch_candidates) if pitch_candidates else 0.5
    radius = max(1.0, pitch * 4.0)
    distances = []
    escaped = 0
    for pad in anchor.pads:
        if not pad.net:
            continue
        candidates = [via for via in board.vias if via.net == pad.net]
        if not candidates:
            continue
        nearest = min(candidates, key=lambda via: point_distance_mm(via.at_mm, pad.at_mm))
        distance = point_distance_mm(nearest.at_mm, pad.at_mm)
        if distance <= radius:
            distances.append(distance)
            escaped += 1
    net_pads = sum(1 for pad in anchor.pads if pad.net)
    return {
        "pads": net_pads,
        "escaped_pads": escaped,
        "escaped_fraction": round(escaped / net_pads, 4) if net_pads else None,
        "average_pad_to_via_mm": round(sum(distances) / len(distances), 4) if distances else None,
        "search_radius_mm": round(radius, 4),
        "pitch_estimate_mm": round(pitch, 4),
    }


def _reference_plane_proxy(board: BoardData, graph: dict) -> dict:
    ground_nets = {name for name in graph if is_ground_net(name)}
    ground_zones = [zone for zone in board.zones if zone.net in ground_nets and zone.fills]
    if not ground_zones:
        return {"status": "unavailable", "reason": "no filled ground zones in source evidence"}
    copper = list(board.copper_layers)
    checked = 0
    covered = 0
    for track in board.tracks:
        if not track.net or is_ground_net(track.net) or is_power_net(track.net):
            continue
        if track.layer not in copper:
            continue
        index = copper.index(track.layer)
        adjacent = []
        if index > 0:
            adjacent.append(copper[index - 1])
        if index + 1 < len(copper):
            adjacent.append(copper[index + 1])
        midpoint = ((track.start_mm[0] + track.end_mm[0]) / 2.0, (track.start_mm[1] + track.end_mm[1]) / 2.0)
        checked += 1
        for zone in ground_zones:
            for layer, geometry in zone.fills:
                if layer in adjacent and geometry is not None and geometry.covers(
                    __import__("shapely.geometry", fromlist=["Point"]).Point(midpoint)
                ):
                    covered += 1
                    break
            else:
                continue
            break
    return {
        "status": "proxy",
        "checked_track_midpoints": checked,
        "covered_fraction": round(covered / checked, 4) if checked else None,
        "note": "checks whether an adjacent filled ground zone covers the track midpoint; not a plane-continuity or return-path simulation",
    }


def calculate_metrics(board: BoardData, patterns: list[dict] | None = None) -> dict:
    graph = net_graph(board)
    net_rows = {name: _net_metric(board, graph, name) for name in graph}
    patterns = patterns or []
    pattern_rows = {
        pattern["id"]: _pattern_metrics(board, pattern, net_rows, graph)
        for pattern in patterns
    }
    group_summary = defaultdict(lambda: {"patterns": 0, "nets": 0, "route_stretch": [], "vias": 0})
    for pattern in patterns:
        entry = group_summary[pattern["kind"]]
        entry["patterns"] += 1
        metrics = pattern_rows[pattern["id"]]
        entry["nets"] += metrics["net_count"]
        if metrics["route_stretch"] is not None:
            entry["route_stretch"].append(metrics["route_stretch"])
        entry["vias"] += metrics["via_count"]
    groups = {}
    for kind, entry in sorted(group_summary.items()):
        stretches = entry.pop("route_stretch")
        groups[kind] = {
            **entry,
            "average_route_stretch": round(sum(stretches) / len(stretches), 4) if stretches else None,
        }
    return {
        "board": _board_metrics(board, net_rows),
        "nets": net_rows,
        "patterns": pattern_rows,
        "groups": groups,
        "reference_plane_proxy": _reference_plane_proxy(board, graph),
        "policy": {
            "stretch_exclusions": ["power", "ground", "plane", "high_fanout_bus", "possible_length_tuning"],
            "note": "metrics describe observed geometry; they do not prove SI, PI, EMC, thermal or manufacturing performance",
        },
    }
