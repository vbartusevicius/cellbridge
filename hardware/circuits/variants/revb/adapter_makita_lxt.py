"""Makita LXT 18 V adapter: one-wire bus with a switched strong pull-up, thermistor, star and charge-enable contacts."""

from blocks.adapter_core import adapter_core
from parts import clamp_bat54s, diode, fet_2n7002, pfet_ao3401a, res, zener_4v3


def build() -> None:
    adapter_core(
        brand_code=1,
        mcu_nets={
            "7": "MAK_TH_MCU",
            "8": "MAK_1W_RX",
            "9": "MAK_1W_TX",
            "10": "MAK_SPU_EN",
            "11": "MAK_STAR_MCU",
            "12": "MAK_CHG_EN_MCU",
        },
        signals=("MAK_1W", "MAK_STAR", "MAK_CHG_EN", "MAK_TH"),
        terminal="Makita 643832-8",
    )
    fet_2n7002("Q1", gate="MAK_1W_TX", source="SGND", drain="MAK_1W")
    res("R1", "4.7k", "ADAPT_3V3", "MAK_1W")
    # A blank MCU leaves PA2 open; the ROM bootloader has it as USART2_TX with a pull-up (AN2606), 25 kOhm or more
    res("R9", "10k", "MAK_1W_TX", "SGND")
    # A slipped wire puts 21 V on a contact: 4.7k then takes 60 mW and lets 3.6 mA into the clamp
    for series, clamp, contact in (("R4", "DZ1", "MAK_1W"), ("R6", "DZ2", "MAK_STAR"), ("R7", "DZ3", "MAK_CHG_EN")):
        pin = f"{contact}_RX" if contact == "MAK_1W" else f"{contact}_MCU"
        res(series, "4.7k", contact, pin)
        zener_4v3(clamp, anode="SGND", cathode=pin)
    res("R8", "4.7k", "MAK_TH", "MAK_TH_MCU")
    clamp_bat54s("D3", "SGND", "ADAPT_3V3", "MAK_TH_MCU")  # a Zener's leakage would falsify the temperature
    diode("D1", "SMF24A", anode="SGND", cathode="MAK_1W", lcsc="C19077514", mfr="")

    pfet_ao3401a("Q2", gate="MAK_SPU_EN", source="ADAPT_3V3", drain="MAK_SPU_SW")
    # Keeps a pack-level voltage on MAK_1W from reaching the 3.3 V rail through Q2's body diode
    diode("D2", "B5819W", anode="MAK_SPU_SW", cathode="MAK_SPU_R", lcsc="C8598", mfr="")
    res("R2", "470R", "MAK_SPU_R", "MAK_1W")
    # Holds Q2 off and PA3 high (ROM bootloader) while the MCU is blank
    res("R5", "10k", "ADAPT_3V3", "MAK_SPU_EN")
    res("R3", "10k", "ADAPT_3V3", "MAK_TH")


NET_CLASSES = {"PACK": ["PACK_POS", "PACK_NEG"]}
