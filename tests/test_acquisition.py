
from pathlib import Path

import pytest

from kicad_scene_reference.acquisition import (
    AcquisitionError,
    fetch_source,
    license_allows_publish,
    load_registry,
    validate_source,
)
from kicad_scene_reference.provenance import sha256_file


def test_local_fetch_and_hash(tmp_path):
    source_file = tmp_path / "source.bin"
    source_file.write_bytes(b"reference-board")
    descriptor = {
        "id": "local-fixture",
        "manufacturer": "Test",
        "family": "Fixture",
        "product": "Local",
        "format": "kicad",
        "url": source_file.as_uri(),
        "sha256": sha256_file(source_file),
        "size_bytes": source_file.stat().st_size,
        "license": {"spdx": "CC0-1.0", "redistribution": "allowed", "publish_derived": True},
    }
    assert validate_source(descriptor) == []
    fetched = fetch_source(descriptor, tmp_path / "cache")
    assert fetched["status"] == "downloaded"
    assert fetched["sha256"] == descriptor["sha256"]
    cached = fetch_source(descriptor, tmp_path / "cache")
    assert cached["status"] == "cached"


def test_hash_mismatch_is_blocked(tmp_path):
    source_file = tmp_path / "source.bin"
    source_file.write_bytes(b"reference-board")
    descriptor = {
        "id": "bad-hash",
        "manufacturer": "Test",
        "family": "Fixture",
        "product": "Local",
        "format": "kicad",
        "url": source_file.as_uri(),
        "sha256": "0" * 64,
        "license": {"spdx": "CC0-1.0", "redistribution": "allowed", "publish_derived": True},
    }
    with pytest.raises(AcquisitionError):
        fetch_source(descriptor, tmp_path / "cache")


def test_license_gate():
    assert license_allows_publish({"license": {"redistribution": "allowed", "publish_derived": True}}) is True
    assert license_allows_publish({"license": {"redistribution": "restricted", "publish_derived": True}}) is False
    assert license_allows_publish({"license": {"redistribution": "allowed", "publish_derived": False}}) is False


def test_candidate_manifests_are_unique():
    import json
    root = Path(__file__).resolve().parents[1] / "sources" / "candidates"
    ids = []
    for path in sorted(root.glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        ids.extend(item["id"] for item in data["candidates"])
    assert len(ids) == 98
    assert len(ids) == len(set(ids))


def test_registry_is_valid_and_expanded():
    registry = load_registry()
    assert len(registry["sources"]) >= 100
    errors = []
    for source in registry["sources"]:
        errors.extend(validate_source(source))
    assert not errors
    ids = [item["id"] for item in registry["sources"]]
    board_ids = [item["board_id"] for item in registry["sources"]]
    assert len(ids) == len(set(ids))
    assert len(board_ids) == len(set(board_ids))
    public = [item for item in registry["sources"] if license_allows_publish(item)]
    assert len(public) >= 80
    unsupported = [item for item in registry["sources"] if (item.get("acquisition") or {}).get("status") == "unsupported"]
    assert len(unsupported) == 3
    mb1381 = next(item for item in registry["sources"] if item["id"] == "st-mb1381b")
    assert mb1381["license"]["redistribution"] == "restricted"
    assert mb1381["expected"]["sdram_resistor_linked_paths"] == 38
