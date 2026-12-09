import importlib.util

import pytest

from kicad_scene_reference.viewer import build_viewer, render_png
from tests.test_extract import _artifacts


def test_viewer_contains_board_layers_and_patterns(tmp_path):
    artifacts = _artifacts(tmp_path)
    output = tmp_path / "review.html"
    result = build_viewer(artifacts, output)
    text = output.read_text(encoding="utf-8")
    assert result["stats"]["components"] == 10
    assert 'id="board"' in text
    assert 'class="layer-toggle"' in text
    assert "series_termination" in text
    assert "<script>" in text


def test_viewer_rasterizes_when_cairo_is_available(tmp_path):
    if importlib.util.find_spec("cairosvg") is None:
        pytest.skip("cairosvg not installed")
    artifacts = _artifacts(tmp_path)
    html = tmp_path / "review.html"
    png = tmp_path / "review.png"
    build_viewer(artifacts, html)
    result = render_png(html, png)
    assert result["status"] == "rendered"
    assert png.stat().st_size > 1000
