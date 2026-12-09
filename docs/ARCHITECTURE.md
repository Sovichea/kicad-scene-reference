# Architecture

Status: proof-of-concept implementation, 2026-12.

## Inspected existing architecture

The implementation reuses these `kicad-scene` capabilities:

- `kicad_scene.pcb_model` for native pad, track, via, zone, outline, stackup
  and drill geometry, including Shapely canonical geometry and unsupported
  feature reporting.
- `kicad_scene.pcb` and `kicad_scene.sexpr` for native S-expression access,
  footprint graphic primitive projection and layer-table parsing.
- `kicad_scene.geom` for the KiCad screen-space rotation convention.
- The published library architecture as the model for a manifest-relative,
  independently retrievable catalog with Brotli-compressed shards.
- Existing native/ODB export capability through KiCad CLI for independent
  conversion evidence.

No previously proposed reference-corpus API or schema was assumed to exist.
The reference contracts below are new, versioned and local to this repository.

## Boundaries

`kicad-scene` remains authoritative for native KiCad parsing and core geometry.
`kicad-scene-reference` owns:

1. Source descriptors, acquisition, hashes, licensing and caches.
2. Conversion orchestration through KiCad CLI, with report capture.
3. Legacy KiCad tree normalization for old `(module ...)` boards.
4. An independent ODB++ product-model importer.
5. Canonical placement, routing, net-graph, pattern and metric records.
6. Catalog packaging, retrieval, verification and review rendering.

The reference package depends on `kicad-scene` but production code in
`kicad-scene` does not depend on this repository or its generated artifacts.

## Data flow

```text
sources/candidates/*.json
  -> promotion (resolve commit, download, hash, license policy)
  -> sources.json
  -> acquisition (HTTPS/file, hash, size, archive members)
  -> optional KiCad CLI conversion (Eagle/Altium/PADS)
  -> native KiCad importer OR ODB++ importer
  -> BoardData (internal, lossy only with explicit notes)
  -> placement.json / routing.json
  -> net graph
  -> patterns.json / metrics.json
  -> summary.json
  -> catalog (manifest + indexes + per-board artifacts)
  -> Brotli package + Python reader/viewer
```

## Internal model

`model.BoardData` is not the public contract. It is a common importer result:

- `PartData`: reference, origin, side, rotation, footprint, value, properties,
  pads, local body/courtyard primitives, assembly centroid.
- `TrackData`, `ViaData`, `ZoneData`: electrical copper evidence.
- `outline`, `stackup`, `unsupported`, `approximations`, `normalization`,
  `conversion_report`.

Every importer must preserve unsupported or approximate evidence in these
lists. Importers are not allowed to fabricate connectivity.

## Native KiCad path

`importers/kicad.py`:

1. Parses the S-expression tree.
2. Normalizes legacy tags in memory: `module` -> `footprint`, `fp_text` ->
   `property`, `tstamp` -> `uuid`, `Top`/`Bottom` -> `F.Cu`/`B.Cu`.
3. Calls `pcb_model._from_kicad` on the normalized tree. This is the only
   private `kicad-scene` dependency and is guarded by an explicit error if the
   dependency changes.
4. Enriches the result with properties, body/courtyard primitives, per-pad
   local canonical offsets, assembly centroid and edge distance.
5. Canonicalizes inner layer names such as `In1(GND).Cu` to `In1.Cu` while
   preserving the source name in stackup/normalization metadata.

The private-call dependency is intentional for the PoC. A production version
should receive a public `load_tree`/normalization API from `kicad-scene` or
reimplement the normalization boundary formally.

## ODB++ path

`importers/odbpp.py` is independent of KiCad. It implements a validated subset:

- zip, tar, tgz and directory containers, including one nested manufacturing
  archive;
- `misc/info`, `matrix/matrix`, `profile`, `eda/data`;
- `NET`, `SNT`, `FID` subnet-to-feature mapping for copper and drill features;
- component/toeprint records and separate CAD origins;
- line, pad, arc and surface features;
- feature symbols with metric/imperial units;
- drill features and via layer spans;
- ODB++ +Y-up to canonical KiCad +Y-down conversion.

ODB++ feature types outside this scope are recorded as unsupported. No-net
copper lines are retained as `graphics`, not silently dropped or invented as
connections.

## Artifacts

The public data contracts are in `schemas/reference-v1/`:

- `kicad-scene-reference-board/1` (`summary.json`)
- `kicad-scene-reference-placement/1` (`placement.json`)
- `kicad-scene-reference-routing/1` (`routing.json`)
- `kicad-scene-reference-pattern/1` (items in `patterns.json`)
- `kicad-scene-reference-catalog/1` (catalog manifest)
- `kicad-scene-reference-package/1` (compressed package manifest)

Placement and routing are separate retrievable artifacts. Patterns are stored
per board and also indexed by kind. The catalog search index contains metadata,
not full geometry.

## Viewer

`viewer.py` emits one self-contained HTML page from the existing artifacts. It
draws the actual outline, pads, tracks, vias, zones, body rectangles and
pattern overlays. It does not start a server, fetch network resources or infer
new geometry. `render_png` is an optional review aid using CairoSVG.

## Validation layers

1. Schema/shape checks and local/global pose round-trips in `validate_artifacts`.
2. Constructed fixtures with known pads, rotations, sides and tracks.
3. Native-versus-ODB++ parity on a real board (`parity.py`).
4. Optional KiCad CLI conversion and native reload for Eagle/Altium.
5. Visual review of the rendered board and pattern overlays.

A successful DRC or a valid manifest is not evidence of electrical, SI/PI,
EMC, thermal or manufacturing qualification.
