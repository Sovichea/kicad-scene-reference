import json
from pathlib import Path

from kicad_scene_reference.catalog import (
    Catalog,
    resolve_catalog_root,
    verify_package,
)

ROOT = Path(__file__).resolve().parents[1]
CATALOG_ROOT = ROOT / "catalog"


def test_committed_latest_resolves_to_verified_package():
    latest = json.loads((CATALOG_ROOT / "latest.json").read_text(encoding="utf-8"))
    root = resolve_catalog_root(CATALOG_ROOT)
    assert root == (CATALOG_ROOT / Path(latest["catalog"]).parent).resolve()
    result = verify_package(root)
    assert result["status"] == "verified"
    assert result["package_id"] == latest["package_id"]
    assert result["catalog_id"] == latest["catalog_id"]
    assert result["counts"]["boards"] == latest["counts"]["boards"]
    assert result["counts"]["patterns"] == latest["counts"]["patterns"]


def test_committed_catalog_search_and_retrieval():
    catalog = Catalog(CATALOG_ROOT)
    assert len(catalog.boards()) == 86
    hits = catalog.search("DDR5 BGA", limit=5)
    assert hits
    assert any(row["id"] == "antmicro-ddr5-testbed" for row in hits)
    summary = catalog.board("antmicro-ddr5-testbed")
    assert summary["board"]["layer_count"] == 6
    patterns = catalog.patterns("antmicro-ddr5-testbed", kind="bga_backside_decoupling")
    assert patterns
    assert patterns[0]["placement_frame"]["name"] == "anchor_local"
    placement = catalog.placement("antmicro-ddr5-testbed")
    assert placement["components"]
    assert all("local_mm" in pad for component in placement["components"] for pad in component["pads"])
