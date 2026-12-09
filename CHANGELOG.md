# Changelog

## 0.2.1 - regenerated catalog

- Regenerated the public catalog after the manufacturing-geometry and
  series-endpoint validation fix.
- Replaced the committed package with `catalog/v1/expanded-2026-12-r2` and
  updated `catalog/latest.json`.
- New package ID: `a8148e0a3e4d8df7d8370294bb1a0d0899eb8f4d09f3e0a329a7a052ac0b7264`.
- New catalog ID: `365aa9c7ee0b57f2ee235469a60654970f07857cd73aa94334048407bf8bfa85`.
- All 104 available boards still validate; public catalog remains 86 boards
  and 1,096 patterns.

## 0.2.0 - expanded corpus

- Added automated GitHub candidate manifests and a reproducible promotion tool.
- Expanded the pinned registry from 10 to 108 sources: 104 validated boards,
  86 public catalog boards, 3 unsupported legacy Eagle files and MB1381B
  blocked/restricted.
- Validated six Altium conversions and the Arduino Uno Eagle conversion.
- Grew the verified corpus to 10,272 components, 177,141 pads, 180,803 routed
  tracks, 23,232 vias and 1,227 patterns.
- Built a 350.6 MB expanded catalog and a 16.8 MB compressed package with 441
  files and manifest verification.
- Committed the verified public package under `catalog/v1/expanded-2026-12`
  with `catalog/latest.json` discovery and integrity tests.
- Added explicit batch skipping for blocked, manual and unsupported sources.

## 0.1.0 - 2026-12-09

- Added a pinned, hash-verified source registry, local cache and license gate.
- Added native KiCad import, legacy module/fp_text/layer normalization, and
  Eagle/Altium conversion through KiCad CLI.
- Added an independent ODB++ importer for components, pads, EDA subnets, lines,
  pads, arcs, surfaces, drills, vias and board profile.
- Added canonical placement with CAD origin, assembly centroid, local/global
  pad transforms, body/courtyard projection and anchor-relative patterns.
- Added routing, via, zone and stackup extraction plus no-net copper graphics.
- Added series termination, decoupling, BGA backside decoupling, crystal, USB,
  switching converter and edge-connector pattern extractors.
- Added per-group route, via, bend, placement, escape, decoupling and copper
  metrics with explicit exclusions.
- Added a manifest-relative catalog, Brotli package, verifier, search client
  and self-contained review viewer.
- Added constructed fixtures, native/ODB++ parity checks and optional
  local-corpus integration tests.
- Documented the nine-board PoC validation, MB1381B source block, scope,
  provenance, licensing and optimizer implications.
