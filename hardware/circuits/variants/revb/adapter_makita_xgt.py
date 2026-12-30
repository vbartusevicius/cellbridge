"""Makita XGT 40 V max adapter: half-duplex serial data on TR, 9600 baud with even parity, idle low, 5 V pulses.

Sources: github.com/Malvineous/makita-xgt-serial, github.com/twaymouth/XGT-Tester, patent US20210075243.
"""

from blocks.adapter_core import adapter_core
from blocks.pack_contact import sense_contact
from parts import cap, diode_1n4148w, fet_2n7002, ldo_rs3007_5v, pfet_si2309, res


def _supply_5v() -> None:
    """ADAPT_VBUS is anything from USB's 5 V to 24 V, with peaks of 43 V; the pack's data line is a 5 V line."""
    ldo_rs3007_5v("U3", vin="ADAPT_VBUS", vout="XGT_5V", gnd="SGND")
    cap("C4", "1uF", "ADAPT_VBUS", "SGND")
    cap("C5", "10uF", "XGT_5V", "SGND")  # the regulator needs 1 uF after tolerance and bias


def _tr_driver() -> None:
    """High puts 5 V on TR, low releases it: the pack answers on the same line."""
    fet_2n7002("Q1", gate="XGT_TR_TX", source="SGND", drain="XGT_TR_ON_N")
    # Holds TR released while PA2 is open. In the ROM bootloader PA2 is an output (USART2_TX, AN2606): the base takes
    # ADAPT_VBUS away before it starts the bootloader
    res("R2", "10k", "XGT_TR_TX", "SGND")
    # Turns Q2 off within a few us: TR falls slowly, and a bit lasts only 104 us
    res("R3", "2.2k", "XGT_5V", "XGT_TR_ON_N")
    # 60 V: if B- alone opens during a load pulse, TR goes to about -42 V
    pfet_si2309("Q2", gate="XGT_TR_ON_N", source="XGT_5V", drain="XGT_TR_5V")
    # Some copies of the pack put 33 V on TR
    diode_1n4148w("D1", anode="XGT_TR_5V", cathode="XGT_TR_DRV")
    res("R4", "470R", "XGT_TR_DRV", "XGT_TR")
    res("R5", "22k", "XGT_TR", "SGND")


def build() -> None:
    adapter_core(
        brand_code=6,
        mcu_nets={"7": "XGT_DS_RX", "8": "XGT_TR_RX", "9": "XGT_TR_TX", "10": "PA3_PU"},
        # DT and CS are for the charger: both testers that read a pack use TR and B- only
        signals=("XGT_TR", "XGT_DS"),
        terminal="Makita 632P65-6",
    )
    res("R1", "10k", "ADAPT_3V3", "PA3_PU")
    _supply_5v()
    _tr_driver()
    sense_contact("XGT_TR", "XGT_TR_RX", series="R6", clamp="D2")
    sense_contact("XGT_DS", "XGT_DS_RX", series="R7", clamp="D3")
    # Takes the current of both clamps at 42 V while the MCU is off
    res("R8", "1k", "ADAPT_3V3", "SGND")


NET_CLASSES = {"PACK": ["PACK_POS", "PACK_NEG"]}
