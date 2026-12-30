"""Milwaukee M18 adapter: LIN-style single-wire UART (TJA1021), wake contact and thermistor / ID."""

from blocks.adapter_core import adapter_core
from parts import cap, connect, diode, make_part, res


def build() -> None:
    adapter_core(
        brand_code=2,
        mcu_nets={
            "7": "MIL_TH_ID",
            "8": "MIL_RXD",  # not PA3: RXD latches low after a LIN wake and would block the ROM bootloader
            "9": "MIL_TXD",
            "10": "PA3_PU",
            "11": "MIL_SLP_N",
            "12": "MIL_J1_WAKE",
        },
        signals=("MIL_J1_WAKE", "MIL_J2_HVUART", "MIL_TH_ID"),
        terminal="Milwaukee 4931465347",
    )
    res("R4", "10k", "ADAPT_3V3", "PA3_PU")
    transceiver = make_part(
        "TJA1021",
        "U3",
        "TJA1021",
        "Package_SO:SOIC-8_3.9x4.9mm_P1.27mm",
        [
            ("1", "RXD"),
            ("2", "SLP_N"),
            ("3", "WAKE_N"),
            ("4", "TXD"),
            ("5", "GND"),
            ("6", "LIN"),
            ("7", "VBAT"),
            ("8", "INH"),
        ],
        mpn="TJA1021T/20/CM,118",
        lcsc="C128810",
        mfr="NXP",
    )
    connect(
        transceiver,
        {
            "1": "MIL_RXD",
            "2": "MIL_SLP_N",
            "3": "MIL_TJ_VBAT",
            "4": "MIL_TXD",
            "5": "SGND",
            "6": "MIL_J2_HVUART",
            "7": "MIL_TJ_VBAT",
        },
    )
    # Hot plugging the 24 V supply reaches about 42 V at ADAPT_VBUS; the transceiver takes 40 V at most
    res("R3", "22R", "ADAPT_VBUS", "MIL_TJ_VBAT")
    diode("D2", "SMBJ30A", anode="SGND", cathode="MIL_TJ_VBAT", lcsc="C113998", mfr="", footprint="Diode_SMD:D_SMB")
    cap("C4", "100nF", "MIL_TJ_VBAT", "SGND")
    res("R1", "4.7k", "ADAPT_3V3", "MIL_RXD")
    res("R2", "10k", "ADAPT_3V3", "MIL_TH_ID")
    diode("D1", "SMF24A", anode="SGND", cathode="MIL_J2_HVUART", lcsc="C19077514", mfr="")


NET_CLASSES = {"PACK": ["PACK_POS", "PACK_NEG"]}
