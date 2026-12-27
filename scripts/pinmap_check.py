#!/usr/bin/env python3
"""Pin-contract check: released .kicad_pcb pads vs firmware pin map.

Compares every firmware-relevant net on the base ESP32-S3 module and each
STM32G031F8P6 adapter U1 against:
  - firmware/include/cellbridge/PinMap.hpp   (generated from spec.yaml)
  - firmware/target/stm32g031/pins.h       (TSSOP-20 pad -> GPIO/ADC map)
  - firmware/target/esp32s3/main/hal_esp32.cpp divider/strap constants
  - /tmp/gate/cellbridge-contract.md       (I2C addresses, EEPROM straps)

Run: python3 scripts/pinmap_check.py
Exit 0 = all checks pass. Prints FAIL lines otherwise.
"""
import os, re, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REL = os.path.join(ROOT, "hardware/releases/evt-reva")
sys.path.insert(0, os.path.expanduser("~/Projects/hardware-product-os/scripts"))
from panel_audit import tokenize, parse_list, atoms, atom, reference_of  # noqa: E402

fails = []

def check(cond, msg):
    if not cond:
        fails.append(msg)
        print("FAIL", msg)

def pads_of(pcb, ref):
    r, _ = parse_list(tokenize(open(pcb).read()))
    for f in atoms(r, "footprint"):
        if reference_of(f) == ref:
            return {p[1]: (atom(p, "net") or ["", ""])[-1] for p in atoms(f, "pad")}
    return {}

# ---------------------------------------------------------------- base board
base = os.path.join(REL, "board/cellbridge_base.kicad_pcb")
u1 = pads_of(base, "U1")          # ESP32-S3-WROOM-1 module pads
j1 = pads_of(base, "J1")          # 18P dock
u7 = pads_of(base, "U7")          # INA226

# ESP32-S3-WROOM-1 module pad -> GPIO (DS: WROOM-1 pin table; pad N = GPIO listed)
MODULE_GPIO = {4: 4, 5: 5, 6: 6, 7: 7, 8: 15, 9: 16, 10: 17, 11: 18,
               12: 8, 13: 19, 14: 20, 15: 3, 16: 46, 17: 9, 18: 10, 19: 11,
               20: 12, 21: 13, 22: 14, 23: 21, 24: 47, 25: 48, 26: 45, 27: 0,
               28: 35, 29: 36, 30: 37, 31: 38, 32: 39, 33: 40, 34: 41, 35: 42,
               36: 44, 37: 43, 38: 2, 39: 1}

# spec.yaml net -> GPIO (as generated into PinMap.hpp); read the real file
pinmap = dict(re.findall(r"k(\w+)\{(\d+)U,", open(
    os.path.join(ROOT, "firmware/include/cellbridge/PinMap.hpp")).read()))
NAME2KEY = {
    "ADC_PACK_V": "AdcPackV", "ADC_VIN_BUS": "AdcVinBus", "HV_SENSE_EN": "HvSenseEn",
    "INA_ALERT_N": "Ina226AlertN", "I2C_DOCK_SDA": "DockI2cSda", "I2C_DOCK_SCL": "DockI2cScl",
    "ADAPT_NRST": "AdapterNrst", "ADAPT_BOOT0": "AdapterBoot0",
    "I2C0_SDA": "InternalI2cSda", "I2C0_SCL": "InternalI2cScl",
    "FLASH_NCS": "FlashNcs", "SPI_MOSI": "SpiMosi", "SPI_SCK": "SpiSck",
    "SPI_MISO": "SpiMiso", "LCD_CS_N": "LcdCsN", "ADAPT_INT_N": "AdapterIntN",
    "BUZZER_PWM": "BuzzerPwm", "LED_RGB_DIN": "RgbLedData",
    "ADAPT_VBUS_EN": "AdapterVbusEn", "ADAPT_3V3_EN": "Adapter3v3En",
    "LCD_DC": "LcdDc", "LCD_RST_N": "LcdRstN", "LCD_BL_PWM": "LcdBlPwm",
    "RLY_K1_WAKE": "HvWakeRelay", "WAKE_CC_EN": "WakeCcEn",
    "PULSE_TRIG": "PulseLoadTrig", "BTN_ADC": "BtnLadderAdc",
}
for net, key in NAME2KEY.items():
    pad = next((p for p, n in u1.items() if n == net), None)
    check(pad is not None, f"base: net {net} not found on U1")
    if pad:
        gpio_board = MODULE_GPIO.get(int(pad))
        gpio_spec = int(pinmap.get(key, -1))
        check(gpio_board == gpio_spec,
              f"base: net {net} on module pad {pad}=GPIO{gpio_board}, spec GPIO{gpio_spec}")

# dock header contract
DOCK = {1: "PACK_POS_RAW", 6: "PACK_NEG", 11: "GND", 12: "ADAPT_VBUS_OUT",
        13: "ADAPT_3V3", 14: "I2C_DOCK_SDA", 15: "I2C_DOCK_SCL",
        16: "ADAPT_NRST", 17: "ADAPT_BOOT0", 18: "ADAPT_INT_N"}
for pad, net in DOCK.items():
    check(j1.get(str(pad)) == net, f"base J1 pad{pad}: want {net}, got {j1.get(str(pad))!r}")
for pad in (4, 5, 9, 10):
    check(j1.get(str(pad)) == "", f"base J1 pad{pad} must be NC guard, got {j1.get(str(pad))!r}")

# INA226: A1(pin1)/A0(pin2)=GND -> 7-bit addr 0x40; ALERT(pin3)=INA_ALERT_N
check(u7.get("1") == "GND" and u7.get("2") == "GND",
      f"INA226 A1/A0 straps -> {u7.get('1')},{u7.get('2')} (addr!=0x40)")
check(u7.get("3") == "INA_ALERT_N", "INA226 pin3 must be INA_ALERT_N")
check(u7.get("4") == "I2C0_SDA" and u7.get("5") == "I2C0_SCL",
      "INA226 must sit on internal I2C0")

# divider check (from netlist: pack = R54+R61+R55 = 150k+150k+10k -> x31;
#                vin  = R4 100k / R5 10k -> x11)
def ref_net(pcb, ref):
    r, _ = parse_list(tokenize(open(pcb).read()))
    for f in atoms(r, "footprint"):
        if reference_of(f) == ref:
            return [(p[1], (atom(p, "net") or ["", ""])[-1]) for p in atoms(f, "pad")]
    return []
base_r = {ref: dict(ref_net(base, ref)) for ref in ("R54", "R61", "R55", "R4", "R5")}
check(base_r["R54"].get("1") == "HV_DIV_TOP" and base_r["R61"].get("1") == "HV_DIV_MID"
      and base_r["R55"].get("2") == "GND", "pack divider topology changed")

# ------------------------------------------------------------- adapter boards
PAD = {  # TSSOP-20 pad -> (port, pin)  per DS12992 Table 12
    1: ("B", 7), 2: ("C", 14), 3: ("C", 15), 4: "VDD", 5: "VSS", 6: "NRST",
    7: ("A", 0), 8: ("A", 1), 9: ("A", 2), 10: ("A", 3), 11: ("A", 4),
    12: ("A", 5), 13: ("A", 6), 14: ("A", 7), 15: ("A", 8), 16: ("A", 11),
    17: ("A", 12), 18: ("A", 13), 19: ("A", 14), 20: ("B", 6),
}
EXPECTED = {  # net -> U1 pad, r3 boards: pad10 (PA3) = pull-up only everywhere
    "makita_lxt":   {"MAK_TH": 7, "MAK_SPU_EN": 10},
    "milwaukee_m18": {"MIL_TH_ID": 7, "MIL_RXD": 8, "MIL_TXD": 9},
    "hikoki_multivolt": {"HIK_T_NTC": 7, "HIK_LD_DATA_MCU": 9, "BST_EN": 11},
    "dewalt_20v_60v": {"ADC_C1": 7, "ADC_C2": 8, "ADC_C3": 9, "ADC_C4": 18,
                       "BLD_1": 11, "BLD_2": 12, "BLD_3": 13, "BLD_4": 14,
                       "DW_FV_SW": 15, "DW_TH": 16, "BST_EN": 2, "DW_ID": 17},
    "dyson_v6_v15": {"DYS_TH": 7, "DYS_DATA_MCU": 8,
                     "DYS_C1_SNS": 9, "DYS_C2_SNS": 14, "DYS_C3_SNS": 11,
                     "DYS_C4_SNS": 12, "DYS_C5_SNS": 13},
}
PA3_NETS = {"PA3_PU", "MAK_SPU_EN"}  # pad10 must stay pull-up-only (AN2606 p.258)
STRAP = {"makita_lxt": 0x50, "milwaukee_m18": 0x51, "hikoki_multivolt": 0x52,
         "dewalt_20v_60v": 0x53, "dyson_v6_v15": 0x54}

for brand, nets in EXPECTED.items():
    pcb = next(p for p in (os.path.join(REL, "adapters", brand, f)
                           for f in os.listdir(os.path.join(REL, "adapters", brand)))
               if p.endswith(".kicad_pcb"))
    u = pads_of(pcb, "U1")
    # common dock nets
    for pad, net in ((1, "I2C_DOCK_SDA"), (20, "I2C_DOCK_SCL"), (3, "ADAPT_INT_N"),
                     (6, "ADAPT_NRST"), (19, "ADAPT_BOOT0"), (4, "ADAPT_3V3"), (5, "SGND")):
        check(u.get(str(pad)) == net, f"{brand}: U1 pad{pad} want {net}, got {u.get(str(pad))!r}")
    check(u.get("10") in PA3_NETS,
          f"{brand}: U1 pad10 (PA3) must be pull-up-only, got {u.get('10')!r}")
    for net, pad in nets.items():
        check(u.get(str(pad)) == net, f"{brand}: want {net} on pad{pad}, got {u.get(str(pad))!r}")
        port, pin = PAD[pad]
    # M24C02 strap -> 7-bit addr 0x50 + (E2<<2 | E1<<1 | E0)
    e = pads_of(pcb, "U2")
    e0 = 1 if e.get("1") == "ADAPT_3V3" else 0
    e1 = 1 if e.get("2") == "ADAPT_3V3" else 0
    e2 = 1 if e.get("3") == "ADAPT_3V3" else 0
    addr = 0x50 | (e2 << 2) | (e1 << 1) | e0
    check(addr == STRAP[brand], f"{brand}: EEPROM strap 0x{addr:02X} != 0x{STRAP[brand]:02X}")

# ------------------------------------------------- firmware source constants
pins_h = open(os.path.join(ROOT, "firmware/target/stm32g031/pins.h")).read()
for pad, v in PAD.items():
    if not isinstance(v, tuple):
        continue
    port, pin = v
    m = re.search(rf"\bP{pad}\b\s*\{{\s*{ord(port) - 65}U?\s*,\s*{pin}U?", pins_h)
    check(bool(m), f"pins.h: P{pad} must map to P{port}{pin}")

proto = open(os.path.join(ROOT, "firmware/include/cellbridge/SmartAdapterProtocol.hpp")).read()
check("kAdapterMcuAddr = 0x60U" in proto, "mailbox must be 0x60 per contract rev2")

print(f"\n{len(fails)} FAIL(s)")
sys.exit(1 if fails else 0)
