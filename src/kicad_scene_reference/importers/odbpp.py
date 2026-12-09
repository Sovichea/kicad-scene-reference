"""Validated ODB++ import for placement, pads, nets and copper evidence.

Supported scope:
- ODB++ design archives (zip, tar, tgz, extracted directory), including a
  manufacturing wrapper that contains one nested ODB++ archive.
- matrix copper layers and layer order;
- component and toeprint records with separate CAD origins;
- EDA NET/SNT/FID subnet mapping;
- line, pad, arc and surface features on positive copper layers;
- drill features referenced by SNT VIA, with through/blind/buried classification;
- board profile outline.

Unsupported records are reported. No connectivity is fabricated: pads without
a source net remain unconnected and features without an EDA subnet remain
`$NONE$`.
"""

from __future__ import annotations

import math
import os
import re
import tarfile
import tempfile
import zipfile
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from shapely.geometry import MultiPolygon, Point, Polygon
from shapely.ops import unary_union

from ..geometry import bbox_of_points, mm, normalize_angle, point_distance_mm
from ..model import BoardData, PadData, PartData, TrackData, ViaData, ZoneData


class OdbError(RuntimeError):
    pass


@dataclass(slots=True)
class Symbol:
    name: str
    kind: str
    width_mm: float = 0.0
    height_mm: float = 0.0
    diameter_mm: float = 0.0
    radius_mm: float = 0.0
    supported: bool = True


@dataclass(slots=True)
class Feature:
    index: int
    kind: str
    fields: list[str]
    contours: list[list[list[float]]] = field(default_factory=list)
    net: str | None = None


@dataclass(slots=True)
class OdbArchive:
    path: Path
    _kind: str
    _zip: zipfile.ZipFile | None = None
    _tar: tarfile.TarFile | None = None
    _root: Path | None = None
    _names: dict[str, str] = field(default_factory=dict)
    _originals: dict[str, str] = field(default_factory=dict)
    _temp_path: Path | None = None

    @classmethod
    def open(cls, path: str | Path) -> OdbArchive:
        path = Path(path)
        if path.is_dir():
            archive = cls(path, "dir", _root=path)
            archive._index_dir()
            return archive
        suffix = path.name.casefold()
        magic = path.read_bytes()[:4] if path.is_file() else b""
        is_zip = suffix.endswith(".zip") or magic[:2] == b"PK"
        is_tar = suffix.endswith((".tgz", ".tar.gz", ".tar")) or magic[:2] == b"\x1f\x8b"
        if is_zip:
            zf = zipfile.ZipFile(path)
            archive = cls(path, "zip", _zip=zf)
            archive._index_zip()
            archive._detect_nested(path)
            return archive
        if is_tar:
            tf = tarfile.open(path)  # noqa: SIM115 - archive is closed by OdbArchive.close()
            archive = cls(path, "tar", _tar=tf)
            archive._index_tar()
            return archive
        raise OdbError(f"unsupported ODB++ container: {path.suffix or path.name}")

    def close(self) -> None:
        if self._zip is not None:
            self._zip.close()
        if self._tar is not None:
            self._tar.close()
        if self._temp_path is not None:
            self._temp_path.unlink(missing_ok=True)
            self._temp_path = None

    def _index_dir(self) -> None:
        for file in self._root.rglob("*"):
            if file.is_file():
                name = file.relative_to(self._root).as_posix()
                self._originals[name] = name
        self._apply_prefix()

    def _index_zip(self) -> None:
        for name in self._zip.namelist():
            if not name.endswith("/"):
                self._originals[name] = name
        self._apply_prefix()

    def _index_tar(self) -> None:
        for member in self._tar.getmembers():
            if member.isfile():
                self._originals[member.name] = member.name
        self._apply_prefix()

    def _apply_prefix(self) -> None:
        prefix = ""
        for name in self._originals:
            if name.endswith("matrix/matrix"):
                prefix = name[: -len("matrix/matrix")]
                break
        if prefix:
            self._names = {
                name[len(prefix):]: name for name in self._originals if name.startswith(prefix)
            }
        else:
            self._names = dict(self._originals)

    def _detect_nested(self, outer: Path) -> None:
        if any(name.endswith("matrix/matrix") for name in self._names):
            return
        nested = [
            name for name in self._names
            if name.casefold().endswith((".tgz", ".tar.gz", ".tar"))
        ]
        if len(nested) != 1:
            raise OdbError("archive does not contain a single nested ODB++ archive")
        with self._zip.open(nested[0]) as handle:
            descriptor, name = tempfile.mkstemp(suffix=Path(nested[0]).suffix)
            os.close(descriptor)
            temp = Path(name)
            temp.write_bytes(handle.read())
        inner = OdbArchive.open(temp)
        # Adopt the inner archive. The temporary file lives as long as the process.
        self._kind = inner._kind
        self._zip = inner._zip
        self._tar = inner._tar
        self._root = inner._root
        self._names = inner._names
        self._originals = inner._originals
        self._temp_path = temp
        inner._temp_path = None

    def names(self) -> list[str]:
        return sorted(self._names)

    def has(self, name: str) -> bool:
        return name in self._names

    def read(self, name: str) -> bytes:
        if name not in self._names:
            raise OdbError(f"missing ODB++ member: {name}")
        original = self._names[name]
        if self._kind == "dir":
            return (self._root / original).read_bytes()
        if self._kind == "zip":
            return self._zip.read(original)
        handle = self._tar.extractfile(original)
        if handle is None:
            raise OdbError(f"cannot read ODB++ member: {name}")
        return handle.read()

    def text(self, name: str) -> str:
        return self.read(name).decode("latin1")

    def find_step(self) -> str:
        for name in self.names():
            match = re.match(r"(steps/[^/]+)/stephdr$", name)
            if match:
                return match.group(1)
        for name in self.names():
            match = re.match(r"(steps/[^/]+)/layers/", name)
            if match:
                return match.group(1)
        raise OdbError("no ODB++ step directory found")

    def resolve_step_member(self, step: str, relative: str) -> str:
        name = f"{step}/{relative}"
        if self.has(name):
            return name
        raise OdbError(f"missing step member: {name}")


def _units(text: str, default: str = "INCH") -> str:
    # ODB++ 8.1 U4, p. 166: file -> product model -> imperial.
    match = re.search(r"^UNITS=(\w+)", text, re.MULTILINE)
    units = match.group(1).upper() if match else default
    if units not in {"MM", "INCH"}:
        raise OdbError(f"unsupported coordinate units: {units}")
    return units


def _to_mm(value: float, units: str) -> float:
    return float(value) * 25.4 if units == "INCH" else float(value)


def _symbol_mm(value: str, suffix: str, layer_units: str) -> float:
    number = float(value)
    if suffix == "M":
        return number / 1000.0
    if suffix == "I":
        return number * 0.0254
    if layer_units == "INCH":
        return number * 0.0254
    return number / 1000.0


def parse_symbol(index: int, text: str, layer_units: str) -> Symbol:
    parts = text.split()
    name = parts[0]
    suffix = parts[1] if len(parts) > 1 and parts[1] in ("I", "M") else ""
    lower = name.casefold()
    try:
        if lower.startswith("r") and len(lower) > 1 and (lower[1].isdigit() or lower[1] == "."):
            diameter = _symbol_mm(lower[1:], suffix, layer_units)
            return Symbol(name, "circle", diameter_mm=diameter)
        if lower.startswith("rect"):
            body = lower[4:]
            pieces = body.split("x")
            width = _symbol_mm(pieces[0], suffix, layer_units)
            height = _symbol_mm(pieces[1], suffix, layer_units) if len(pieces) > 1 else width
            radius = 0.0
            for piece in pieces[2:]:
                if piece.startswith("r"):
                    radius = _symbol_mm(piece[1:], suffix, layer_units)
            return Symbol(name, "rect", width_mm=width, height_mm=height, radius_mm=radius)
        if lower.startswith("oval"):
            pieces = lower[4:].split("x")
            width = _symbol_mm(pieces[0], suffix, layer_units)
            height = _symbol_mm(pieces[1], suffix, layer_units) if len(pieces) > 1 else width
            return Symbol(name, "oval", width_mm=width, height_mm=height)
        if lower.startswith("s") and lower[1:].replace(".", "", 1).isdigit():
            width = _symbol_mm(lower[1:], suffix, layer_units)
            return Symbol(name, "square", width_mm=width, height_mm=width)
        if lower.startswith("oct"):
            width = _symbol_mm(lower[3:], suffix, layer_units)
            return Symbol(name, "octagon", width_mm=width, height_mm=width)
    except (TypeError, ValueError):
        return Symbol(name, "unsupported", supported=False)
    return Symbol(name, "unsupported", supported=False)


def _shape_geometry(symbol: Symbol, center: tuple[float, float], angle: float):
    if not symbol.supported:
        return None
    if symbol.kind == "circle":
        return Point(center).buffer(symbol.diameter_mm / 2.0, quad_segs=48)
    if symbol.kind in ("square", "rect", "oval", "octagon"):
        width = symbol.width_mm
        height = symbol.height_mm or width
        from shapely.geometry import box as shapely_box
        if symbol.kind == "oval":
            from shapely.affinity import rotate as shapely_rotate
            geometry = Point(center).buffer(min(width, height) / 2.0, quad_segs=32)
            if width != height:
                geometry = shapely_box(center[0] - width / 2, center[1] - height / 2,
                                       center[0] + width / 2, center[1] + height / 2)
            return geometry
        geometry = shapely_box(center[0] - width / 2, center[1] - height / 2,
                               center[0] + width / 2, center[1] + height / 2)
        if angle:
            from shapely.affinity import rotate as shapely_rotate
            geometry = shapely_rotate(geometry, -angle, origin=center)
        return geometry
    return None


def _net_sections(text: str) -> dict[int, str]:
    names = {}
    current = None
    for line in text.splitlines():
        match = re.match(r"#NET (\d+)\s*$", line)
        if match:
            current = int(match.group(1))
            continue
        if current is not None and line.startswith("NET "):
            name = line.split(None, 1)[1].split(";", 1)[0].strip()
            names[current] = name
            current = None
    return names


def _eda_mapping(text: str, layer_alias: dict[str, str] | None = None, *, feature_roles: dict[tuple[str, int], set[str]] | None = None) -> tuple[list[str], dict[tuple[str, int], set[str]], dict[tuple[str, int, int], set[str]], dict[int, str]]:
    """Return layer names, feature-net map, toeprint-net map and net names."""
    layer_alias = layer_alias or {}
    layer_names: list[str] = []
    net_names: dict[int, str] = {}
    feature_nets: dict[tuple[str, int], set[str]] = defaultdict(set)
    toeprint_nets: dict[tuple[str, int, int], set[str]] = defaultdict(set)
    current_net = None
    current_snt = None
    for line in text.splitlines():
        if line.startswith("LYR "):
            layer_names = line.split()[1:]
        elif line.startswith("NET "):
            name = line.split(None, 1)[1].split(";", 1)[0].strip()
            current_net = name
            current_snt = None
        elif line.startswith("SNT "):
            args = line.split()
            current_snt = args[1] if len(args) > 1 else None
            if current_net is not None and current_snt == "TOP" and len(args) >= 5:
                toeprint_nets[(args[2], int(args[3]), int(args[4]))].add(current_net)
        elif line.startswith("FID ") and current_net is not None:
            args = line.split()
            if len(args) < 4:
                continue
            kind, layer_index, feature_index = args[1], int(args[2]), int(args[3])
            raw_layer = layer_names[layer_index] if 0 <= layer_index < len(layer_names) else ""
            layer_name = layer_alias.get(raw_layer.casefold(), raw_layer)
            if layer_name and (kind == "C" or (kind == "H" and current_snt == "VIA")):
                key = (layer_name.casefold(), feature_index)
                feature_nets[key].add(current_net)
                if feature_roles is not None and current_snt:
                    feature_roles.setdefault(key, set()).add(current_snt)
    return layer_names, feature_nets, toeprint_nets, net_names


def _parse_matrix(text: str) -> list[dict]:
    layers = []
    for block in re.findall(r"LAYER\s*\{(.*?)\}", text, re.DOTALL):
        values = {}
        for line in block.splitlines():
            if "=" in line:
                key, value = line.split("=", 1)
                values[key.strip()] = value.strip()
        if values:
            layers.append(values)
    return layers


def _layer_name(name: str) -> str:
    upper = name.upper()
    if upper in ("F.CU", "TOP"):
        return "F.Cu"
    if upper in ("B.CU", "BOTTOM"):
        return "B.Cu"
    match = re.fullmatch(r"IN(\d+)\.CU", upper)
    if match:
        return f"In{int(match.group(1))}.Cu"
    return name


def _parse_profile(text: str, units: str):
    contours = []
    current = None
    for line in text.splitlines():
        if line.startswith("OB "):
            if current:
                contours.append(current)
            fields = line.split()
            current = [[_to_mm(fields[1], units), _to_mm(fields[2], units)]]
        elif line.startswith("OS ") and current is not None:
            fields = line.split()
            current.append([_to_mm(fields[1], units), _to_mm(fields[2], units)])
        elif line.startswith("OE") and current is not None:
            contours.append(current)
            current = None
    if current:
        contours.append(current)
    polygons = []
    for contour in contours:
        if len(contour) < 3:
            continue
        try:
            polygon = Polygon(contour)
            if polygon.is_valid and polygon.area > 0:
                polygons.append(polygon)
        except Exception:  # noqa: BLE001, S112 - skip malformed profile contour
            continue
    if not polygons:
        return None
    return unary_union(polygons)


def _parse_features(text: str, layer_units: str) -> tuple[dict[int, Symbol], list[Feature], list[str]]:
    symbols: dict[int, Symbol] = {}
    features: list[Feature] = []
    unsupported: list[str] = []
    current_surface: Feature | None = None
    current_contour: list[list[float]] | None = None
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith(("#", "UNITS=", "ID=")):
            continue
        if line.startswith("F "):
            continue
        if line.startswith("$"):
            fields = line[1:].split(None, 1)
            if len(fields) >= 2:
                index = int(fields[0])
                symbols[index] = parse_symbol(index, fields[1], layer_units)
            continue
        if line.startswith(("@", "&")):
            continue
        fields = line.split(";", 1)[0].split()
        record = fields[0] if fields else ""
        if record == "SE":
            if current_contour and current_surface is not None:
                current_surface.contours.append(current_contour)
            current_surface = None
            current_contour = None
            continue
        tag = record
        if record in ("OB", "OS", "OC", "OE"):
            if current_surface is None:
                unsupported.append(f"contour record without surface: {line[:40]}")
                continue
            if record == "OB":
                if current_contour:
                    current_surface.contours.append(current_contour)
                if len(fields) >= 3:
                    current_contour = [[_to_mm(fields[1], layer_units), _to_mm(fields[2], layer_units)]]
                else:
                    current_contour = []
            elif record == "OS" and current_contour is not None and len(fields) >= 3:
                current_contour.append([_to_mm(fields[1], layer_units), _to_mm(fields[2], layer_units)])
            elif record == "OC" and current_contour is not None and len(fields) >= 6:
                # OC end_x end_y center_x center_y cw
                end = (_to_mm(fields[1], layer_units), _to_mm(fields[2], layer_units))
                center = (_to_mm(fields[3], layer_units), _to_mm(fields[4], layer_units))
                clockwise = fields[5].upper() == "Y"
                start = tuple(current_contour[-1]) if current_contour else center
                current_contour.extend(_arc_points(start, end, center, clockwise))
            elif record == "OE":
                if current_contour:
                    current_surface.contours.append(current_contour)
                current_contour = None
            continue
        if tag in ("L", "P", "A", "S", "T", "B"):
            feature = Feature(index=len(features), kind=tag, fields=fields)
            features.append(feature)
            if tag == "S":
                current_surface = feature
                current_contour = None
            else:
                current_surface = None
                current_contour = None
            if tag in ("T", "B"):
                unsupported.append(f"{tag} feature is not projected")
            continue
        unsupported.append(f"unknown feature record: {line[:40]}")
    if current_contour and current_surface is not None:
        current_surface.contours.append(current_contour)
    return symbols, features, unsupported


def _arc_points(start, end, center, clockwise: bool, steps: int = 24):
    ax, ay = start
    bx, by = end
    cx, cy = center
    radius = math.hypot(ax - cx, ay - cy)
    if radius <= 1e-9:
        return [list(end)]
    start_angle = math.atan2(ay - cy, ax - cx)
    end_angle = math.atan2(by - cy, bx - cx)
    if clockwise:
        sweep = (start_angle - end_angle) % (2 * math.pi)
        sign = -1
    else:
        sweep = (end_angle - start_angle) % (2 * math.pi)
        sign = 1
    return [
        [cx + radius * math.cos(start_angle + sign * sweep * i / steps),
         cy + radius * math.sin(start_angle + sign * sweep * i / steps)]
        for i in range(1, steps + 1)
    ]


def _surface_polygon(contours: list[list[list[float]]]):
    if not contours:
        return None
    polygons = []
    for contour in contours:
        if len(contour) < 3:
            continue
        try:
            polygon = Polygon(contour)
            if not polygon.is_valid:
                from shapely import make_valid
                polygon = make_valid(polygon)
            if isinstance(polygon, MultiPolygon):
                polygons.extend(item for item in polygon.geoms if item.area > 0)
            elif polygon.area > 0:
                polygons.append(polygon)
        except Exception:  # noqa: BLE001, S112 - skip malformed surface contour
            continue
    if not polygons:
        return None
    outer = max(polygons, key=lambda item: item.area)
    holes = [polygon for polygon in polygons if polygon is not outer and outer.contains(polygon)]
    if holes:
        try:
            return Polygon(outer.exterior.coords, [hole.exterior.coords for hole in holes])
        except Exception:  # noqa: BLE001, S110 - fall back to union of valid contours
            pass
    return unary_union(polygons)


def _feature_at(feature: Feature, units: str) -> tuple[float, float] | None:
    if feature.kind == "L" and len(feature.fields) >= 6:
        return (_to_mm(feature.fields[1], units), _to_mm(feature.fields[2], units))
    if feature.kind == "P" and len(feature.fields) >= 4:
        return (_to_mm(feature.fields[1], units), _to_mm(feature.fields[2], units))
    if feature.kind == "A" and len(feature.fields) >= 8:
        return (_to_mm(feature.fields[1], units), _to_mm(feature.fields[2], units))
    return None


def _component_properties(text: str) -> dict[str, str]:
    properties = {}
    for line in text.splitlines():
        if line.startswith("PRP "):
            fields = line.split(None, 2)
            if len(fields) >= 3:
                value = fields[2].strip()
                if value.startswith("'") and value.endswith("'"):
                    value = value[1:-1]
                properties[fields[1]] = value
    return properties


def _parse_pnp(path: Path | None) -> dict[str, dict]:
    if path is None:
        return {}
    result = {}
    text = path.read_text(encoding="latin1")
    pattern = re.compile(
        r"^(\S+)\s+(.+?)\s+(TopLayer|BottomLayer)\s+(\S+)\s+(-?\d+(?:\.\d+)?)\s+"
        r"(-?\d+(?:\.\d+)?)\s+(-?\d+(?:\.\d+)?)\s*(.*)$"
    )
    for line in text.splitlines():
        match = pattern.match(line.strip())
        if not match:
            continue
        reference, comment, side, footprint, x, y, rotation, description = match.groups()
        result[reference] = {
            "center_mm": [float(x), float(y)],
            "rotation_deg": float(rotation),
            "side": "F" if side == "TopLayer" else "B",
            "footprint": footprint,
            "comment": comment,
            "description": description.strip(),
        }
    return result


def load_odb_board(path: str | Path, *, pnp_path: str | Path | None = None) -> BoardData:
    archive = OdbArchive.open(path)
    try:
        return _load_archive(archive, Path(path), pnp_path)
    finally:
        archive.close()


def _load_archive(archive: OdbArchive, source_path: Path, pnp_path: str | Path | None) -> BoardData:
    info = archive.text("misc/info") if archive.has("misc/info") else ""
    base_units = _units(info)
    altium_source = bool(re.search(r"^ODB_SOURCE=Altium Designer", info, re.MULTILINE | re.IGNORECASE))
    step = archive.find_step()
    matrix_text = archive.text("matrix/matrix") if archive.has("matrix/matrix") else ""
    matrix_layers = _parse_matrix(matrix_text)
    feature_dirs = []
    matrix_copper_names = {
        row.get("NAME", "").casefold() for row in matrix_layers
        if row.get("TYPE", "").upper() in {"SIGNAL", "POWER_GROUND", "MIXED", "PLANE"}
        and row.get("CONTEXT", "BOARD").upper() == "BOARD"
    }
    for name in archive.names():
        match = re.match(rf"{re.escape(step)}/layers/([^/]+)/features$", name)
        if not match:
            continue
        directory = match.group(1)
        lower = directory.casefold()
        if lower in matrix_copper_names or (lower.endswith(".cu") and not lower.startswith(("drill", "comp"))):
            feature_dirs.append(directory)

    copper_rows = []
    for row in sorted(matrix_layers, key=lambda item: int(item.get("ROW", 0))):
        layer_type = row.get("TYPE", "").upper()
        name = row.get("NAME", "")
        if layer_type in ("DRILL", "ROUT", "DOCUMENT", "SOLDER_MASK", "SOLDER_PASTE", "COMPONENT", "SILK_SCREEN"):
            continue
        if "DRILL" in name.upper() or "ROUT" in name.upper():
            continue
        if layer_type in ("SIGNAL", "POWER_GROUND", "MIXED", "PLANE") or name.upper().endswith(".CU"):
            copper_rows.append(row)
    if not copper_rows:
        copper_rows = [{"NAME": directory, "TYPE": "SIGNAL", "ROW": str(index)}
                       for index, directory in enumerate(feature_dirs)]

    copper_layers = []
    stackup = []
    layer_alias = {}
    layer_dirs = {}
    inner_index = 0
    unused = set(feature_dirs)
    for row in copper_rows:
        name = row.get("NAME", "")
        upper = name.upper()
        if upper in {"F.CU", "TOP", "TOP_LAYER"}:
            canonical = "F.Cu"
        elif upper in {"B.CU", "BOTTOM", "BOTTOM_LAYER"}:
            canonical = "B.Cu"
        else:
            inner_index += 1
            canonical = f"In{inner_index}.Cu"
        directory = next((item for item in feature_dirs if item.casefold() == name.casefold()), None)
        if directory is None:
            prefix = name.casefold().split(".")[0]
            matches = [item for item in sorted(unused) if item.casefold().startswith(prefix + ".")]
            if len(matches) == 1:
                directory = matches[0]
        # Never assign an unmatched physical layer by directory iteration order.
        if directory is not None:
            unused.discard(directory)
            layer_dirs[canonical] = directory
            layer_alias[directory.casefold()] = canonical
        layer_alias[name.casefold()] = canonical
        if canonical not in copper_layers:
            copper_layers.append(canonical)
            stackup.append({
                "name": canonical,
                "source_name": name,
                "type": row.get("TYPE", "SIGNAL"),
                "polarity": row.get("POLARITY", "POSITIVE"),
                "row": int(row.get("ROW", 0)),
            })
    # Add any copper feature directory not referenced by the matrix.
    for directory in sorted(unused):
        inner_index += 1
        canonical = f"In{inner_index}.Cu"
        layer_dirs[canonical] = directory
        layer_alias[directory.casefold()] = canonical
        if canonical not in copper_layers:
            copper_layers.append(canonical)
            stackup.append({"name": canonical, "source_name": directory, "type": "SIGNAL", "polarity": "POSITIVE", "row": len(copper_layers)})

    eda_member = f"{step}/eda/data"
    eda_text = archive.text(eda_member) if archive.has(eda_member) else ""
    feature_roles: dict[tuple[str, int], set[str]] = defaultdict(set)
    _names, feature_nets, toeprint_nets, net_names = _eda_mapping(eda_text, layer_alias, feature_roles=feature_roles)
    net_name_by_index = _net_sections(eda_text)

    parts: list[PartData] = []
    unsupported: list[str] = []
    approximations: list[str] = []
    copper_pads: list[dict] = []
    for side, component_dir, code in (("F", "comp_+_top", "T"), ("B", "comp_+_bot", "B")):
        member = f"{step}/layers/{component_dir}/components"
        if not archive.has(member):
            continue
        text = archive.text(member)
        component_units = _units(text, base_units)
        current_index = None
        current_cmp = None
        for line in text.splitlines():
            if line.startswith("# CMP "):
                current_index = int(line.split()[2])
                current_cmp = None
            elif line.startswith("CMP "):
                fields = line.split()
                if len(fields) < 8 or current_index is None:
                    unsupported.append(f"malformed component record: {line[:60]}")
                    continue
                try:
                    x = _to_mm(fields[2], component_units)
                    y = _to_mm(fields[3], component_units)
                    rotation = float(fields[4])
                    reference = fields[6]
                    package_name = fields[7]
                except (ValueError, IndexError):
                    unsupported.append(f"malformed component record: {line[:60]}")
                    continue
                current_cmp = PartData(
                    reference=reference,
                    origin_mm=(mm(x), mm(y)),
                    side=side,
                    rotation_deg=normalize_angle(rotation),
                    footprint=package_name,
                    mirrored=side == "B",
                    properties={},
                    population="unknown",
                )
                parts.append(current_cmp)
            elif line.startswith("PRP ") and current_cmp is not None:
                fields = line.split(None, 2)
                if len(fields) >= 3:
                    value = fields[2].strip()
                    if value.startswith("'") and value.endswith("'"):
                        value = value[1:-1]
                    current_cmp.properties[fields[1]] = value
                    if fields[1] == "Value":
                        current_cmp.value = value
                    elif fields[1] == "Package" and current_cmp.footprint in {"_", "N/A", ""}:
                        current_cmp.footprint = value
            elif line.startswith("TOP ") and current_cmp is not None and current_index is not None:
                fields = line.split()
                if len(fields) < 7:
                    unsupported.append(f"malformed toeprint: {line[:60]}")
                    continue
                try:
                    toep_index = int(fields[1])
                    x = _to_mm(fields[2], component_units)
                    y = _to_mm(fields[3], component_units)
                    pad_rotation = float(fields[4])
                    net_index = int(fields[6])
                    name = fields[-1] if len(fields) >= 9 else str(toep_index)
                except (ValueError, IndexError):
                    unsupported.append(f"malformed toeprint: {line[:60]}")
                    continue
                net = net_name_by_index.get(net_index, net_names.get(net_index))
                evidence = toeprint_nets.get((code, current_index, toep_index), set())
                if evidence and (len(evidence) != 1 or net not in evidence):
                    unsupported.append(
                        f"toeprint net conflict {reference}.{name}: TOP={net} EDA={sorted(evidence)}"
                    )
                if not evidence:
                    approximations.append(f"{reference}.{name}: no independent EDA TOP association")
                number = name.removeprefix(reference + "-") if altium_source else name
                current_cmp.pads.append(PadData(
                    number=str(number),
                    at_mm=(mm(x), mm(y)),
                    net=net,
                    name=str(name),
                    angle_deg=normalize_angle(pad_rotation),
                    layers=(_outer_layer(side),),
                    pad_type="smd",
                    status="exact",
                ))

    # Flatten component pads for copper-feature matching.
    for part in parts:
        for pad in part.pads:
            copper_pads.append({"part": part, "pad": pad})

    # Copper features: tracks, pads, surfaces and drill/via evidence.
    tracks: list[TrackData] = []
    graphics: list[TrackData] = []
    vias: list[ViaData] = []
    zones: list[ZoneData] = []
    pad_feature_positions = []
    for layer in copper_layers:
        directory = layer_dirs.get(layer, layer.casefold())
        member = f"{step}/layers/{directory}/features"
        if not archive.has(member):
            candidates = [name for name in archive.names() if name.endswith(f"/layers/{directory}/features")]
            if not candidates:
                unsupported.append(f"missing copper feature file for {layer}")
                continue
            member = candidates[0]
        text = archive.text(member)
        units = _units(text, base_units)
        symbols, features, feature_unsupported = _parse_features(text, units)
        unsupported.extend(f"{layer}: {item}" for item in feature_unsupported)
        for feature in features:
            key = (layer.casefold(), feature.index)
            nets = feature_nets.get(key, set())
            roles = feature_roles.get(key, set())
            feature.net = _normalize_net(next(iter(nets))) if len(nets) == 1 else None
            is_routed_trace = bool(feature.net and roles == {"TRC"})
            if len(nets) > 1:
                unsupported.append(f"{layer}: feature {feature.index} belongs to multiple nets {sorted(nets)}")
            if feature.kind == "L":
                start = (_to_mm(feature.fields[1], units), _to_mm(feature.fields[2], units))
                end = (_to_mm(feature.fields[3], units), _to_mm(feature.fields[4], units))
                symbol = symbols.get(int(feature.fields[5])) if len(feature.fields) > 5 else None
                width = symbol.diameter_mm if symbol and symbol.supported else 0.0
                if width > 0:
                    track = TrackData(
                        id=f"{layer}:line:{feature.index}",
                        net=feature.net,
                        layer=layer,
                        start_mm=(mm(start[0]), mm(start[1])),
                        end_mm=(mm(end[0]), mm(end[1])),
                        width_mm=mm(width),
                        status="exact" if symbol and symbol.supported else "unsupported",
                    )
                    (tracks if is_routed_trace else graphics).append(track)
                else:
                    unsupported.append(f"{layer}: line {feature.index} has unsupported symbol")
            elif feature.kind == "A":
                start = (_to_mm(feature.fields[1], units), _to_mm(feature.fields[2], units))
                end = (_to_mm(feature.fields[3], units), _to_mm(feature.fields[4], units))
                center = (_to_mm(feature.fields[5], units), _to_mm(feature.fields[6], units))
                symbol = symbols.get(int(feature.fields[7])) if len(feature.fields) > 7 else None
                width = symbol.diameter_mm if symbol and symbol.supported else 0.0
                clockwise = feature.fields[8].upper() == "Y" if len(feature.fields) > 8 else False
                mid = _arc_mid(start, end, center, clockwise)
                if width > 0:
                    track = TrackData(
                        id=f"{layer}:arc:{feature.index}",
                        net=feature.net,
                        layer=layer,
                        start_mm=(mm(start[0]), mm(start[1])),
                        end_mm=(mm(end[0]), mm(end[1])),
                        mid_mm=(mm(mid[0]), mm(mid[1])),
                        width_mm=mm(width),
                        arc=True,
                        status="bounded",
                    )
                    (tracks if is_routed_trace else graphics).append(track)
            elif feature.kind == "P":
                at = (_to_mm(feature.fields[1], units), _to_mm(feature.fields[2], units))
                symbol = symbols.get(int(feature.fields[3])) if len(feature.fields) > 3 else None
                if symbol is not None:
                    if not symbol.supported:
                        unsupported.append(f"{layer}: pad symbol {symbol.name} is unsupported")
                    pad_feature_positions.append({
                        "layer": layer,
                        "at": at,
                        "net": feature.net,
                        "symbol": symbol,
                        "angle": float(feature.fields[7]) if len(feature.fields) > 7 else 90.0 * (int(feature.fields[6]) % 4),
                    })
                else:
                    unsupported.append(f"{layer}: pad {feature.index} has no symbol")
            elif feature.kind == "S":
                polygon = _surface_polygon(feature.contours)
                if polygon is not None:
                    zones.append(ZoneData(
                        id=f"{layer}:surface:{feature.index}",
                        layers=(layer,),
                        outline=polygon,
                        net=feature.net,
                        fills=[(layer, polygon)],
                        status="bounded",
                    ))
                else:
                    unsupported.append(f"{layer}: empty surface {feature.index}")

    if zones:
        approximations.append("surface contours are polygon projections; native zone equivalence is not established")
    # Drill features and vias.
    drill_layers = [name for name in archive.names() if name.endswith("/features") and "/drill" in name.casefold()]
    raw_layer_names = _eda_layer_names(eda_text)
    via_feature_ids = {
        (layer_alias.get(name.casefold(), name).casefold(), feature_index)
        for name, feature_index in _eda_via_features(eda_text, raw_layer_names)
    }
    drill_rows = {row.get("NAME", "").casefold(): row for row in matrix_layers if row.get("TYPE", "").upper() == "DRILL"}
    drill_positions: list[tuple[tuple[float, float], float, str]] = []
    for member in drill_layers:
        layer_name = member.split("/layers/")[1].split("/")[0]
        text = archive.text(member)
        units = _units(text, base_units)
        symbols, features, feature_unsupported = _parse_features(text, units)
        unsupported.extend(f"{layer_name}: {item}" for item in feature_unsupported)
        drill_row = drill_rows.get(layer_name.casefold(), {})
        start = layer_alias.get(drill_row.get("START_NAME", "").casefold())
        end = layer_alias.get(drill_row.get("END_NAME", "").casefold())
        if start in copper_layers and end in copper_layers:
            lo, hi = sorted((copper_layers.index(start), copper_layers.index(end)))
            span = tuple(copper_layers[lo:hi + 1])
        elif layer_name.casefold() in {"drill_plated_f.cu-b.cu", "drill_plated_b.cu-f.cu"}:
            span = tuple(copper_layers)
        else:
            span = ()
        for feature in features:
            if feature.kind != "P" or len(feature.fields) < 4:
                unsupported.append(f"{layer_name}: non-round drill feature {feature.index} not projected")
                continue
            at = (_to_mm(feature.fields[1], units), _to_mm(feature.fields[2], units))
            symbol = symbols.get(int(feature.fields[3]))
            drill = symbol.diameter_mm if symbol and symbol.supported else 0.0
            if (layer_name.casefold(), feature.index) not in via_feature_ids:
                drill_positions.append((at, drill, layer_name))
                continue
            if not span:
                unsupported.append(f"{layer_name}: unknown via layer span")
            nets = feature_nets.get((layer_name.casefold(), feature.index), set())
            net = _normalize_net(next(iter(nets))) if len(nets) == 1 else None
            if len(nets) > 1:
                unsupported.append(f"{layer_name}: conflicting via net association {feature.index}")
            diameter = drill
            for candidate in pad_feature_positions:
                if point_distance_mm(candidate["at"], at) <= 0.01:
                    diameter = max(diameter, candidate["symbol"].diameter_mm or candidate["symbol"].width_mm)
            vias.append(ViaData(
                id=f"{layer_name}:via:{feature.index}",
                at_mm=(mm(at[0]), mm(at[1])),
                net=net,
                diameter_mm=mm(diameter),
                drill_mm=mm(drill),
                layers=span,
                status="exact" if symbol and symbol.supported else "unsupported",
            ))

    # Attach copper pad geometry to component pads by side, net and position.
    for item in copper_pads:
        part = item["part"]
        pad = item["pad"]
        candidates = [
            candidate for candidate in pad_feature_positions
            if point_distance_mm(candidate["at"], pad.at_mm) <= 0.02
            and (candidate["layer"] == _outer_layer(part.side))
            and (candidate["net"] == _normalize_net(pad.net) or candidate["net"] is None)
        ]
        if not candidates:
            approximations.append(f"{part.reference}.{pad.number}: copper pad shape not matched")
            continue
        candidate = min(candidates, key=lambda item: point_distance_mm(item["at"], pad.at_mm))
        symbol = candidate["symbol"]
        pad.shape = symbol.kind
        if symbol.kind == "circle":
            pad.size_mm = (mm(symbol.diameter_mm), mm(symbol.diameter_mm))
        else:
            pad.size_mm = (mm(symbol.width_mm), mm(symbol.height_mm or symbol.width_mm))
        pad.angle_deg = normalize_angle(candidate["angle"])
        pad.layers = (candidate["layer"],)
        pad.status = "exact" if symbol.supported else "unsupported"

    # Mark through-hole pads using all drill features, including toeprint drills
    # that are not part of SNT VIA.
    for component in parts:
        for pad in component.pads:
            matches = [row for row in drill_positions if point_distance_mm(row[0], pad.at_mm) <= 0.02]
            if not matches:
                continue
            match = max(matches, key=lambda item: item[1])
            if match[1] > 0:
                drill_layer = match[2].casefold().replace("_", "-")
                pad.plated = "plated" in drill_layer and "non-plated" not in drill_layer and "nonplated" not in drill_layer
                pad.pad_type = "thru_hole" if pad.plated else "np_thru_hole"
                pad.drill_mm = mm(match[1])
                pad.drill_size_mm = (mm(match[1]), mm(match[1]))
                pad.layers = tuple(copper_layers) if pad.plated else ()

    # Body and assembly data from pad extents and optional pick-and-place.
    pnp = _parse_pnp(Path(pnp_path) if pnp_path else None)
    for part in parts:
        if part.pads:
            local_points = []
            for pad in part.pads:
                from ..geometry import board_to_local
                local_points.append(board_to_local(pad.at_mm, part.origin_mm, part.rotation_deg, part.mirrored))
            part.body_bbox_mm = bbox_of_points(local_points)
            part.body_board_bbox_mm = bbox_of_points([pad.at_mm for pad in part.pads])
            part.assembly_centroid_mm = [
                mm(sum(pad.at_mm[0] for pad in part.pads) / len(part.pads)),
                mm(sum(pad.at_mm[1] for pad in part.pads) / len(part.pads)),
            ]
            part.centroid_source = "pad_origin_average"
        entry = pnp.get(part.reference)
        if entry:
            part.assembly_centroid_mm = [mm(entry["center_mm"][0]), mm(entry["center_mm"][1])]
            part.assembly_rotation_deg = normalize_angle(entry["rotation_deg"])
            part.centroid_source = "pick_and_place"
            part.population = "populated"
            if entry.get("side") and entry["side"] != part.side:
                unsupported.append(f"{part.reference}: pick-and-place side differs from component layer")
        approximations.append(f"{part.reference}: body and courtyard approximated by pad extents")
        if part.body_board_bbox_mm:
            from shapely.geometry import box as shapely_box
            part.edge_distance_mm = None

    profile_member = f"{step}/profile"
    outline = None
    outline_closed = False
    if archive.has(profile_member):
        profile_text = archive.text(profile_member)
        outline = _parse_profile(profile_text, _units(profile_text, base_units))
        outline_closed = outline is not None
    if outline is None:
        points = [pad.at_mm for part in parts for pad in part.pads]
        bounds = bbox_of_points(points)
        if bounds:
            from shapely.geometry import box as shapely_box
            outline = shapely_box(*bounds)
            approximations.append("board profile unavailable; pad bounds used as conservative boundary")

    result = BoardData(
        path=source_path,
        source_format="odbpp",
        layers=tuple(copper_layers),
        copper_layers=tuple(copper_layers),
        parts=parts,
        tracks=tracks,
        graphics=graphics,
        vias=vias,
        zones=zones,
        outline=outline,
        outline_closed=outline_closed,
        stackup=stackup,
        thickness_mm=0.0,
        material="",
        unsupported=list(dict.fromkeys(unsupported)),
        approximations=list(dict.fromkeys(approximations)),
        source_units=base_units,
        source_frame="odbpp_board_y_up_normalized_to_kicad_y_down",
    )
    _flip_y_to_canonical(result)
    _recompute_part_geometry(result)
    return result


def _normalize_net(name: str | None) -> str | None:
    if name is None:
        return None
    value = str(name).strip()
    if value in ("", "$NONE$"):
        return None
    if re.fullmatch(r"[PH]\$\d+", value):
        return None
    return value


def _flip_y_to_canonical(board: BoardData) -> None:
    """Convert the ODB++ board frame (+Y up) to KiCad screen space (+Y down)."""
    from shapely.affinity import scale as shapely_scale

    for part in board.parts:
        x, y = part.origin_mm
        part.origin_mm = (mm(x), mm(-y))
        part.rotation_deg = normalize_angle(-part.rotation_deg)
        for pad in part.pads:
            px, py = pad.at_mm
            pad.at_mm = (mm(px), mm(-py))
            pad.angle_deg = normalize_angle(-pad.angle_deg)
            pad.net = _normalize_net(pad.net)
        if part.assembly_centroid_mm:
            cx, cy = part.assembly_centroid_mm
            part.assembly_centroid_mm = [mm(cx), mm(-cy)]
        part.body_bbox_mm = None
        part.body_board_bbox_mm = None
    for track in [*board.tracks, *board.graphics]:
        track.start_mm = (mm(track.start_mm[0]), mm(-track.start_mm[1]))
        track.end_mm = (mm(track.end_mm[0]), mm(-track.end_mm[1]))
        if track.mid_mm:
            track.mid_mm = (mm(track.mid_mm[0]), mm(-track.mid_mm[1]))
        track.net = _normalize_net(track.net)
    for via in board.vias:
        via.at_mm = (mm(via.at_mm[0]), mm(-via.at_mm[1]))
        via.net = _normalize_net(via.net)
    for zone in board.zones:
        zone.net = _normalize_net(zone.net)
        if zone.outline is not None:
            zone.outline = shapely_scale(zone.outline, xfact=1.0, yfact=-1.0, origin=(0.0, 0.0))
        zone.fills = [
            (layer, shapely_scale(geometry, xfact=1.0, yfact=-1.0, origin=(0.0, 0.0)))
            for layer, geometry in zone.fills
        ]
    if board.outline is not None:
        board.outline = shapely_scale(board.outline, xfact=1.0, yfact=-1.0, origin=(0.0, 0.0))


def _recompute_part_geometry(board: BoardData) -> None:
    from ..geometry import board_to_local

    for part in board.parts:
        if part.pads:
            local_points = [
                board_to_local(pad.at_mm, part.origin_mm, part.rotation_deg, part.mirrored)
                for pad in part.pads
            ]
            part.body_bbox_mm = bbox_of_points(local_points)
            part.body_board_bbox_mm = bbox_of_points([pad.at_mm for pad in part.pads])
            if part.centroid_source != "pick_and_place":
                part.assembly_centroid_mm = [
                    mm(sum(pad.at_mm[0] for pad in part.pads) / len(part.pads)),
                    mm(sum(pad.at_mm[1] for pad in part.pads) / len(part.pads)),
                ]
                part.centroid_source = "pad_origin_average"
        if part.body_board_bbox_mm and board.outline is not None:
            from shapely.geometry import box as shapely_box
            part.edge_distance_mm = round(shapely_box(*part.body_board_bbox_mm).distance(board.outline), 4)


def _outer_layer(side: str) -> str:
    return "F.Cu" if side == "F" else "B.Cu"


def _eda_layer_names(text: str) -> list[str]:
    for line in text.splitlines():
        if line.startswith("LYR "):
            return line.split()[1:]
    return []


def _eda_via_features(text: str, layer_names: list[str]) -> list[tuple[str, int]]:
    result = []
    current = None
    for line in text.splitlines():
        if line.startswith("SNT "):
            current = line.split()[1] if len(line.split()) > 1 else None
        elif line.startswith("FID ") and current == "VIA":
            fields = line.split()
            if len(fields) >= 4 and fields[1] == "H":
                index = int(fields[2])
                if 0 <= index < len(layer_names):
                    result.append((layer_names[index], int(fields[3])))
    return result


def _arc_mid(start, end, center, clockwise: bool):
    points = _arc_points(start, end, center, clockwise, steps=2)
    return tuple(points[0]) if points else start
