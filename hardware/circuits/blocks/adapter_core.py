"""What every brand adapter has: dock socket, pack wires, STM32G031 and the brand ID EEPROM."""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from parts import cap, connect, make_part, wires

EEPROM_ADDRESS_PINS = ("1", "2", "3")  # E0..E2

# DS12992 Table 12, TSSOP-20
STM32G031_PINS = [
    ("1", "PB7/PB8"),
    ("2", "PB9/PC14-OSC32_IN"),
    ("3", "PC15"),
    ("4", "VDD/VDDA"),
    ("5", "VSS/VSSA"),
    ("6", "PF2-NRST"),
    ("7", "PA0"),
    ("8", "PA1"),
    ("9", "PA2"),
    ("10", "PA3"),
    ("11", "PA4"),
    ("12", "PA5"),
    ("13", "PA6"),
    ("14", "PA7"),
    ("15", "PB0/PB1/PB2/PA8"),
    ("16", "PA11[PA9]"),
    ("17", "PA12[PA10]"),
    ("18", "PA13"),
    ("19", "PA15/PA14-BOOT0"),
    ("20", "PB3/PB4/PB5/PB6"),
]

DOCK = {
    **dict.fromkeys("123", "PACK_POS"),
    # 4, 5: open, distance between pack voltage and PACK_NEG
    **dict.fromkeys("678", "PACK_NEG"),
    # 9, 10: open, distance between the pack and the logic side
    "11": "SGND",
    "12": "ADAPT_VBUS",
    "13": "ADAPT_3V3",
    "14": "I2C_DOCK_SDA",
    "15": "I2C_DOCK_SCL",
    "16": "ADAPT_NRST",
    "17": "ADAPT_BOOT0",
    "18": "ADAPT_INT_N",
}


def _pack_wire(ref: str, value: str, net_name: str, mpn: str) -> None:
    part = make_part(
        "PACK_WIRE",
        ref,
        value,
        "Connector_Wire:SolderWire-2.5sqmm_1x01_D2.4mm_OD3.6mm",
        [("1", "WIRE")],
        mpn=mpn,
        assembly="hand",
        source="14 AWG silicone wire, soldered",
    )
    connect(part, {"1": net_name})


def _mounting_holes() -> None:
    for index in range(1, 5):
        make_part("HOLE", f"MH{index}", "M2.5", "MountingHole:MountingHole_2.7mm_M2.5", [], mpn="", assembly="none")


def adapter_core(brand_code: int, mcu_nets: Mapping[str, str], signals: Sequence[str], terminal: str) -> None:
    """`brand_code` sets the EEPROM address 0x50 + brand_code - 1. `mcu_nets`: the brand's own U1 pins.
    `signals`: nets of the wires at J2, pin 1 first. `terminal`: the brand's terminal block the wires go to."""
    _mounting_holes()
    dock = make_part(
        "DOCK_18P_SOCKET",
        "J1",
        "DOCK_18P_SOCKET",
        "Connector_PinSocket_2.54mm:PinSocket_2x09_P2.54mm_Vertical",
        [(str(i), DOCK.get(str(i), f"NC{i}")) for i in range(1, 19)],
        mpn="HC-PM254-8.5H-2x9PZ",
        lcsc="C22373914",
        assembly="hand",
        source="18-pin dock socket, soldered by hand",
    )
    connect(dock, DOCK)
    _pack_wire("P1", "B+_14AWG", "PACK_POS", "14AWG-SILICONE-RED-35MM")
    _pack_wire("P2", "B-_14AWG", "PACK_NEG", "14AWG-SILICONE-BLK-35MM")
    count = len(signals)
    wires(
        "J2",
        f"SIGNAL_WIRES_{count}",
        count,
        signals,
        mpn=f"24AWG-SILICONE-x{count} ({terminal})",
        source="24 AWG silicone wires, soldered: a mated XH plug does not fit the cartridge",
    )

    # The ST ROM bootloader (AN2606) talks I2C1 on PB6/PB7 and waits forever if PA3 is low
    mcu = make_part(
        "STM32G031F8P6",
        "U1",
        "STM32G031F8P6",
        "Package_SO:TSSOP-20_4.4x6.5mm_P0.65mm",
        STM32G031_PINS,
        mpn="STM32G031F8P6",
        lcsc="C529334",
        mfr="STMicroelectronics",
    )
    connect(
        mcu,
        {
            "1": "I2C_DOCK_SDA",
            "3": "ADAPT_INT_N",
            "4": "ADAPT_3V3",
            "5": "SGND",
            "6": "ADAPT_NRST",
            "19": "ADAPT_BOOT0",
            "20": "I2C_DOCK_SCL",
            **mcu_nets,
        },
    )

    eeprom = make_part(
        "M24C02",
        "U2",
        f"M24C02_0x{brand_code:02X}",
        "Package_SO:SOIC-8_3.9x4.9mm_P1.27mm",
        [("1", "E0"), ("2", "E1"), ("3", "E2"), ("4", "VSS"), ("5", "SDA"), ("6", "SCL"), ("7", "WC"), ("8", "VCC")],
        mpn="M24C02-WMN6TP",
        lcsc="C7562",
        mfr="STMicroelectronics",
    )
    straps = {
        pin: "ADAPT_3V3" if (brand_code - 1) >> bit & 1 else "SGND" for bit, pin in enumerate(EEPROM_ADDRESS_PINS)
    }
    connect(eeprom, {**straps, "4": "SGND", "5": "I2C_DOCK_SDA", "6": "I2C_DOCK_SCL", "7": "SGND", "8": "ADAPT_3V3"})
    cap("C1", "100nF", "ADAPT_3V3", "SGND")
    cap("C2", "1uF", "ADAPT_3V3", "SGND")
    cap("C3", "100nF", "ADAPT_NRST", "SGND")
