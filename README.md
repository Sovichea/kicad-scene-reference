# kicad-scene-reference

A searchable engineering reference corpus for PCB placement and routing,
extracted from professionally designed open hardware boards.

Status: **expanded proof of concept, 2026-12**. 108 pinned sources are
registered; 104 available boards have verified placement, copper evidence,
functional-block patterns and extraction validation; the public catalog
contains 86 redistributable boards. The ST MB1381B conversion target is
implemented and documented, but its vendor archive is not reachable from this
environment; the expected MB1381B evidence remains recorded in the source
registry and validation plan.

This repository is deliberately separate from `kicad-scene`, analogous to
`kicad-scene-library`. The core scene, native PCB parser, geometry engine and
specification contracts stay in `kicad-scene`. This repository owns source
acquisition, provenance, conversion validation, reference extraction, pattern
classification, metrics, catalog packaging and review pages.

## What it extracts

For each board:

- **Placement**: CAD origin, assembly centroid, rotation, side, mirror state,
  footprint, value, MPN when present, population state, body and courtyard
  geometry, pad positions, pad nets, pad shapes and drills.
- **Routing and copper**: tracks and arcs, widths and lengths, vias with drill
  and layer span, zones and filled polygons, layer order and stackup.
- **Electrical graph**: nets, pad membership, series elements, differential
  pairs, decoupling relationships and inferred functional groups.
- **Patterns**: series-termination banks, decoupling and BGA backside
  decoupling, crystal/oscillator groups, USB interfaces, switching converters,
  and edge-connector arrangements. Patterns are anchor-relative, not absolute
  coordinates.
- **Metrics**: route stretch, via density, bends, direction consistency,
  placement connectivity, BGA escape distance, decoupling loop perimeter,
  power-copper area and a conservative reference-plane proxy.
- **Catalog**: manifest-relative indexes, Brotli-compressed shards, search by
  manufacturer, family, component count, layer count, via technology,
  interfaces and pattern kinds.

## Precompiled catalog

The repository includes the verified public catalog at `catalog/latest.json`:
86 boards and 1,096 patterns in a 16.8 MB Brotli package. You do not need to
rerun acquisition or packaging to use it.

```sh
kicad-reference verify catalog
kicad-reference search catalog "DDR5 BGA"
kicad-reference patterns catalog antmicro-ddr5-testbed --kind bga_backside_decoupling
```

```python
from kicad_scene_reference.catalog import Catalog

catalog = Catalog("catalog")
hits = catalog.search("DDR5 BGA", limit=5)
board = catalog.board("antmicro-ddr5-testbed")
placement = catalog.placement("antmicro-ddr5-testbed")
```

The catalog contains derived public reference data only. GPL and
unknown-license boards remain local and are not included in the package. See
[`catalog/README.md`](catalog/README.md).

## Quick start

Prerequisite: a checkout or installed copy of `kicad-scene` that exposes
`kicad_scene.pcb_model`, plus Python 3.10-3.13.

```sh
python -m pip install -e ../kicad-scene
python -m pip install -e .
kicad-reference sources list
```

Acquire and extract the registered board set:

```sh
kicad-reference batch \
  --cache cache \
  --output outputs/corpus \
  --kicad-cli "C:/Program Files/KiCad/10.0/bin/kicad-cli.exe"
```

For an isolated local board:

```sh
kicad-reference import board.kicad_pcb \
  --source-id antmicro-hq-example \
  --output outputs/boards/example
kicad-reference validate outputs/boards/example
kicad-reference view outputs/boards/example \
  --output outputs/reviews/example.html \
  --png outputs/reviews/example.png
```

Build, verify and search a compressed catalog:

```sh
kicad-reference build-catalog outputs/corpus/boards --output outputs/catalog
kicad-reference verify outputs/catalog
kicad-reference pack outputs/catalog --output outputs/package
kicad-reference verify outputs/package --original outputs/catalog
kicad-reference search outputs/package "Jetson Ethernet"
kicad-reference patterns outputs/package antmicro-jetson-nano-baseboard --kind decoupling
```

## Supported import paths

| Source | Path | Status |
|---|---|---|
| Native KiCad 5-10 | Direct parser plus in-memory legacy normalization | Validated |
| Eagle | KiCad CLI import, validated report and native reload | Validated on Arduino Uno; three legacy binary Eagle files are explicitly unsupported |
| Altium | KiCad CLI import, validated report and native reload | Validated on six Antmicro Altium boards |
| PADS, CADSTAR, Fabmaster, PCAD, SolidWorks | KiCad CLI import | Adapter present; board-specific validation pending |
| ODB++ | Independent parser for matrix, components, EDA subnets, lines, pads, arcs, surfaces, drills and profile | Validated against KiCad-exported ODB++ |
| Gerber/Excellon | Geometry-only route not enabled in this PoC | Explicitly unsupported |

## Coordinate convention

Board coordinates are millimetres in KiCad screen space: x right, y down, top
view. Positive rotation is counter-clockwise in that view. A back-side
component is mirrored across the board plane. The canonical placement
transform and the ODB++ Y-up conversion are documented in
[docs/PLACEMENT-MODEL.md](docs/PLACEMENT-MODEL.md).

Every extraction normalizes the board frame so the outline bounding-box
minimum is `(0, 0)`; the applied offset is recorded. Component records retain
both the CAD origin and a separately computed assembly centroid.

## Provenance and licensing

Vendor archives and derived geometry stay in the local cache. The public
catalog builder includes a board only when its source descriptor explicitly
permits redistribution and derived publication. MB1381B is marked
`restricted` and `publish_derived: false`.

See [docs/PROVENANCE-AND-LICENSING.md](docs/PROVENANCE-AND-LICENSING.md).

## Current PoC results

- 108 pinned sources: 104 available and validated, 3 legacy Eagle files
  explicitly unsupported, and MB1381B blocked/restricted.
- 104 verified boards: 10,272 components, 177,141 pads, 180,803 routed
  tracks, 23,232 vias and 5,349 zones.
- 1,227 extracted patterns across 7 kinds; 1,096 patterns on 86 public boards.
- 97 native KiCad, 6 Altium, 4 Eagle and 1 ODB++ source format.
- 350.6 MB expanded catalog; 16.8 MB compressed package.
- ICE40 native-vs-ODB++ parity: 0 origin, rotation, side or pad-net mismatches
  over 341 compared pads; 279 vias on both views.
- 31 deterministic tests pass; optional integration tests pass for ICE40 and
  Uno when the local source cache is configured.

Measured details, commands and limitations are in
[docs/VALIDATION.md](docs/VALIDATION.md). Architecture and retrieval guidance:

- [Architecture](docs/ARCHITECTURE.md)
- [PoC scope and stopping criteria](docs/POC-SCOPE.md)
- [Placement and coordinate model](docs/PLACEMENT-MODEL.md)
- [Routing and metrics](docs/ROUTING-AND-METRICS.md)
- [Provenance and licensing](docs/PROVENANCE-AND-LICENSING.md)
- [Corpus acquisition plan](docs/CORPUS.md)
- [Agent retrieval workflow](docs/AGENT-RETRIEVAL.md)
- [Implementation plan](docs/IMPLEMENTATION-PLAN.md)
- [Optimizer findings](docs/OPTIMIZER-FINDINGS.md)

## Stopping criteria

The PoC is frozen when:

1. At least eight representative boards have reproducible provenance and
   validated placement.
2. At least one native-versus-manufacturing conversion has measured parity.
3. Patterns include an observed processor-memory series bank with intervening
   resistors and a decoupling/interface group.
4. The catalog is compressed, manifest-verifiable, searchable and independently
   retrievable per board.
5. The viewer renders actual placement, copper and pattern overlays.
6. Unsupported records remain explicit and restricted sources cannot enter a
   public catalog.

The expanded run now exceeds the original 100-source target. Further work
should evaluate the production architecture before expanding further or
publishing a hosted catalog. The STM32H750 Revision D1 remains a connectivity
benchmark and a failed layout-quality benchmark; it is not polished in this
phase.

## License

Repository source code is MIT. Extracted board data inherits the upstream
board license; see each board summary and the attribution file. Do not publish
restricted vendor data.


