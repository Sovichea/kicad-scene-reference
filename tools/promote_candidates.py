#!/usr/bin/env python3
"""Promote candidate GitHub PCB files into the pinned source registry.

Candidates live under ``sources/candidates/``. The script resolves the current
commit for each repository, downloads the exact file, records its SHA-256 and
size, applies the license policy, and rewrites the packaged source registry.
It never edits upstream sources and keeps downloads under ``cache/``.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import tempfile
import urllib.parse
import urllib.request
from pathlib import Path

from kicad_scene_reference.provenance import sha256_file

ROOT = Path(__file__).resolve().parents[1]
REGISTRY = ROOT / "src" / "kicad_scene_reference" / "data" / "sources.json"
API = "https://api.github.com"
ALLOWED_PUBLIC = {
    "Apache-2.0", "MIT", "BSD-2-Clause", "BSD-3-Clause",
    "CC0-1.0", "CC-BY-4.0", "CC-BY-SA-4.0",
}
REVIEW_ONLY = {"GPL-2.0", "GPL-3.0", "AGPL-3.0", "LGPL-2.1", "LGPL-3.0"}


def _token() -> str | None:
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if token:
        return token
    try:
        return subprocess.check_output(["gh", "auth", "token"], text=True).strip()
    except Exception:  # noqa: BLE001 - gh is optional
        return None


def _headers() -> dict[str, str]:
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "kicad-reference-promote/1"}
    token = _token()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def _cache_json(path: str, cache_dir: Path) -> dict:
    key = cache_dir / (urllib.parse.quote(path, safe="") + ".json")
    if key.exists():
        return json.loads(key.read_text(encoding="utf-8"))
    request = urllib.request.Request(API + path, headers=_headers())
    with urllib.request.urlopen(request, timeout=60) as response:
        value = json.loads(response.read().decode("utf-8"))
    key.parent.mkdir(parents=True, exist_ok=True)
    key.write_text(json.dumps(value), encoding="utf-8")
    return value


def _download(url: str, target: Path, max_bytes: int = 128 * 1024 * 1024) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    request = urllib.request.Request(url, headers={
        "User-Agent": "kicad-reference-promote/1",
        "Accept": "application/octet-stream",
    })
    with urllib.request.urlopen(request, timeout=120) as response, tempfile.NamedTemporaryFile(
        dir=target.parent, delete=False, suffix=target.suffix
    ) as handle:
        total = 0
        while True:
            chunk = response.read(1024 * 1024)
            if not chunk:
                break
            total += len(chunk)
            if total > max_bytes:
                raise RuntimeError(f"file exceeds {max_bytes} bytes")
            handle.write(chunk)
        temp = Path(handle.name)
    temp.replace(target)


def _format_for(path: str) -> str:
    lower = path.casefold()
    if lower.endswith(".kicad_pcb"):
        return "kicad"
    if lower.endswith(".brd"):
        return "eagle"
    if lower.endswith((".pcbdoc", ".pcb")):
        return "altium"
    raise ValueError(f"unsupported candidate file: {path}")


def _license(source: dict, repo: dict) -> dict:
    explicit = source.get("license")
    if explicit:
        return explicit
    spdx = (repo.get("license") or {}).get("spdx_id") or "NOASSERTION"
    if spdx in ALLOWED_PUBLIC:
        redistribution = "allowed"
        publish = True
        name = (repo.get("license") or {}).get("name", spdx)
        url = (repo.get("license") or {}).get("url", "")
    elif spdx in REVIEW_ONLY:
        redistribution = "allowed"
        publish = False
        name = (repo.get("license") or {}).get("name", spdx)
        url = (repo.get("license") or {}).get("url", "")
    else:
        redistribution = "unknown"
        publish = False
        name = (repo.get("license") or {}).get("name", "No machine-recognized license")
        url = (repo.get("license") or {}).get("url", "")
    return {
        "spdx": spdx,
        "name": name,
        "url": url,
        "redistribution": redistribution,
        "publish_derived": publish,
        "attribution": f"{source['manufacturer']} {source['product']}",
    }


def promote(candidates_path: Path, *, cache_dir: Path, replace: bool, dry_run: bool) -> dict:
    registry = json.loads(REGISTRY.read_text(encoding="utf-8"))
    existing = {source["id"]: source for source in registry.get("sources", [])}
    data = json.loads(candidates_path.read_text(encoding="utf-8"))
    api_cache = cache_dir / "github-api"
    api_cache.mkdir(parents=True, exist_ok=True)
    added = []
    skipped = []
    failed = []
    for candidate in data.get("candidates", []):
        source_id = candidate["id"]
        if source_id in existing and not replace:
            skipped.append({"id": source_id, "reason": "already registered"})
            continue
        repo_name = candidate["repo"]
        try:
            repo = _cache_json(f"/repos/{repo_name}", api_cache)
            branch = candidate.get("branch") or repo.get("default_branch")
            commit_data = _cache_json(f"/repos/{repo_name}/commits/{branch}", api_cache)
            commit = candidate.get("commit") or commit_data["sha"]
            path = candidate["path"].lstrip("/")
            source_format = candidate.get("format") or _format_for(path)
            filename = Path(path).name
            target = cache_dir / "registry" / source_id / filename
            if not target.exists():
                raw_url = (
                    "https://raw.githubusercontent.com/" + repo_name + "/"
                    + commit + "/" + urllib.parse.quote(path, safe="/")
                )
                _download(raw_url, target)
            size = target.stat().st_size
            digest = sha256_file(target)
            descriptor = {
                "id": source_id,
                "board_id": source_id,
                "manufacturer": candidate["manufacturer"],
                "family": candidate["family"],
                "product": candidate["product"],
                "revision": candidate.get("revision") or f"{branch}-{commit[:7]}",
                "kind": candidate.get("kind", "reference"),
                "format": source_format,
                "url": (
                    "https://raw.githubusercontent.com/" + repo_name + "/"
                    + commit + "/" + urllib.parse.quote(path, safe="/")
                ),
                "source_page": repo.get("html_url", f"https://github.com/{repo_name}"),
                "commit": commit,
                "sha256": digest,
                "size_bytes": size,
                "license": _license(candidate, repo),
                "notes": [
                    f"GitHub path: {path}",
                    "Hash and size were measured by tools/promote_candidates.py.",
                ] + list(candidate.get("notes", [])),
            }
            if candidate.get("acquisition"):
                descriptor["acquisition"] = dict(candidate["acquisition"])
            if dry_run:
                added.append({"id": source_id, "sha256": digest, "size_bytes": size, "dry_run": True})
            else:
                existing[source_id] = descriptor
                added.append({"id": source_id, "sha256": digest, "size_bytes": size,
                              "publish": descriptor["license"]["publish_derived"]})
        except Exception as error:  # noqa: BLE001 - one candidate must not abort promotion
            failed.append({"id": source_id, "error": str(error)})
    if not dry_run:
        registry["sources"] = [existing[key] for key in sorted(existing)]
        registry["revision"] = "expanded-2026-12"
        REGISTRY.write_text(
            json.dumps(registry, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
            encoding="utf-8",
            newline="\n",
        )
    return {
        "status": "failed" if failed else "ok",
        "added": added,
        "skipped": skipped,
        "failed": failed,
        "registry": str(REGISTRY),
        "total_sources": len(existing),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidates", type=Path)
    parser.add_argument("--cache", type=Path, default=ROOT / "cache")
    parser.add_argument("--replace", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    result = promote(args.candidates, cache_dir=args.cache, replace=args.replace, dry_run=args.dry_run)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["status"] == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(main())
