# Placement model and coordinate conventions

## Board frame

All canonical board coordinates are millimetres in KiCad PCB screen space:

- x grows to the right;
- y grows downward;
- the view is the top view of the board;
- positive rotation is counter-clockwise in this top view;
- angles are normalized to `[0, 360)`.

The extraction translates the board outline bounding-box minimum to `(0, 0)`.
The applied translation is recorded as `board.frame_offset_mm`. Source-frame
bounds are retained in `board.source_bounds_mm`. Pattern geometry is
anchor-relative and is unaffected by this translation.

## Component pose

A component record contains:

- `origin_mm`: the CAD footprint origin in the canonical board frame;
- `rotation_deg`: the normalized placement rotation;
- `side`: `F` or `B`;
- `mirrored`: true when the component is mounted on the back side;
- `assembly_centroid_mm`: the separately computed physical centroid.

The body origin and the assembly centroid can differ. Capacitors, connectors,
regulators and asymmetric packages often have a non-zero centroid offset. Both
are preserved; `centroid_source` states whether the centroid came from a
pick-and-place file, copper-pad area, pad-origin average or body bbox.

## Local canonical footprint frame

The local canonical frame is the footprint as viewed from the top side before
placement:

- x right, y down;
- the unmirrored library orientation;
- pad offsets are relative to the CAD origin.

For a component on the front side:

```text
P_board = O + R(angle) * L
```

For a component on the back side:

```text
P_board = O + R(angle) * M_y(L)
M_y(x, y) = (x, -y)
```

`R(angle)` is the KiCad screen-space rotation used by `kicad_scene.geom.rotate`.
The inverse is:

```text
L = R(-angle) * (P_board - O)        front
L = M_y(R(-angle) * (P_board - O))   back
```

`placement.json` stores both `at_mm` and `local_mm` for every pad. The validator
recomputes `local_to_board(local_mm, origin_mm, rotation_deg, mirrored)` and
requires agreement within 0.002 mm.

## Back-side evidence

KiCad stores back-side footprint pads in a mirrored local coordinate frame in
the board file; `pcb_model` applies the placement rotation to that stored
frame. The reference extraction treats the side as authoritative, not the raw
pad mirror flag. The ODB++ importer follows the same rule: `comp_+_bot` means
back side regardless of the component-record mirror token.

The native/ODB++ parity test includes a real back-side component. Its origin,
rotation, pad positions and side match the native KiCad view after conversion.

## ODB++ frame conversion

ODB++ board coordinates are +Y up. The importer converts them to canonical
KiCad +Y down:

```text
x' = x
y' = -y
rotation' = -rotation
pad_angle' = -pad_angle
```

Surfaces, profiles, tracks, arcs and vias receive the same Y reflection. The
source frame label records
`odbpp_board_y_up_normalized_to_kicad_y_down`.

## Anchor-relative patterns

Every functional pattern names an anchor component. Member poses are stored in
two useful frames:

- `offset_anchor_mm`: the member origin relative to the anchor, rotated by the
  inverse anchor rotation. This is the top-view anchor frame.
- `offset_block_mm`: the same offset with Y mirrored when the anchor is on the
  back side. This is a side-normalized block frame.

Each member also stores:

- `angle_delta_deg`: member rotation minus anchor rotation;
- `side_relation`: `same` or `opposite`;
- `pad_offsets_anchor_mm` and `pad_offsets_block_mm`: per-pad offsets.

`placement_frame.block_mirrored` states whether the block frame was mirrored.
An adapter can therefore reproduce a top-side block directly and mirror the
whole block for a back-side application, instead of copying source coordinates.

## Pattern adaptation rules

1. Match by electrical role and net topology first, not by reference designator.
2. Replace footprints and pad numbers using the actual device pin map.
3. Recompute local pad offsets from the target footprint; never assume the
   source pad names.
4. Preserve observed relative angles and side relations unless a datasheet or
   mechanical constraint requires a change.
5. Treat `constraints.observed` as measured evidence and
   `constraints.inferred` as a design proposal.
6. Re-run placement, escape, routing and verification for the target board.
7. A pattern is not a qualification of SI, PI, EMC, thermal or manufacturing
   performance.

## Body and courtyard

`body` and `courtyard` are projected from native footprint primitives and
stored as local segments/polygons plus local and board bounding boxes. ODB++
does not carry editable body/courtyard outlines in the supported subset; its
body is approximated by pad extents and marked in `approximations`.

## Population

Population is `populated`, `dnp` or `unknown`. Presence in a manufacturing
archive is not proof of population. A pick-and-place file can set
`populated`; components absent from it remain `unknown` rather than being
silently marked DNP.
