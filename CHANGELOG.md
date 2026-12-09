# Changelog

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
