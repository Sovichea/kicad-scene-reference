"""Hashing, canonical serialization and board identity helpers."""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterable
from pathlib import Path


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: str | Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def canonical(value) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


def canonical_file(value) -> bytes:
    return canonical(value) + b"\n"


def digest_json(value) -> str:
    return sha256_bytes(canonical(value))


def read_json(path: str | Path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def write_json(path: str | Path, value, *, indent: int | None = 2, canonical_form: bool = False) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    if canonical_form:
        target.write_bytes(canonical_file(value))
    else:
        target.write_text(
            json.dumps(value, ensure_ascii=False, sort_keys=True, indent=indent, allow_nan=False) + "\n",
            encoding="utf-8",
            newline="\n",
        )


_SAFE = re.compile(r"[^a-z0-9]+")


def slug(value: str, fallback: str = "item") -> str:
    result = _SAFE.sub("-", str(value).casefold()).strip("-")
    return result or fallback


def board_id(manufacturer: str, family: str, product: str, revision: str = "") -> str:
    parts = [manufacturer, family, product, revision]
    return "-".join(filter(None, (slug(item, "") for item in parts)))


def normalized_text(value) -> str:
    return " ".join(str(value or "").casefold().split())


def board_fingerprint(components: Iterable[dict], outline_bounds: list[float] | None) -> str:
    """Stable identity for deduplicating revisions and derivative board files.

    The fingerprint intentionally ignores absolute translation and uses integer
    micrometre placement so harmless floating-point formatting does not split
    otherwise identical placements.
    """
    rows = []
    for component in components:
        origin = component.get("origin_mm") or [0.0, 0.0]
        rows.append([
            normalized_text(component.get("reference")),
            normalized_text(component.get("value")),
            normalized_text(component.get("footprint")),
            component.get("side", "F"),
            round(float(origin[0]) * 1000),
            round(float(origin[1]) * 1000),
            round(float(component.get("rotation_deg", 0.0)) * 1000),
            int(bool(component.get("mirrored", False))),
        ])
    rows.sort()
    bounds = [round(float(value) * 1000) for value in (outline_bounds or [])]
    return digest_json({"components": rows, "outline_micrometres": bounds})
