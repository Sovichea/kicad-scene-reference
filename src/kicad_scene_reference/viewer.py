"""Self-contained interactive review page for extracted reference artifacts."""

from __future__ import annotations

import html
import json
from pathlib import Path

LAYER_COLORS = {
    "F.Cu": "#d45b4e",
    "B.Cu": "#2f6fb0",
    "In1.Cu": "#4d9a62",
    "In2.Cu": "#b58a2d",
    "In3.Cu": "#8a62b5",
    "In4.Cu": "#3f9a9a",
    "In5.Cu": "#b55b8a",
    "In6.Cu": "#7b7b3f",
}


def _color(layer: str) -> str:
    if layer in LAYER_COLORS:
        return LAYER_COLORS[layer]
    digits = "".join(char for char in layer if char.isdigit())
    if digits:
        return LAYER_COLORS.get(f"In{digits}.Cu", "#6d7785")
    return "#6d7785"


def _poly_path(payload: dict | None) -> str:
    if not payload:
        return ""
    kind = payload.get("kind")
    if kind == "polygon":
        return _polygon_path(payload)
    if kind == "multipolygon":
        return " ".join(_polygon_path(item) for item in payload.get("polygons", []))
    if kind == "line":
        points = payload.get("points", [])
        if len(points) < 2:
            return ""
        return "M" + " L".join(f"{point[0]:.3f},{point[1]:.3f}" for point in points)
    if kind == "collection":
        return " ".join(_poly_path(item) for item in payload.get("geometries", []))
    return ""


def _ring_path(points: list[list[float]]) -> str:
    if len(points) < 3:
        return ""
    return "M" + " L".join(f"{point[0]:.3f},{point[1]:.3f}" for point in points) + " Z"


def _polygon_path(payload: dict) -> str:
    path = _ring_path(payload.get("outer", []))
    for hole in payload.get("holes", []):
        path += " " + _ring_path(hole)
    return path


def _escape(value) -> str:
    return html.escape(str(value), quote=True)


def _svg(artifacts: dict) -> tuple[str, dict]:
    summary = artifacts["summary"]
    placement = artifacts["placement"]
    routing = artifacts["routing"]
    patterns = artifacts["patterns"]
    board = summary["board"]
    bounds = board.get("bounds_mm") or [0, 0, 100, 100]
    width = max(1.0, bounds[2] - bounds[0])
    height = max(1.0, bounds[3] - bounds[1])
    margin = max(1.0, min(width, height) * 0.04)
    view = f"{bounds[0]-margin:.3f} {bounds[1]-margin:.3f} {width+2*margin:.3f} {height+2*margin:.3f}"
    pixel_scale = 10.0
    parts = [
        (f'<svg id="board" viewBox="{view}" width="{width*pixel_scale:.0f}" '
         f'height="{height*pixel_scale:.0f}" xmlns="http://www.w3.org/2000/svg" role="img">'),
        '<rect x="-10000" y="-10000" width="20000" height="20000" fill="#ffffff"/>',
    ]
    outline = _poly_path(board.get("outline"))
    if outline:
        parts.append(f'<path d="{outline}" fill="#eef5ee" fill-rule="evenodd" stroke="#294b3c" stroke-width="0.2"/>')
    # Copper graphics (no net) behind functional copper.
    for graphic in routing.get("graphics", []):
        points = _track_points(graphic)
        if points:
            parts.append(
                f'<path d="{points}" fill="none" stroke="#8c949c" stroke-width="{graphic["width_mm"]:.3f}" '
                f'stroke-linecap="round" data-layer="{_escape(graphic["layer"])}" opacity="0.35"/>'
            )
    # Zones first, ground/planes behind signal tracks.
    for zone in sorted(routing.get("zones", []), key=lambda item: (item.get("net") or "").upper() not in ("GND", "VSS")):
        for fill in zone.get("fills", []):
            path = _poly_path(fill.get("geometry"))
            if path:
                layer = fill.get("layer", "")
                parts.append(
                    f'<path d="{path}" fill="{_color(layer)}" fill-rule="evenodd" opacity="0.22" '
                    f'data-layer="{_escape(layer)}" data-zone="{_escape(zone.get("id", ""))}"/>'
                )
    for track in routing.get("tracks", []):
        path = _track_path(track)
        if not path:
            continue
        parts.append(
            f'<path d="{path}" fill="none" stroke="{_color(track["layer"])}" '
            f'stroke-width="{track["width_mm"]:.3f}" stroke-linecap="round" '
            f'data-layer="{_escape(track["layer"])}" data-net="{_escape(track.get("net") or "")}"/>'
        )
    for via in routing.get("vias", []):
        x, y = via["at_mm"]
        parts.append(
            f'<circle cx="{x:.3f}" cy="{y:.3f}" r="{max(0.15, via["diameter_mm"]/2):.3f}" '
            f'fill="#7a5c42" stroke="#4c3727" stroke-width="0.06" data-layer="{_escape(via["layers"][0]) if via["layers"] else ""}"/>'
        )
    # Components: courtyard/body and pads.
    for component in placement["components"]:
        ref = component["reference"]
        body_bounds = component.get("body_bounds_board_mm") or component.get("courtyard_bounds_board_mm")
        if body_bounds:
            x0, y0, x1, y1 = body_bounds
            parts.append(
                f'<rect x="{x0:.3f}" y="{y0:.3f}" width="{max(0.01,x1-x0):.3f}" height="{max(0.01,y1-y0):.3f}" '
                f'fill="none" stroke="#6f7a86" stroke-width="0.07" stroke-dasharray="0.5 0.35" '
                f'data-component="{_escape(ref)}"/>'
            )
        for pad in component["pads"]:
            parts.append(_pad_svg(pad, component))
        cx, cy = component["assembly_centroid_mm"]
        parts.append(
            f'<text x="{cx:.3f}" y="{cy-0.5:.3f}" font-size="0.8" text-anchor="middle" '
            f'fill="#1e2d3d" pointer-events="none">{_escape(ref)}</text>'
        )
    parts.append("</svg>")
    # Pattern overlay data is rendered with a second transparent SVG above the board.
    overlay = [f'<svg id="overlay" viewBox="{view}" width="100%" height="100%" preserveAspectRatio="xMidYMid meet" xmlns="http://www.w3.org/2000/svg">']
    for pattern in patterns.get("patterns", []):
        overlay.append(f'<g class="pattern" data-pattern="{_escape(pattern["id"])}" style="display:none">')
        for member in pattern.get("members", []):
            component = next((item for item in placement["components"] if item["reference"] == member["reference"]), None)
            if component and component.get("body_bounds_board_mm"):
                x0, y0, x1, y1 = component["body_bounds_board_mm"]
                overlay.append(
                    f'<rect x="{x0-0.5:.3f}" y="{y0-0.5:.3f}" width="{x1-x0+1:.3f}" height="{y1-y0+1:.3f}" '
                    f'fill="none" stroke="#d97706" stroke-width="0.30"/>'
                )
        overlay.append("</g>")
    overlay.append("</svg>")
    stats = {
        "width": width,
        "height": height,
        "components": len(placement["components"]),
        "pads": sum(len(item["pads"]) for item in placement["components"]),
        "tracks": len(routing.get("tracks", [])),
        "vias": len(routing.get("vias", [])),
        "zones": len(routing.get("zones", [])),
        "patterns": len(patterns.get("patterns", [])),
    }
    return "".join(parts) + "".join(overlay), stats


def _track_points(track: dict) -> str:
    start = track["start_mm"]
    end = track["end_mm"]
    return f"M{start[0]:.3f},{start[1]:.3f} L{end[0]:.3f},{end[1]:.3f}"


def _track_path(track: dict) -> str:
    start = track["start_mm"]
    end = track["end_mm"]
    mid = track.get("mid_mm")
    if mid:
        return f"M{start[0]:.3f},{start[1]:.3f} Q{mid[0]:.3f},{mid[1]:.3f} {end[0]:.3f},{end[1]:.3f}"
    return _track_points(track)


def _pad_svg(pad: dict, component: dict) -> str:
    x, y = pad["at_mm"]
    width, height = pad["size_mm"]
    angle = pad.get("angle_deg", 0.0)
    shape = pad.get("shape")
    color = "#b8b8b8" if not pad.get("net") else "#8b6a44"
    if shape == "circle" or (width == height and shape not in ("rect", "roundrect")):
        return f'<circle cx="{x:.3f}" cy="{y:.3f}" r="{max(0.08, width/2):.3f}" fill="{color}" opacity="0.85"/>'
    rotate = f' transform="rotate({-angle:.3f} {x:.3f} {y:.3f})"' if angle else ""
    return (
        f'<rect x="{x-width/2:.3f}" y="{y-height/2:.3f}" width="{max(0.05,width):.3f}" '
        f'height="{max(0.05,height):.3f}" fill="{color}" opacity="0.85"{rotate}/>'
    )


def build_viewer(artifacts: dict, output: str | Path) -> dict:
    svg, stats = _svg(artifacts)
    summary = artifacts["summary"]
    placement = artifacts["placement"]
    patterns = artifacts["patterns"]
    pattern_rows = []
    for pattern in patterns.get("patterns", []):
        pattern_rows.append(
            f'<button class="pattern-button" data-pattern="{_escape(pattern["id"])}">'
            f'{_escape(pattern["kind"])}<br><small>{_escape(pattern["label"])}</small></button>'
        )
    layer_names = [layer for layer in summary["board"].get("copper_layers", [])]
    layer_rows = "".join(
        f'<label><input type="checkbox" class="layer-toggle" value="{_escape(layer)}" checked> '
        f'<span class="swatch" style="background:{_color(layer)}"></span>{_escape(layer)}</label>'
        for layer in layer_names
    )
    component_rows = "".join(
        f'<tr><td>{_escape(item["reference"])}</td><td>{_escape(item["footprint"])}</td>'
        f'<td>{_escape(item["value"])}</td><td>{_escape(item["side"])}</td>'
        f'<td>{item["origin_mm"][0]:.3f}, {item["origin_mm"][1]:.3f}</td>'
        f'<td>{item["rotation_deg"]:.1f}</td><td>{len(item["pads"])}</td></tr>'
        for item in placement["components"]
    )
    pattern_details = json.dumps({
        item["id"]: {
            "kind": item["kind"],
            "label": item["label"],
            "confidence": item["confidence"],
            "anchor": item["anchor"],
            "members": [{"reference": member["reference"], "role": member["role"]} for member in item["members"]],
            "nets": item["nets"] if item["kind"] not in ("decoupling", "bga_backside_decoupling") else [],
        }
        for item in patterns.get("patterns", [])
    }, ensure_ascii=False)
    title = f"{summary['source'].get('manufacturer', '')} {summary['source'].get('product', '')} reference"
    document = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{_escape(title)}</title>
<style>
:root {{ color-scheme: light; --ink:#1e2d3d; --muted:#5f6b78; --line:#d7dde3; --bg:#f6f7f9; }}
* {{ box-sizing: border-box; }}
body {{ margin:0; font:14px/1.45 system-ui, sans-serif; color:var(--ink); background:var(--bg); }}
header {{ padding:18px 22px; background:#fff; border-bottom:1px solid var(--line); }}
header h1 {{ margin:0 0 4px; font-size:20px; }}
header p {{ margin:0; color:var(--muted); }}
main {{ display:grid; grid-template-columns: minmax(0,1fr) 360px; gap:16px; padding:16px; }}
.panel {{ background:#fff; border:1px solid var(--line); border-radius:10px; padding:14px; }}
.board-wrap {{ position:relative; min-height:420px; overflow:hidden; }}
#board, #overlay {{ width:100%; height:auto; display:block; }}
#overlay {{ position:absolute; inset:0; pointer-events:none; }}
.toolbar {{ display:flex; flex-wrap:wrap; gap:10px; align-items:center; margin-bottom:10px; }}
.toolbar button {{ border:1px solid var(--line); background:#fff; border-radius:7px; padding:5px 9px; cursor:pointer; }}
.toolbar button:hover {{ background:#eef2f6; }}
.layers label {{ display:block; margin:3px 0; }}
.swatch {{ display:inline-block; width:10px; height:10px; border-radius:2px; margin-right:6px; }}
table {{ width:100%; border-collapse:collapse; font-size:12px; }}
th, td {{ text-align:left; padding:4px 5px; border-bottom:1px solid #edf0f3; white-space:nowrap; }}
th {{ color:var(--muted); font-weight:600; }}
.pattern-button {{ display:block; width:100%; text-align:left; margin:4px 0; padding:7px; border:1px solid var(--line); border-radius:7px; background:#fff; cursor:pointer; }}
.pattern-button.active {{ border-color:#d97706; background:#fff7ed; }}
small {{ color:var(--muted); }}
.muted {{ color:var(--muted); }}
@media (max-width:1000px) {{ main {{ grid-template-columns:1fr; }} }}
</style>
</head>
<body>
<header>
  <h1>{_escape(title)}</h1>
  <p>{_escape(summary['id'])} · {stats['components']} components · {stats['pads']} pads · {stats['tracks']} tracks · {stats['vias']} vias · {stats['patterns']} patterns</p>
</header>
<main>
  <section class="panel board-wrap">
    <div class="toolbar">
      <button id="fit">Fit</button>
      <button id="zoom-in">Zoom in</button>
      <button id="zoom-out">Zoom out</button>
      <span class="muted">Drag to pan. Toggle layers on the right.</span>
    </div>
    {svg}
    <div id="tooltip" class="muted" style="margin-top:8px"></div>
  </section>
  <aside>
    <section class="panel">
      <h2>Layers</h2>
      <div class="layers">{layer_rows}</div>
    </section>
    <section class="panel">
      <h2>Functional patterns</h2>
      <div>{''.join(pattern_rows) or '<span class="muted">No patterns extracted.</span>'}</div>
      <div id="pattern-detail" class="muted">Select a pattern to highlight its components.</div>
    </section>
    <section class="panel">
      <h2>Board statement</h2>
      <p class="muted">This is a reference extraction, not a manufacturing or electrical qualification. Unsupported source records remain listed in the summary JSON.</p>
      <p class="muted">Source: {_escape(summary['source'].get('source_page', ''))}</p>
    </section>
  </aside>
</main>
<section class="panel" style="margin:0 16px 16px">
  <h2>Component inventory</h2>
  <div style="max-height:360px; overflow:auto">
    <table><thead><tr><th>Ref</th><th>Footprint</th><th>Value</th><th>Side</th><th>Origin mm</th><th>Rot</th><th>Pads</th></tr></thead>
    <tbody>{component_rows}</tbody></table>
  </div>
</section>
<script>
const patternData = {pattern_details};
const view = document.getElementById('board').getAttribute('viewBox').split(' ').map(Number);
let currentView = view.slice();
function setView(next) {{
  const svg = document.getElementById('board');
  svg.setAttribute('viewBox', next.join(' '));
  const aspect = next[2] / next[3];
  const width = svg.clientWidth;
  const height = width / aspect;
  svg.style.height = height + 'px';
  document.getElementById('overlay').style.height = height + 'px';
}}
function fit() {{ currentView = view.slice(); setView(currentView); }}
function zoom(factor) {{
  const cx = currentView[0] + currentView[2]/2;
  const cy = currentView[1] + currentView[3]/2;
  const w = currentView[2]/factor, h = currentView[3]/factor;
  currentView = [cx-w/2, cy-h/2, w, h];
  setView(currentView);
}}
document.getElementById('fit').onclick = fit;
document.getElementById('zoom-in').onclick = () => zoom(1.25);
document.getElementById('zoom-out').onclick = () => zoom(0.8);
let drag = null;
const board = document.getElementById('board');
board.addEventListener('mousedown', event => {{ drag = [event.clientX, event.clientY, currentView.slice()]; }});
window.addEventListener('mousemove', event => {{
  if (!drag) return;
  const dx = (event.clientX - drag[0]) / board.clientWidth * drag[2][2];
  const dy = (event.clientY - drag[1]) / board.clientHeight * drag[2][3];
  currentView = [drag[2][0]-dx, drag[2][1]-dy, drag[2][2], drag[2][3]];
  setView(currentView);
}});
window.addEventListener('mouseup', () => {{ drag = null; }});
document.querySelectorAll('.layer-toggle').forEach(input => {{
  input.onchange = () => {{
    document.querySelectorAll(`[data-layer]`).forEach(element => {{
      if (element.getAttribute('data-layer') === input.value) element.style.display = input.checked ? '' : 'none';
    }});
  }};
}});
function selectPattern(id) {{
  document.querySelectorAll('.pattern').forEach(element => {{
    element.style.display = element.getAttribute('data-pattern') === id ? '' : 'none';
  }});
  document.querySelectorAll('.pattern-button').forEach(element => {{
    element.classList.toggle('active', element.getAttribute('data-pattern') === id);
  }});
  const value = patternData[id];
  const detail = document.getElementById('pattern-detail');
  if (!value) {{ detail.textContent = 'Select a pattern to highlight its components.'; return; }}
  detail.innerHTML = `<strong>${{value.kind}}</strong> · ${{value.confidence}}<br>${{value.label}}<br><span class="muted">anchor: ${{value.anchor.reference}}</span><br>` +
    value.members.map(item => `${{item.reference}} (${{item.role}})`).join(', ');
}}
document.querySelectorAll('.pattern-button').forEach(button => {{
  button.onclick = () => selectPattern(button.getAttribute('data-pattern'));
}});
fit();
</script>
</body>
</html>
"""
    target = Path(output)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(document, encoding="utf-8", newline="\n")
    return {"status": "written", "path": str(target), "stats": stats, "bytes": target.stat().st_size}


def render_png(html_path: str | Path, png_path: str | Path) -> dict:
    try:
        import cairosvg
    except ImportError as error:
        raise RuntimeError("cairosvg is required to rasterize the viewer") from error
    # The standalone SVG is embedded; extract it for rasterization.
    text = Path(html_path).read_text(encoding="utf-8")
    start = text.find("<svg id=\"board\"")
    end = text.find("</svg>", start)
    if start < 0 or end < 0:
        raise RuntimeError("viewer does not contain an SVG")
    svg = text[start:end + 6]
    cairosvg.svg2png(bytestring=svg.encode("utf-8"), write_to=str(png_path), scale=2.0)
    return {"status": "rendered", "path": str(png_path), "bytes": Path(png_path).stat().st_size}
