"""Versioned contracts for reference corpus artifacts."""

BOARD_SCHEMA = "kicad-scene-reference-board/1"
PATTERN_SCHEMA = "kicad-scene-reference-pattern/1"
CATALOG_SCHEMA = "kicad-scene-reference-catalog/1"
PACKAGE_SCHEMA = "kicad-scene-reference-package/1"
SEARCH_SCHEMA = "kicad-scene-reference-search/1"
SOURCE_SCHEMA = "kicad-scene-reference-sources/1"
EXTRACTION_SCHEMA = "kicad-scene-reference-extraction/1"

COORDINATE_SYSTEM = {
    "units": "mm",
    "space": "KiCad PCB screen space: x right, y down, top view",
    "rotation": "degrees counter-clockwise in the top view; normalized to [0, 360)",
    "side": "F = front, B = back; B components are mirrored across the board plane",
    "canonical_local": (
        "footprint-local coordinates as seen from the top side before placement: "
        "x right, y down; for B components the stored ODB/KiCad local Y is mirrored "
        "to recover this frame"
    ),
}

GROUND_NET_NAMES = {
    "GND", "GNDA", "GNDD", "GNDPWR", "AGND", "DGND", "PGND", "SGND", "EARTH",
    "VSS", "VSSA", "0V",
}
POWER_NET_HINTS = (
    "+", "VCC", "VDD", "VBUS", "VBAT", "VIN", "VOUT", "3V3", "5V", "1V8",
    "2V5", "1V2", "1V0", "0V9", "PWR", "POWER", "VREF", "AVDD", "DVDD",
)
CLOCK_NET_HINTS = ("CLK", "XTAL", "OSC", "MCLK", "SCLK", "SCK", "REFCLK")
DIFF_PAIR_HINTS = (
    ("D+", "D-"), ("DP", "DM"), ("USB_DP", "USB_DM"), ("TX+", "TX-"),
    ("RX+", "RX-"), ("MDI+", "MDI-"), ("P", "N"),
)
