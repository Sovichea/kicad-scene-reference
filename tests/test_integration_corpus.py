"""Optional integration checks against a local source cache.

Set KICAD_REFERENCE_CACHE to the directory containing the downloaded KiCad
boards. Set KICAD_CLI to the KiCad CLI executable when it is not on PATH.
These tests are skipped in an isolated checkout without vendor sources.
"""

from __future__ import annotations

import os
import shutil
import zipfile
from pathlib import Path

import pytest

from kicad_scene_reference.acquisition import (
    convert_to_kicad,
    load_registry,
    source_provenance,
    sources_by_id,
)
from kicad_scene_reference.extract import extract_board, validate_artifacts
from kicad_scene_reference.importers.kicad import load_kicad_board
from kicad_scene_reference.importers.odbpp import load_odb_board
from kicad_scene_reference.parity import compare_artifacts

CACHE = Path(os.environ.get("KICAD_REFERENCE_CACHE", ""))
KICAD_CLI = os.environ.get("KICAD_CLI", "kicad-cli")
pytestmark = pytest.mark.skipif(not CACHE.is_dir(), reason="KICAD_REFERENCE_CACHE is not configured")


def _source(source_id: str) -> dict:
    return sources_by_id(load_registry())[source_id]


def _provenance(source: dict) -> dict:
    return source_provenance(source, {"sha256": source.get("sha256"), "size_bytes": source.get("size_bytes")})


def test_ice40_native_and_odb_parity(tmp_path):
    native_path = CACHE / "ice40.kicad_pcb"
    if not native_path.exists():
        pytest.skip("ice40 board is not cached")
    cli = shutil.which(KICAD_CLI) or (KICAD_CLI if Path(KICAD_CLI).exists() else None)
    if cli is None:
        pytest.skip("KiCad CLI is not available")
    source = _source("olimex-ice40hx1k-evb")
    provenance = _provenance(source)
    native_artifacts = extract_board(load_kicad_board(native_path), provenance, source["board_id"])
    assert validate_artifacts(native_artifacts)["status"] == "pass"
    odb_path = tmp_path / "ice40-odb"
    import subprocess
    subprocess.run([str(cli), "pcb", "export", "odb", "-o", str(odb_path), str(native_path)],
                   check=True, capture_output=True, text=True)
    odb_artifacts = extract_board(load_odb_board(odb_path), provenance, source["board_id"])
    assert validate_artifacts(odb_artifacts)["status"] == "pass"
    parity = compare_artifacts(native_artifacts, odb_artifacts)
    assert parity["status"] in ("pass", "pass_with_warnings")
    assert not parity["placement"]["components"]["origin_mismatches"]
    assert not parity["placement"]["components"]["angle_mismatches"]
    assert not parity["placement"]["components"]["side_mismatches"]
    assert not parity["placement"]["pads"]["net_mismatches"]
    assert parity["routing"]["vias"]["native"] == parity["routing"]["vias"]["converted"]


def test_uno_eagle_conversion(tmp_path):
    board = CACHE / "A000066-cad-files" / "UNO-TH_Rev3e.brd"
    if not board.exists():
        pytest.skip("Arduino Uno Eagle board is not cached")
    source = _source("arduino-uno-rev3e")
    converted = tmp_path / "uno.kicad_pcb"
    conversion = convert_to_kicad(source, board, converted, kicad_cli=KICAD_CLI)
    assert conversion["status"] == "converted"
    artifacts = extract_board(
        load_kicad_board(converted),
        source_provenance(source, {"sha256": source.get("sha256"), "size_bytes": source.get("size_bytes")}, conversion),
        source["board_id"],
    )
    assert validate_artifacts(artifacts)["status"] == "pass"
    counts = artifacts["summary"]["counts"]
    assert counts["components"] >= 110
    assert counts["pads"] >= 300
    assert counts["tracks"] >= 800


def test_mb1381_expected_placement_and_series_bank(tmp_path):
    archive = CACHE / "mb1381-manufacturing.zip"
    if not archive.exists():
        pytest.skip("MB1381 manufacturing archive is not available locally")
    source = _source("st-mb1381b")
    with zipfile.ZipFile(archive) as outer:
        pnp_name = next((name for name in outer.namelist() if name.endswith("_PickandPlace.txt")), None)
        pnp_path = None
        if pnp_name:
            pnp_path = tmp_path / "mb1381-pnp.txt"
            pnp_path.write_bytes(outer.read(pnp_name))
    board = load_odb_board(archive, pnp_path=pnp_path)
    artifacts = extract_board(
        board,
        source_provenance(source, {"sha256": None, "size_bytes": archive.stat().st_size}),
        source["board_id"],
    )
    expected = source["expected"]
    assert len(board.parts) == expected["components"]
    assert sum(len(part.pads) for part in board.parts) == expected["pads"]
    assert len(board.copper_layers) == expected["copper_layers"]
    series = [item for item in artifacts["patterns"]["patterns"] if item["kind"] == "series_termination"]
    paths = sum(len(item["nets"]) for item in series if {item["anchor"]["reference"], item["members"][-1]["reference"]} == {"U6", "U7"})
    assert paths == expected["sdram_resistor_linked_paths"]
