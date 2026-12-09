"""Constructed fixtures with known geometry for importer and pattern tests."""

from __future__ import annotations

import zipfile
from pathlib import Path


def _pads(prefix: str, at, net_names: list[str], side: str = "F") -> str:
    rows = []
    pads = 8
    start_x = at[0] - 3.0
    for index in range(pads):
        net = net_names[index % len(net_names)]
        x = start_x + index * 0.8
        layer = "F.Cu" if side == "F" else "B.Cu"
        paste = "F.Paste" if side == "F" else "B.Paste"
        mask = "F.Mask" if side == "F" else "B.Mask"
        rows.append(
            f'    (pad "{index + 1}" smd rect (at {x:.3f} {-2.5 if index < 4 else 2.5:.3f}) '
            f'(size 0.5 0.5) (layers "{layer}" "{paste}" "{mask}") (net {net_codes[net]} "{net}"))'
        )
    return "\n".join(rows)


net_codes = {
    "GND": 1,
    "+3V3": 2,
    "SDRAM_A0_MCU": 3,
    "SDRAM_A0": 4,
    "XTAL1": 5,
    "XTAL2": 6,
    "USB_DP": 7,
    "USB_DM": 8,
    "VIN": 9,
    "SW": 10,
    "VOUT": 11,
    "FB": 12,
}


def kicad_board_text(*, legacy: bool = False) -> str:
    tag = "module" if legacy else "footprint"
    ref_tag = (
        '    (fp_text reference "{}" (at 0 -4) (layer "F.SilkS") (effects (font (size 1 1))))'
        if legacy else
        '    (property "Reference" "{}" (at 0 -4 0) (layer "F.SilkS"))'
    )
    value_tag = (
        '    (fp_text value "{}" (at 0 4) (layer "F.Fab") (effects (font (size 1 1))))'
        if legacy else
        '    (property "Value" "{}" (at 0 4 0) (layer "F.Fab"))'
    )
    uuid_tag = "tstamp" if legacy else "uuid"

    def footprint(reference, value, x, y, angle, side, at_pads, nets, body=True):
        layer = "F.Cu" if side == "F" else "B.Cu"
        fab = "F.Fab" if side == "F" else "B.Fab"
        crt = "F.CrtYd" if side == "F" else "B.CrtYd"
        rows = [
            f'  ({tag} "Test:{reference}" (layer "{layer}") (at {x} {y} {angle}) ({uuid_tag} "{reference}-uuid")',
            ref_tag.format(reference),
            value_tag.format(value),
            '    (attr smd)',
        ]
        if body:
            rows.append(f'    (fp_rect (start -4 -3) (end 4 3) (stroke (width 0.1) (type solid)) (fill none) (layer "{fab}") ({uuid_tag} "{reference}-fab"))')
            rows.append(f'    (fp_rect (start -4.5 -3.5) (end 4.5 3.5) (stroke (width 0.1) (type solid)) (fill none) (layer "{crt}") ({uuid_tag} "{reference}-crt"))')
        rows.append(_pads(reference, (0.0, 0.0), nets, side))
        rows.append("  )")
        return "\n".join(rows)

    def resistor(reference, x, y, angle, net_a, net_b):
        return "\n".join([
            f'  ({tag} "Test:R_0603" (layer "F.Cu") (at {x} {y} {angle}) ({uuid_tag} "{reference}-uuid")',
            ref_tag.format(reference),
            value_tag.format("33R"),
            '    (attr smd)',
            f'    (pad "1" smd roundrect (at -1.2 0 {angle}) (size 1.2 0.7) (layers "F.Cu" "F.Paste" "F.Mask") (roundrect_rratio 0.25) (net {net_codes[net_a]} "{net_a}"))',
            f'    (pad "2" smd roundrect (at 1.2 0 {angle}) (size 1.2 0.7) (layers "F.Cu" "F.Paste" "F.Mask") (roundrect_rratio 0.25) (net {net_codes[net_b]} "{net_b}"))',
            "  )",
        ])

    def capacitor(reference, x, y, net_a, net_b):
        return "\n".join([
            f'  ({tag} "Test:C_0603" (layer "F.Cu") (at {x} {y} 0) ({uuid_tag} "{reference}-uuid")',
            ref_tag.format(reference),
            value_tag.format("100n"),
            '    (attr smd)',
            f'    (pad "1" smd roundrect (at -1.2 0) (size 1.2 0.7) (layers "F.Cu" "F.Paste" "F.Mask") (roundrect_rratio 0.25) (net {net_codes[net_a]} "{net_a}"))',
            f'    (pad "2" smd roundrect (at 1.2 0) (size 1.2 0.7) (layers "F.Cu" "F.Paste" "F.Mask") (roundrect_rratio 0.25) (net {net_codes[net_b]} "{net_b}"))',
            "  )",
        ])

    layer_table = (
        '(layers (0 "Top" signal) (1 "In1(GND).Cu" signal) (31 "Bottom" signal) '
        '(32 "B.SilkS" user) (37 "F.SilkS" user) (44 "Edge.Cuts" user))'
        if legacy else
        '(layers (0 "F.Cu" signal) (1 "In1(GND).Cu" signal) (2 "B.Cu" signal) '
        '(31 "B.SilkS" user) (37 "F.SilkS" user) (44 "Edge.Cuts" user))'
    )
    nets = "\n".join(f'  (net {code} "{name}")' for name, code in net_codes.items())
    return "\n".join([
        '(kicad_pcb (version 20240108) (generator "reference-fixture")',
        '  (general (thickness 1.6))',
        '  (paper "A4")',
        f'  {layer_table}',
        '  (net 0 "")',
        nets,
        footprint("U1", "MCU", 20, 20, 0, "F", (20, 20), ["SDRAM_A0_MCU", "+3V3", "GND", "XTAL1", "XTAL2", "USB_DP", "USB_DM", "SDRAM_A0_MCU"]),
        footprint("U2", "SDRAM", 45, 20, 0, "F", (45, 20), ["SDRAM_A0", "+3V3", "GND", "SDRAM_A0", "SDRAM_A0", "SDRAM_A0", "SDRAM_A0", "SDRAM_A0"]),
        footprint("U3", "USB PHY", 30, 32, 180, "B", (30, 32), ["USB_DP", "USB_DM", "GND", "+3V3", "USB_DP", "USB_DM", "GND", "+3V3"]),
        resistor("R1", 32.5, 14, 0, "SDRAM_A0_MCU", "SDRAM_A0"),
        resistor("R2", 32.5, 16, 0, "SDRAM_A0_MCU", "SDRAM_A0"),
        resistor("R3", 32.5, 18, 0, "SDRAM_A0_MCU", "SDRAM_A0"),
        capacitor("C1", 20, 25, "+3V3", "GND"),
        capacitor("C2", 23, 25, "+3V3", "GND"),
        capacitor("C3", 26, 25, "XTAL1", "GND"),
        capacitor("C4", 29, 25, "XTAL2", "GND"),
        '  (gr_rect (start 0 0) (end 60 40) (stroke (width 0.1) (type solid)) (fill none) (layer "Edge.Cuts") (uuid "edge"))',
        '  (segment (start 19.0 17.5) (end 22.0 17.5) (width 0.25) (layer "F.Cu") (net 3) (uuid "t1"))',
        '  (segment (start 22.0 17.5) (end 22.0 14.0) (width 0.25) (layer "F.Cu") (net 3) (uuid "t2"))',
        '  (segment (start 22.0 14.0) (end 31.3 14.0) (width 0.25) (layer "F.Cu") (net 3) (uuid "t3"))',
        '  (segment (start 33.7 14.0) (end 40.0 14.0) (width 0.25) (layer "F.Cu") (net 4) (uuid "t4"))',
        '  (segment (start 40.0 14.0) (end 40.0 17.5) (width 0.25) (layer "F.Cu") (net 4) (uuid "t5"))',
        '  (via (at 22.0 17.5) (size 0.6) (drill 0.3) (layers "F.Cu" "B.Cu") (net 1) (uuid "v1"))',
        "  )",
    ]) + "\n"


def write_kicad_fixture(path: str | Path, *, legacy: bool = False) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(kicad_board_text(legacy=legacy), encoding="utf-8", newline="\n")
    return target


def series_bank_board_text(count: int = 38) -> str:
    """Construct the MB1381-like MCU -> series resistors -> memory topology."""
    nets = ['  (net 0 "")', '  (net 1 "GND")']
    for index in range(count):
        nets.append(f'  (net {index * 2 + 2} "SDRAM_D{index}_MCU")')
        nets.append(f'  (net {index * 2 + 3} "SDRAM_D{index}")')
    footprints = []
    for reference, x, net_suffix in (("U6", 15.0, "MCU"), ("U7", 55.0, "MEM")):
        pads = []
        for index in range(count):
            code = index * 2 + (2 if net_suffix == "MCU" else 3)
            net = f"SDRAM_D{index}_{net_suffix}" if net_suffix == "MCU" else f"SDRAM_D{index}"
            pads.append(
                f'    (pad "{index + 1}" smd rect (at {-3.0 + (index % 10) * 0.7:.3f} '
                f'{-3.0 + (index // 10) * 0.7:.3f}) (size 0.35 0.35) '
                f'(layers "F.Cu" "F.Paste" "F.Mask") (net {code} "{net}"))'
            )
        footprints.append("\n".join([
            f'  (footprint "Test:{reference}" (layer "F.Cu") (at {x} 25 0) (uuid "{reference}-uuid")',
            f'    (property "Reference" "{reference}" (at 0 -5 0) (layer "F.SilkS"))',
            f'    (property "Value" "{"MCU" if reference == "U6" else "SDRAM"}" (at 0 5 0) (layer "F.Fab"))',
            '    (attr smd)',
            '    (fp_rect (start -4 -4) (end 4 4) (stroke (width 0.1) (type solid)) (fill none) (layer "F.Fab") (uuid "fab"))',
            *pads,
            "  )",
        ]))
    resistors = []
    for index in range(count):
        resistors.append("\n".join([
            f'  (footprint "Test:R_0402" (layer "F.Cu") (at 35 {5 + index * 0.8:.3f} 0) (uuid "R{index + 1}-uuid")',
            f'    (property "Reference" "R{index + 1}" (at 0 -1.5 0) (layer "F.SilkS"))',
            '    (property "Value" "33R" (at 0 1.5 0) (layer "F.Fab"))',
            '    (attr smd)',
            f'    (pad "1" smd roundrect (at -0.5 0) (size 0.5 0.5) (layers "F.Cu" "F.Paste" "F.Mask") (roundrect_rratio 0.25) (net {index * 2 + 2} "SDRAM_D{index}_MCU"))',
            f'    (pad "2" smd roundrect (at 0.5 0) (size 0.5 0.5) (layers "F.Cu" "F.Paste" "F.Mask") (roundrect_rratio 0.25) (net {index * 2 + 3} "SDRAM_D{index}"))',
            "  )",
        ]))
    return "\n".join([
        '(kicad_pcb (version 20240108) (generator "reference-fixture")',
        '  (general (thickness 1.6))',
        '  (paper "A4")',
        '  (layers (0 "F.Cu" signal) (31 "B.Cu" signal) (37 "F.SilkS" user) (44 "Edge.Cuts" user))',
        *nets,
        *footprints,
        *resistors,
        '  (gr_rect (start 0 0) (end 70 50) (stroke (width 0.1) (type solid)) (fill none) (layer "Edge.Cuts") (uuid "edge"))',
        "  )",
    ]) + "\n"


def write_series_bank_fixture(path: str | Path, count: int = 38) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(series_bank_board_text(count), encoding="utf-8", newline="\n")
    return target


def write_odb_fixture(path: str | Path, *, prefix: str = "") -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    matrix = """STEP {
 COL=1
 NAME=PCB
}
LAYER {
 ROW=1
 CONTEXT=BOARD
 TYPE=SIGNAL
 NAME=F.CU
 POLARITY=POSITIVE
}
LAYER {
 ROW=2
 CONTEXT=BOARD
 TYPE=SIGNAL
 NAME=B.CU
 POLARITY=POSITIVE
}
LAYER {
 ROW=3
 CONTEXT=BOARD
 TYPE=COMPONENT
 NAME=COMP_+_TOP
 POLARITY=POSITIVE
}
"""
    eda = """HDR fixture
UNITS=MM
LYR f.cu b.cu drill_plated_f.cu-b.cu
#NET 0
NET $NONE$
#NET 1
NET GND
SNT TOP T 0 0
FID C 0 0
#NET 2
NET SIG
SNT TOP T 0 1
FID C 0 1
SNT TRC
FID C 0 2
SNT VIA
FID H 2 0
"""
    components = """UNITS=MM
# CMP 0
CMP 0 10.0 -10.0 0.0 N U1 TEST_PKG ;0=0
PRP Value 'MCU'
TOP 0 9.0 -10.0 0.0 N 1 0 1
TOP 1 11.0 -10.0 0.0 N 2 1 2
"""
    features = """UNITS=MM
F 3
#Feature symbol names
$0 r600.0
$1 rect500.0x500.0xr50.0
#Feature attribute names
@0 .pad_usage
#Feature attribute text strings
&0 VIA
#Layer features
P 9.0 -10.0 1 P 0 8 0.0 ;1=1
P 11.0 -10.0 1 P 0 8 0.0 ;1=2
L 9.0 -10.0 11.0 -10.0 0 P 0
"""
    b_features = "UNITS=MM\nF 0\n"
    drill = """UNITS=MM
F 1
#Feature symbol names
$0 r300.0
#Layer features
P 10.0 -10.0 0 P 0 8 0.0 ;1=1
"""
    profile = """UNITS=MM
F 1
S P 0
OB 0 0 I
OS 60 0
OS 60 -40
OS 0 -40
OE
"""
    files = {
        "misc/info": "UNITS=MM\nODB_SOURCE=fixture\n",
        "matrix/matrix": matrix,
        "steps/pcb/stephdr": "UNITS=MM\n",
        "steps/pcb/profile": profile,
        "steps/pcb/eda/data": eda,
        "steps/pcb/layers/comp_+_top/components": components,
        "steps/pcb/layers/comp_+_top/features": "UNITS=MM\nF 0\n",
        "steps/pcb/layers/comp_+_bot/components": "UNITS=MM\n",
        "steps/pcb/layers/comp_+_bot/features": "UNITS=MM\nF 0\n",
        "steps/pcb/layers/f.cu/features": features,
        "steps/pcb/layers/b.cu/features": b_features,
        "steps/pcb/layers/drill_plated_f.cu-b.cu/features": drill,
    }
    with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, text in files.items():
            archive.writestr(prefix + name, text)
    return target
