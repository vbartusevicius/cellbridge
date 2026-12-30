"""Dyson V6/V7/V8 adapter: pack voltage and an optional probe on the cells of an opened pack.

These packs have no data or thermistor contact (schematics: github.com/tinfever/FW-Dyson-BMS,
github.com/dr-mark-roberts/open-dyson-battery).
"""

from blocks.adapter_core import adapter_core
from parts import cap, polyfuse_50ma, res

CELL_TAPS = range(1, 6)


def _cell_tap(cell: int) -> None:
    """21 V at the top tap becomes 2.5 V at the MCU."""
    res(f"R{cell}", "200k 0.1%", f"DYS_C{cell}", f"DYS_C{cell}_SNS")
    res(f"R{cell + 5}", "27k 0.1%", f"DYS_C{cell}_SNS", "SGND")
    cap(f"C{cell + 3}", "10nF", f"DYS_C{cell}_SNS", "SGND")


def build() -> None:
    adapter_core(
        brand_code=5,
        mcu_nets={
            "9": "DYS_C1_SNS",
            "10": "PA3_PU",
            "11": "DYS_C3_SNS",
            "12": "DYS_C4_SNS",
            "13": "DYS_C5_SNS",
            "14": "DYS_C2_SNS",  # not PA3: a divider without a pack would hold it low
        },
        signals=("DYS_CELL_NEG", *(f"DYS_C{cell}" for cell in CELL_TAPS)),
        terminal="cells of an opened Dyson pack",
    )
    res("R11", "10k", "ADAPT_3V3", "PA3_PU")
    # The pack switches its output in B-. A plain wire from the cells would bypass that switch and its current limit.
    polyfuse_50ma("F1", "DYS_CELL_NEG", "PACK_NEG")
    for cell in CELL_TAPS:
        _cell_tap(cell)


NET_CLASSES = {"PACK": ["PACK_POS", "PACK_NEG"]}
