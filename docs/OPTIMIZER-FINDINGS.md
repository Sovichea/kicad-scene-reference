# Optimizer findings carried forward

## Historical STM32H750 Revision D1 result

The separate STM32H750 Revision D1 six-layer experiment achieved complete
native KiCad connectivity:

- 6 copper layers;
- 740 through vias;
- 5,328 track segments;
- no microvias;
- no open items;
- no reported DRC or parity violations under the recorded rules (five
  inherited ignored checks).

It is preserved as a **connectivity benchmark** and a **failed layout-quality
benchmark**. It is not a professional reference and must not be polished during
this reference-corpus phase.

Observed quality failures:

- excessive via count;
- unnecessary trace jogs;
- poor routing organization;
- inadequate functional placement planning;
- layout that passes connectivity checks but is visually and structurally
  inefficient.

## Negotiable routing findings

Previously routed connections must remain negotiable. A route that passes DRC
is not immutable. The optimizer work established the need to support:

- coordinated rip-up and reroute;
- alternative blocker selection;
- bidirectional path search;
- alternative restoration orders;
- temporary deterioration of intermediate routing states;
- alternative power branch and ground-via choices;
- escape-path alternatives rather than fixed fanout.

Genuinely immutable constraints are electrical intent, mechanical anchors,
stackup/manufacturing limits, controlled-impedance requirements and
project-approved rules. Temporary routes, vias, layer choices and restoration
orders are optimization decisions.

## Reference-derived optimization direction

The reference corpus should feed a future workflow, not replace it with a
single global score:

1. Analyze the target electrical topology.
2. Retrieve comparable professional boards by interface, package, layer count,
   via technology and functional pattern.
3. Adapt anchor-relative placement patterns with actual footprints and pin
   maps.
4. Plan pad escape and shared routing corridors from observed references.
5. Adapt critical routing, differential-pair and power-distribution patterns.
6. Complete remaining connections through negotiated routing.
7. Optimize against engineering constraints and per-group reference metrics.
8. Verify independently through native DRC/ERC, parity checks and visual review.

## What the corpus must not do

- Treat a professional reference as a constraint set to copy blindly.
- Freeze a route because it currently passes DRC.
- Infer connectivity from proximity.
- Penalize intentional length tuning, impedance geometry, thermal copper or
  plane routing with a naive global metric.
- Claim that a low via count or low route stretch is electrically better
  without checking the actual interface requirements.
- Use the failed H750 board as a quality target.

## Immediate implication for this PoC

The PoC measures and retrieves evidence. It does not implement a new
autorouter. The next optimizer decision should be driven by measured
reference comparisons and the existing negotiation experiments, not by adding
more routing heuristics to the corpus repository.
