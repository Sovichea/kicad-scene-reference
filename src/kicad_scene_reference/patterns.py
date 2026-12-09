"""Deterministic functional-block and placement-pattern detection.

Patterns are derived from the actual electrical graph. Proximity alone never
creates a connection. Every record separates observed topology from inferred
engineering intent and keeps anchor-relative poses so a pattern can be adapted
to new footprints and pin assignments.
"""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from collections.abc import Iterable

from .constants import PATTERN_SCHEMA
from .geometry import (
    bbox_center,
    bbox_of_points,
    mm,
    normalize_angle,
    point_distance_mm,
    point_mm,
    rotate,
)
from .model import BoardData, PadData, PartData
from .nets import is_ground_net, is_power_net, net_class, track_length
from .provenance import slug
from .version import __version__

PASSIVE_PREFIXES = ("R", "C", "L", "D", "FB", "F", "Y", "X", "Q", "U", "J", "P", "CN", "SW")
USB_PAIR_PATTERNS = (
    ("D+", "D-"), ("DP", "DM"), ("USB_DP", "USB_DM"),
    ("TX+", "TX-"), ("RX+", "RX-"), ("MDI+", "MDI-"),
    ("USB2_DP", "USB2_DM"),
)


def _ref_prefix(reference: str) -> str:
    letters = []
    for char in reference:
        if char.isalpha():
            letters.append(char.upper())
        elif letters:
            break
    return "".join(letters)


def _is_capacitor(part: PartData) -> bool:
    return _ref_prefix(part.reference) == "C" and len(part.pads) >= 2


def _is_resistor(part: PartData) -> bool:
    return _ref_prefix(part.reference) == "R" and len(part.pads) == 2


def _is_inductor(part: PartData) -> bool:
    return _ref_prefix(part.reference) == "L" and len(part.pads) == 2


def _component_on_net(net_graph: dict, net: str, exclude: set[str] | None = None) -> list[str]:
    values = net_graph.get(net, {}).get("components", [])
    return [item for item in values if not exclude or item not in exclude]


def _pads_on_net(board: BoardData, net: str | None, exclude: set[str] | None = None) -> list[tuple[PartData, PadData]]:
    if not net:
        return []
    excluded = exclude or set()
    return [
        (part, pad) for part, pad in board.all_pads()
        if pad.net == net and part.reference not in excluded
    ]


def _common_prefix(names: Iterable[str]) -> str:
    values = [str(name) for name in names if name]
    if not values:
        return ""
    prefix = values[0]
    for value in values[1:]:
        index = 0
        while index < min(len(prefix), len(value)) and prefix[index] == value[index]:
            index += 1
        prefix = prefix[:index]
        if not prefix:
            break
    return prefix.rstrip("_-/ ")


def _pose(part: PartData, anchor: PartData, offset) -> dict:
    anchor_origin = (anchor.origin_mm[0] + offset[0], anchor.origin_mm[1] + offset[1])
    part_origin = (part.origin_mm[0] + offset[0], part.origin_mm[1] + offset[1])
    offset_anchor = rotate(
        (part_origin[0] - anchor_origin[0], part_origin[1] - anchor_origin[1]),
        -anchor.rotation_deg,
    )
    block_mirror = anchor.side == "B"
    offset_block = (offset_anchor[0], -offset_anchor[1]) if block_mirror else offset_anchor
    pad_offsets = {}
    pad_offsets_block = {}
    for pad in part.pads:
        pad_point = (pad.at_mm[0] + offset[0], pad.at_mm[1] + offset[1])
        local = rotate((pad_point[0] - anchor_origin[0], pad_point[1] - anchor_origin[1]), -anchor.rotation_deg)
        pad_offsets[pad.number] = point_mm(local)
        pad_offsets_block[pad.number] = point_mm((local[0], -local[1]) if block_mirror else local)
    return {
        "reference": part.reference,
        "role": "",
        "value": part.value,
        "footprint": part.footprint,
        "side": part.side,
        "side_relation": "same" if part.side == anchor.side else "opposite",
        "mirrored": bool(part.mirrored),
        "origin_mm": [mm(part_origin[0]), mm(part_origin[1])],
        "offset_anchor_mm": point_mm(offset_anchor),
        "offset_block_mm": point_mm(offset_block),
        "angle_delta_deg": normalize_angle(part.rotation_deg - anchor.rotation_deg),
        "pad_offsets_anchor_mm": pad_offsets,
        "pad_offsets_block_mm": pad_offsets_block,
    }


def _routing_for_nets(board: BoardData, nets: Iterable[str]) -> dict:
    names = sorted({name for name in nets if name})
    tracks = [track for track in board.tracks if track.net in names]
    vias = [via for via in board.vias if via.net in names]
    widths = Counter(round(track.width_mm, 6) for track in tracks)
    lengths = defaultdict(float)
    for track in tracks:
        lengths[track.net] += track_length(track)
    return {
        "nets": names,
        "track_count": len(tracks),
        "track_length_mm": round(sum(lengths.values()), 4),
        "length_by_net_mm": {key: round(value, 4) for key, value in sorted(lengths.items())},
        "via_count": len(vias),
        "layers": sorted({track.layer for track in tracks}),
        "widths_mm": [[value, count] for value, count in sorted(widths.items())],
    }


def _base(board_id: str, kind: str, key: str, label: str, anchor: PartData, offset, confidence: str, evidence: dict) -> dict:
    anchor_origin = (anchor.origin_mm[0] + offset[0], anchor.origin_mm[1] + offset[1])
    return {
        "schema": PATTERN_SCHEMA,
        "id": f"{board_id}:{kind}:{slug(key, 'pattern')}",
        "board_id": board_id,
        "kind": kind,
        "label": label,
        "confidence": confidence,
        "tool_version": __version__,
        "anchor": {
            "reference": anchor.reference,
            "role": "anchor",
            "origin_mm": [mm(anchor_origin[0]), mm(anchor_origin[1])],
            "rotation_deg": normalize_angle(anchor.rotation_deg),
            "side": anchor.side,
            "mirrored": bool(anchor.mirrored),
            "footprint": anchor.footprint,
            "value": anchor.value,
        },
        "placement_frame": {
            "name": "anchor_local",
            "anchor": anchor.reference,
            "anchor_side": anchor.side,
            "block_mirrored": anchor.side == "B",
            "note": (
                "offset_anchor_mm is in the top-view anchor frame; offset_block_mm "
                "additionally mirrors Y when the anchor is on the back side"
            ),
        },
        "members": [],
        "nets": [],
        "routing": {},
        "constraints": {},
        "evidence": evidence,
        "inferred_intent": [],
    }


def _member(part: PartData, anchor: PartData, offset, role: str) -> dict:
    pose = _pose(part, anchor, offset)
    pose["role"] = role
    return pose


def _nearest_pad(pads: list[tuple[PartData, PadData]], point: tuple[float, float]) -> tuple[PartData, PadData] | None:
    if not pads:
        return None
    return min(pads, key=lambda item: point_distance_mm(item[1].at_mm, point))


def _nearest_via(board: BoardData, net: str | None, point: tuple[float, float]):
    if not net:
        return None
    candidates = [via for via in board.vias if via.net == net]
    return min(candidates, key=lambda via: point_distance_mm(via.at_mm, point)) if candidates else None


def _series_termination(board: BoardData, graph: dict, board_id: str, offset) -> list[dict]:
    parts = {part.reference: part for part in board.parts}
    groups = defaultdict(list)
    for part in board.parts:
        if not _is_resistor(part):
            continue
        nets = [pad.net for pad in part.pads if pad.net]
        if len(set(nets)) != 2:
            continue
        first, second = nets
        if is_ground_net(first) or is_ground_net(second):
            continue
        if is_power_net(first) or is_power_net(second):
            continue
        for anchor_net, target_net in ((first, second), (second, first)):
            for anchor_ref in _component_on_net(graph, anchor_net, {part.reference}):
                anchor = parts.get(anchor_ref)
                if anchor is None or len(anchor.pads) < 8:
                    continue
                for target_ref in _component_on_net(graph, target_net, {part.reference, anchor_ref}):
                    target = parts.get(target_ref)
                    if target is None or len(target.pads) < 8:
                        continue
                    if len(anchor.pads) < len(target.pads):
                        continue
                    if len(anchor.pads) == len(target.pads) and anchor_ref > target_ref:
                        continue
                    anchor_pad = _nearest_pad(
                        [(anchor, pad) for pad in anchor.pads if pad.net == anchor_net],
                        part.origin_mm,
                    )
                    target_pad = _nearest_pad(
                        [(target, pad) for pad in target.pads if pad.net == target_net],
                        part.origin_mm,
                    )
                    if anchor_pad is None or target_pad is None:
                        continue
                    key = (anchor_ref, target_ref, part.value.strip().upper())
                    groups[key].append({
                        "resistor": part,
                        "anchor_net": anchor_net,
                        "target_net": target_net,
                        "anchor_pad": anchor_pad[1],
                        "target_pad": target_pad[1],
                    })
    patterns = []
    for (anchor_ref, target_ref, value), entries in sorted(groups.items()):
        anchor = parts[anchor_ref]
        target = parts[target_ref]
        entries.sort(key=lambda item: (item["target_net"], item["resistor"].reference))
        # Keep only one entry per resistor/target net pair.
        unique = []
        seen = set()
        for entry in entries:
            key = (entry["resistor"].reference, entry["target_net"])
            if key not in seen:
                seen.add(key)
                unique.append(entry)
        if not unique:
            continue
        target_text = f"{target.footprint} {target.value}".upper()
        memory_hint = any(token in target_text for token in ("SDRAM", "DDR", "RAM", "FLASH", "FPGA", "MEMORY"))
        net_hint = any(
            any(token in str(entry["target_net"]).upper() for token in ("SDRAM", "DDR", "QSPI", "ADDR", "DATA", "DQ", "DQS"))
            for entry in unique
        )
        if len(unique) < 2 and not memory_hint and not net_hint:
            continue
        prefixes = _common_prefix(entry["target_net"] for entry in unique)
        label = f"{anchor_ref} to {target_ref} series termination"
        if prefixes:
            label += f" ({prefixes} bus)"
        evidence = {
            "method": "electrical_net_graph",
            "facts": [
                f"{len(unique)} two-pad resistors directly bridge {anchor_ref} and {target_ref} nets",
                f"resistor value group: {value or 'unspecified'}",
            ],
            "limitations": [
                "series elements may be omitted if the source design uses a different termination topology",
                "straight-line distances are not routed lengths",
            ],
        }
        pattern = _base(
            board_id, "series_termination",
            f"{anchor_ref}-{target_ref}-{value}", label, anchor, offset,
            "high" if len(unique) >= 3 else "medium", evidence,
        )
        pattern["members"] = [_member(anchor, anchor, offset, "source")]
        pattern["members"].extend(_member(entry["resistor"], anchor, offset, "series_resistor") for entry in unique)
        pattern["members"].append(_member(target, anchor, offset, "target"))
        pattern["nets"] = [
            {
                "name": entry["target_net"],
                "anchor_net": entry["anchor_net"],
                "anchor_pad": entry["anchor_pad"].number,
                "series_reference": entry["resistor"].reference,
                "series_value": entry["resistor"].value,
                "series_input_pad": next((pad.number for pad in entry["resistor"].pads if pad.net == entry["anchor_net"]), ""),
                "series_output_pad": next((pad.number for pad in entry["resistor"].pads if pad.net == entry["target_net"]), ""),
                "target_pad": entry["target_pad"].number,
                "anchor_to_series_mm": point_distance_mm(entry["anchor_pad"].at_mm, entry["resistor"].origin_mm),
                "series_to_target_mm": point_distance_mm(entry["resistor"].origin_mm, entry["target_pad"].at_mm),
                "topology": "series",
            }
            for entry in unique
        ]
        pattern["routing"] = _routing_for_nets(board, [entry["target_net"] for entry in unique])
        distances = [entry["anchor_to_series_mm"] for entry in pattern["nets"]]
        pattern["constraints"] = {
            "observed": {
                "resistor_bank_bbox_mm": bbox_of_points([
                    (entry["resistor"].origin_mm[0] + offset[0], entry["resistor"].origin_mm[1] + offset[1])
                    for entry in unique
                ]),
                "max_anchor_to_series_mm": max(distances) if distances else None,
                "side_relation": "same" if all(entry["resistor"].side == anchor.side for entry in unique) else "mixed",
            },
            "inferred": [
                "resistors are grouped as a termination bank because they share the same source, target and value",
                "placement and routing are a reference, not a requirement for a different stackup or driver",
            ],
        }
        patterns.append(pattern)
    return patterns


def _decoupling(board: BoardData, graph: dict, board_id: str, offset) -> list[dict]:
    parts = {part.reference: part for part in board.parts}
    groups = defaultdict(list)
    for part in board.parts:
        if not _is_capacitor(part):
            continue
        pads = [pad for pad in part.pads if pad.net]
        if len(pads) != 2:
            continue
        nets = [pad.net for pad in pads]
        ground = next((net for net in nets if is_ground_net(net)), None)
        power = next((net for net in nets if net != ground and is_power_net(net)), None)
        if not ground or not power:
            continue
        candidates = []
        for target_ref in _component_on_net(graph, power, {part.reference}):
            target = parts.get(target_ref)
            if target is None or len(target.pads) < 4:
                continue
            target_pads = [(target, pad) for pad in target.pads if pad.net == power]
            target_pad = _nearest_pad(target_pads, part.origin_mm)
            if target_pad is None:
                continue
            candidates.append((point_distance_mm(target_pad[1].at_mm, part.origin_mm), target, target_pad[1]))
        if not candidates:
            continue
        candidates.sort(key=lambda item: (item[0], item[1].reference))
        distance, target, target_pad = candidates[0]
        groups[(target.reference, power, ground)].append({
            "capacitor": part,
            "power_net": power,
            "ground_net": ground,
            "target_power_pad": target_pad,
            "distance_mm": distance,
        })
    patterns = []
    for (target_ref, power, ground), entries in sorted(groups.items()):
        target = parts[target_ref]
        entries.sort(key=lambda item: item["capacitor"].reference)
        backside = any(entry["capacitor"].side != target.side for entry in entries)
        bga = "BGA" in target.footprint.upper() or len(target.pads) >= 100
        kind = "bga_backside_decoupling" if bga and backside else "decoupling"
        label = f"{target_ref} {power}/{ground} decoupling"
        if kind == "bga_backside_decoupling":
            label = f"{target_ref} backside BGA decoupling"
        evidence = {
            "method": "electrical_net_graph_and_proximity",
            "facts": [
                f"{len(entries)} capacitors connect {power} to {ground} near {target_ref}",
                "target power pin is selected by the shortest capacitor-to-pad distance",
            ],
            "limitations": [
                "loop perimeter is inferred from pad and via geometry, not measured current loop",
                "capacitor value and dielectric are source data, not a recommendation",
            ],
        }
        pattern = _base(board_id, kind, f"{target_ref}-{power}-{ground}", label, target, offset,
                        "high" if len(entries) >= 2 else "medium", evidence)
        pattern["members"] = [_member(target, target, offset, "decoupled_component")]
        pattern["members"].extend(_member(entry["capacitor"], target, offset, "decoupling_capacitor") for entry in entries)
        loop_rows = []
        for entry in entries:
            cap = entry["capacitor"]
            cap_pads = [pad for pad in cap.pads if pad.net]
            cap_power = next((pad for pad in cap_pads if pad.net == power), None)
            cap_ground = next((pad for pad in cap_pads if pad.net == ground), None)
            ground_via = _nearest_via(board, ground, cap_ground.at_mm if cap_ground else cap.origin_mm)
            points = [entry["target_power_pad"].at_mm]
            if cap_power:
                points.append(cap_power.at_mm)
            if cap_ground:
                points.append(cap_ground.at_mm)
            if ground_via:
                points.append(ground_via.at_mm)
                return_path = "via"
            else:
                return_rows = [(part, pad) for part, pad in _pads_on_net(board, ground)]
                return_pad = _nearest_pad(return_rows, cap_ground.at_mm if cap_ground else cap.origin_mm)
                if return_pad:
                    points.append(return_pad[1].at_mm)
                return_path = "pad" if return_pad else "unknown"
            perimeter = sum(math.dist(points[i], points[i + 1]) for i in range(len(points) - 1)) if len(points) > 1 else None
            loop_rows.append({
                "capacitor": cap.reference,
                "capacitor_value": cap.value,
                "side": cap.side,
                "power_net": power,
                "ground_net": ground,
                "target_power_pad": entry["target_power_pad"].number,
                "target_to_capacitor_mm": entry["distance_mm"],
                "return_path": return_path,
                "return_via": ground_via.id if ground_via else None,
                "loop_perimeter_mm": round(perimeter, 4) if perimeter is not None else None,
            })
        pattern["nets"] = loop_rows
        pattern["routing"] = _routing_for_nets(board, [power])
        pattern["routing"]["ground_net"] = ground
        pattern["routing"]["return_via_count"] = len({row["return_via"] for row in loop_rows if row.get("return_via")})
        pattern["constraints"] = {
            "observed": {
                "capacitor_count": len(entries),
                "backside_capacitors": sum(entry["capacitor"].side != target.side for entry in entries),
                "max_target_to_capacitor_mm": max(entry["distance_mm"] for entry in entries),
            },
            "inferred": [
                "capacitors are associated with the nearest power pin on the same net",
                "the return path should be verified against the actual plane and via arrangement",
            ],
        }
        patterns.append(pattern)
    return patterns


def _crystal(board: BoardData, graph: dict, board_id: str, offset) -> list[dict]:
    parts = {part.reference: part for part in board.parts}
    patterns = []
    for crystal in board.parts:
        prefix = _ref_prefix(crystal.reference)
        text = f"{crystal.value} {crystal.footprint}".upper()
        if prefix not in ("Y", "X") and "CRYSTAL" not in text and "RESONATOR" not in text:
            continue
        active_pads = [pad for pad in crystal.pads if pad.net and not is_ground_net(pad.net)]
        nets = sorted({pad.net for pad in active_pads})
        if len(nets) < 2:
            continue
        common_mcu = None
        for ref in _component_on_net(graph, nets[0]):
            mcu = parts.get(ref)
            if mcu is None or len(mcu.pads) < 8 or ref == crystal.reference:
                continue
            if (all(ref in graph.get(net, {}).get("components", []) for net in nets)
                    and (common_mcu is None or len(mcu.pads) > len(common_mcu.pads))):
                common_mcu = mcu
        if common_mcu is None:
            continue
        load_caps = []
        for net in nets:
            for ref in _component_on_net(graph, net, {common_mcu.reference, crystal.reference}):
                cap = parts.get(ref)
                if cap is None or not _is_capacitor(cap):
                    continue
                other = [pad.net for pad in cap.pads if pad.net and pad.net != net]
                if any(is_ground_net(value) for value in other):
                    load_caps.append((net, cap))
        evidence = {
            "method": "electrical_net_graph",
            "facts": [
                f"crystal {crystal.reference} shares {len(nets)} active nets with {common_mcu.reference}",
                f"{len(load_caps)} load capacitors with ground return were observed",
            ],
            "limitations": [
                "load capacitor values and crystal specifications must be checked against the device datasheet",
                "oscillator-internal variants do not use this topology",
            ],
        }
        pattern = _base(board_id, "crystal_oscillator", f"{common_mcu.reference}-{crystal.reference}",
                        f"{common_mcu.reference} crystal {crystal.reference}", common_mcu, offset,
                        "high" if len(load_caps) >= 2 else "medium", evidence)
        pattern["members"] = [
            _member(common_mcu, common_mcu, offset, "oscillator"),
            _member(crystal, common_mcu, offset, "crystal"),
        ]
        pattern["members"].extend(_member(cap, common_mcu, offset, "load_capacitor") for _, cap in load_caps)
        pattern["nets"] = []
        for net in nets:
            mcu_pad = _nearest_pad([(common_mcu, pad) for pad in common_mcu.pads if pad.net == net], crystal.origin_mm)
            crystal_pad = _nearest_pad([(crystal, pad) for pad in crystal.pads if pad.net == net], common_mcu.origin_mm)
            pattern["nets"].append({
                "name": net,
                "oscillator_pad": mcu_pad[1].number if mcu_pad else "",
                "crystal_pad": crystal_pad[1].number if crystal_pad else "",
                "load_capacitors": [cap.reference for cap_net, cap in load_caps if cap_net == net],
            })
        pattern["routing"] = _routing_for_nets(board, nets)
        pattern["constraints"] = {
            "observed": {
                "crystal_to_oscillator_mm": point_distance_mm(crystal.origin_mm, common_mcu.origin_mm),
                "load_capacitor_count": len(load_caps),
                "side_relation": "same" if all(cap.side == common_mcu.side for _, cap in load_caps) else "mixed",
            },
            "inferred": [
                "short crystal-to-oscillator and load-capacitor-to-ground loops are preferred",
                "guard and return-path requirements depend on the oscillator and stackup",
            ],
        }
        patterns.append(pattern)
    return patterns


def _usb_interfaces(board: BoardData, graph: dict, board_id: str, offset) -> list[dict]:
    parts = {part.reference: part for part in board.parts}
    net_names = set(graph)
    pairs = []
    for positive, negative in USB_PAIR_PATTERNS:
        pos = [name for name in net_names if positive in name.upper() and negative not in name.upper()]
        neg = [name for name in net_names if negative in name.upper()]
        for p in pos:
            for n in neg:
                if p.upper().replace(positive, "") == n.upper().replace(negative, ""):
                    pairs.append((p, n))
    groups = defaultdict(list)
    for positive, negative in pairs:
        pos_comps = set(_component_on_net(graph, positive))
        neg_comps = set(_component_on_net(graph, negative))
        common = pos_comps & neg_comps
        connectors = [ref for ref in common if _ref_prefix(ref) in ("J", "P", "CN", "CON")]
        controllers = [ref for ref in common if _ref_prefix(ref) in ("U", "IC")]
        for connector_ref in connectors:
            for controller_ref in controllers:
                intermediates = sorted((pos_comps | neg_comps) - {connector_ref, controller_ref})
                if intermediates:
                    groups[(connector_ref, controller_ref)].append((positive, negative, intermediates))
    patterns = []
    for (connector_ref, controller_ref), rows in sorted(groups.items()):
        connector = parts.get(connector_ref)
        controller = parts.get(controller_ref)
        if connector is None or controller is None:
            continue
        nets = sorted({net for row in rows for net in row[:2]})
        intermediates = sorted({ref for row in rows for ref in row[2]})
        evidence = {
            "method": "electrical_net_graph_and_net_name",
            "facts": [
                f"{connector_ref} and {controller_ref} share differential nets {', '.join(nets)}",
                f"intermediate components: {', '.join(intermediates) or 'none'}",
            ],
            "limitations": [
                "differential impedance, pair skew and ESD protection are not inferred from names",
                "connector and controller roles are inferred from reference prefix and shared nets",
            ],
        }
        pattern = _base(board_id, "usb_interface", f"{connector_ref}-{controller_ref}",
                        f"{connector_ref} to {controller_ref} differential interface",
                        connector, offset, "high" if len(nets) >= 2 else "medium", evidence)
        pattern["members"] = [
            _member(connector, connector, offset, "connector"),
            _member(controller, connector, offset, "controller"),
        ]
        pattern["members"].extend(_member(parts[ref], connector, offset, "protection_or_series") for ref in intermediates if ref in parts)
        pattern["nets"] = [
            {
                "name": net,
                "class": net_class(net, len(graph.get(net, {}).get("pads", []))),
                "pads": graph.get(net, {}).get("pads", []),
                "routed_length_mm": graph.get(net, {}).get("routed_length_mm", 0.0),
                "via_count": graph.get(net, {}).get("via_count", 0),
            }
            for net in nets
        ]
        pattern["routing"] = _routing_for_nets(board, nets)
        pattern["constraints"] = {
            "observed": {
                "connector_to_controller_mm": point_distance_mm(connector.origin_mm, controller.origin_mm),
                "intermediate_count": len(intermediates),
            },
            "inferred": [
                "differential pairs should be routed together with a continuous reference plane",
                "ESD and series elements are placed between connector and controller when observed",
            ],
        }
        patterns.append(pattern)
    return patterns


def _power_converters(board: BoardData, graph: dict, board_id: str, offset) -> list[dict]:
    parts = {part.reference: part for part in board.parts}
    patterns = []
    for inductor in board.parts:
        if not _is_inductor(inductor):
            continue
        nets = [pad.net for pad in inductor.pads if pad.net]
        if len(set(nets)) != 2:
            continue
        first, second = nets
        switch_hint = any(token in f"{first} {second}".upper() for token in ("SW", "LX", "PHASE", "PH"))
        for switch_net, output_net in ((first, second), (second, first)):
            controllers = []
            for ref in _component_on_net(graph, switch_net, {inductor.reference}):
                candidate = parts.get(ref)
                if candidate is None or len(candidate.pads) < 3:
                    continue
                text = f"{candidate.value} {candidate.footprint}".upper()
                if _ref_prefix(ref) in ("U", "IC", "Q") or switch_hint or any(token in text for token in ("REG", "BUCK", "BOOST", "CONVERTER", "LDO")):
                    controllers.append(candidate)
            if not controllers:
                continue
            controllers.sort(key=lambda item: (-len(item.pads), item.reference))
            controller = controllers[0]
            output_components = _component_on_net(graph, output_net, {inductor.reference})
            input_caps = []
            for ref in _component_on_net(graph, switch_net):
                cap = parts.get(ref)
                if cap and _is_capacitor(cap) and any(is_ground_net(pad.net) for pad in cap.pads):
                    input_caps.append(cap)
            output_caps = []
            for ref in output_components:
                cap = parts.get(ref)
                if cap and _is_capacitor(cap) and any(is_ground_net(pad.net) for pad in cap.pads):
                    output_caps.append(cap)
            feedback = []
            for ref in output_components:
                resistor = parts.get(ref)
                if resistor and _is_resistor(resistor):
                    feedback.append(resistor)
            if not output_caps and not feedback:
                continue
            if not switch_hint and not any(token in f"{controller.value} {controller.footprint}".upper() for token in ("REG", "BUCK", "BOOST", "CONVERTER")):
                continue
            evidence = {
                "method": "electrical_net_graph_and_component_role",
                "facts": [
                    f"inductor {inductor.reference} connects {controller.reference} switch node to {output_net}",
                    f"input capacitors: {', '.join(cap.reference for cap in input_caps) or 'none'}",
                    f"output capacitors: {', '.join(cap.reference for cap in output_caps) or 'none'}",
                ],
                "limitations": [
                    "converter topology and compensation are inferred from reference prefixes, values and nets",
                    "loop area and current density are not qualified",
                ],
            }
            pattern = _base(board_id, "power_converter", f"{controller.reference}-{inductor.reference}",
                            f"{controller.reference} switching converter", controller, offset,
                            "medium", evidence)
            pattern["members"] = [
                _member(controller, controller, offset, "regulator"),
                _member(inductor, controller, offset, "inductor"),
            ]
            pattern["members"].extend(_member(cap, controller, offset, "input_capacitor") for cap in input_caps)
            pattern["members"].extend(_member(cap, controller, offset, "output_capacitor") for cap in output_caps)
            pattern["members"].extend(_member(res, controller, offset, "feedback_or_output_resistor") for res in feedback)
            pattern["nets"] = [
                {"name": switch_net, "role": "switch_or_input"},
                {"name": output_net, "role": "output"},
            ]
            pattern["routing"] = _routing_for_nets(board, [switch_net, output_net])
            pattern["constraints"] = {
                "observed": {
                    "controller_to_inductor_mm": point_distance_mm(controller.origin_mm, inductor.origin_mm),
                    "inductor_to_output_cap_mm": min(
                        (point_distance_mm(inductor.origin_mm, cap.origin_mm) for cap in output_caps),
                        default=None,
                    ),
                },
                "inferred": [
                    "input capacitor, switch, inductor and output capacitor form the critical high-di/dt loop",
                    "the observed geometry is a reference, not a validated thermal or EMC design",
                ],
            }
            patterns.append(pattern)
    return patterns


def _connector_edges(board: BoardData, board_id: str, offset) -> list[dict]:
    if board.outline is None or board.outline.is_empty:
        return []
    bounds = board.outline.bounds
    groups = defaultdict(list)
    for part in board.parts:
        if _ref_prefix(part.reference) not in ("J", "P", "CN", "CON"):
            continue
        bbox = part.body_board_bbox_mm or bbox_of_points([pad.at_mm for pad in part.pads])
        if not bbox:
            continue
        cx, cy = bbox_center(bbox)
        distances = {
            "left": cx - bounds[0],
            "right": bounds[2] - cx,
            "top": cy - bounds[1],
            "bottom": bounds[3] - cy,
        }
        edge = min(distances, key=distances.get)
        groups[edge].append((part, distances[edge]))
    patterns = []
    for edge, rows in sorted(groups.items()):
        rows.sort(key=lambda item: item[0].reference)
        anchor = rows[0][0]
        evidence = {
            "method": "mechanical_body_bbox_and_board_outline",
            "facts": [f"{len(rows)} connectors are nearest to the {edge} board edge"],
            "limitations": ["edge distance uses the body/package bounding box, not the exact mechanical envelope"],
        }
        pattern = _base(board_id, "connector_edge", edge, f"{edge.title()} edge connector arrangement",
                        anchor, offset, "high" if max(item[1] for item in rows) <= 2.0 else "medium", evidence)
        pattern["members"] = [_member(part, anchor, offset, "edge_connector") for part, _ in rows]
        pattern["nets"] = []
        pattern["constraints"] = {
            "observed": {
                "edge": edge,
                "connectors": [
                    {
                        "reference": part.reference,
                        "distance_to_edge_mm": round(distance, 4),
                        "side": part.side,
                    }
                    for part, distance in rows
                ],
            },
            "inferred": ["connector arrangement is a mechanical reference; enclosure and cable access are not verified"],
        }
        patterns.append(pattern)
    return patterns


def extract_patterns(board: BoardData, board_id: str, offset: list[float] | None = None) -> list[dict]:
    offset = offset or [0.0, 0.0]
    from .nets import net_graph

    graph = net_graph(board)
    patterns = []
    patterns.extend(_series_termination(board, graph, board_id, offset))
    patterns.extend(_decoupling(board, graph, board_id, offset))
    patterns.extend(_crystal(board, graph, board_id, offset))
    patterns.extend(_usb_interfaces(board, graph, board_id, offset))
    patterns.extend(_power_converters(board, graph, board_id, offset))
    patterns.extend(_connector_edges(board, board_id, offset))
    patterns.sort(key=lambda item: (item["kind"], item["id"]))
    return patterns


def pattern_summary(patterns: list[dict]) -> list[dict]:
    return [
        {
            "id": item["id"],
            "kind": item["kind"],
            "label": item["label"],
            "confidence": item["confidence"],
            "anchor": item["anchor"]["reference"],
            "member_count": len(item["members"]),
            "net_count": len(item["nets"]),
        }
        for item in patterns
    ]
