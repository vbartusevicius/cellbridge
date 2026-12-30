"""DeWalt 20 V MAX / FlexVolt adapter: four cell taps with bleed and the thermistor, which hangs on B+.

A FlexVolt pack stays in its 20 V state here: 60 V needs the slider of a 60 V tool and a bridge between C1 and C3 (US
patent 11133772). Never add that bridge: without the slider it shorts cells.
"""

from blocks.adapter_core import adapter_core
from parts import fet_2n7002, res

BLEED = {1: "1k", 2: "2.2k", 3: "2.2k", 4: "4.7k"}  # at most 60 % of the resistor's rating at each tap


def _cell_tap(cell: int, bleed: str) -> None:
    res(f"R{cell}", "200k 0.1%", f"DW_C{cell}", f"ADC_C{cell}")
    res(f"R{cell + 4}", "27k 0.1%", f"ADC_C{cell}", "SGND")
    fet_2n7002(f"Q{cell}", gate=f"BLD_{cell}", source="SGND", drain=f"BLD_D{cell}")
    res(f"R{cell + 8}", bleed, f"DW_C{cell}", f"BLD_D{cell}")
    res(f"R{cell + 17}", "10k", f"BLD_{cell}", "SGND")


def _divider(contact: str, pin: str, top: str, bottom: str) -> None:
    res(top, "27k 0.1%", contact, pin)
    res(bottom, "2.2k 0.1%", pin, "SGND")


def build() -> None:
    adapter_core(
        brand_code=4,
        mcu_nets={
            "7": "ADC_C1",
            "8": "ADC_C2",
            "9": "ADC_C3",
            "10": "PA3_PU",
            "11": "BLD_1",
            "12": "BLD_2",
            "13": "BLD_3",
            "14": "BLD_4",
            "15": "ADC_C4",
            "16": "DW_TH_SNS",
            "17": "DW_BP_SNS",
        },
        signals=("DW_C1", "DW_C2", "DW_C3", "DW_C4", "DW_TH"),
        terminal="DeWalt N438683",
    )
    res("R13", "10k", "ADAPT_3V3", "PA3_PU")
    for cell, bleed in BLEED.items():
        _cell_tap(cell, bleed)
    # Equal dividers: the ratio of the two readings gives the thermistor without the supply's error. With 1 % resistors a
    # pack at 45 C, the limit for charging, could read 35 C
    _divider("DW_TH", "DW_TH_SNS", "R14", "R15")
    _divider("PACK_POS", "DW_BP_SNS", "R16", "R17")


NET_CLASSES = {"PACK": ["PACK_POS", "PACK_NEG"]}
