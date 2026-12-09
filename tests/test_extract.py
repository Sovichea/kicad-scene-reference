
from kicad_scene_reference.acquisition import source_provenance
from kicad_scene_reference.extract import (
    extract_board,
    load_artifacts,
    validate_artifacts,
    write_artifacts,
)
from kicad_scene_reference.importers.kicad import load_kicad_board
from tests.fixtures import write_kicad_fixture, write_series_bank_fixture

SOURCE = {
    "id": "fixture",
    "manufacturer": "Test",
    "family": "Fixture",
    "product": "Placement board",
    "revision": "A",
    "source_page": "https://example.invalid/fixture",
    "url": "file:///fixture.kicad_pcb",
    "format": "kicad",
    "license": {"spdx": "CC0-1.0", "redistribution": "allowed", "publish_derived": True},
}


def _artifacts(tmp_path):
    path = write_kicad_fixture(tmp_path / "fixture.kicad_pcb")
    board = load_kicad_board(path)
    provenance = source_provenance(SOURCE, {"sha256": "0" * 64, "size_bytes": path.stat().st_size})
    return extract_board(board, provenance, "test-fixture")


def test_extraction_and_validation(tmp_path):
    artifacts = _artifacts(tmp_path)
    result = validate_artifacts(artifacts)
    assert result["status"] == "pass", result["errors"]
    summary = artifacts["summary"]
    assert summary["counts"]["components"] == 10
    assert summary["counts"]["pads"] == 38
    assert summary["board"]["layer_count"] == 3
    assert "In1.Cu" in summary["board"]["copper_layers"]
    placement = artifacts["placement"]
    u3 = next(item for item in placement["components"] if item["reference"] == "U3")
    assert u3["side"] == "B"
    assert u3["mirrored"] is True
    assert u3["assembly_centroid_mm"] != u3["origin_mm"]
    assert u3["body_bbox_local_mm"] is not None


def test_series_termination_and_decoupling_patterns(tmp_path):
    artifacts = _artifacts(tmp_path)
    patterns = artifacts["patterns"]["patterns"]
    series = [item for item in patterns if item["kind"] == "series_termination"]
    assert len(series) == 1
    pattern = series[0]
    assert pattern["anchor"]["reference"] == "U1"
    assert len([item for item in pattern["members"] if item["role"] == "series_resistor"]) == 3
    assert len(pattern["nets"]) == 3
    assert pattern["nets"][0]["topology"] == "series"
    assert pattern["placement_frame"]["name"] == "anchor_local"
    decoupling = [item for item in patterns if item["kind"] == "decoupling"]
    assert decoupling
    assert any(item["anchor"]["reference"] == "U1" for item in decoupling)


def test_series_bank_matches_mb1381_shape(tmp_path):
    path = write_series_bank_fixture(tmp_path / "series-bank.kicad_pcb", count=38)
    board = load_kicad_board(path)
    provenance = source_provenance(SOURCE, {"sha256": "0" * 64, "size_bytes": path.stat().st_size})
    artifacts = extract_board(board, provenance, "series-bank-fixture")
    series = [item for item in artifacts["patterns"]["patterns"] if item["kind"] == "series_termination"]
    assert len(series) == 1
    pattern = series[0]
    assert pattern["anchor"]["reference"] == "U6"
    assert len([item for item in pattern["members"] if item["role"] == "series_resistor"]) == 38
    assert len(pattern["nets"]) == 38
    assert all(item["series_value"] == "33R" for item in pattern["nets"])


def test_metrics_and_artifact_round_trip(tmp_path):
    artifacts = _artifacts(tmp_path)
    metrics = artifacts["metrics"]
    assert metrics["board"]["tracks"] == 5
    assert metrics["board"]["vias"] == 1
    net = metrics["nets"]["SDRAM_A0"]
    assert net["route_stretch"] is not None
    assert net["route_stretch"] > 0
    output = tmp_path / "artifacts"
    write_artifacts(artifacts, output)
    loaded = load_artifacts(output)
    assert loaded["summary"]["id"] == artifacts["summary"]["id"]
    assert validate_artifacts(loaded)["status"] == "pass"
