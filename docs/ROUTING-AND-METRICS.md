# Routing extraction and layout-quality metrics

## Extracted routing

`routing.json` contains:

- `tracks`: start, end, optional arc midpoint, width, layer, net, length and
  geometry status.
- `graphics`: no-net copper line features retained separately. These are not
  counted as routed connections.
- `vias`: position, net, pad diameter, drill, layer span and through/blind/
  buried classification.
- `zones`: net, layers, keepout flag, outline, filled polygons per layer and
  area.
- `stackup` and `copper_layers`.
- Summary counts, lengths, width distribution and zone area by net/layer.

Native tracks come from the source `segment`/`arc` records. Zones and stackup
come from `kicad_scene.pcb_model`. ODB++ tracks, pads, arcs, surfaces and
drills come from the independent importer and its EDA subnet mapping.

No-net copper is never assigned to a net by proximity. It remains `graphics`
or an explicit unsupported/approximation note.

## Net graph

The electrical graph is built from actual pad nets plus track/via/zone net
membership. It records:

- pad references, component, side and pin function;
- component membership;
- track count and layers;
- via count;
- zone count and area;
- routed length.

Series components are not collapsed. A source-to-target path through a
resistor is represented as `source pad -> resistor pad -> resistor pad ->
target pad`, with the actual net for each side.

## Metrics

Metrics are descriptive. They are not one global score and they do not prove
electrical performance.

### Route stretch

For a net:

```text
route_stretch = routed_length / minimum_spanning_length(pad_centers)
```

For patterns, the ratio is computed over the pattern's signal nets. Values
below 1 are possible when a shared trunk is shorter than the MST of all pad
centers; the metric is reported, not clamped.

Excluded from stretch comparison:

- power, ground, plane and unconnected nets;
- nets with more than 12 pads (high-fanout bus);
- nets with at least four bends and a stretch above 1.5, flagged as
  `possible_length_tuning` rather than automatically penalized.

### Via metrics

- `vias_per_connection = vias / max(1, pad_count - 1)`;
- `vias_per_100mm = 100 * vias / routed_length`;
- `vias_per_signal_connection` board-wide.

Ground vias are not charged to every decoupling capacitor group; decoupling
patterns record their own return-via count.

### Bends and direction

Track endpoints on the same layer are joined into a degree-two graph. A node
with exactly two incident segments contributes a bend when the unsigned turn
is at least 15 degrees. Metrics:

- `bend_count`;
- `total_turn_deg`;
- `bends_per_100mm`;
- `bend_density_deg_per_mm`;
- `dominant_direction` and `direction_consistency`.

Branch nodes and vias are not counted as bends. Arcs are treated as a single
segment for this simple topology metric.

### Placement connectivity

For each net, the MST length of pad centers is reported as `pad_span_mm`.
Patterns report the average pad span over their nets as
`placement_connection_mm` and block bounding-box area per member. Lower values
mean tighter observed placement, not better electrical performance by
definition.

### BGA escape

For BGA/large-pitch anchors, the metric estimates pitch from unique pad
coordinates, searches for the nearest same-net via within four pitches, and
reports:

- escaped pads and fraction;
- average pad-to-via distance;
- search radius and pitch estimate.

It is an observed escape proxy, not a fanout feasibility proof.

### Decoupling loop

For each decoupling capacitor, the extractor records the target power pad,
capacitor power pad, capacitor ground pad and nearest ground via or ground pad.
The perimeter of that ordered point set is reported as
`loop_perimeter_mm`. It is a geometric estimate, not a current-loop field
solver.

### Power copper

Zone filled area is reported by net and layer. Track width distributions are
reported for power nets. The metric does not establish current density,
thermal rise or plane impedance.

### Reference-plane proxy

For each signal track midpoint, the extractor checks whether a filled ground
zone on an adjacent copper layer covers that point. The result is a coarse
`covered_fraction` with an explicit `proxy` status. It is not a
reference-plane continuity or return-path simulation.

## Group-level evaluation

Pattern groups are summarized separately: decoupling, series termination,
crystal, USB, switching converter, connector edge and BGA backside
decoupling. There is no global quality score. Intentional length tuning,
impedance-controlled routing, thermal copper and plane geometry remain
explicitly excluded from naive penalties.

## Visual review

Metrics do not replace visual inspection. The viewer page and PNG render show
actual outlines, pads, tracks, vias, zones, component bodies and pattern
overlays. The iCE40HX1K-EVB reference was visually reviewed; this does not
qualify the design.
