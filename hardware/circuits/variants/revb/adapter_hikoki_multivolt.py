"""HiKOKI 18 V / MultiVolt adapter: serial data on T (from the pack), V and LS (to the pack), and the LD contact.

C+ stays unwired: it feeds the cells directly, and nothing supports waking a pack through it. Contact roles: Koki patents
US20190259985 and US20200127339, reader github.com/TheRepairforge/PocketOBI-BSL.
"""

from blocks.adapter_core import adapter_core
from blocks.pack_contact import sense_contact
from parts import diode_bat46w, fet_2n7002, res


def _pull_up(contact: str, value: str, resistor: str, diode: str) -> None:
    """The diode keeps a pack voltage on the contact away from the 3.3 V supply. Its low drop keeps the high level
    near that of PocketOBI-BSL, which reads real packs with the same pull-up on T."""
    diode_bat46w(diode, anode="ADAPT_3V3", cathode=f"{contact}_PU")
    res(resistor, value, f"{contact}_PU", contact)


def _driven_contact(name: str, fet: str, gate_resistor: str, pull_up: str, diode: str, series: str) -> None:
    """Open-drain output. 42 V on the contact puts 1.2 W into the 2 W series resistor while the
    transistor is on: firmware that uses it must end every pulse by itself."""
    fet_2n7002(fet, gate=f"{name}_TX", source="SGND", drain=f"{name}_DRV")
    # Keeps the transistor off while the MCU's pin is open
    res(gate_resistor, "10k", f"{name}_TX", "SGND")
    _pull_up(f"{name}_DRV", "470R", pull_up, diode)
    res(series, "1.5k 2W", f"{name}_DRV", name, pkg="2512")


def build() -> None:
    adapter_core(
        brand_code=3,
        mcu_nets={
            "7": "HIK_LD_RX",
            "8": "HIK_T_RX",
            "9": "HIK_V_TX",
            "10": "PA3_PU",
            "11": "HIK_LS_TX",
            "12": "HIK_V_RX",
            "13": "HIK_LS_RX",
        },
        signals=("HIK_T", "HIK_V", "HIK_LS", "HIK_LD"),
        terminal="HiKOKI 339383",
    )
    res("R1", "10k", "ADAPT_3V3", "PA3_PU")
    _pull_up("HIK_T", "4.7k", "R2", "D1")
    _pull_up("HIK_LD", "10k", "R3", "D2")
    _driven_contact("HIK_V", "Q1", "R4", "R5", "D3", "R6")
    _driven_contact("HIK_LS", "Q2", "R7", "R8", "D4", "R9")
    sense_contact("HIK_T", "HIK_T_RX", series="R10", clamp="D5")
    sense_contact("HIK_V", "HIK_V_RX", series="R11", clamp="D6")
    sense_contact("HIK_LS", "HIK_LS_RX", series="R12", clamp="D7")
    sense_contact("HIK_LD", "HIK_LD_RX", series="R13", clamp="D8")
    # Takes the current of four clamps at 42 V while the MCU is off
    res("R14", "1k", "ADAPT_3V3", "SGND")


NET_CLASSES = {"PACK": ["PACK_POS", "PACK_NEG"]}
