# Implementation plan and status

The work was staged so that acquisition, conversion fidelity and placement
extraction were proven before catalog or pattern expansion.

| Stage | Deliverable | Status |
|---|---|---|
| 0 | Inspect existing scene model, native parser, geometry engine, library catalog and viewer | Complete |
| 1 | Source registry, provenance, hashes, caches, license gate and acquisition | Complete |
| 2 | Native KiCad import and legacy normalization | Complete |
| 3 | Eagle/Altium conversion through KiCad CLI with import reports | Eagle validated; Altium adapter present |
| 4 | Independent ODB++ importer for placement, pads, subnets, copper, vias and profile | Complete for validated subset |
| 5 | Canonical placement model, CAD origin/centroid, pose transforms, body/courtyard | Complete |
| 6 | Routing, via, zone, stackup and no-net copper evidence | Complete |
| 7 | Electrical graph and initial functional pattern extractors | Complete |
| 8 | Per-group quality metrics and supported exclusions | Complete |
| 9 | Manifest catalog, compressed package, search and per-board retrieval | Complete |
| 10 | Self-contained viewer and PNG review aid | Complete |
| 11 | Ten-board conversion target | Exceeded: 104 validated boards; MB1381B source blocked |
| 12 | Automated discovery and promotion to 100+ sources | Complete: 108 pinned sources |
| 13 | Freeze PoC and define production evaluation gates | Complete |

## Sequence rationale

1. **Fidelity before scale.** A larger malformed catalog is worse than a small
   verified one. The native/ODB++ parity check and transform tests gate the
   placement model.
2. **Placement before patterns.** Pattern poses depend on a correct local frame,
   side relation and assembly centroid.
3. **Electrical graph before routing metrics.** Series resistors and
   decoupling groups cannot be inferred from proximity alone.
4. **Catalog after stable artifacts.** The package manifest pins exact bytes;
   rebuilding before contracts settle would invalidate retrieval evidence.
5. **Freeze before broad expansion.** The PoC accepts explicit unsupported
   data instead of hiding conversion defects behind volume.

## Future production stages

1. Obtain a public `kicad-scene` tree-loading API or formalize the guarded
   legacy-normalization boundary.
2. Expand the committed candidate manifests and license-review queue beyond
   the current 108 sources.
3. Expand ODB++ feature coverage and validate against more manufacturing
   exports, including negative planes and blind/buried drills.
4. Add Gerber/Excellon geometry-only references with explicit loss of
   electrical semantics.
5. Add human-reviewed pattern labels and a larger native/ODB parity sample.
6. Evaluate compressed catalog hosting, sharding and license notices.
7. Only then implement agent-side pattern adaptation and optimizer integration.

Do not use board count as a substitute for conversion fidelity.
