"""Command line entry point for acquisition, extraction and retrieval."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .acquisition import (
    AcquisitionError,
    convert_to_kicad,
    fetch_source,
    license_allows_publish,
    load_registry,
    materialize_source,
    prepare_source,
    source_provenance,
    sources_by_id,
    validate_source,
)
from .catalog import (
    Catalog,
    CatalogError,
    build_catalog,
    pack_catalog,
    resolve_catalog_root,
    verify_catalog,
    verify_package,
)
from .extract import extract_board, load_artifacts, validate_artifacts, write_artifacts
from .importers.kicad import load_kicad_board
from .importers.odbpp import load_odb_board
from .provenance import read_json
from .viewer import build_viewer, render_png


def _print(value) -> None:
    print(json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2))


def _fail(message: str, code: int = 2) -> int:
    print(message, file=sys.stderr)
    return code


def _source_or_fail(registry: dict, source_id: str) -> dict:
    source = sources_by_id(registry).get(source_id)
    if source is None:
        raise AcquisitionError(f"unknown source: {source_id}")
    return source


def _registry(args) -> dict:
    return load_registry(args.registry)


def _materialized_source(args, source: dict, cache: Path) -> tuple[Path, dict, dict | None]:
    if source.get("format") in ("eagle", "altium", "pads", "kicad"):
        context = prepare_source(
            source, cache,
            output_dir=cache / "converted",
            kicad_cli=args.kicad_cli,
            allow_unverified=args.allow_unverified,
        )
        return context.materialized, context.fetch, context.conversion
    fetch = fetch_source(source, cache, allow_unverified=args.allow_unverified)
    return materialize_source(source, fetch, cache), fetch, None


def _load_path(path: Path, source: dict, pnp_path: Path | None = None):
    if source.get("format") == "odbpp":
        return load_odb_board(path, pnp_path=pnp_path)
    if path.suffix.casefold() in (".kicad_pcb", ".kicad_pro"):
        return load_kicad_board(path)
    # Content sniffing for extensionless manufacturing archives.
    magic = path.read_bytes()[:2]
    if magic == b"PK" or magic == b"\x1f\x8b":
        return load_odb_board(path, pnp_path=pnp_path)
    return load_kicad_board(path)


def _import_one(source: dict, path: Path, output: Path, *, kind: str = "reference", pnp: Path | None = None, fetch: dict | None = None, conversion: dict | None = None) -> dict:
    board = _load_path(path, source, pnp)
    provenance = source_provenance(source, fetch or {"sha256": None, "size_bytes": None}, conversion)
    artifacts = extract_board(board, provenance, source["board_id"], kind=kind)
    validation = validate_artifacts(artifacts)
    if validation["status"] != "pass":
        artifacts["summary"]["extraction"]["status"] = "validation_failed"
    written = write_artifacts(artifacts, output)
    return {
        "board_id": source["board_id"],
        "status": validation["status"],
        "counts": artifacts["summary"]["counts"],
        "extraction_status": artifacts["summary"]["extraction"]["status"],
        "validation": validation,
        "files": written["files"],
    }


def command_sources(args) -> int:
    registry = _registry(args)
    sources = list(sources_by_id(registry).values())
    if args.action == "list":
        _print({
            "schema": registry.get("schema"),
            "revision": registry.get("revision"),
            "sources": [
                {
                    "id": item["id"],
                    "manufacturer": item.get("manufacturer"),
                    "family": item.get("family"),
                    "product": item.get("product"),
                    "format": item.get("format"),
                    "license": (item.get("license") or {}).get("spdx"),
                    "redistributable": license_allows_publish(item),
                    "status": (item.get("acquisition") or {}).get("status", "available"),
                }
                for item in sources
            ],
        })
        return 0
    errors = []
    for source in sources:
        errors.extend(validate_source(source))
    _print({"status": "ok" if not errors else "invalid", "sources": len(sources), "errors": errors})
    return 0 if not errors else 2


def command_acquire(args) -> int:
    registry = _registry(args)
    cache = Path(args.cache)
    selected = [sources_by_id(registry)[args.source_id]] if args.source_id else [
        item for item in registry.get("sources", [])
        if item.get("sha256") and (item.get("acquisition") or {}).get("status") not in ("blocked", "manual", "unsupported")
    ]
    rows = []
    failed = []
    for source in selected:
        try:
            fetch = fetch_source(source, cache, allow_unverified=args.allow_unverified)
            materialized = materialize_source(source, fetch, cache)
            rows.append({
                "id": source["id"],
                "status": fetch["status"],
                "artifact": fetch["path"],
                "sha256": fetch["sha256"],
                "size_bytes": fetch["size_bytes"],
                "materialized": str(materialized),
                "candidate_members": fetch.get("candidate_members", []),
            })
        except Exception as error:  # noqa: BLE001 - source failure must not abort the batch
            failed.append({"id": source.get("id"), "error": str(error)})
    _print({"acquired": rows, "failed": failed, "cache": str(cache)})
    return 0 if not failed else 1


def command_import(args) -> int:
    source = _source_or_fail(_registry(args), args.source_id)
    path = Path(args.input)
    if not path.exists():
        return _fail(f"input not found: {path}")
    conversion = None
    fetch = {"sha256": None, "size_bytes": None}
    if source.get("format") in ("eagle", "altium", "pads") and path.suffix.casefold() not in (".kicad_pcb",):
        converted = Path(args.output).parent / f"{source['board_id']}.kicad_pcb"
        conversion = convert_to_kicad(source, path, converted, kicad_cli=args.kicad_cli)
        path = Path(conversion["output"])
    result = _import_one(source, path, Path(args.output), kind=args.kind, pnp=args.pnp, fetch=fetch, conversion=conversion)
    _print(result)
    return 0 if result["status"] == "pass" else 1


def command_batch(args) -> int:
    registry = _registry(args)
    cache = Path(args.cache)
    output_root = Path(args.output)
    artifacts_by_board = {}
    results = []
    for source in registry.get("sources", []):
        if args.source and source["id"] not in args.source:
            continue
        acquisition = source.get("acquisition") or {}
        if acquisition.get("status") in ("blocked", "unsupported", "manual"):
            results.append({
                "id": source["id"],
                "status": "skipped",
                "reason": f"acquisition marked {acquisition['status']}: {acquisition.get('reason', '')}".strip(),
            })
            continue
        if source.get("sha256") is None:
            results.append({"id": source["id"], "status": "skipped", "reason": "source artifact hash not registered"})
            continue
        try:
            path, fetch, conversion = _materialized_source(args, source, cache)
            board_output = output_root / "boards" / source["board_id"]
            result = _import_one(source, path, board_output, kind=source.get("kind", "reference"),
                                 pnp=Path(args.pnp) if args.pnp else None, fetch=fetch, conversion=conversion)
            artifacts = load_artifacts(board_output)
            artifacts_by_board[source["board_id"]] = artifacts
            results.append(result)
        except Exception as error:  # noqa: BLE001 - source failure must not abort the batch
            results.append({"id": source["id"], "status": "failed", "error": str(error)})
    catalog_result = None
    if artifacts_by_board and not args.no_catalog:
        catalog_result = build_catalog(
            artifacts_by_board,
            output_root / "catalog" / "reference-v1",
            public_only=not args.include_restricted,
            source_set=registry.get("revision", "initial"),
        )
    _print({
        "status": "complete" if all(item["status"] in ("pass", "skipped") for item in results) else "partial",
        "results": results,
        "catalog": catalog_result,
    })
    return 0 if all(item["status"] in ("pass", "skipped") for item in results) else 1


def command_validate(args) -> int:
    artifacts = load_artifacts(args.directory)
    result = validate_artifacts(artifacts)
    _print(result)
    return 0 if result["status"] == "pass" else 1


def command_build_catalog(args) -> int:
    root = Path(args.artifacts)
    artifacts_by_board = {}
    for directory in sorted(path for path in root.iterdir() if path.is_dir()):
        if (directory / "summary.json").exists():
            artifacts_by_board[directory.name] = load_artifacts(directory)
    if not artifacts_by_board:
        return _fail(f"no artifact directories under {root}")
    result = build_catalog(
        artifacts_by_board, args.output,
        public_only=not args.include_restricted,
        source_set=args.source_set,
    )
    _print(result)
    return 0


def command_pack(args) -> int:
    _print(pack_catalog(args.catalog, args.output, quality=args.quality))
    return 0


def command_verify(args) -> int:
    root = resolve_catalog_root(args.directory)
    manifest = read_json(root / "manifest.json")
    schema = manifest.get("schema")
    if schema == "kicad-scene-reference-package/1":
        _print(verify_package(root, args.original))
    else:
        _print(verify_catalog(root))
    return 0


def _open_catalog(args) -> Catalog:
    return Catalog(args.catalog)


def command_search(args) -> int:
    catalog = _open_catalog(args)
    rows = catalog.search(args.query, limit=args.limit)
    if args.kind:
        rows = [row for row in rows if args.kind in row.get("patterns", "").split()]
    _print({"query": args.query, "count": len(rows), "results": rows})
    return 0


def command_board(args) -> int:
    catalog = _open_catalog(args)
    _print(catalog.board(args.board_id))
    return 0


def command_patterns(args) -> int:
    catalog = _open_catalog(args)
    rows = catalog.patterns(args.board_id, kind=args.kind)
    _print({"board_id": args.board_id, "count": len(rows), "patterns": rows})
    return 0


def command_view(args) -> int:
    artifacts = load_artifacts(args.directory)
    result = build_viewer(artifacts, args.output)
    if args.png:
        result["png"] = render_png(args.output, args.png)
    _print(result)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="kicad-reference", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    source = sub.add_parser("sources", help="inspect the source registry")
    source.add_argument("action", choices=["list", "verify"])
    source.add_argument("--registry")
    source.set_defaults(func=command_sources)

    acquire = sub.add_parser("acquire", help="download and verify registered sources")
    acquire.add_argument("source_id", nargs="?")
    acquire.add_argument("--registry")
    acquire.add_argument("--cache", default="cache")
    acquire.add_argument("--allow-unverified", action="store_true")
    acquire.set_defaults(func=command_acquire)

    imp = sub.add_parser("import", help="import one board and write reference artifacts")
    imp.add_argument("input")
    imp.add_argument("--source-id", required=True)
    imp.add_argument("--output", required=True)
    imp.add_argument("--kind", default="reference", choices=["reference", "benchmark"])
    imp.add_argument("--pnp")
    imp.add_argument("--registry")
    imp.add_argument("--kicad-cli", default="kicad-cli")
    imp.set_defaults(func=command_import)

    batch = sub.add_parser("batch", help="acquire, extract and catalog registered sources")
    batch.add_argument("--source", action="append")
    batch.add_argument("--registry")
    batch.add_argument("--cache", default="cache")
    batch.add_argument("--output", default="outputs/corpus")
    batch.add_argument("--pnp")
    batch.add_argument("--include-restricted", action="store_true")
    batch.add_argument("--no-catalog", action="store_true")
    batch.add_argument("--allow-unverified", action="store_true")
    batch.add_argument("--kicad-cli", default="kicad-cli")
    batch.set_defaults(func=command_batch)

    validate = sub.add_parser("validate", help="validate one extracted artifact directory")
    validate.add_argument("directory")
    validate.set_defaults(func=command_validate)

    build = sub.add_parser("build-catalog", help="build a catalog from artifact directories")
    build.add_argument("artifacts")
    build.add_argument("--output", required=True)
    build.add_argument("--include-restricted", action="store_true")
    build.add_argument("--source-set", default="initial")
    build.set_defaults(func=command_build_catalog)

    pack = sub.add_parser("pack", help="Brotli-compress a catalog")
    pack.add_argument("catalog")
    pack.add_argument("--output", required=True)
    pack.add_argument("--quality", type=int, default=6)
    pack.set_defaults(func=command_pack)

    verify = sub.add_parser("verify", help="verify a catalog or compressed package")
    verify.add_argument("directory")
    verify.add_argument("--original")
    verify.set_defaults(func=command_verify)

    search = sub.add_parser("search", help="search a catalog")
    search.add_argument("catalog")
    search.add_argument("query")
    search.add_argument("--kind")
    search.add_argument("--limit", type=int, default=20)
    search.set_defaults(func=command_search)

    board = sub.add_parser("board", help="show a board summary")
    board.add_argument("catalog")
    board.add_argument("board_id")
    board.set_defaults(func=command_board)

    patterns = sub.add_parser("patterns", help="show board patterns")
    patterns.add_argument("catalog")
    patterns.add_argument("board_id")
    patterns.add_argument("--kind")
    patterns.set_defaults(func=command_patterns)

    view = sub.add_parser("view", help="write a self-contained review page")
    view.add_argument("directory")
    view.add_argument("--output", required=True)
    view.add_argument("--png")
    view.set_defaults(func=command_view)
    return parser


def main(argv=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except (AcquisitionError, CatalogError, OSError, ValueError) as error:
        return _fail(str(error))


if __name__ == "__main__":
    raise SystemExit(main())
