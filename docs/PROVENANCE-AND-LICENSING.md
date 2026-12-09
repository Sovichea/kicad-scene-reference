# Provenance, caching and redistribution controls

## Source descriptor

Every source in `src/kicad_scene_reference/data/sources.json` records:

- stable `id` and `board_id`;
- manufacturer, family, product and revision;
- format (`kicad`, `eagle`, `altium`, `pads`, `odbpp`, ...);
- source page, raw URL and Git commit where applicable;
- archive SHA-256 and size;
- optional archive member and member SHA-256;
- license identifier, license URL, redistribution policy, derived-publication
  policy and attribution;
- converter command when KiCad CLI performs the conversion;
- acquisition status and reason when a source cannot be fetched;
- expected evidence counts for later validation.

## Promoting a candidate

Candidate manifests under `sources/candidates/` are the discovery input.
`tools/promote_candidates.py` resolves the current repository commit, downloads
the exact board file, records SHA-256 and size, applies the license policy and
rewrites `data/sources.json`. Run it again only with an intentional cache and
replacement decision; the generated registry is the authoritative pinned set.

## Reproducing an extraction

1. Fetch the artifact and verify its SHA-256 and declared size.
2. For an archive, verify/extract the declared member and its hash.
3. Convert Eagle/Altium/PADS through KiCad CLI with a JSON import report.
4. Parse the exact resulting artifact; never rely on a mutable source URL
   without a pinned commit or hash.
5. Record the source path, hash, size, commit, conversion report and tool
   versions in every emitted summary/placement/routing/pattern artifact.
6. Validate placement transforms and, where available, compare two independent
   views.

The local cache is not a lossless source archive substitute. Public artifacts
are normalized reference records, not a redistribution of the original CAD
files.

## Cache

Default cache root: `cache/` (ignored by Git). Layout:

```text
cache/<source-slug>/
  <artifact>
  source/<member>
  converted/<board>.kicad_pcb
  converted/<board>.import-report.json
```

The cache may contain restricted vendor material. Do not commit it. Do not
upload a catalog built with `--include-restricted` unless every included
license explicitly permits it.

## Publication gate

`build_catalog(..., public_only=True)` includes a board only when its source
descriptor has:

```json
{"license": {"redistribution": "allowed", "publish_derived": true}}
```

Restricted or unknown sources are listed in `manifest.counts.skipped` and are
not copied into the public catalog.

MB1381B is explicitly:

- `redistribution: restricted`;
- `publish_derived: false`;
- local-cache only.

## Licenses in the initial set

- Arduino Uno Rev3e: CC BY-SA 4.0. Derived data must retain attribution and
  share-alike terms.
- Antmicro Qomu: CC BY-SA 4.0.
- Antmicro Jetson Nano baseboard, ICT baseboard, environment sensor, storage
  expansion and HDMI/MIPI bridge: Apache-2.0.
- Olimex iCE40HX1K-EVB and BB-PWR-8009: Apache-2.0.
- ST MB1381B: proprietary ST design files; no redistribution.

The code in this repository is MIT. Catalog data inherits the upstream license.

## Deduplication

`board_fingerprint` hashes normalized component references/values/footprints,
side, integer-micrometre origins, rotations and outline bounds. It is used to
detect duplicate revisions and derivative board files. A fingerprint match is
evidence for review, not automatic deletion. Population variants and assembly
options remain separate metadata.

## Conversion fidelity

KiCad CLI import is treated as a validated conversion path because it emits an
import report and produces a native board that can be reloaded and inspected.
It is not proof of source-to-target parity for every pad, net, polygon or
custom feature. Native-versus-ODB++ parity is an additional independent check
where both views are available.

## Unsupported data

Do not infer missing connectivity from proximity. Unsupported features are
listed in `extraction.unsupported`; approximations are listed separately.
A restricted board or a failed source remains explicitly blocked rather than
being replaced by a different revision.
