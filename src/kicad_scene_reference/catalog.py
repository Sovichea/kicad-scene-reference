"""Searchable, independently retrievable reference catalog and package."""

from __future__ import annotations

import json
import re
from collections import OrderedDict
from pathlib import Path

import brotli

from .constants import CATALOG_SCHEMA, PACKAGE_SCHEMA, SEARCH_SCHEMA
from .provenance import (
    canonical,
    canonical_file,
    read_json,
    sha256_bytes,
    slug,
    write_json,
)

MAX_UNCOMPRESSED = 256 * 1024 * 1024
DEFAULT_QUALITY = 6
LATEST_SCHEMA = "kicad-scene-reference-latest/1"


class CatalogError(ValueError):
    pass


def resolve_catalog_root(source: str | Path) -> Path:
    """Resolve a package directory, a ``latest.json`` file or a catalog root."""
    root = Path(source).resolve()
    if root.is_file():
        if root.name != "latest.json":
            raise CatalogError("catalog source file must be latest.json")
        base = root.parent
        latest_path = root
    else:
        base = root
        latest_path = root / "latest.json"
    if (base / "manifest.json").exists():
        return base
    if not latest_path.exists() and (base / "catalog" / "latest.json").exists():
        base = base / "catalog"
        latest_path = base / "latest.json"
    if not latest_path.exists():
        raise CatalogError("catalog manifest or latest.json not found")
    latest = read_json(latest_path)
    if latest.get("schema") != LATEST_SCHEMA:
        raise CatalogError("unsupported latest catalog schema")
    rel = str(latest.get("catalog", ""))
    if not rel.endswith("/manifest.json") or rel.startswith("/") or ".." in Path(rel).parts or "\\" in rel:
        raise CatalogError("invalid catalog path in latest.json")
    target = (base / rel).resolve()
    if not target.is_relative_to(base) or not target.is_file():
        raise CatalogError("latest catalog target is missing or unsafe")
    manifest = read_json(target)
    if latest.get("package_id") and manifest.get("package_id") != latest["package_id"]:
        raise CatalogError("latest.json package_id does not match manifest")
    if latest.get("catalog_id") and manifest.get("catalog_id") != latest["catalog_id"]:
        raise CatalogError("latest.json catalog_id does not match manifest")
    return target.parent


def _descriptor(path: str, data: bytes) -> dict:
    return {
        "path": path,
        "bytes": len(data),
        "sha256": sha256_bytes(data),
    }


def _publication_allowed(summary: dict) -> bool:
    publication = ((summary.get("source") or {}).get("publication") or {})
    return bool(publication.get("redistributable"))


def _search_row(artifacts: dict) -> list:
    summary = artifacts["summary"]
    board = summary["board"]
    source = summary["source"]
    pattern_kinds = sorted({item["kind"] for item in summary.get("pattern_summary", [])})
    via = board.get("via_technology", {})
    via_text = ",".join(key for key in ("through", "blind", "buried") if via.get(key))
    return [
        summary["id"],
        source.get("manufacturer", ""),
        source.get("family", ""),
        source.get("product", ""),
        source.get("revision", ""),
        int(board.get("layer_count", 0)),
        via_text,
        " ".join(summary.get("interfaces", [])),
        " ".join(pattern_kinds),
        int(summary.get("counts", {}).get("components", 0)),
        (source.get("license") or {}).get("spdx", ""),
        str(bool((source.get("publication") or {}).get("redistributable"))).lower(),
    ]


SEARCH_FIELDS = [
    "id", "manufacturer", "family", "product", "revision", "layers", "via",
    "interfaces", "patterns", "components", "license", "public",
]


def build_catalog(artifacts_by_board: dict[str, dict], output_dir: str | Path, *, public_only: bool = True, source_set: str = "initial") -> dict:
    output = Path(output_dir)
    if output.exists() and any(output.iterdir()):
        raise CatalogError("catalog output must be a new or empty directory")
    output.mkdir(parents=True, exist_ok=True)
    (output / "boards").mkdir(parents=True, exist_ok=True)
    (output / "patterns").mkdir(parents=True, exist_ok=True)
    board_rows = []
    pattern_rows = []
    search_rows = []
    file_descriptors = {}
    skipped = []
    for board_id, artifacts in sorted(artifacts_by_board.items()):
        summary = artifacts["summary"]
        if summary.get("id") != board_id:
            raise CatalogError(f"board identity mismatch: {board_id}")
        if public_only and not _publication_allowed(summary):
            skipped.append({"id": board_id, "reason": "publication not permitted"})
            continue
        board_dir = output / "boards" / slug(board_id)
        board_dir.mkdir(parents=True, exist_ok=True)
        locators = {}
        for key, filename in (
            ("summary", "summary.json"),
            ("placement", "placement.json"),
            ("routing", "routing.json"),
            ("patterns", "patterns.json"),
            ("metrics", "metrics.json"),
        ):
            path = board_dir / filename
            write_json(path, artifacts[key], canonical_form=False)
            data = path.read_bytes()
            rel = path.relative_to(output).as_posix()
            file_descriptors[rel] = _descriptor(rel, data)
            locators[key] = rel
        board_rows.append({
            "id": board_id,
            "manufacturer": summary["source"].get("manufacturer", ""),
            "family": summary["source"].get("family", ""),
            "product": summary["source"].get("product", ""),
            "revision": summary["source"].get("revision", ""),
            "layer_count": summary["board"].get("layer_count", 0),
            "counts": summary["counts"],
            "locators": locators,
        })
        for pattern in artifacts["patterns"].get("patterns", []):
            pattern_rows.append({
                "id": pattern["id"],
                "board_id": board_id,
                "kind": pattern["kind"],
                "label": pattern["label"],
                "confidence": pattern["confidence"],
                "anchor": pattern["anchor"]["reference"],
                "locator": locators["patterns"],
                "member_count": len(pattern["members"]),
            })
        search_rows.append(_search_row(artifacts))

    boards_payload = canonical_file({
        "schema": "kicad-scene-reference-board-index/1",
        "boards": board_rows,
    })
    (output / "boards/index.json").write_bytes(boards_payload)
    file_descriptors["boards/index.json"] = _descriptor("boards/index.json", boards_payload)

    pattern_kinds = {}
    for row in pattern_rows:
        pattern_kinds.setdefault(row["kind"], []).append(row)
    for kind, rows in pattern_kinds.items():
        payload = canonical_file({
            "schema": "kicad-scene-reference-pattern-index/1",
            "kind": kind,
            "patterns": rows,
        })
        rel = f"patterns/{slug(kind)}.json"
        path = output / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(payload)
        file_descriptors[rel] = _descriptor(rel, payload)
    patterns_payload = canonical_file({
        "schema": "kicad-scene-reference-pattern-index/1",
        "kinds": {
            kind: {"count": len(rows), "path": f"patterns/{slug(kind)}.json"}
            for kind, rows in sorted(pattern_kinds.items())
        },
        "patterns": pattern_rows,
    })
    (output / "patterns/index.json").write_bytes(patterns_payload)
    file_descriptors["patterns/index.json"] = _descriptor("patterns/index.json", patterns_payload)

    search_rows.sort(key=lambda row: row[0])
    search_payload = canonical_file({
        "schema": SEARCH_SCHEMA,
        "fields": SEARCH_FIELDS,
        "records": search_rows,
    })
    (output / "search.json").write_bytes(search_payload)
    file_descriptors["search.json"] = _descriptor("search.json", search_payload)

    manifest = {
        "schema": CATALOG_SCHEMA,
        "source_set": source_set,
        "public_only": public_only,
        "counts": {
            "boards": len(board_rows),
            "patterns": len(pattern_rows),
            "pattern_kinds": len(pattern_kinds),
            "skipped": len(skipped),
        },
        "skipped": skipped,
        "files": {path: file_descriptors[path] for path in sorted(file_descriptors)},
        "boards": board_rows,
        "pattern_kinds": {
            kind: {"count": len(rows), "path": f"patterns/{slug(kind)}.json"}
            for kind, rows in sorted(pattern_kinds.items())
        },
    }
    manifest["catalog_id"] = sha256_bytes(canonical(manifest))
    (output / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
        encoding="utf-8", newline="\n",
    )
    return {
        "status": "built",
        "catalog_id": manifest["catalog_id"],
        "counts": manifest["counts"],
        "output": str(output),
        "skipped": skipped,
    }


def _read_descriptor(root: Path, descriptor: dict) -> bytes:
    rel = descriptor.get("path", "")
    if not rel or rel.startswith("/") or ".." in Path(rel).parts or "\\" in rel:
        raise CatalogError(f"unsafe catalog path {rel!r}")
    data = (root / rel).read_bytes()
    if len(data) != descriptor["bytes"] or sha256_bytes(data) != descriptor["sha256"]:
        raise CatalogError(f"catalog descriptor mismatch: {rel}")
    return data


def verify_catalog(catalog_dir: str | Path) -> dict:
    root = resolve_catalog_root(catalog_dir)
    manifest = read_json(root / "manifest.json")
    if manifest.get("schema") != CATALOG_SCHEMA:
        raise CatalogError(f"unsupported catalog schema {manifest.get('schema')!r}")
    claimed = manifest.pop("catalog_id", None)
    if claimed != sha256_bytes(canonical(manifest)):
        raise CatalogError("catalog_id mismatch")
    manifest["catalog_id"] = claimed
    boards = 0
    patterns = 0
    for path, descriptor in manifest["files"].items():
        _read_descriptor(root, {"path": path, **descriptor})
    index = json.loads((root / "boards/index.json").read_text(encoding="utf-8"))
    for row in index["boards"]:
        boards += 1
        summary = json.loads((root / row["locators"]["summary"]).read_text(encoding="utf-8"))
        if summary["id"] != row["id"]:
            raise CatalogError(f"board identity mismatch: {row['id']}")
        patterns += len(json.loads((root / row["locators"]["patterns"]).read_text(encoding="utf-8")).get("patterns", []))
    if boards != manifest["counts"]["boards"] or patterns != manifest["counts"]["patterns"]:
        raise CatalogError("catalog count mismatch")
    return {
        "status": "verified",
        "catalog_id": claimed,
        "counts": manifest["counts"],
        "files": len(manifest["files"]),
    }


def pack_catalog(catalog_dir: str | Path, package_dir: str | Path, *, quality: int = DEFAULT_QUALITY) -> dict:
    if not 0 <= quality <= 11:
        raise CatalogError("Brotli quality must be between 0 and 11")
    source = Path(catalog_dir)
    output = Path(package_dir)
    if output.exists() and any(output.iterdir()):
        raise CatalogError("package output must be a new or empty directory")
    manifest = read_json(source / "manifest.json")
    if manifest.get("schema") != CATALOG_SCHEMA:
        raise CatalogError("unsupported source catalog schema")
    output.mkdir(parents=True, exist_ok=True)
    files = {}
    for rel, descriptor in manifest["files"].items():
        data = (source / rel).read_bytes()
        if sha256_bytes(data) != descriptor["sha256"]:
            raise CatalogError(f"source changed while packing: {rel}")
        packed = brotli.compress(data, mode=brotli.MODE_GENERIC, quality=quality, lgwin=22)
        target = output / (rel + ".br")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(packed)
        files[rel] = {
            "path": rel + ".br",
            "compressed_bytes": len(packed),
            "uncompressed_bytes": len(data),
            "compressed_sha256": sha256_bytes(packed),
            "uncompressed_sha256": descriptor["sha256"],
        }
    package_manifest = {
        "schema": PACKAGE_SCHEMA,
        "catalog_id": manifest["catalog_id"],
        "source_set": manifest.get("source_set", ""),
        "counts": manifest["counts"],
        "compression": {"algorithm": "brotli", "quality": quality, "independent_streams": True},
        "files": files,
        "boards": manifest["boards"],
        "pattern_kinds": manifest["pattern_kinds"],
    }
    package_manifest["package_id"] = sha256_bytes(canonical(package_manifest))
    (output / "manifest.json").write_text(
        json.dumps(package_manifest, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
        encoding="utf-8", newline="\n",
    )
    return {
        "status": "packed",
        "package_id": package_manifest["package_id"],
        "catalog_id": manifest["catalog_id"],
        "counts": manifest["counts"],
        "files": len(files),
        "bytes": sum(path.stat().st_size for path in output.rglob("*") if path.is_file()),
    }


def _decompress_descriptor(root: Path, descriptor: dict) -> bytes:
    rel = descriptor.get("path", "")
    if not rel or rel.startswith("/") or ".." in Path(rel).parts or "\\" in rel:
        raise CatalogError(f"unsafe package path {rel!r}")
    packed = (root / rel).read_bytes()
    if len(packed) != descriptor["compressed_bytes"] or sha256_bytes(packed) != descriptor["compressed_sha256"]:
        raise CatalogError(f"compressed descriptor mismatch: {rel}")
    raw = brotli.decompress(packed)
    if len(raw) > MAX_UNCOMPRESSED:
        raise CatalogError("decompressed payload exceeds limit")
    if len(raw) != descriptor["uncompressed_bytes"] or sha256_bytes(raw) != descriptor["uncompressed_sha256"]:
        raise CatalogError(f"uncompressed descriptor mismatch: {rel}")
    return raw


def verify_package(package_dir: str | Path, original_dir: str | Path | None = None) -> dict:
    root = Path(package_dir)
    manifest = read_json(root / "manifest.json")
    if manifest.get("schema") != PACKAGE_SCHEMA:
        raise CatalogError(f"unsupported package schema {manifest.get('schema')!r}")
    claimed = manifest.pop("package_id", None)
    if claimed != sha256_bytes(canonical(manifest)):
        raise CatalogError("package_id mismatch")
    manifest["package_id"] = claimed
    for descriptor in manifest["files"].values():
        _decompress_descriptor(root, descriptor)
    if original_dir is not None:
        catalog = verify_catalog(original_dir)
        if catalog["catalog_id"] != manifest["catalog_id"]:
            raise CatalogError("package does not match original catalog")
    return {
        "status": "verified",
        "package_id": claimed,
        "catalog_id": manifest["catalog_id"],
        "counts": manifest["counts"],
        "files": len(manifest["files"]),
    }


class Catalog:
    """Lazy reader for an unpacked catalog or a compressed package directory."""

    def __init__(self, source: str | Path, *, max_cache: int = 8):
        self.root = resolve_catalog_root(source)
        self.max_cache = max_cache
        self.cache: OrderedDict[str, dict] = OrderedDict()
        if (self.root / "manifest.json").exists():
            manifest = read_json(self.root / "manifest.json")
            if manifest.get("schema") == PACKAGE_SCHEMA:
                self.package = True
                self.manifest = manifest
                self._verify_package_manifest()
            elif manifest.get("schema") == CATALOG_SCHEMA:
                self.package = False
                self.manifest = manifest
            else:
                raise CatalogError("unknown catalog manifest schema")
        else:
            raise CatalogError("catalog manifest not found")

    def _verify_package_manifest(self) -> None:
        candidate = dict(self.manifest)
        claimed = candidate.pop("package_id", None)
        if claimed != sha256_bytes(canonical(candidate)):
            raise CatalogError("package_id integrity mismatch")

    def _json(self, rel: str) -> dict:
        if rel in self.cache:
            self.cache.move_to_end(rel)
            return self.cache[rel]
        if self.package:
            descriptor = self.manifest["files"].get(rel)
            if descriptor is None:
                raise CatalogError(f"file not in package: {rel}")
            raw = _decompress_descriptor(self.root, descriptor)
        else:
            raw = (self.root / rel).read_bytes()
        value = json.loads(raw)
        self.cache[rel] = value
        if len(self.cache) > self.max_cache:
            self.cache.popitem(last=False)
        return value

    def search(self, query: str, *, limit: int = 20) -> list[dict]:
        index = self._json("search.json")
        fields = index["fields"]
        rows = [dict(zip(fields, row)) for row in index["records"]]
        terms = [term.casefold() for term in re.findall(r"[A-Za-z0-9_.+/#-]+", query) if term]
        if not terms:
            return rows[:limit]
        scored = []
        for row in rows:
            text = " ".join(str(row.get(key, "")) for key in fields).casefold()
            score = sum(text.count(term) for term in terms)
            if score:
                scored.append((score, row))
        scored.sort(key=lambda item: (-item[0], item[1]["id"]))
        return [row for _, row in scored[:limit]]

    def boards(self) -> list[dict]:
        if self.package:
            return self.manifest["boards"]
        return self._json("boards/index.json")["boards"]

    def board(self, board_id: str) -> dict:
        row = next((item for item in self.boards() if item["id"] == board_id), None)
        if row is None:
            raise CatalogError(f"unknown board: {board_id}")
        return self._json(row["locators"]["summary"])

    def placement(self, board_id: str) -> dict:
        return self._artifact(board_id, "placement")

    def routing(self, board_id: str) -> dict:
        return self._artifact(board_id, "routing")

    def patterns(self, board_id: str, *, kind: str | None = None) -> list[dict]:
        rows = self._artifact(board_id, "patterns").get("patterns", [])
        return [row for row in rows if kind is None or row["kind"] == kind]

    def metrics(self, board_id: str) -> dict:
        return self._artifact(board_id, "metrics")

    def _artifact(self, board_id: str, key: str) -> dict:
        row = next((item for item in self.boards() if item["id"] == board_id), None)
        if row is None:
            raise CatalogError(f"unknown board: {board_id}")
        return self._json(row["locators"][key])

    def pattern_index(self, kind: str) -> dict:
        if self.package:
            descriptor = self.manifest["pattern_kinds"].get(kind)
            if not descriptor:
                raise CatalogError(f"unknown pattern kind: {kind}")
            return self._json(descriptor["path"].removesuffix(".br"))
        return self._json(f"patterns/{slug(kind)}.json")
