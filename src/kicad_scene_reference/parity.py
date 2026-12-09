"""Independent conversion-parity checks between native and manufacturing views."""

from __future__ import annotations

from collections import defaultdict

from .geometry import point_distance_mm

SYNTHETIC_PREFIXES = ("UNNAMED", "MH", "FID", "REF**", "MOUNTINGHOLE")


def _is_synthetic(reference: str) -> bool:
    return not reference or reference.upper().startswith(SYNTHETIC_PREFIXES)


def _angle_difference(first: float, second: float) -> float:
    return abs((float(first) - float(second) + 180.0) % 360.0 - 180.0)


def compare_placement(native: dict, converted: dict, *, position_tolerance: float = 0.02, angle_tolerance: float = 0.1) -> dict:
    first = {item["reference"]: item for item in native["components"]}
    second = {item["reference"]: item for item in converted["components"]}
    matched = sorted(set(first) & set(second))
    missing = sorted(set(first) - set(second))
    extra = sorted(set(second) - set(first))
    origin_mismatches = []
    angle_mismatches = []
    side_mismatches = []
    pad_position_mismatches = []
    pad_net_mismatches = []
    pad_missing = []
    pad_layer_mismatches = []
    pads_compared = 0
    for reference in matched:
        left = first[reference]
        right = second[reference]
        distance = point_distance_mm(left["origin_mm"], right["origin_mm"])
        if distance > position_tolerance:
            origin_mismatches.append({"reference": reference, "distance_mm": distance,
                                      "native": left["origin_mm"], "converted": right["origin_mm"]})
        if _angle_difference(left["rotation_deg"], right["rotation_deg"]) > angle_tolerance:
            angle_mismatches.append({"reference": reference, "native": left["rotation_deg"],
                                     "converted": right["rotation_deg"]})
        if left["side"] != right["side"]:
            side_mismatches.append({"reference": reference, "native": left["side"], "converted": right["side"]})
        right_pads = {pad["number"]: pad for pad in right["pads"]}
        for pad in left["pads"]:
            other = right_pads.get(pad["number"])
            if other is None:
                pad_missing.append({"reference": reference, "pad": pad["number"]})
                continue
            pads_compared += 1
            distance = point_distance_mm(pad["at_mm"], other["at_mm"])
            if distance > position_tolerance:
                pad_position_mismatches.append({
                    "reference": reference, "pad": pad["number"], "distance_mm": distance,
                    "native": pad["at_mm"], "converted": other["at_mm"],
                })
            if pad.get("net") != other.get("net"):
                pad_net_mismatches.append({
                    "reference": reference, "pad": pad["number"],
                    "native": pad.get("net"), "converted": other.get("net"),
                })
            if tuple(pad.get("layers", [])) != tuple(other.get("layers", [])):
                pad_layer_mismatches.append({
                    "reference": reference, "pad": pad["number"],
                    "native": pad.get("layers"), "converted": other.get("layers"),
                })
    blocking_missing = [item for item in missing if not _is_synthetic(item)]
    blocking_extra = [item for item in extra if not _is_synthetic(item)]
    status = "pass"
    if blocking_missing or blocking_extra or side_mismatches:
        status = "fail"
    elif origin_mismatches or angle_mismatches or pad_position_mismatches or pad_net_mismatches or pad_missing:
        status = "fail" if (
            len(origin_mismatches) > max(2, len(matched) // 50)
            or len(pad_position_mismatches) > max(4, pads_compared // 50)
            or len(pad_net_mismatches) > max(2, pads_compared // 100)
        ) else "pass_with_warnings"
    return {
        "status": status,
        "components": {
            "native": len(first),
            "converted": len(second),
            "matched": len(matched),
            "missing": missing,
            "missing_non_synthetic": blocking_missing,
            "extra": extra,
            "extra_non_synthetic": blocking_extra,
            "origin_mismatches": origin_mismatches,
            "angle_mismatches": angle_mismatches,
            "side_mismatches": side_mismatches,
        },
        "pads": {
            "compared": pads_compared,
            "missing": pad_missing,
            "position_mismatches": pad_position_mismatches,
            "net_mismatches": pad_net_mismatches,
            "layer_mismatches": pad_layer_mismatches,
        },
        "tolerances": {"position_mm": position_tolerance, "angle_deg": angle_tolerance},
    }


def compare_routing(native: dict, converted: dict, *, length_tolerance_mm: float = 1.0, via_tolerance: int = 1) -> dict:
    def net_lengths(document):
        result = defaultdict(float)
        for track in document.get("tracks", []):
            if track.get("net"):
                result[track["net"]] += track.get("length_mm", 0.0)
        return result

    first = net_lengths(native)
    second = net_lengths(converted)
    shared = sorted(set(first) & set(second))
    differences = []
    for net in shared:
        difference = abs(first[net] - second[net])
        if difference > length_tolerance_mm:
            differences.append({"net": net, "native_mm": round(first[net], 4),
                                "converted_mm": round(second[net], 4), "difference_mm": round(difference, 4)})
    native_vias = len(native.get("vias", []))
    converted_vias = len(converted.get("vias", []))
    native_tracks = len(native.get("tracks", []))
    converted_tracks = len(converted.get("tracks", []))
    status = "pass"
    if abs(native_vias - converted_vias) > via_tolerance:
        status = "fail"
    elif differences:
        status = "pass_with_warnings"
    return {
        "status": status,
        "nets_compared": len(shared),
        "net_length_mismatches": differences,
        "vias": {"native": native_vias, "converted": converted_vias},
        "tracks": {"native": native_tracks, "converted": converted_tracks,
                   "converted_graphics": len(converted.get("graphics", []))},
        "tolerances": {"net_length_mm": length_tolerance_mm, "via_count": via_tolerance},
    }


def compare_artifacts(native: dict, converted: dict) -> dict:
    placement = compare_placement(native["placement"], converted["placement"])
    routing = compare_routing(native["routing"], converted["routing"])
    status = "pass"
    if "fail" in (placement["status"], routing["status"]):
        status = "fail"
    elif "pass_with_warnings" in (placement["status"], routing["status"]):
        status = "pass_with_warnings"
    return {"status": status, "placement": placement, "routing": routing}
