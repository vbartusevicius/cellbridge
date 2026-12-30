"""HiKOKI MultiVolt 18/36 V adapter: 42.6 V wake supply on C+, LD data line and thermistor."""

from blocks.adapter_core import adapter_core
from blocks.wake_boost import WakeBoostRefs, wake_boost
from parts import diode_us1m, res, zener_4v3

REFS = WakeBoostRefs(
    input_switch="Q4",
    switch_driver="Q5",
    gate_pullup="R8",
    gate_clamp="DZ2",
    gate_series="R19",
    gate_slope="C24",
    fast_stop="D5",
    enable_pulldown="R4",
    uvlo_top="R9",
    uvlo_bottom="R10",
    frequency="R11",
    mode="R12",
    compensation="R13",
    feedback_top="R1",
    feedback_bottom="R2",
    snubber="R7",
    output_caps=("C12", "C13", "C14", "C15", "C16", "C17", "C18", "C23"),
)


def build() -> None:
    adapter_core(
        brand_code=3,
        mcu_nets={"7": "HIK_T_NTC", "9": "HIK_LD_DATA_MCU", "10": "PA3_PU", "11": "BST_EN"},
        signals=("HIK_C_PLUS", "HIK_T_NTC", "HIK_LD_DATA"),
        terminal="HiKOKI 339383",
    )
    res("R14", "10k", "ADAPT_3V3", "PA3_PU")
    res("R5", "1k", "HIK_LD_DATA", "HIK_LD_DATA_MCU")
    zener_4v3("DZ1", anode="SGND", cathode="HIK_LD_DATA_MCU")
    res("R6", "10k", "HIK_LD_DATA", "ADAPT_3V3")
    res("R3", "10k", "ADAPT_3V3", "HIK_T_NTC")

    wake_boost(REFS, volts=42, feedback_bottom="1.2k")
    # Limits the wake current; the diode keeps the pack from feeding back into the boost output
    res("R18", "1.5k 2W", "HV_WAKE_OUT", "HIK_WAKE_R", pkg="2512")
    diode_us1m("D4", anode="HIK_WAKE_R", cathode="HIK_C_PLUS")


NET_CLASSES = {
    "PACK": ["PACK_POS", "PACK_NEG"],
    "HV": ["HV_WAKE_OUT", "HIK_WAKE_R", "HIK_C_PLUS", "BST_SW"],
}
