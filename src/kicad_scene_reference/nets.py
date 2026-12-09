"""Electrical graph summaries derived from actual pad, track, via and zone data."""

from __future__ import annotations

from collections import Counter, defaultdict

from .constants import CLOCK_NET_HINTS, GROUND_NET_NAMES, POWER_NET_HINTS
from .model import BoardData


def is_ground_net(name: str | None) -> bool:
    if not name:
        return False
    upper = name.upper()
    return upper in GROUND_NET_NAMES or upper.startswith(("GND", "AGND", "DGND", "PGND"))


def is_power_net(name: str | None) -> bool:
    if not name or is_ground_net(name):
        return False
    upper = name.upper()
    if upper in {"D+", "D-", "DP", "DM", "TX+", "TX-", "RX+", "RX-", "MDI+", "MDI-"}:
        return False
    return any(hint in upper for hint in POWER_NET_HINTS)


def is_clock_net(name: str | None) -> bool:
    if not name:
        return False
    upper = name.upper()
    return any(hint in upper for hint in CLOCK_NET_HINTS)


def net_class(name: str | None, pad_count: int = 0, zone_area: float = 0.0) -> str:
    if name is None or name == "$NONE$":
        return "unconnected"
    if is_ground_net(name):
        return "ground"
    if is_power_net(name):
        return "power"
    if is_clock_net(name):
        return "clock"
    if zone_area > 0:
        return "plane"
    if pad_count > 8:
        return "bus"
    return "signal"


def net_graph(board: BoardData) -> dict:
    pads = defaultdict(list)
    for part, pad in board.all_pads():
        if pad.net:
            pads[pad.net].append({
                "component": part.reference,
                "pad": pad.number,
                "at_mm": list(pad.at_mm),
                "side": part.side,
                "pinfunction": pad.pinfunction,
            })
    tracks = defaultdict(list)
    for track in board.tracks:
        if track.net:
            tracks[track.net].append(track)
    vias = defaultdict(list)
    for via in board.vias:
        if via.net:
            vias[via.net].append(via)
    zones = defaultdict(list)
    for zone in board.zones:
        if zone.net:
            zones[zone.net].append(zone)
    names = sorted(set(pads) | set(tracks) | set(vias) | set(zones))
    result = {}
    for name in names:
        layers = sorted({track.layer for track in tracks[name]})
        zone_area = 0.0
        for zone in zones[name]:
            for _, geometry in zone.fills:
                if geometry is not None and not geometry.is_empty:
                    zone_area += geometry.area
        result[name] = {
            "name": name,
            "class": net_class(name, len(pads[name]), zone_area),
            "pads": pads[name],
            "pad_count": len(pads[name]),
            "components": sorted({item["component"] for item in pads[name]}),
            "track_count": len(tracks[name]),
            "track_layers": layers,
            "via_count": len(vias[name]),
            "zone_count": len(zones[name]),
            "zone_area_mm2": round(zone_area, 4),
            "routed_length_mm": round(sum(
                track_length(track) for track in tracks[name]
            ), 4),
        }
    return result


def track_length(track) -> float:
    from .routing import track_length as _track_length

    return _track_length(track)


def net_summary(graph: dict, limit: int | None = None) -> list[dict]:
    rows = []
    for name, net in sorted(graph.items()):
        row = {
            "name": name,
            "class": net["class"],
            "pad_count": net["pad_count"],
            "components": net["components"],
            "track_count": net["track_count"],
            "track_layers": net["track_layers"],
            "via_count": net["via_count"],
            "zone_count": net["zone_count"],
            "zone_area_mm2": net["zone_area_mm2"],
            "routed_length_mm": net["routed_length_mm"],
        }
        rows.append(row)
    if limit is not None:
        return rows[:limit]
    return rows


def net_class_counts(graph: dict) -> dict:
    return dict(sorted(Counter(net["class"] for net in graph.values()).items()))
