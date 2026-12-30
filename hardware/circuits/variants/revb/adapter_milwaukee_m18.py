"""Milwaukee M18 adapter: serial data at pack voltage. J2 carries data into the pack, J1 out of it.

Sources: github.com/mnh-jansson/m18-protocol, github.com/fred314159265/m18-usb-interface.
"""

from blocks.adapter_core import adapter_core
from blocks.pack_contact import sense_contact
from parts import diode, fet_2n7002, pnp_mmbt5401, res


def _j2_driver() -> None:
    """Off is low: a pack counts J2 held high as a charge by a charger without data."""
    fet_2n7002("Q1", gate="MIL_TXD", source="SGND", drain="MIL_DRV")
    # Holds J2 low while PA2 is open. In the ROM bootloader PA2 is an output (USART2_TX, AN2606) and can put J2 high:
    # docs/assembly.md has the adapter loaded without a pack
    res("R3", "10k", "MIL_TXD", "SGND")
    res("R4", "10k", "PACK_POS", "MIL_DRV_B")
    res("R5", "22k", "MIL_DRV_B", "MIL_DRV")
    pnp_mmbt5401("Q2", base="MIL_DRV_B", emitter="PACK_POS", collector="MIL_J2_HIGH")
    # J2 stays near the 9 to 12 V of published adapters. Two resistors share the heat of a J2 shorted to B-
    res("R6", "10k", "MIL_J2_HIGH", "MIL_J2")
    res("R7", "10k", "MIL_J2_HIGH", "MIL_J2")
    res("R8", "10k", "MIL_J2", "SGND")
    diode("D1", "SMF24A", anode="SGND", cathode="MIL_J2", lcsc="C19077514", mfr="")


def build() -> None:
    adapter_core(
        brand_code=2,
        mcu_nets={"8": "MIL_RXD", "9": "MIL_TXD", "10": "PA3_PU"},
        # The fifth contact of the pack is for charging and can carry its voltage: it stays unwired
        signals=("MIL_J1", "MIL_J2"),
        terminal="Milwaukee 4931465347",
    )
    res("R1", "10k", "ADAPT_3V3", "PA3_PU")
    sense_contact("MIL_J1", "MIL_RXD", series="R2", clamp="D2")
    # Takes the current that an idle J1 at pack voltage puts through the clamp while the MCU is off
    res("R9", "4.7k", "ADAPT_3V3", "SGND")
    _j2_driver()


NET_CLASSES = {"PACK": ["PACK_POS", "PACK_NEG"]}
