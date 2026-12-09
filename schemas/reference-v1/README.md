# Reference corpus contracts

Version 1 proof-of-concept contracts. These files document the required shape
of artifacts; the runtime verifier in `kicad_scene_reference.catalog` and
`extract.validate_artifacts` performs dependency-free structural and semantic
checks. JSON Schema validation is optional.

| Schema | Artifact |
|---|---|
| `board.schema.json` | `summary.json` |
| `placement.schema.json` | `placement.json` |
| `routing.schema.json` | `routing.json` |
| `pattern.schema.json` | item inside `patterns.json` |
| `catalog.schema.json` | catalog `manifest.json` |
| `package.schema.json` | compressed package `manifest.json` |
| `latest.schema.json` | `catalog/latest.json` discovery document |

All coordinates are millimetres in the canonical KiCad screen-space board
frame unless a field name states otherwise. Local footprint coordinates use
the canonical top-side frame documented in `docs/PLACEMENT-MODEL.md`.

Patterns and catalog artifacts are versioned independently of
`kicad-scene/2` review snapshots and `kicad-scene-library-object/1`.
