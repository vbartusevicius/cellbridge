"""Wake supply of the HiKOKI and DeWalt adapters: LM51581 boost from ADAPT_VBUS to HV_WAKE_OUT.

Off by default twice: without BST_EN the input PFET is open and EN/UVLO is held low. A 5 V supply can never start it:
the UVLO divider starts at 9.9 V typical and is off below 9.4 V.
"""

from __future__ import annotations

from dataclasses import dataclass

from parts import cap, connect, diode, diode_1n4148w, fet_2n7002, make_part, pfet_ao4421, res, zener_12v


@dataclass(frozen=True)
class WakeBoostRefs:
    """Reference numbers differ between the two routed boards."""

    input_switch: str
    switch_driver: str
    gate_pullup: str
    gate_clamp: str
    gate_series: str
    gate_slope: str
    fast_stop: str
    enable_pulldown: str
    uvlo_top: str
    uvlo_bottom: str
    frequency: str
    mode: str
    compensation: str
    feedback_top: str
    feedback_bottom: str
    snubber: str
    output_caps: tuple[str, ...]


INPUT_CAPS = ("C5", "C7", "C8", "C9", "C10", "C11")

# TI SNVSBZ7 Table 7-1
LM51581_PINS = [
    ("1", "PGND"),
    ("2", "VCC"),
    ("3", "BIAS"),
    ("4", "PGOOD"),
    ("5", "RT"),
    ("6", "EN/UVLO/SYNC"),
    ("7", "AGND"),
    ("8", "COMP"),
    ("9", "FB"),
    ("10", "SS"),
    ("11", "MODE"),
    ("12", "NC"),
    ("13", "SW"),
    ("14", "SW"),
    ("15", "NC"),
    ("16", "PGND"),
    ("17", "EP"),
]


def _input_switch(r: WakeBoostRefs) -> None:
    """ADAPT_VBUS -> BST_VIN. The base clamps a hot plug at 42 V, so the switch needs more than 30 V."""
    pfet_ao4421(r.input_switch, gate="BST_PG", source="ADAPT_VBUS", drain="BST_VIN")
    fet_2n7002(r.switch_driver, gate="BST_EN", source="SGND", drain="BST_PGD")
    res(r.gate_pullup, "100k", "ADAPT_VBUS", "BST_PG")
    zener_12v(r.gate_clamp, anode="BST_PG", cathode="ADAPT_VBUS")
    # 100k and 1 uF open the switch over about 10 ms (start-up current below 1.7 A). Without the 100k the zener would
    # sit across the supply.
    res(r.gate_series, "100k", "BST_PG", "BST_PGD")
    cap(r.gate_slope, "1uF", "BST_PG", "ADAPT_VBUS")
    # Stops the converter at once while the gate voltage still decays
    diode_1n4148w(r.fast_stop, anode="BST_ENUV", cathode="BST_EN")
    res(r.enable_pulldown, "10k", "BST_EN", "SGND")
    for ref in INPUT_CAPS:
        cap(ref, "10uF 50V", "SGND", "ADAPT_VBUS", pkg="1206")


def wake_boost(r: WakeBoostRefs, *, volts: int, feedback_bottom: str) -> None:
    _input_switch(r)
    converter = make_part(
        "LM51581RTER",
        "U3",
        f"LM51581_{volts}V",
        "Package_DFN_QFN:WQFN-16-1EP_3x3mm_P0.5mm_EP1.6x1.6mm",
        LM51581_PINS,
        mpn="LM51581RTER",
        lcsc="C5219219",
        mfr="Texas Instruments",
    )
    connect(
        converter,
        {
            **dict.fromkeys(("1", "7", "16", "17"), "SGND"),
            "2": "BST_VCC",
            "3": "BST_VIN",
            "4": "BST_PGOOD",
            "5": "BST_RT",
            "6": "BST_ENUV",
            "8": "BST_COMP",
            "9": "BST_FB",
            "10": "BST_SS",
            "11": "BST_MODE",
            **dict.fromkeys(("13", "14"), "BST_SW"),
        },
    )
    cap("C6", "1uF", "BST_VIN", "SGND")
    res(r.uvlo_top, "56k", "BST_VIN", "BST_ENUV")
    res(r.uvlo_bottom, "10k", "BST_ENUV", "SGND")
    res(r.frequency, "49.9k", "BST_RT", "SGND")  # 435 kHz
    res(r.mode, "62k", "BST_MODE", "SGND")  # hiccup overcurrent protection
    res(r.compensation, "10k", "BST_CC", "BST_COMP")
    cap("C20", "10nF", "SGND", "BST_CC")
    cap("C21", "22nF", "BST_SS", "SGND")
    cap("C22", "1uF", "BST_VCC", "SGND")

    inductor = make_part(
        "INDUCTOR",
        "L1",
        "47uH_3.3A",
        "Inductor_SMD:L_SOREDE_SNR.1050_10x10x5mm",
        [("1", "1"), ("2", "2")],
        mpn="YNR1050-470M",
        lcsc="C5142143",
    )
    connect(inductor, {"1": "BST_VIN", "2": "BST_SW"})
    diode("D2", "SS310", anode="BST_SW", cathode="HV_WAKE_OUT", lcsc="C7420364", mfr="", footprint="Diode_SMD:D_SMA")
    res(r.snubber, "100R", "BST_SW", "BST_SN")
    # D2 is across the snubber: it sees the whole output voltage and the ringing on top
    cap("C19", "1.5nF 100V", "BST_SN", "HV_WAKE_OUT")

    res(r.feedback_top, "49.9k", "HV_WAKE_OUT", "BST_FB")
    res(r.feedback_bottom, feedback_bottom, "BST_FB", "SGND")
    cap("C4", "4.7uF 100V", "HV_WAKE_OUT", "SGND", pkg="1206")
    for ref in r.output_caps:
        cap(ref, "4.7uF 100V", "SGND", "HV_WAKE_OUT", pkg="1206")
