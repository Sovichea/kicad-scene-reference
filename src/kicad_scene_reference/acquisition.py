"""Reproducible source acquisition, conversion and license gating.

Vendor archives and derived geometry stay in a local cache. Only sources whose
license explicitly permits redistribution may enter a public catalog. A failed
or unavailable source is reported as blocked, never silently replaced.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tarfile
import zipfile
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from .constants import SOURCE_SCHEMA
from .provenance import read_json, sha256_file, slug

DEFAULT_MAX_BYTES = 512 * 1024 * 1024
DEFAULT_TIMEOUT = 60
ARCHIVE_SUFFIXES = (".zip", ".tgz", ".tar.gz", ".tar", ".7z")


class AcquisitionError(RuntimeError):
    pass


@dataclass(slots=True)
class SourceContext:
    source: dict
    cache_dir: Path
    artifact: Path
    materialized: Path
    fetch: dict
    conversion: dict | None = None


def load_registry(path: str | Path | None = None) -> dict:
    if path is None:
        path = Path(__file__).with_name("data") / "sources.json"
    data = read_json(path)
    if data.get("schema") != SOURCE_SCHEMA:
        raise AcquisitionError(f"unsupported source registry schema {data.get('schema')!r}")
    return data


def sources_by_id(registry: dict) -> dict[str, dict]:
    result = {}
    for source in registry.get("sources", []):
        source_id = source.get("id")
        if not source_id:
            raise AcquisitionError("source registry entry has no id")
        if source_id in result:
            raise AcquisitionError(f"duplicate source id: {source_id}")
        result[source_id] = source
    return result


def validate_source(source: dict) -> list[str]:
    errors = []
    for key in ("id", "manufacturer", "family", "product", "format", "license"):
        if not source.get(key):
            errors.append(f"{source.get('id', '<unknown>')}: missing {key}")
    if source.get("format") not in ("kicad", "eagle", "altium", "pads", "odbpp", "gerber", "excellon"):
        errors.append(f"{source.get('id')}: unsupported format {source.get('format')!r}")
    license_data = source.get("license") or {}
    if license_data.get("redistribution") not in ("allowed", "restricted", "unknown"):
        errors.append(f"{source.get('id')}: invalid redistribution policy")
    if source.get("sha256") is not None and len(str(source["sha256"])) != 64:
        errors.append(f"{source.get('id')}: sha256 must be 64 hex characters")
    return errors


def _safe_member(name: str) -> bool:
    path = Path(name)
    return bool(name) and not path.is_absolute() and ".." not in path.parts and "\\" not in name


def _archive_members(path: Path) -> list[dict]:
    members = []
    text = str(path).casefold()
    try:
        if text.endswith(".zip"):
            with zipfile.ZipFile(path) as archive:
                for info in archive.infolist():
                    if info.is_dir():
                        continue
                    members.append({"name": info.filename, "size": info.file_size})
        elif text.endswith((".tgz", ".tar.gz", ".tar")):
            with tarfile.open(path) as archive:
                for info in archive.getmembers():
                    if info.isfile():
                        members.append({"name": info.name, "size": info.size})
        elif text.endswith(".7z"):
            members.append({"name": "<7z archive>", "size": path.stat().st_size})
    except (OSError, tarfile.TarError, zipfile.BadZipFile) as error:
        return [{"name": "<unreadable archive>", "size": 0, "error": str(error)}]
    return members


def _candidate_members(members: list[dict]) -> list[dict]:
    candidates = []
    for member in members:
        name = member.get("name", "")
        lower = name.casefold()
        if lower.endswith((".kicad_pcb", ".brd", ".pcb", ".pcbdoc", ".tgz", ".tar.gz", ".zip")) or "/odb/" in lower or "odb++" in lower:
            candidates.append(member)
    return candidates


def _download(url: str, target: Path, *, timeout: int, max_bytes: int) -> dict:
    parsed = urlparse(url)
    if parsed.scheme == "file":
        source_path = Path(parsed.path.lstrip("/")) if os.name == "nt" else Path(parsed.path)
        if not source_path.exists():
            raise AcquisitionError(f"local source not found: {source_path}")
        if source_path.stat().st_size > max_bytes:
            raise AcquisitionError("source exceeds size limit")
        shutil.copyfile(source_path, target)
        return {"url": url, "scheme": "file"}
    if parsed.scheme not in ("https", "http"):
        raise AcquisitionError(f"unsupported URL scheme: {parsed.scheme}")
    if parsed.scheme == "http":
        raise AcquisitionError("plain HTTP is not accepted for reference acquisition")
    request = Request(url, headers={
        "User-Agent": "kicad-scene-reference/0.1",
        "Accept": "*/*",
        "Accept-Encoding": "identity",
    })
    tmp = target.with_suffix(target.suffix + ".part")
    total = 0
    try:
        with urlopen(request, timeout=timeout) as response:
            final = urlparse(response.geturl())
            if final.scheme != "https":
                raise AcquisitionError("redirect left HTTPS")
            with tmp.open("wb") as handle:
                while True:
                    chunk = response.read(1024 * 1024)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > max_bytes:
                        raise AcquisitionError("source exceeds size limit")
                    handle.write(chunk)
        os.replace(tmp, target)
    except Exception:
        tmp.unlink(missing_ok=True)
        raise
    return {"url": url, "scheme": "https", "bytes": total}


def fetch_source(
    source: dict,
    cache_dir: str | Path = "cache",
    *,
    timeout: int = DEFAULT_TIMEOUT,
    max_bytes: int = DEFAULT_MAX_BYTES,
    allow_unverified: bool = False,
) -> dict:
    errors = validate_source(source)
    if errors:
        raise AcquisitionError("; ".join(errors))
    source_id = source["id"]
    root = Path(cache_dir) / slug(source_id)
    root.mkdir(parents=True, exist_ok=True)
    url = source.get("url")
    if not url:
        raise AcquisitionError(f"{source_id}: no acquisition URL")
    filename = source.get("filename") or Path(urlparse(url).path).name or "source.bin"
    target = root / filename
    if target.exists():
        expected = source.get("sha256")
        actual = sha256_file(target)
        if expected and actual != expected:
            raise AcquisitionError(f"{source_id}: cached artifact hash mismatch")
        members = _archive_members(target) if target.suffix.casefold() in (".zip", ".tgz", ".tar", ".7z") or filename.endswith(".tar.gz") else []
        return {
            "status": "cached",
            "source_id": source_id,
            "path": str(target),
            "sha256": actual,
            "size_bytes": target.stat().st_size,
            "members": members,
            "candidate_members": _candidate_members(members),
        }
    blocked = (source.get("acquisition") or {}).get("status")
    if blocked in ("blocked", "manual") and not allow_unverified:
        raise AcquisitionError(
            f"{source_id}: acquisition is marked {blocked}: "
            f"{(source.get('acquisition') or {}).get('reason', 'manual source placement required')}"
        )
    transport = _download(url, target, timeout=timeout, max_bytes=max_bytes)
    actual = sha256_file(target)
    expected = source.get("sha256")
    if expected and actual != expected:
        target.unlink(missing_ok=True)
        raise AcquisitionError(f"{source_id}: downloaded hash mismatch: {actual} != {expected}")
    size = target.stat().st_size
    if source.get("size_bytes") is not None and int(source["size_bytes"]) != size:
        target.unlink(missing_ok=True)
        raise AcquisitionError(f"{source_id}: downloaded size mismatch: {size} != {source['size_bytes']}")
    members = _archive_members(target) if filename.casefold().endswith((".zip", ".tgz", ".tar", ".7z", ".tar.gz")) else []
    return {
        "status": "downloaded",
        "source_id": source_id,
        "path": str(target),
        "sha256": actual,
        "size_bytes": size,
        "members": members,
        "candidate_members": _candidate_members(members),
        "transport": transport,
    }


def materialize_source(source: dict, fetch: dict, cache_dir: str | Path = "cache") -> Path:
    source_id = source["id"]
    artifact = Path(fetch["path"])
    member = source.get("member")
    if not member:
        return artifact
    if not _safe_member(member):
        raise AcquisitionError(f"{source_id}: unsafe archive member {member!r}")
    root = Path(cache_dir) / slug(source_id) / "source"
    root.mkdir(parents=True, exist_ok=True)
    target = root / Path(member).name
    if target.exists():
        expected = source.get("member_sha256")
        if expected and sha256_file(target) != expected:
            raise AcquisitionError(f"{source_id}: cached member hash mismatch")
        return target
    text = str(artifact).casefold()
    try:
        if text.endswith(".zip"):
            with zipfile.ZipFile(artifact) as archive:
                info = archive.getinfo(member)
                if info.file_size > DEFAULT_MAX_BYTES:
                    raise AcquisitionError("archive member exceeds size limit")
                with archive.open(info) as handle, target.open("wb") as output:
                    shutil.copyfileobj(handle, output)
        elif text.endswith((".tgz", ".tar.gz", ".tar")):
            with tarfile.open(artifact) as archive:
                info = archive.getmember(member)
                if not info.isfile() or info.size > DEFAULT_MAX_BYTES:
                    raise AcquisitionError("unsafe archive member")
                with archive.extractfile(info) as handle, target.open("wb") as output:
                    shutil.copyfileobj(handle, output)
        else:
            raise AcquisitionError(f"{source_id}: member extraction is not supported for this archive type")
    except (KeyError, OSError, tarfile.TarError, zipfile.BadZipFile) as error:
        raise AcquisitionError(f"{source_id}: cannot extract {member}: {error}") from error
    expected = source.get("member_sha256")
    if expected and sha256_file(target) != expected:
        target.unlink(missing_ok=True)
        raise AcquisitionError(f"{source_id}: extracted member hash mismatch")
    return target


def convert_to_kicad(
    source: dict,
    input_path: str | Path,
    output_path: str | Path,
    *,
    kicad_cli: str = "kicad-cli",
    timeout: int = 300,
) -> dict:
    source_format = source.get("format")
    if source_format == "kicad":
        return {"status": "native", "input": str(input_path), "output": str(input_path), "report": None}
    if source_format not in ("eagle", "altium", "pads"):
        raise AcquisitionError(f"{source['id']}: conversion is not supported for {source_format}")
    executable = shutil.which(kicad_cli) or (kicad_cli if Path(kicad_cli).exists() else None)
    if executable is None:
        raise AcquisitionError(
            f"{source['id']}: KiCad CLI ({kicad_cli}) is required for {source_format} conversion"
        )
    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    report_path = output.with_suffix(".import-report.json")
    command = [
        str(executable), "pcb", "import", "--format", source_format,
        "--report-format", "json", "--report-file", str(report_path),
        "-o", str(output), str(input_path),
    ]
    result = subprocess.run(command, capture_output=True, text=True, timeout=timeout, check=False)
    if result.returncode != 0:
        raise AcquisitionError(
            f"{source['id']}: KiCad conversion failed: {result.stderr.strip() or result.stdout.strip()}"
        )
    report = read_json(report_path) if report_path.exists() else None
    errors = (report or {}).get("errors", [])
    if errors:
        raise AcquisitionError(f"{source['id']}: KiCad conversion reported errors: {errors}")
    if not output.exists() or output.stat().st_size == 0:
        raise AcquisitionError(f"{source['id']}: conversion produced no board")
    return {
        "status": "converted",
        "input": str(input_path),
        "output": str(output),
        "converter": "kicad-cli",
        "command": command,
        "report": report,
        "output_sha256": sha256_file(output),
    }


def prepare_source(
    source: dict,
    cache_dir: str | Path = "cache",
    output_dir: str | Path | None = None,
    *,
    timeout: int = DEFAULT_TIMEOUT,
    max_bytes: int = DEFAULT_MAX_BYTES,
    kicad_cli: str = "kicad-cli",
    allow_unverified: bool = False,
) -> SourceContext:
    fetch = fetch_source(
        source, cache_dir,
        timeout=timeout, max_bytes=max_bytes, allow_unverified=allow_unverified,
    )
    materialized = materialize_source(source, fetch, cache_dir)
    conversion = None
    final_path = materialized
    if source.get("format") in ("eagle", "altium", "pads"):
        target = Path(output_dir or (Path(cache_dir) / slug(source["id"]) / "converted")) / f"{slug(source['id'])}.kicad_pcb"
        conversion = convert_to_kicad(source, materialized, target, kicad_cli=kicad_cli)
        final_path = Path(conversion["output"])
    return SourceContext(
        source=source,
        cache_dir=Path(cache_dir),
        artifact=Path(fetch["path"]),
        materialized=final_path,
        fetch=fetch,
        conversion=conversion,
    )


def license_allows_publish(source: dict) -> bool:
    policy = source.get("license") or {}
    return policy.get("redistribution") == "allowed" and bool(policy.get("publish_derived"))


def source_provenance(source: dict, fetch: dict, conversion: dict | None = None) -> dict:
    return {
        "source_id": source["id"],
        "manufacturer": source["manufacturer"],
        "family": source["family"],
        "product": source["product"],
        "revision": source.get("revision", ""),
        "source_page": source.get("source_page", ""),
        "url": source.get("url", ""),
        "commit": source.get("commit"),
        "archive_sha256": fetch.get("sha256"),
        "archive_size_bytes": fetch.get("size_bytes"),
        "member": source.get("member"),
        "member_sha256": source.get("member_sha256"),
        "format": source.get("format"),
        "license": source.get("license"),
        "conversion": conversion,
        "publication": {
            "redistributable": license_allows_publish(source),
            "policy": (source.get("license") or {}).get("redistribution", "unknown"),
        },
    }
