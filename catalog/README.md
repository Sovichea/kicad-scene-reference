# Precompiled reference catalog

This directory contains a verified, compressed distribution of the public
reference corpus. It is generated data, not the authoring source.

## Entry point

```text
catalog/latest.json
```

`latest.json` pins the active catalog and package identifiers. The current
catalog is:

```text
catalog/v1/expanded-2026-12/manifest.json
```

## Contents

- 86 public boards.
- 1,096 functional patterns across 7 kinds.
- Brotli-compressed per-board summary, placement, routing, pattern and metric
  artifacts.
- A search index and pattern-kind indexes.
- Manifest-relative paths and SHA-256 checks for every file.

The package is about 16.8 MB compressed. Do not expand the whole corpus into
an agent context. Read `latest.json`, then the search index, then only the
selected board or artifact.

## Verification

From the repository root:

```sh
python -m pip install -e ../kicad-scene
python -m pip install -e .
kicad-reference verify catalog/v1/expanded-2026-12
```

## Retrieval

```python
from kicad_scene_reference.catalog import Catalog

catalog = Catalog("catalog")          # resolves catalog/latest.json
hits = catalog.search("DDR5 BGA")
board = catalog.board("antmicro-ddr5-testbed")
patterns = catalog.patterns("antmicro-ddr5-testbed", kind="bga_backside_decoupling")
```

or from the command line:

```sh
kicad-reference search catalog "DDR5 BGA"
kicad-reference patterns catalog antmicro-ddr5-testbed --kind bga_backside_decoupling
```

## Licensing

The catalog contains derived reference data from public open-hardware
projects. See the repository `ATTRIBUTION.md` and each board's `summary.json`
for the exact source, revision and license. GPL and unknown-license boards are
not included in this public package. The repository code is MIT; the catalog
data inherits the upstream board licenses.

The catalog does not include original vendor archives or an unrestricted
right to redistribute them.
