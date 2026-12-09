# PoC validation record

Date: 2026-12-09

## Environment

| Item | Value |
|---|---|
| OS | Windows 11 x64 |
| Python | 3.12.10 |
| `kicad-scene` | main `2c31b22`, editable checkout |
| KiCad CLI | 10.0.8 (`C:/Program Files/KiCad/10.0/bin/kicad-cli.exe`) |
| Brotli | installed |
| Shapely | installed |

The exact board revisions, URLs and hashes are in
`src/kicad_scene_reference/data/sources.json`.

## Commands

```sh
python -m pytest -q
kicad-reference batch --cache cache --output outputs/corpus \
  --kicad-cli "C:/Program Files/KiCad/10.0/bin/kicad-cli.exe"
kicad-reference verify outputs/corpus/catalog/reference-v1
kicad-reference pack outputs/corpus/catalog/reference-v1 --output outputs/package
kicad-reference verify outputs/package --original outputs/corpus/catalog/reference-v1
kicad-reference search outputs/package "Jetson Ethernet"
```

## Deterministic tests

`python -m pytest -q`:

- 31 tests passed, with 3 optional integration tests skipped.
- Constructed fixtures cover modern and legacy KiCad, ODB++ component/pad/net
  Y-up conversion, local/global transforms, series and decoupling patterns,
  metrics, catalog verification/tamper detection, viewer rendering and parity.
- A constructed 38-net MCU -> series resistors -> SDRAM bank reproduces the
  MB1381B topology and extracts exactly 38 resistor-linked paths with 38
  observed 33R series elements.

Optional integration tests (`tests/test_integration_corpus.py`) were run with
`KICAD_REFERENCE_CACHE` and `KICAD_CLI` configured:

- iCE40 native-versus-ODB++ parity: passed.
- Arduino Uno Eagle conversion and extraction: passed.
- MB1381B: skipped because the vendor archive is not available locally.

## Expanded corpus results

The registry was expanded with automated GitHub discovery and a reproducible
promotion tool that pins the current commit, downloads the exact board file,
hashes it and applies the license policy.

| Item | Value |
|---|---:|
| Pinned sources | 108 |
| Available and validated | 104 |
| Explicitly unsupported | 3 legacy binary Eagle files |
| Blocked / restricted | 1 (MB1381B) |
| Verified components | 10,272 |
| Verified pads | 177,141 |
| Verified routed tracks | 180,803 |
| Verified vias | 23,232 |
| Verified zones | 5,349 |
| Extracted patterns | 1,227 |
| Public catalog boards | 86 |
| Public catalog patterns | 1,096 |
| Expanded catalog files / bytes | 441 / 350,575,729 |
| Compressed package files / bytes | 441 / 16,802,214 |
| Catalog ID | `365aa9c7ee0b57f2ee235469a60654970f07857cd73aa94334048407bf8bfa85` |
| Package ID | `a8148e0a3e4d8df7d8370294bb1a0d0899eb8f4d09f3e0a329a7a052ac0b7264` |
| Cached full batch time | 167.19 s |

Verified boards by manufacturer: Antmicro 53, Olimex 50, Arduino 1.
By source format: native KiCad 97, Altium 6, Eagle 1. All 104 available
sources passed placement-transform and artifact validation. The three
unsupported Olimex `.brd` files are legacy binary Eagle data rejected by the
KiCad 10 XML importer; they remain explicitly unsupported rather than being
counted.

Public catalog pattern distribution:

| Kind | Count |
|---|---:|
| Decoupling | 664 |
| Series termination | 168 |
| Connector edge | 148 |
| Power converter | 46 |
| Crystal / oscillator | 36 |
| BGA backside decoupling | 30 |
| USB interface | 4 |

The public catalog excludes 18 local-only or unknown-license boards. GPL
boards remain extractable locally but require a separate publication review.
The compressed package and the expanded catalog both verify against their
manifests. The verified public package is committed under
`catalog/v1/expanded-2026-12-r2`, with `catalog/latest.json` pinning the
package and catalog identifiers. This package was regenerated after the
manufacturing-geometry and series-endpoint validation fix.

## Initial nine-board checkpoint

The original nine-board checkpoint is retained as historical evidence; the
expanded corpus above supersedes it for scale.

| Board | Components | Pads | Tracks | Vias | Zones | Patterns | Validation |
|---|---:|---:|---:|---:|---:|---:|---|
| Arduino Uno Rev3e | 120 | 312 | 838 | 82 | 30 | 8 | pass |
| Antmicro Qomu | 69 | 216 | 853 | 194 | 12 | 15 | pass (partial extraction) |
| Antmicro Jetson Nano baseboard | 391 | 1,522 | 15,624 | 794 | 47 | 53 | pass |
| Antmicro ICT baseboard | 277 | 895 | 1,672 | 214 | 17 | 29 | pass |
| Antmicro environment sensor | 109 | 325 | 863 | 144 | 9 | 17 | pass |
| Antmicro storage expansion | 110 | 466 | 1,551 | 378 | 31 | 20 | pass |
| Antmicro HDMI/MIPI bridge | 121 | 498 | 1,967 | 312 | 13 | 25 | pass |
| Olimex iCE40HX1K-EVB | 85 | 378 | 2,527 | 279 | 10 | 11 | pass |
| Olimex BB-PWR-8009 | 17 | 31 | 63 | 0 | 2 | 2 | pass (partial extraction) |
| **Total** | **1,299** | **4,643** | **25,958** | **2,397** | **171** | **180** | 9/9 pass |

Pattern kinds: 120 decoupling, 27 series termination, 18 connector edge,
7 crystal/oscillator, 7 switching converter, 1 USB interface.

The initial checkpoint completed all nine sources registered at that time.
MB1381B was reported as skipped because no artifact hash was registered and
the vendor endpoint did not return data.

## Native-versus-manufacturing parity

Board: Olimex iCE40HX1K-EVB. Native KiCad geometry was exported to ODB++ with
the same KiCad CLI, then imported independently.

| Check | Result |
|---|---|
| Components matched | 73 of 79 ODB component records; all non-synthetic refs matched |
| Origins, rotations, sides | 0 mismatches |
| Pads compared | 341 |
| Pad net mismatches | 0 |
| Pad position mismatches | 1 (PWR1 custom/mechanical pad, 5.48 mm) |
| Pad layer mismatches | 3 (PWR1 through-hole pad layer set) |
| Vias | 279 native, 279 ODB++ |
| Nets with length comparison | 90 |
| Nets outside 1.0 mm length tolerance | 8, small/uncertain nets |
| ODB++ no-net copper lines | 18 retained as `graphics`; not fabricated into nets |

The small net-length differences come from ODB++ feature records without a
subnet mapping and from segmentation differences around small nets. They are
explicitly retained as warnings. The result supports placement, side/rotation,
pad-net and via conversion fidelity, but not a claim of complete copper
semantic preservation for every ODB++ feature.

The constructed ODB++ fixture also verifies:

- +Y-up to +Y-down conversion;
- component and pad net mapping;
- line, pad, via, drill and profile extraction;
- through-hole pad detection from drill features.

## Retrieval checks

The compressed package uses Brotli quality 6 with independent streams.
Catalog and package verification both pass. Search examples:

- `Jetson Ethernet` returns the Jetson Nano, ICT and storage-expansion boards.
- `USB HDMI` returns the HDMI/MIPI bridge and related boards.
- Per-board retrieval fetches only that board's placement/routing/patterns or
  the selected pattern-kind index.

## Visual review

The iCE40HX1K-EVB viewer page and PNG were generated and inspected at overview
scale. Actual pads, top/bottom/inner copper, vias, zones, body rectangles and
reference labels are visible and align with the extracted coordinates. The
viewer is a review artifact, not a manufacturing plot.

## MB1381B expected evidence

The source descriptor retains the earlier reproducible extractor results:

- 583 component records;
- 2,292 pad records;
- 2,289 matching independent EDA subnet associations;
- three missing and zero conflicting associations;
- 38 SDRAM resistor-linked paths;
- six copper layers and through vias.

The vendor manufacturing ZIP endpoint timed out repeatedly in this
environment, while the schematic PDF endpoint responded. A fresh MB1381B
extraction requires a locally supplied archive. The source is restricted and
must not be published.

## Limitations

- ODB++ support is a validated subset, not the complete specification.
- ODB++ body/courtyard geometry is approximated by pad extents.
- Native KiCad legacy normalization depends on a guarded private
  `pcb_model._from_kicad` call.
- Reference-plane coverage is a coarse midpoint proxy.
- Bend, via and route-stretch metrics are topology approximations; they are
  reported by functional group and do not replace visual review or SI/PI.
- Pattern detection uses net names, reference prefixes, values and connectivity
  heuristics. Confidence is explicit and medium-confidence records require
  engineering review.
- The public catalog excludes restricted sources; it does not include the
  original CAD files.
- No DRC, ERC, SI/PI, EMC, thermal or manufacturing acceptance is claimed.

## Production decision

The PoC demonstrates the data flow and retrieval workflow. Before expanding to
100 boards, evaluate:

1. A public `kicad-scene` tree-loading API to remove the private parser call.
2. A more complete ODB++ feature and net-mapping validation matrix.
3. Pattern quality review on a larger sample and human-labeled ground truth.
4. Catalog hosting, compression sharding and license-notice automation.
5. Scale tests for catalog build, search and viewer rendering.

Do not expand scope solely to increase board count. Conversion fidelity and
pattern usefulness are the gating measures.







