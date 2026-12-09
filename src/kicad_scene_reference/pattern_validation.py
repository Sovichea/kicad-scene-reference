"""Check serialized series-pattern endpoint identities against placement evidence."""

from __future__ import annotations


def validate_series_endpoints(pattern: dict, components: list[dict]) -> list[str]:
    """Reject a path unless its four named endpoints exist on the stated nets.

    This is a semantic consistency check, not a physical connectivity/DRC check.
    Multiple copper shapes with one pad number are allowed when the net agrees.
    """
    identity = pattern["id"]
    source = [m["reference"] for m in pattern["members"] if m["role"] == "source"]
    target = [m["reference"] for m in pattern["members"] if m["role"] == "target"]
    resistors = {m["reference"] for m in pattern["members"] if m["role"] == "series_resistor"}
    if (len(source) != 1 or len(target) != 1 or source == target
            or source[0] != pattern["anchor"]["reference"]):
        return [f"{identity}: invalid source/target roles"]
    by_ref = {c["reference"]: c for c in components}
    errors = []
    for path in pattern["nets"]:
        r = path["series_reference"]
        if (r not in resistors or r in (source[0], target[0])
                or path["series_input_pad"] == path["series_output_pad"]
                or not path["anchor_net"] or not path["name"]
                or path["anchor_net"] == path["name"]):
            errors.append(f"{identity}: {r}: invalid series topology")
            continue
        endpoints = (
            (source[0], path["anchor_pad"], path["anchor_net"]),
            (r, path["series_input_pad"], path["anchor_net"]),
            (r, path["series_output_pad"], path["name"]),
            (target[0], path["target_pad"], path["name"]),
        )
        for ref, number, net in endpoints:
            found = {p["net"] for p in by_ref.get(ref, {}).get("pads", []) if p["number"] == number}
            if found != {net}:
                errors.append(f"{identity}: {r}: {ref}.{number} not exclusively on {net}")
    return errors
