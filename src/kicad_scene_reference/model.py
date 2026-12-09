"""Internal board representation shared by native and manufacturing importers.

This model is deliberately lossy about unsupported primitives. Every importer
must add an explicit note to ``unsupported`` or ``approximations`` instead of
silently discarding a feature.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

from shapely.geometry.base import BaseGeometry


@dataclass(slots=True)
class PadData:
    number: str
    at_mm: tuple[float, float]
    net: str | None = None
    name: str = ""
    angle_deg: float = 0.0
    shape: str = "unknown"
    size_mm: tuple[float, float] = (0.0, 0.0)
    layers: tuple[str, ...] = ()
    drill_mm: float = 0.0
    drill_size_mm: tuple[float, float] = (0.0, 0.0)
    plated: bool = False
    pad_type: str = ""
    pinfunction: str = ""
    pintype: str = ""
    status: str = "exact"
    source_id: str = ""


@dataclass(slots=True)
class PartData:
    reference: str
    origin_mm: tuple[float, float]
    side: str = "F"
    rotation_deg: float = 0.0
    footprint: str = ""
    value: str = ""
    uuid: str = ""
    mirrored: bool = False
    dnp: bool = False
    on_board: bool = True
    attributes: tuple[str, ...] = ()
    properties: dict[str, str] = field(default_factory=dict)
    pads: list[PadData] = field(default_factory=list)
    body_prims: list[dict] = field(default_factory=list)
    courtyard_prims: list[dict] = field(default_factory=list)
    body_bbox_mm: list[float] | None = None
    courtyard_bbox_mm: list[float] | None = None
    body_board_bbox_mm: list[float] | None = None
    courtyard_board_bbox_mm: list[float] | None = None
    edge_distance_mm: float | None = None
    assembly_centroid_mm: list[float] | None = None
    centroid_source: str = "unknown"
    assembly_rotation_deg: float | None = None
    population: str = "unknown"
    notes: list[str] = field(default_factory=list)


@dataclass(slots=True)
class TrackData:
    id: str
    net: str | None
    layer: str
    start_mm: tuple[float, float]
    end_mm: tuple[float, float]
    width_mm: float
    mid_mm: tuple[float, float] | None = None
    arc: bool = False
    status: str = "exact"


@dataclass(slots=True)
class ViaData:
    id: str
    at_mm: tuple[float, float]
    net: str | None = None
    diameter_mm: float = 0.0
    drill_mm: float = 0.0
    layers: tuple[str, ...] = ()
    status: str = "exact"


@dataclass(slots=True)
class ZoneData:
    id: str
    layers: tuple[str, ...]
    outline: BaseGeometry | None
    net: str | None = None
    name: str = ""
    priority: int = 0
    keepout: bool = False
    fills: list[tuple[str, BaseGeometry]] = field(default_factory=list)
    status: str = "exact"


@dataclass(slots=True)
class BoardData:
    path: Path
    source_format: str
    layers: tuple[str, ...] = ()
    copper_layers: tuple[str, ...] = ()
    parts: list[PartData] = field(default_factory=list)
    tracks: list[TrackData] = field(default_factory=list)
    graphics: list[TrackData] = field(default_factory=list)
    vias: list[ViaData] = field(default_factory=list)
    zones: list[ZoneData] = field(default_factory=list)
    outline: BaseGeometry | None = None
    outline_closed: bool = False
    stackup: list[dict] = field(default_factory=list)
    thickness_mm: float = 0.0
    material: str = ""
    unsupported: list[str] = field(default_factory=list)
    approximations: list[str] = field(default_factory=list)
    conversion_report: dict | None = None
    normalization: dict = field(default_factory=dict)
    source_units: str = "mm"
    source_frame: str = "source"

    def all_pads(self) -> Iterable[tuple[PartData, PadData]]:
        for part in self.parts:
            for pad in part.pads:
                yield part, pad

    def nets(self) -> list[str]:
        names = {pad.net for _, pad in self.all_pads() if pad.net}
        names.update(track.net for track in self.tracks if track.net)
        names.update(via.net for via in self.vias if via.net)
        names.update(zone.net for zone in self.zones if zone.net)
        return sorted(names)

    def part(self, reference: str) -> PartData | None:
        return next((part for part in self.parts if part.reference == reference), None)
