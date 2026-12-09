
import pytest

from kicad_scene_reference.importers.kicad import load_kicad_board
from tests.fixtures import write_kicad_fixture


def test_modern_kicad_placement_and_layers(tmp_path):
    path = write_kicad_fixture(tmp_path / "modern.kicad_pcb")
    board = load_kicad_board(path)
    assert len(board.parts) == 10
    assert len(board.tracks) == 5
    assert len(board.vias) == 1
    assert board.copper_layers == ("F.Cu", "In1.Cu", "B.Cu")
    assert board.normalization["layer_aliases"]["In1(GND).Cu"] == "In1.Cu"
    u1 = board.part("U1")
    assert u1 is not None
    assert u1.origin_mm == (20.0, 20.0)
    assert len(u1.pads) == 8
    assert u1.pads[0].at_mm == (17.0, 17.5)
    assert u1.body_bbox_mm is not None
    assert u1.assembly_centroid_mm is not None
    u3 = board.part("U3")
    assert u3 is not None
    assert u3.side == "B"
    assert u3.mirrored is True
    assert u3.rotation_deg == 180.0
    assert all("B.Cu" in pad.layers for pad in u3.pads)


def test_legacy_kicad_module_and_fp_text(tmp_path):
    path = write_kicad_fixture(tmp_path / "legacy.kicad_pcb", legacy=True)
    board = load_kicad_board(path)
    assert board.normalization["legacy"] is True
    assert board.normalization["legacy_modules"] == 10
    assert board.normalization["legacy_fp_text"] == 20
    assert len(board.parts) == 10
    assert board.part("U1") is not None
    assert board.copper_layers == ("F.Cu", "In1.Cu", "B.Cu")
    assert board.part("U3").side == "B"


def test_missing_board_is_explicit(tmp_path):
    with pytest.raises(FileNotFoundError):
        load_kicad_board(tmp_path / "does-not-exist.kicad_pcb")
