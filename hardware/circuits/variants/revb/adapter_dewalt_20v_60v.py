"""DeWalt 20 V MAX / 60 V FlexVolt adapter: four cell taps with bleed, FlexVolt interlock and 49.9 V wake supply."""

from blocks.adapter_core import adapter_core
from blocks.wake_boost import WakeBoostRefs, wake_boost
from parts import diode_us1m, fet_2n7002, res, wires

REFS = WakeBoostRefs(
    input_switch="Q5",
    switch_driver="Q6",
    gate_pullup="R21",
    gate_clamp="DZ1",
    gate_series="R28",
    gate_slope="C23",
    fast_stop="D4",
    enable_pulldown="R19",
    uvlo_top="R22",
    uvlo_bottom="R23",
    frequency="R24",
    mode="R25",
    compensation="R26",
    feedback_top="R15",
    feedback_bottom="R16",
    snubber="R20",
    output_caps=("C12", "C13", "C14", "C15", "C16", "C17", "C18"),
)
BLEED = {1: "1k", 2: "2.2k", 3: "2.2k", 4: "4.7k"}  # at most 60 % of the resistor's rating at each tap


def _cell_tap(cell: int, bleed: str) -> None:
    res(f"R{cell}", "200k", f"DW_C{cell}", f"ADC_C{cell}")
    res(f"R{cell + 4}", "10k", f"ADC_C{cell}", "SGND")
    fet_2n7002(f"Q{cell}", gate=f"BLD_{cell}", source="SGND", drain=f"BLD_D{cell}")
    res(f"R{cell + 8}", bleed, f"DW_C{cell}", f"BLD_D{cell}")


def build() -> None:
    adapter_core(
        brand_code=4,
        mcu_nets={
            "2": "BST_EN",
            "7": "ADC_C1",
            "8": "ADC_C2",
            "9": "ADC_C3",
            "10": "PA3_PU",
            "11": "BLD_1",
            "12": "BLD_2",
            "13": "BLD_3",
            "14": "BLD_4",
            "15": "DW_FV_SW",
            "16": "DW_TH",
            "17": "DW_ID",
            "18": "ADC_C4",  # uses SWDIO, so this board can only be flashed over I2C
        },
        signals=("DW_C1", "DW_C2", "DW_C3", "DW_C4", "DW_ID", "DW_TH"),
        terminal="DeWalt N438683",
    )
    res("R27", "10k", "ADAPT_3V3", "PA3_PU")
    for cell, bleed in BLEED.items():
        _cell_tap(cell, bleed)
    res("R13", "10k", "ADAPT_3V3", "DW_TH")
    res("R14", "10k", "ADAPT_3V3", "DW_ID")
    wires(
        "J3",
        "FLEXVOLT_SW",
        2,
        ("DW_FV_SW", "SGND"),
        mpn="24AWG-WIRE-PAIR",
        source="24 AWG wires to the Omron D2F-01F interlock switch, soldered",
    )

    wake_boost(REFS, volts=50, feedback_bottom="1.02k")
    # Limits the wake current; the diode keeps the pack from feeding back into the boost output
    res("R17", "1.5k 2W", "HV_WAKE_OUT", "DW_WAKE_R", pkg="2512")
    diode_us1m("D3", anode="DW_WAKE_R", cathode="PACK_POS")


NET_CLASSES = {
    "PACK": ["PACK_POS", "PACK_NEG"],
    "HV": ["HV_WAKE_OUT", "DW_WAKE_R", "BST_SW"],
}
