# Agent retrieval workflow

The repository includes the verified public package at `catalog/latest.json`.
The catalog is a directed tree of small files. An agent should retrieve the
search index, select candidate boards, then fetch only the needed board
artifacts or pattern kind.

## Python

```python
from kicad_scene_reference.catalog import Catalog

catalog = Catalog("catalog")
hits = catalog.search("STM32 SDRAM 6 layers", limit=10)
board = catalog.board("antmicro-stm32h7-renode-reference-platform")
patterns = catalog.patterns(board["id"], kind="series_termination")
metrics = catalog.metrics(board["id"])
```

`Catalog.search` reads only `search.json.br`. `board()` reads one summary
shard. `patterns()` reads one board's pattern artifact. `placement()` and
`routing()` are separate lazy retrievals.

## CLI

```sh
kicad-reference search catalog "Jetson Ethernet"
kicad-reference board catalog antmicro-jetson-nano-baseboard
kicad-reference patterns catalog antmicro-jetson-nano-baseboard --kind decoupling
```

## Choosing a reference

Match in this order:

1. Interface and electrical topology (SDRAM/DDR, USB, Ethernet, HDMI, camera,
   switching converter, crystal, edge connector).
2. Package and pin count (BGA pitch, QFN, connector family).
3. Layer count, stackup and via technology.
4. Board area and mechanical constraints.
5. Observed placement/routing metrics within the same functional group.

Do not rank boards by a single global metric. Do not treat a pattern's
absolute source coordinates as transferable; use `offset_anchor_mm`,
`offset_block_mm`, `angle_delta_deg` and per-pad offsets.

## Adapter checklist

Before using a retrieved pattern:

- [ ] Confirm the source license still applies to the intended use.
- [ ] Match component roles and electrical topology, not reference names.
- [ ] Rebuild local pad offsets from the target footprint.
- [ ] Check side relation and mirror the block deliberately if needed.
- [ ] Check layer count and via technology; do not assume blind/buried support.
- [ ] Re-plan board outline, mechanical anchors and edge connectors.
- [ ] Re-run placement, escape, routing and native verification.
- [ ] Visually inspect the actual resulting geometry.
- [ ] Record the reference ID, revision and digest used.

## What the catalog does not provide

- A guaranteed compatible package or pin map.
- A legal right to redistribute the source files.
- A complete netlist for unsupported Gerber-only data.
- Measured SI/PI, EMC, thermal or manufacturing qualification.
- A replacement for target-specific engineering decisions.
