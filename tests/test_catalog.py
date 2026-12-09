
import pytest

from kicad_scene_reference.acquisition import source_provenance
from kicad_scene_reference.catalog import (
    Catalog,
    CatalogError,
    build_catalog,
    pack_catalog,
    verify_catalog,
    verify_package,
)
from kicad_scene_reference.extract import extract_board
from kicad_scene_reference.importers.kicad import load_kicad_board
from tests.fixtures import write_kicad_fixture
from tests.test_extract import SOURCE


def _artifacts(tmp_path):
    path = write_kicad_fixture(tmp_path / "fixture.kicad_pcb")
    board = load_kicad_board(path)
    provenance = source_provenance(SOURCE, {"sha256": "0" * 64, "size_bytes": path.stat().st_size})
    return extract_board(board, provenance, "test-fixture")


def test_catalog_build_pack_search_and_tamper(tmp_path):
    artifacts = _artifacts(tmp_path)
    catalog_dir = tmp_path / "catalog"
    result = build_catalog({"test-fixture": artifacts}, catalog_dir, public_only=True)
    assert result["status"] == "built"
    assert result["counts"]["boards"] == 1
    verified = verify_catalog(catalog_dir)
    assert verified["status"] == "verified"
    assert verified["catalog_id"] == result["catalog_id"]

    package_dir = tmp_path / "package"
    packed = pack_catalog(catalog_dir, package_dir, quality=5)
    assert packed["status"] == "packed"
    verified_package = verify_package(package_dir, catalog_dir)
    assert verified_package["package_id"] == packed["package_id"]

    catalog = Catalog(package_dir)
    hits = catalog.search("fixture MCU")
    assert hits and hits[0]["id"] == "test-fixture"
    summary = catalog.board("test-fixture")
    assert summary["id"] == "test-fixture"
    patterns = catalog.patterns("test-fixture")
    assert patterns
    assert catalog.patterns("test-fixture", kind="series_termination")
    assert catalog.placement("test-fixture")["board_id"] == "test-fixture"

    target = package_dir / "boards" / "test-fixture" / "summary.json.br"
    data = bytearray(target.read_bytes())
    data[0] ^= 0xFF
    target.write_bytes(data)
    with pytest.raises(CatalogError):
        verify_package(package_dir)


def test_restricted_board_is_skipped_from_public_catalog(tmp_path):
    artifacts = _artifacts(tmp_path)
    artifacts["summary"]["source"]["publication"]["redistributable"] = False
    result = build_catalog({"test-fixture": artifacts}, tmp_path / "catalog", public_only=True)
    assert result["counts"]["boards"] == 0
    assert result["counts"]["skipped"] == 1
