"""Compose canonical board, placement, routing, pattern and metric artifacts."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

from .constants import BOARD_SCHEMA, COORDINATE_SYSTEM
from .geometry import (
    geometry_to_dict,
    local_to_board,
    mm,
    point_distance_mm,
)
from .metrics import calculate_metrics
from .model import BoardData
from .nets import net_class_counts, net_graph, net_summary
from .pattern_validation import validate_series_endpoints
from .patterns import extract_patterns, pattern_summary
from .placement import board_frame_offset, placement_document, placement_summary
from .provenance import board_fingerprint, write_json
from .routing import routing_document
from .version import __version__

ARTIFACT_FILES = {
    "summary": "summary.json",
    "placement": "placement.json",
    "routing": "routing.json",
    "patterns": "patterns.json",
    "metrics": "metrics.json",
}


def _interface_families(board: BoardData, graph: dict) -> list[str]:
    net_text = " ".join(net.upper() for net in graph)
    part_text = " ".join(f"{part.footprint} {part.value}".upper() for part in board.parts)
    families = []
    checks = (
        ("USB", ("USB", "D+", "D-", "VBUS"), ()),
        ("Ethernet", ("ETH", "MDI", "PHY", "RGMII", "SGMII", "GBE", "RJ45", "MAGNETIC"), ("ETHERNET",)),
        ("SDRAM", ("SDRAM", "DDR", "DQ", "DQS"), ()),
        ("QSPI", ("QSPI", "QUADSPI", "QSPI_"), ()),
        ("CAN", ("CANH", "CANL", "CAN_"), ()),
        ("LCD", ("LCD", "RGB", "LTDC", "TMDS"), ()),
        ("Camera", ("CSI", "MIPI", "CAMERA"), ()),
        ("SDIO", ("SDIO", "SDMMC", "SD_CARD"), ()),
        ("PCIe", ("PCIE", "PCI_EXPRESS"), ()),
        ("HDMI", ("HDMI",), ("HDMI",)),
        ("Analog", ("ADC", "DAC", "OPAMP", "ANALOG", "VREF"), ()),
        ("FPGA", ("FPGA", "ICE40", "ECP5", "ARTIX", "ZYNQ"), ("FPGA", "ICE40", "ECP5", "ARTIX", "ZYNQ")),
        ("Power conversion", ("BUCK", "BOOST", "VIN", "VOUT", "REG"), ("BUCK", "BOOST", "CONVERTER", "REGULATOR", "LDO")),
    )
    for family, net_tokens, part_tokens in checks:
        if any(token in net_text for token in net_tokens) or any(token in part_text for token in part_tokens):
            families.append(family)
    rf_nets = any(token in net_text for token in ("RF", "RF_", "ANT", "ANT_", "SMA", "U.FL", "MMCX"))
    rf_parts = any(token in part_text for token in ("SMA", "U.FL", "MMCX"))
    if rf_nets or rf_parts:
        families.append("RF")
    return families


def _via_technology(routing: dict) -> dict:
    counts = Counter(via["type"] for via in routing["vias"])
    return {
        "through": counts.get("through", 0),
        "blind": counts.get("blind", 0),
        "buried": counts.get("buried", 0),
        "unknown": counts.get("unknown", 0),
        "minimum_drill_mm": min(
            (via["drill_mm"] for via in routing["vias"] if via["drill_mm"] > 0),
            default=None,
        ),
    }


def _board_summary(board: BoardData, source: dict, board_id: str, kind: str, placement: dict, routing: dict, patterns: list[dict], metrics: dict) -> dict:
    offset = board_frame_offset(board)
    source_bounds = list(board.outline.bounds) if board.outline is not None and not board.outline.is_empty else None
    canonical_bounds = [mm(source_bounds[0] + offset[0]), mm(source_bounds[1] + offset[1]),
                        mm(source_bounds[2] + offset[0]), mm(source_bounds[3] + offset[1])] if source_bounds else None
    components = placement["components"]
    fingerprint = board_fingerprint(components, canonical_bounds)
    graph = net_graph(board)
    interface_families = _interface_families(board, graph)
    status = "complete"
    if board.unsupported:
        status = "partial"
    elif board.approximations:
        status = "approximate"
    return {
        "schema": BOARD_SCHEMA,
        "id": board_id,
        "kind": kind,
        "tool_version": __version__,
        "source": source,
        "coordinate_system": {
            **COORDINATE_SYSTEM,
            "board_frame": "outline bounding-box minimum translated to (0, 0)",
            "frame_offset_mm": offset,
        },
        "board": {
            "source_format": board.source_format,
            "source_frame": board.source_frame,
            "source_bounds_mm": source_bounds,
            "bounds_mm": canonical_bounds,
            "frame_offset_mm": offset,
            "outline": geometry_to_dict(board.outline),
            "outline_closed": bool(board.outline_closed),
            "layers": list(board.layers),
            "copper_layers": list(board.copper_layers),
            "layer_count": len(board.copper_layers),
            "stackup": board.stackup,
            "thickness_mm": mm(board.thickness_mm),
            "material": board.material,
            "via_technology": _via_technology(routing),
        },
        "counts": {
            "components": len(components),
            "pads": sum(len(item["pads"]) for item in components),
            "nets": len(graph),
            "tracks": len(routing["tracks"]),
            "vias": len(routing["vias"]),
            "zones": len(routing["zones"]),
            "patterns": len(patterns),
        },
        "interfaces": interface_families,
        "net_classes": net_class_counts(graph),
        "components": placement_summary(placement)["components"],
        "nets": net_summary(graph),
        "pattern_summary": pattern_summary(patterns),
        "routing_summary": routing["summary"],
        "metrics_summary": {
            "board": metrics["board"],
            "groups": metrics["groups"],
            "reference_plane_proxy": metrics["reference_plane_proxy"],
        },
        "fingerprint": fingerprint,
        "extraction": {
            "status": status,
            "unsupported": list(board.unsupported),
            "approximations": list(board.approximations),
            "normalization": board.normalization,
            "conversion_report": board.conversion_report,
            "limitations": [
                "extraction preserves source evidence; it is not a manufacturing or electrical qualification",
                "body and courtyard geometry is projected from native footprint graphics",
                "ODB++ support is limited to validated feature types; unsupported records are reported",
            ],
        },
    }


def extract_board(board: BoardData, source: dict, board_id: str, *, kind: str = "reference") -> dict:
    placement = placement_document(board, board_id, source)
    routing = routing_document(board, board_id, source)
    patterns = extract_patterns(board, board_id, board_frame_offset(board))
    metrics = calculate_metrics(board, patterns)
    summary = _board_summary(board, source, board_id, kind, placement, routing, patterns, metrics)
    return {
        "summary": summary,
        "placement": placement,
        "routing": routing,
        "patterns": {
            "schema": "kicad-scene-reference-patterns/1",
            "board_id": board_id,
            "tool_version": __version__,
            "source": source,
            "patterns": patterns,
        },
        "metrics": {
            "schema": "kicad-scene-reference-metrics/1",
            "board_id": board_id,
            "tool_version": __version__,
            "source": source,
            **metrics,
        },
    }


def write_artifacts(artifacts: dict, output_dir: str | Path) -> dict:
    target = Path(output_dir)
    target.mkdir(parents=True, exist_ok=True)
    files = {}
    for key, filename in ARTIFACT_FILES.items():
        value = artifacts[key]
        path = target / filename
        write_json(path, value)
        files[key] = str(path)
    return {"status": "written", "directory": str(target), "files": files}


def load_artifacts(directory: str | Path) -> dict:
    root = Path(directory)
    return {
        key: json.loads((root / filename).read_text(encoding="utf-8"))
        for key, filename in ARTIFACT_FILES.items()
    }


def validate_artifacts(artifacts: dict, *, tolerance: float = 0.002) -> dict:
    summary = artifacts["summary"]
    placement = artifacts["placement"]
    routing = artifacts["routing"]
    patterns = artifacts["patterns"]
    metrics = artifacts["metrics"]
    errors = []
    warnings = []
    board_id = summary.get("id")
    for name, document in (("placement", placement), ("routing", routing), ("patterns", patterns), ("metrics", metrics)):
        if document.get("board_id") != board_id:
            errors.append(f"{name}: board_id mismatch")
    components = placement.get("components", [])
    refs = {item["reference"] for item in components}
    if len(refs) != len(components):
        errors.append("placement: duplicate component references")
    pad_count = sum(len(item["pads"]) for item in components)
    if pad_count != summary["counts"]["pads"]:
        errors.append("summary: pad count mismatch")
    if len(components) != summary["counts"]["components"]:
        errors.append("summary: component count mismatch")
    if len(routing["tracks"]) != summary["counts"]["tracks"]:
        errors.append("summary: track count mismatch")
    if len(routing["vias"]) != summary["counts"]["vias"]:
        errors.append("summary: via count mismatch")
    offsets = summary["coordinate_system"].get("frame_offset_mm", [0.0, 0.0])
    for component in components:
        origin = component["origin_mm"]
        angle = component["rotation_deg"]
        mirrored = component["mirrored"]
        for pad in component["pads"]:
            expected = local_to_board(tuple(pad["local_mm"]), tuple(origin), angle, mirrored)
            distance = point_distance_mm(expected, tuple(pad["at_mm"]))
            if distance > tolerance:
                errors.append(
                    f"{component['reference']}.{pad['number']}: local/global transform error {distance:.6f} mm"
                )
                break
    all_nets = {net["name"] for net in summary.get("nets", [])}
    for pattern in patterns.get("patterns", []):
        if pattern.get("kind") == "series_termination":
            errors.extend(validate_series_endpoints(pattern, components))
        for member in pattern.get("members", []):
            if member["reference"] not in refs:
                errors.append(f"{pattern['id']}: unknown member {member['reference']}")
        for net in pattern.get("routing", {}).get("nets", []):
            if net not in all_nets:
                warnings.append(f"{pattern['id']}: pattern net {net} not in board net summary")
        if pattern.get("anchor", {}).get("reference") not in refs:
            errors.append(f"{pattern['id']}: unknown anchor")
    for row in metrics.get("nets", {}).values():
        if row["route_stretch"] is not None and row["route_stretch"] < 0:
            errors.append(f"metrics: negative route stretch for {row['name']}")
    if summary["extraction"]["status"] == "partial":
        warnings.append("extraction is partial; unsupported source records are listed in the summary")
    return {
        "status": "pass" if not errors else "fail",
        "board_id": board_id,
        "errors": errors,
        "warnings": warnings,
        "counts": summary["counts"],
        "frame_offset_mm": offsets,
    }
