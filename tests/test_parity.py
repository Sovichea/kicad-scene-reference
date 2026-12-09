from kicad_scene_reference.parity import compare_artifacts
from tests.test_extract import _artifacts


def test_identical_artifacts_pass(tmp_path):
    artifacts = _artifacts(tmp_path)
    result = compare_artifacts(artifacts, artifacts)
    assert result["status"] == "pass"
    assert result["placement"]["components"]["matched"] == 10
    assert result["placement"]["pads"]["net_mismatches"] == []


def test_net_and_position_mismatch_is_reported(tmp_path):
    native = _artifacts(tmp_path / "native")
    converted = _artifacts(tmp_path / "converted")
    converted["placement"]["components"][0]["origin_mm"][0] += 1.0
    converted["placement"]["components"][0]["pads"][0]["net"] = "WRONG"
    converted["placement"]["components"][0]["side"] = "B"
    result = compare_artifacts(native, converted)
    assert result["status"] == "fail"
    assert result["placement"]["components"]["origin_mismatches"]
    assert result["placement"]["pads"]["net_mismatches"]
    assert result["placement"]["components"]["side_mismatches"]
