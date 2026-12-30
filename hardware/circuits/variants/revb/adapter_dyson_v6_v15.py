"""Dyson V7/V8 adapter: single-wire data, thermistor and five cell taps for the optional 6S probe."""

from blocks.adapter_core import adapter_core
from parts import cap, diode, res, wires, zener_4v3

CELL_TAPS = range(1, 6)


def _cell_tap(cell: int) -> None:
    """21 V at the top tap becomes 2.5 V at the MCU."""
    res(f"R{cell + 4}", "200k", f"DYS_C{cell}", f"DYS_C{cell}_SNS")
    res(f"R{cell + 9}", "27k", f"DYS_C{cell}_SNS", "SGND")
    cap(f"C{cell + 4}", "10nF", f"DYS_C{cell}_SNS", "SGND")


def build() -> None:
    adapter_core(
        brand_code=5,
        mcu_nets={
            "7": "DYS_TH",
            "8": "DYS_DATA_MCU",
            "9": "DYS_C1_SNS",
            "10": "PA3_PU",
            "11": "DYS_C3_SNS",
            "12": "DYS_C4_SNS",
            "13": "DYS_C5_SNS",
            "14": "DYS_C2_SNS",  # not PA3: a divider without a pack would hold it low
        },
        signals=("DYS_DATA", "DYS_TH"),
        terminal="Dyson 967834-02",
    )
    res("R16", "10k", "ADAPT_3V3", "PA3_PU")
    res("R1", "4.7k", "ADAPT_3V3", "DYS_DATA")
    res("R2", "10k", "ADAPT_3V3", "DYS_TH")
    diode("D1", "SMF24A", anode="SGND", cathode="DYS_DATA", lcsc="C19077514", mfr="")
    res("R15", "1k", "DYS_DATA", "DYS_DATA_MCU")
    zener_4v3("DZ1", anode="SGND", cathode="DYS_DATA_MCU")
    for cell in CELL_TAPS:
        _cell_tap(cell)
    wires(
        "J3",
        "DYSON_6S_PROBE",
        7,
        ("PACK_NEG", *(f"DYS_C{cell}" for cell in CELL_TAPS), "PACK_POS"),
        mpn="24AWG-SILICONE-x7",
        source="optional cell probe wires, soldered",
    )


NET_CLASSES = {"PACK": ["PACK_POS", "PACK_NEG"]}
