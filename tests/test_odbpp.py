import zipfile

from kicad_scene_reference.importers.odbpp import load_odb_board, parse_symbol
from tests.fixtures import write_odb_fixture


def test_minimal_odb_archive(tmp_path):
    path = write_odb_fixture(tmp_path / "board.zip")
    board = load_odb_board(path)
    assert board.source_format == "odbpp"
    assert board.copper_layers == ("F.Cu", "B.Cu")
    assert len(board.parts) == 1
    part = board.parts[0]
    assert part.reference == "U1"
    assert part.origin_mm == (10.0, 10.0)
    assert part.rotation_deg == 0.0
    assert len(part.pads) == 2
    assert part.pads[0].at_mm == (9.0, 10.0)
    assert part.pads[0].net == "GND"
    assert part.pads[1].at_mm == (11.0, 10.0)
    assert part.pads[1].net == "SIG"
    assert len(board.tracks) == 1
    assert board.tracks[0].net == "SIG"
    assert board.tracks[0].start_mm == (9.0, 10.0)
    assert board.tracks[0].end_mm == (11.0, 10.0)
    assert board.tracks[0].width_mm == 0.6
    assert len(board.vias) == 1
    assert board.vias[0].at_mm == (10.0, 10.0)
    assert board.vias[0].drill_mm == 0.3
    assert board.outline is not None
    assert board.outline.bounds == (0.0, 0.0, 60.0, 40.0)
    assert board.unsupported == []


def test_odb_prefix_and_nested_archive(tmp_path):
    prefixed = write_odb_fixture(tmp_path / "prefixed.zip", prefix="odb/")
    board = load_odb_board(prefixed)
    assert board.parts[0].reference == "U1"
    assert board.outline.bounds == (0.0, 0.0, 60.0, 40.0)

    nested = tmp_path / "manufacturing.zip"
    with zipfile.ZipFile(nested, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("MB1381B.tgz", prefixed.read_bytes())
        archive.writestr("pick-and-place.txt", "U1 MCU TopLayer TEST 9.0 -10.0 0 desc\n")
    board = load_odb_board(nested)
    assert board.parts[0].reference == "U1"


def test_symbol_units_and_shapes():
    symbol = parse_symbol(0, "rect550.0x1200.0xr50.80", "MM")
    assert symbol.kind == "rect"
    assert symbol.width_mm == 0.55
    assert symbol.height_mm == 1.2
    assert symbol.radius_mm == 0.0508
    circle = parse_symbol(1, "r609.60", "MM")
    assert circle.kind == "circle"
    assert circle.diameter_mm == 0.6096
    imperial = parse_symbol(2, "rect20x60 I", "MM")
    assert imperial.width_mm == 0.508
    assert imperial.height_mm == 1.524
    assert parse_symbol(3, "unknown_shape", "MM").supported is False
