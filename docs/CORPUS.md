# Corpus acquisition plan and initial coverage

## Initial target set

The PoC targets ten representative boards across manufacturers and design
styles. Nine were acquired and validated; MB1381B is blocked at the vendor
download.

| Board | Manufacturer | Format | Layers | Status |
|---|---|---|---|---|
| Arduino Uno Rev3e | Arduino | Eagle -> KiCad | 2 | Validated |
| Qomu development board | Antmicro | KiCad 5 | 6 | Validated |
| Jetson Nano baseboard | Antmicro | KiCad | 8 | Validated |
| ICT baseboard | Antmicro | KiCad | 4 | Validated |
| Environment sensor | Antmicro | KiCad | 4 | Validated |
| Jetson Orin storage expansion | Antmicro | KiCad | 4 | Validated |
| HDMI/MIPI bridge | Antmicro | KiCad | 4 | Validated |
| iCE40HX1K-EVB | Olimex | KiCad 4/5 | 4 | Validated |
| BB-PWR-8009 | Olimex | KiCad | 2 | Validated |
| MB1381B | STMicroelectronics | Altium/ODB++ | 6 | Blocked (restricted) |

This set includes legacy module syntax, through-hole and SMD assembly, BGA,
FPGA, USB, Ethernet, HDMI, camera, SDRAM, power conversion and mixed-signal
blocks.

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

## Scaling to 100 boards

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
2. Eagle through KiCad CLI.
3. Altium through KiCad CLI.
4. ODB++ manufacturing data.
5. PADS/CADSTAR/Fabmaster/PCAD/SolidWorks through KiCad CLI (adapter present,
   board-specific validation pending).
6. Gerber/Excellon geometry-only (not enabled).

## Discovery candidates

Manufacturer families to prioritize next:

- STMicroelectronics evaluation and discovery boards with published design
  archives.
- Antmicro open hardware with DDR/BGA and high-speed interfaces.
- Olimex FPGA and embedded Linux boards.
- Raspberry Pi HAT and Compute Module carrier designs.
- BeagleBoard open hardware.
- Texas Instruments EVM Altium projects.
- NXP evaluation boards.
- Espressif reference designs.
- Arduino, SparkFun and Adafruit Eagle designs with explicit open licenses.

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
