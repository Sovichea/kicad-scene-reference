# PoC scope and stopping criteria

Status: expanded proof of concept frozen at 104 validated boards and 86 public catalog boards.

## Objective

Build the smallest reference corpus that demonstrates deterministic,
provenance-preserving learning from actual professional PCB geometry, and that
can be extended to 100+ boards without redesigning the data flow.

This is not an ML project, an autorouter, or a production manufacturing data
service in this phase.

## In scope

- Source registry with URLs, commits, archive/member hashes, licenses,
  population/variant notes and acquisition state.
- Local cache with explicit public/restricted publication policy.
- Native KiCad import, legacy KiCad normalization, Eagle and Altium conversion
  through KiCad CLI, and an independent ODB++ importer.
- Board-frame canonicalization, component/pad local-to-global transforms,
  CAD origin versus assembly centroid, body/courtyard projection.
- Copper, via, zone, layer and stackup extraction.
- Electrical graph, series-component awareness and functional pattern
  extraction with anchor-relative poses.
- Per-group metrics that do not punish intentional tuning or plane routing.
- Manifest-relative compressed catalog, search, per-board retrieval, viewer.
- Regression tests, parity checks, validation reports and licensing controls.

## Out of scope / deferred

- Full Altium or Eagle native parsers (KiCad CLI is the validated translator).
- Complete ODB++ specification, negative planes, embedded components, HDI
  netlists, impedance XML and every manufacturer extension.
- Gerber/Excellon geometry-only import.
- Automatic routing, placement optimization or an ML model.
- Production catalog hosting, public data publication, signatures or a web
  service.
- Electrical, SI/PI, EMC, thermal, test or manufacturing qualification.
- Polishing the existing STM32H750 Revision D1 routing.

## Stopping criteria

The PoC stops when all of the following are true:

1. At least eight professional boards have a reproducible source descriptor,
   content hash and extraction result. **Met: 104.**
2. Component origins, rotations, sides and pad positions pass constructed
   transform tests. **Met.**
3. At least one board has an independent native-versus-ODB++ parity result.
   **Met: Olimex iCE40HX1K-EVB.**
4. A series-termination bank with intervening observed resistors and a
   decoupling/interface pattern are represented with anchor-relative geometry
   and electrical topology. **Met: constructed SDRAM bank and real boards.**
5. Unsupported records are explicit and restricted data is excluded from the
   public catalog. **Met.**
6. The compressed catalog verifies, searches and retrieves one board without
   loading the entire corpus. **Met.**
7. The interactive page renders actual placement, copper and pattern overlays.
   **Met and visually reviewed on the iCE40HX1K-EVB.**
8. The measured limitations and the production-architecture decision are
   documented. **Met in `VALIDATION.md` and this scope record.**

## Acceptance matrix

| Requirement | Evidence | Status |
|---|---|---|
| Reproducible acquisition and provenance | source registry, hashes, fetch reports, provenance in every artifact | Met for 104 validated boards; 86 public |
| Verified component and pad locations | constructed transforms, native/ODB parity, 341 pads compared | Met with documented custom-pad warning |
| Correct orientation and side transforms | top/bottom round-trip tests, ODB +Y-up conversion, ODB bottom component parity | Met |
| Verified electrical connectivity | net graph from pads/tracks/vias/zones; ODB EDA subnet mapping; native net comparison | Met for supported records |
| Accurate copper geometry | native parser geometry; ODB lines/pads/arcs/surfaces; 90 net lengths compared | Met with 8 small no-net/ODB export mismatches documented |
| Searchable board and pattern metadata | catalog search index and per-kind indexes | Met |
| Reusable anchor-relative placement patterns | pattern records with `offset_anchor_mm`, `offset_block_mm`, pad offsets, angle deltas | Met |
| Interactive scene review | self-contained HTML and PNG render | Met |
| Explicit unsupported data | `unsupported`/`approximations` in summary/routing | Met |
| Regression tests and conversion reports | pytest fixtures, integration parity, KiCad import report capture | Met |
| Licensing and redistribution controls | restricted MB1381 descriptor, public-only catalog gate | Met |

## MB1381B status

The MB1381B manufacturing ZIP endpoint timed out repeatedly from this
environment. The ST schematic PDF endpoint was reachable. The source registry
retains the expected ODB++ evidence from the earlier reproducible extractor:

- 583 component records;
- 2,292 pad-location records;
- 2,289 matching independent EDA subnet associations;
- three missing and zero conflicting associations;
- 38 observed SDRAM resistor-linked paths;
- six copper layers with through vias.

The ODB++ importer and pattern extractor have constructed tests for this
topology. A local MB1381B archive is required to replace the recorded expected
values with a fresh extraction. Do not publish vendor files or derived MB1381B
geometry.
