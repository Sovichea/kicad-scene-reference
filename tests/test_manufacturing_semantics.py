"""Regression cases from manufacturing import and series endpoint review."""
from pathlib import Path

from kicad_scene_reference.importers.odbpp import _eda_mapping, _parse_features, _units
from kicad_scene_reference.model import BoardData, PadData, PartData
from kicad_scene_reference.nets import net_graph
from kicad_scene_reference.pattern_validation import validate_series_endpoints
from kicad_scene_reference.patterns import _series_termination
from kicad_scene_reference.placement import placement_document


def test_implicit_imperial_and_explicit_metric():
    assert _units('') == 'INCH'
    assert _units('UNITS=MM\n') == 'MM'
    assert _units('', 'MM') == 'MM'


def test_surface_end_is_not_a_feature():
    text = '$0 r600\nS P 0\nOB 0 0 I\nOS 1 0\nOS 1 1\nOS 0 1\nOE\nSE\nL 0 0 1 1 0 P 0\n'
    _, features, unsupported = _parse_features(text, 'MM')
    assert [(f.index, f.kind) for f in features] == [(0, 'S'), (1, 'L')]
    assert not unsupported


def test_eda_tracks_and_via_auxiliary_roles():
    roles = {}
    _, nets, toeprints, _ = _eda_mapping('LYR top drill\nNET SIG\nSNT TOP T 0 1\nSNT TRC\nFID C 0 2\nSNT VIA\nFID C 0 3\nFID H 1 4\n', feature_roles=roles)
    assert toeprints[('T', 0, 1)] == {'SIG'}
    assert nets[('top', 2)] == {'SIG'}
    assert roles[('top', 2)] == {'TRC'}
    assert roles[('top', 3)] == {'VIA'}
    assert roles[('drill', 4)] == {'VIA'}


def test_series_pin_identity_is_component_scoped():
    a = PartData('U1', (0, 0), pads=[PadData('A1', (0, 0), 'DATA_A')] + [PadData(str(i), (0, i)) for i in range(2, 10)])
    b = PartData('U2', (10, 0), pads=[PadData('B1', (10, 0), 'DATA_B')] + [PadData(str(i), (10, i)) for i in range(2, 9)])
    r = PartData('R1', (5, 0), value='33R', pads=[PadData('1', (4.9, 0), 'DATA_A'), PadData('2', (5.1, 0), 'DATA_B')])
    # Unrelated pads are closer to the resistor than the stated endpoints.
    other = PartData('J1', (5, 1), pads=[PadData('99', (5, 1), 'DATA_A'), PadData('98', (5, 1), 'DATA_B')])
    board = BoardData(Path('fixture'), 'fixture', parts=[a, b, r, other])
    patterns = _series_termination(board, net_graph(board), 'fixture', [0, 0])
    assert len(patterns) == 1
    p = patterns[0]
    assert p['nets'][0]['anchor_pad'] == 'A1'
    assert p['nets'][0]['target_pad'] == 'B1'
    components = placement_document(board, 'fixture', {})['components']
    assert validate_series_endpoints(p, components) == []
    p['nets'][0]['anchor_pad'] = '99'
    assert validate_series_endpoints(p, components)
