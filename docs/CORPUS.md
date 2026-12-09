# Corpus acquisition plan and coverage

## Expanded coverage

The registry now contains 108 pinned sources. 104 available boards were
downloaded or converted, extracted and validated. Three legacy binary Eagle
files are explicitly unsupported, and MB1381B remains blocked and restricted.

| Group | Sources | Available / validated | Public catalog |
|---|---:|---:|---:|
| Antmicro | 53 | 53 | 53 |
| Olimex | 53 | 50 | 32 |
| Arduino | 1 | 1 | 1 |
| STMicroelectronics | 1 | 0 | 0 |
| **Total** | **108** | **104** | **86** |

By source format: 97 native KiCad, 6 Altium, 4 Eagle and 1 ODB++.

The verified set includes legacy KiCad module syntax, through-hole and SMD
assembly, BGA, FPGA, USB, Ethernet, HDMI, camera, DDR/LPDDR, power conversion,
RF, sensors, badges, retro computers and mixed-signal blocks. The public
catalog excludes GPL and unknown-license sources until a separate publication
review is completed.

## Acquisition

```sh
kicad-reference sources list
kicad-reference sources verify
kicad-reference acquire --cache cache
kicad-reference batch --cache cache --output outputs/corpus
```

The fetcher accepts HTTPS and local `file://` URLs, enforces a size limit,
rejects plain HTTP, verifies SHA-256 and declared size, and writes atomically.
Archive member extraction rejects traversal and verifies member hashes.

Candidate manifests under `sources/candidates/` are promoted with:

```sh
python tools/promote_candidates.py sources/candidates/initial-expansion.json
python tools/promote_candidates.py sources/candidates/second-expansion.json
python tools/promote_candidates.py sources/candidates/final-expansion.json
```

Promotion resolves the current commit for each repository, downloads the exact
file, records SHA-256 and size, applies the license policy and rewrites the
packaged registry. Candidate manifests and the promotion script are committed;
downloaded boards and API caches are ignored.

## Scaling beyond the current 108 sources

The registry is data-driven. To scale:

1. Add pinned source descriptors with hashes and licenses.
2. Prefer repositories with editable native or convertible geometry.
3. Use a discovery pass over organization repositories and open-hardware
   indexes; do not scrape arbitrary search results without verifying the
   license and board revision.
4. Reject or queue PDF/Gerber-only products until the geometry-only path is
   implemented.
5. Deduplicate revisions by fingerprint and explicit `derived_from` metadata.
6. Keep restricted sources in a separate local cache and public catalog build.

The batch command already extracts every available descriptor and records
blocked/failed sources without aborting the run. It does not silently skip a
registered source with a hash and then claim complete coverage.

## Supported formats in implementation order

1. Native KiCad.
2. Altium through KiCad CLI (six boards validated).
3. Eagle through KiCad CLI (Arduino Uno validated; legacy binary files unsupported).
4. ODB++ manufacturing data.
5. PADS/CADSTAR/Fabmaster/PCAD/SolidWorks through KiCad CLI (adapter present,
   board-specific validation pending).
6. Gerber/Excellon geometry-only (not enabled).

## Discovery candidates

Manufacturer families to prioritize next:

- STMicroelectronics evaluation and discovery boards with published design
  archives.
- Raspberry Pi HAT and Compute Module carrier designs.
- BeagleBoard open hardware.
- Texas Instruments EVM Altium projects.
- NXP evaluation boards.
- Espressif reference designs.
- SparkFun and Adafruit Eagle designs with explicit open licenses.

GitHub discovery already identified SparkFun and Adafruit Eagle repositories,
but their machine-readable license metadata is `NOASSERTION` or absent. They
remain a manual license-review queue and are not silently added as public
sources. The current public set is therefore intentionally dominated by
Antmicro, Olimex and Arduino, where the licenses are explicit.

Public availability is not redistribution permission. Record the exact license
and publication policy before adding a board.

## Unsupported or blocked cases

- MB1381B manufacturing ZIP: vendor endpoint timed out repeatedly; schematic
  PDF endpoint is reachable. Keep expected evidence and require a local archive
  for fresh extraction.
- A source whose format requires a KiCad GUI conversion without a headless
  path is not claimed as automated.
- Boards without editable PCB geometry are discovery leads, not references.
- A board with no license or an ambiguous license is `unknown` and excluded
  from public catalog builds.
