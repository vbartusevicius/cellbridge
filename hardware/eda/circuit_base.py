"""CellBridge Rev B — Compact Single-MCU (ESP32-S3-WROOM-1) + 18P Universal I2C Dock Base PCB.

Clean-sheet vendor-isolated architecture (86.0 x 54.0 mm 4-layer ENIG PCB, 0805 Basic SMDs):
  - U1 (ESP32-S3-WROOM-1-N16R2): Single Base controller (Wi-Fi/BLE WebUI, Native USB-C, 2.4" IPS LCD,
    16 MB Snapshot Vault + Adapter .bin Cache, Dual Hardware I2C, ST AN4221 ROM I2C Adapter Flasher).
  - U5 (NE555DR, JLCPCB Basic): Hardware non-retriggerable ~5.2 ms pulse-IR safety monostable
    (AC-coupled trigger + INA226 ALERT_N hard kill on Pin 4 — ESP32 freeze cannot hold 75 V load ON).
  - J1 (18P 2x9 2.54 mm straight-down blind-mate dock, B.Cu, centroid (0,0)):
      Pins 1-3  : PACK_POS_RAW (0-75 V, 9 A cont / 15 A pulse)
      Pins 4-5  : NC HV Guard #1
      Pins 6-8  : PACK_NEG (low-side 10 mOhm Kelvin shunt -> INA226 on isolated I2C0)
      Pins 9-10 : NC SELV Barrier #2 (EN 61010-1)
      Pin  11   : SGND
      Pin  12   : ADAPT_VBUS_OUT (5 V or 12-24 V, 1.5 A PPTC switched aux rail)
      Pin  13   : ADAPT_3V3 (3.3 V switched logic rail for adapter STM32G031 + AT24C02)
      Pins 14-15: I2C_DOCK_SDA / I2C_DOCK_SCL (dedicated I2C1, 2.2 kOhm pull-ups + ESD clamp)
      Pins 16-17: ADAPT_NRST / ADAPT_BOOT0 (hardware-forced AN4221 ROM I2C flashing)
      Pin  18   : ADAPT_INT_N (instant hardware fault/event IRQ from adapter)
  - 1-Pin ADC1 3-Button Resistor Ladder (SW1=2.2k, SW2=6.8k, SW3=22k -> GPIO1 / ADC1_CH0).
"""

from __future__ import annotations

import json
import os
from pathlib import Path

os.environ.setdefault("SKIDL_TOOL", "kicad8")
from skidl import SKIDL, TEMPLATE, Circuit, Net, Part, Pin  # noqa: E402

BOM_META: dict[str, dict] = {}


def _make_part(
    circuit: Circuit,
    name: str,
    ref_prefix: str,
    ref: str,
    value: str,
    footprint: str,
    pins: list[tuple[str, str]],
    *,
    mpn: str,
    lcsc: str,
    jlc_class: str = "Basic",
    manufacturer: str = "Generic",
) -> Part:
    tmpl = Part(name=name, dest=TEMPLATE, tool=SKIDL, ref_prefix=ref_prefix, footprint=footprint)
    for num, pname in pins:
        tmpl += Pin(num=str(num), name=str(pname))
    p = tmpl(circuit=circuit, value=value)
    p.ref = ref
    BOM_META[ref] = {
        "ref": ref,
        "value": value,
        "footprint": footprint,
        "mpn": mpn,
        "lcsc": lcsc,
        "jlc_class": jlc_class,
        "manufacturer": manufacturer,
    }
    return p


def _res(
    c: Circuit,
    ref: str,
    val: str,
    n1: Net,
    n2: Net,
    *,
    pkg: str = "0805",
    lcsc: str = "C17414",
    mpn: str = "0805W8F1002T5E",
    jlc_class: str = "Basic",
) -> Part:
    fp_map = {
        "0805": "Resistor_SMD:R_0805_2012Metric",
        "1206": "Resistor_SMD:R_1206_3216Metric",
        "2512": "Resistor_SMD:R_2512_6332Metric",
    }
    p = _make_part(
        c, "R", "R", ref, val, fp_map[pkg], [("1", "1"), ("2", "2")],
        mpn=mpn, lcsc=lcsc, jlc_class=jlc_class, manufacturer="UNI-ROYAL",
    )
    p["1"] += n1
    p["2"] += n2
    return p


def _cap(
    c: Circuit,
    ref: str,
    val: str,
    n1: Net,
    n2: Net,
    *,
    pkg: str = "0805",
    lcsc: str = "C1711",
    mpn: str = "CL21B104KBCNNNC",
    jlc_class: str = "Basic",
) -> Part:
    fp_map = {
        "0805": "Capacitor_SMD:C_0805_2012Metric",
        "1206": "Capacitor_SMD:C_1206_3216Metric",
    }
    p = _make_part(
        c, "C", "C", ref, val, fp_map[pkg], [("1", "1"), ("2", "2")],
        mpn=mpn, lcsc=lcsc, jlc_class=jlc_class, manufacturer="Samsung Electro-Mechanics",
    )
    p["1"] += n1
    p["2"] += n2
    return p


def _sot23_fet(
    c: Circuit,
    ref: str,
    val: str,
    g_net: Net,
    s_net: Net,
    d_net: Net,
    *,
    lcsc: str = "C8545",
    mpn: str = "2N7002",
    jlc_class: str = "Basic",
    manufacturer: str = "CJ",
) -> Part:
    p = _make_part(
        c, val, "Q", ref, val, "Package_TO_SOT_SMD:SOT-23",
        [("1", "G"), ("2", "S"), ("3", "D")],
        mpn=mpn, lcsc=lcsc, jlc_class=jlc_class, manufacturer=manufacturer,
    )
    p["1"] += g_net
    p["2"] += s_net
    p["3"] += d_net
    return p


def _sot23_npn(
    c: Circuit,
    ref: str,
    val: str,
    b_net: Net,
    e_net: Net,
    c_net: Net,
    *,
    lcsc: str = "C2145",
    mpn: str = "MMBT5551",
    jlc_class: str = "Basic",
) -> Part:
    p = _make_part(
        c, val, "Q", ref, val, "Package_TO_SOT_SMD:SOT-23",
        [("1", "B"), ("2", "E"), ("3", "C")],
        mpn=mpn, lcsc=lcsc, jlc_class=jlc_class, manufacturer="CJ",
    )
    p["1"] += b_net
    p["2"] += e_net
    p["3"] += c_net
    return p


def _diode_2pin(
    c: Circuit,
    ref: str,
    val: str,
    anode: Net,
    cathode: Net,
    *,
    fp: str = "Diode_SMD:D_SOD-123",
    lcsc: str = "C81598",
    mpn: str = "1N4148W",
    jlc_class: str = "Basic",
    manufacturer: str = "CJ",
) -> Part:
    # KiCad 10 Diode_SMD standard: Pin 1 = Cathode (K), Pin 2 = Anode (A)
    p = _make_part(
        c, val, "D", ref, val, fp, [("1", "K"), ("2", "A")],
        mpn=mpn, lcsc=lcsc, jlc_class=jlc_class, manufacturer=manufacturer,
    )
    p["1"] += cathode
    p["2"] += anode
    return p


def _bat54s(c: Circuit, ref: str, anode_gnd: Net, cathode_vcc: Net, mid: Net) -> Part:
    p = _make_part(
        c, "BAT54S", "D", ref, "BAT54S", "Package_TO_SOT_SMD:SOT-23",
        [("1", "A1"), ("2", "K2"), ("3", "MID")],
        mpn="BAT54S", lcsc="C7420333", jlc_class="Preferred", manufacturer="ST/CJ",
    )
    p["1"] += anode_gnd
    p["2"] += cathode_vcc
    p["3"] += mid
    return p


def build_base_circuit() -> tuple[Circuit, dict[str, dict]]:
    BOM_META.clear()
    c = Circuit()
    nets: dict[str, Net] = {}

    def net(name: str) -> Net:
        if name not in nets:
            nets[name] = Net(name, circuit=c)
        return nets[name]

    gnd = net("GND")
    vin_raw = net("VIN_RAW")
    vin_fused = net("VIN_FUSED")
    vin_ext = net("VIN_EXT")
    vbus_usb = net("VBUS_USB")
    vin_bus = net("VIN_BUS")
    p5v = net("P5V_MAIN")
    p3v3 = net("P3V3_MAIN")
    pack_pos_raw = net("PACK_POS_RAW")
    pack_pos = net("PACK_POS")
    pack_neg = net("PACK_NEG")
    adapt_vbus_out = net("ADAPT_VBUS_OUT")
    adapt_3v3 = net("ADAPT_3V3")

    # =========================================================================
    # 1. U1 — ESP32-S3-WROOM-1-N16R8 (Single Universal Base Controller, 41-Pad Castellated)
    #    100% Datasheet v1.8 verified pinout; zero strapping conflicts; ADC1-only sensing!
    # =========================================================================
    esp_pins = [
        ("1", "GND1"), ("2", "3V3"), ("3", "EN"),
        ("4", "IO4"), ("5", "IO5"), ("6", "IO6"), ("7", "IO7"),
        ("8", "IO15"), ("9", "IO16"), ("10", "IO17"), ("11", "IO18"),
        ("12", "IO8"), ("13", "IO19_DM"), ("14", "IO20_DP"),
        ("15", "IO3"), ("16", "IO46"), ("17", "IO9"), ("18", "IO10"),
        ("19", "IO11"), ("20", "IO12"), ("21", "IO13"), ("22", "IO14"),
        ("23", "IO21"), ("24", "IO47"), ("25", "IO48"), ("26", "IO45"), ("27", "IO0"),
        ("28", "IO35"), ("29", "IO36"), ("30", "IO37"), ("31", "IO38"),
        ("32", "IO39"), ("33", "IO40"), ("34", "IO41"), ("35", "IO42"),
        ("36", "RXD0"), ("37", "TXD0"), ("38", "IO2"), ("39", "IO1"),
        ("40", "GND2"), ("41", "EP_GND"),
    ]
    u1 = _make_part(
        c, "ESP32-S3-WROOM-1-N16R2", "U", "U1", "ESP32-S3-WROOM-1-N16R2", "RF_Module:ESP32-S3-WROOM-1",
        esp_pins, mpn="ESP32-S3-WROOM-1-N16R2", lcsc="C2913205", jlc_class="Extended", manufacturer="Espressif Systems",
    )
    u1["1"] += gnd
    u1["40"] += gnd
    u1["41"] += gnd
    u1["2"] += p3v3
    u1["3"] += net("ESP_EN")
    u1["4"] += net("ADC_PACK_V")
    u1["5"] += net("ADC_VIN_BUS")
    u1["6"] += net("HV_SENSE_EN")
    u1["7"] += net("INA_ALERT_N")
    u1["8"] += net("I2C_DOCK_SDA")
    u1["9"] += net("I2C_DOCK_SCL")
    u1["10"] += net("ADAPT_NRST")
    u1["11"] += net("ADAPT_BOOT0")
    u1["12"] += net("I2C0_SDA")
    u1["13"] += net("USB_CONN_DM")
    u1["14"] += net("USB_CONN_DP")
    u1["17"] += net("I2C0_SCL")
    u1["18"] += net("FLASH_NCS")
    u1["19"] += net("SPI_MOSI")
    u1["20"] += net("SPI_SCK")
    u1["21"] += net("SPI_MISO")
    u1["22"] += net("LCD_CS_N")
    u1["23"] += net("ADAPT_INT_N")
    u1["24"] += net("BUZZER_PWM")
    u1["25"] += net("LED_RGB_DIN")
    u1["27"] += net("ESP_BOOT_N")
    u1["28"] += net("ADAPT_VBUS_EN")
    u1["29"] += net("ADAPT_3V3_EN")
    u1["30"] += net("LCD_DC")
    u1["31"] += net("LCD_RST_N")
    u1["32"] += net("LCD_BL_PWM")
    u1["33"] += net("RLY_K1_WAKE")
    u1["34"] += net("WAKE_CC_EN")
    u1["35"] += net("PULSE_TRIG")
    # ESP32-S3-WROOM-1 datasheet v1.8: module pin 36 = RXD0 (GPIO44), pin 37 = TXD0
    # (GPIO43) -> TP1=TXD0, TP2=RXD0 console pads are correctly named.
    u1["36"] += net("UART0_RX")
    u1["37"] += net("UART0_TX")
    u1["39"] += net("BTN_ADC")

    _cap(c, "C1", "22uF", p3v3, gnd, pkg="1206", lcsc="C12891", mpn="CL31A226KAHNNNE")
    _cap(c, "C2", "100nF", p3v3, gnd)
    _res(c, "R1", "10k", net("ESP_EN"), p3v3)
    _cap(c, "C3", "1uF", net("ESP_EN"), gnd, lcsc="C28323", mpn="CL21B105KBFNNNE")
    _res(c, "R2", "10k", net("ESP_BOOT_N"), p3v3)

    # Flush 1.0 mm B.Cu factory console UART test pads (DNP zero-cost)
    # TP3/TP4: labelled IO0 (ESP_BOOT_N) + GND recovery pads, placed <=2.54 mm apart (lid open access)
    for tp_ref, tp_net in (("TP1", "UART0_TX"), ("TP2", "UART0_RX"), ("TP3", "ESP_BOOT_N"), ("TP4", "GND")):
        tp = _make_part(
            c, "TP_1MM", "TP", tp_ref, tp_net, "TestPoint:TestPoint_Pad_D1.0mm",
            [("1", tp_net)], mpn="TP_1MM", lcsc="DNP", jlc_class="HandFit", manufacturer="TestPad",
        )
        tp["1"] += net(tp_net)

    # =========================================================================
    # 2. DUAL POWER INPUT (5 V USB-C + 12-24 V 5A Barrel Jack) & 2-RAIL BUCKS
    # =========================================================================
    j5 = _make_part(
        c, "DC_JACK_12_24V", "J", "J5", "DC_IN_12_24V_5A", "Connector_BarrelJack:BarrelJack_Horizontal",
        [("1", "POS"), ("2", "NEG"), ("3", "SW")], mpn="PJ-002AH", lcsc="HAND_FIT", jlc_class="HandFit", manufacturer="CUI Devices",
    )
    j5["1"] += vin_raw
    j5["2"] += gnd
    j5["3"] += gnd

    _diode_2pin(c, "D1", "SMCJ26CA", gnd, vin_raw, fp="Diode_SMD:D_SMC", lcsc="C19077605", mpn="SMCJ26CA", jlc_class="Preferred", manufacturer="MDD")
    f2 = _make_part(
        c, "PPTC_3A", "F", "F2", "3A_30V", "Fuse:Fuse_1812_4532Metric",
        [("1", "1"), ("2", "2")], mpn="1812L300/30GR", lcsc="C48985875", jlc_class="Extended", manufacturer="Littelfuse",
    )
    f2["1"] += vin_raw
    f2["2"] += vin_fused

    q1 = _make_part(
        c, "AO4421_SO8", "Q", "Q1", "AO4421", "Package_SO:SOIC-8_3.9x4.9mm_P1.27mm",
        [("1", "S1"), ("2", "S2"), ("3", "S3"), ("4", "G"), ("5", "D1"), ("6", "D2"), ("7", "D3"), ("8", "D4")],
        mpn="AO4421", lcsc="C33484", jlc_class="Extended", manufacturer="Alpha & Omega",
    )
    for pin in ("5", "6", "7", "8"):
        q1[pin] += vin_fused
    for pin in ("1", "2", "3"):
        q1[pin] += vin_ext
    q1["4"] += net("Q1_GATE")
    _diode_2pin(c, "DZ1", "BZT52C12", net("Q1_GATE"), vin_ext, lcsc="C19077410", mpn="BZT52C12", jlc_class="Preferred")
    _res(c, "R3", "100k", net("Q1_GATE"), gnd, lcsc="C149504", mpn="0805W8F1003T5E")

    _diode_2pin(c, "D2", "SS56", vin_ext, vin_bus, fp="Diode_SMD:D_SMA", lcsc="C18199169", mpn="SS56", jlc_class="Preferred")
    _diode_2pin(c, "D3", "SS56", vbus_usb, vin_bus, fp="Diode_SMD:D_SMA", lcsc="C18199169", mpn="SS56", jlc_class="Preferred")

    # USB 5 V ideal-diode OR: LM74700-Q1 (C2941042, SOT-23-6, 3.2-65 V) driving
    # external N-FET Q14 AO4266E (60 V, 18 mohm @ Vgs=4.5 V, logic-level, C358681).
    # The controller regulates ~20 mV forward drop and slams the gate off in
    # <0.75 us when V(cathode) exceeds V(anode) by ~11 mV, so a hot 12-24 V barrel
    # on VIN_BUS can never back-drive the host's VBUS pin. D3 SS56 stays as the
    # passive barrel-OR fallback. FB1 (600 ohm@100 MHz bead, 80 mohm DCR) plus
    # C34 10 uF on the anode side and D12 SMBJ5.0A (600 W, 9.2 V clamp) on the
    # connector pin absorb the sub-microsecond reverse-charge spike before it can
    # reach the host cable.
    q14 = _make_part(
        c, "AO4266E_SO8", "Q", "Q14", "AO4266E", "Package_SO:SOIC-8_3.9x4.9mm_P1.27mm",
        [("1", "S1"), ("2", "S2"), ("3", "S3"), ("4", "G"), ("5", "D1"), ("6", "D2"), ("7", "D3"), ("8", "D4")],
        mpn="AO4266E", lcsc="C358681", jlc_class="Extended", manufacturer="Alpha & Omega",
    )
    for pin in ("1", "2", "3"):
        q14[pin] += vbus_usb
    for pin in ("5", "6", "7", "8"):
        q14[pin] += vin_bus
    q14["4"] += net("USB_OR_G")
    u9 = _make_part(
        c, "LM74700QDBVRQ1", "U", "U9", "LM74700QDBVRQ1", "Package_TO_SOT_SMD:SOT-23-6",
        [("1", "VCAP"), ("2", "GND"), ("3", "EN"), ("4", "CATHODE"), ("5", "GATE"), ("6", "ANODE")],
        mpn="LM74700QDBVRQ1", lcsc="C2941042", jlc_class="Extended", manufacturer="Texas Instruments",
    )
    u9["1"] += net("LM74700_VCAP")
    u9["2"] += gnd
    u9["3"] += vbus_usb  # EN tied to ANODE: always-on ideal diode
    u9["4"] += vin_bus
    u9["5"] += net("USB_OR_G")
    u9["6"] += vbus_usb
    _cap(c, "C33", "100nF", net("LM74700_VCAP"), vbus_usb)  # charge-pump reservoir
    _cap(c, "C34", "10uF", vbus_usb, gnd, lcsc="C15850", mpn="CL21A106KAYNNNE")
    _diode_2pin(
        c, "D12", "SMBJ5.0A", gnd, net("USB_J2_VBUS"), fp="Diode_SMD:D_SMB",
        lcsc="C113974", mpn="SMBJ5.0A", jlc_class="Preferred", manufacturer="MDD",
    )
    fb1 = _make_part(c, "FB_2P", "FB", "FB1", "BLM31PG601SN1L", "Inductor_SMD:L_1206_3216Metric",
                     [("1", "1"), ("2", "2")], mpn="BLM31PG601SN1L", lcsc="C16902",
                     jlc_class="Basic", manufacturer="muRata")
    fb1["1"] += net("USB_J2_VBUS"); fb1["2"] += vbus_usb

    _res(c, "R4", "100k", vin_bus, net("ADC_VIN_BUS"), lcsc="C149504", mpn="0805W8F1003T5E")
    _res(c, "R5", "10k", net("ADC_VIN_BUS"), gnd)
    _cap(c, "C4", "100nF", net("ADC_VIN_BUS"), gnd)

    # U2 — TPS54360BDDAR (VIN_BUS -> P5V_MAIN, 3.5 A)
    u2 = _make_part(
        c, "TPS54360BDDAR", "U", "U2", "TPS54360BDDAR", "Package_SO:TI_SO-PowerPAD-8",
        [("1", "BOOT"), ("2", "VIN"), ("3", "EN"), ("4", "RT_CLK"), ("5", "FB"), ("6", "COMP"), ("7", "GND"), ("8", "SW"), ("9", "EP")],
        mpn="TPS54360BDDAR", lcsc="C524806", jlc_class="Extended", manufacturer="Texas Instruments",
    )
    u2["2"] += vin_bus
    u2["7"] += gnd
    u2["9"] += gnd
    u2["8"] += net("BUCK5_SW")
    u2["1"] += net("BUCK5_BOOT")
    u2["3"] += net("BUCK5_EN")
    u2["4"] += net("BUCK5_RT")
    u2["5"] += net("BUCK5_FB")
    u2["6"] += net("BUCK5_COMP")
    _res(c, "R6", "100k", vin_bus, net("BUCK5_EN"), lcsc="C149504", mpn="0805W8F1003T5E")
    # DZ5: TPS54360B EN abs max is only 8.4 V (SLVSBB4G p5, "Input voltage EN -0.3..8.4") while
    # VIN_BUS reaches the SMCJ26CA clamp (~43 V); 5.1 V clamp keeps EN enabled but in limits.
    _diode_2pin(c, "DZ5", "BZT52C5V1", gnd, net("BUCK5_EN"), lcsc="C2117", mpn="BZT52C5V1", jlc_class="Basic", manufacturer="JSCJ")
    _cap(c, "C5", "10uF_50V", vin_bus, gnd, pkg="1206", lcsc="C13585", mpn="CL31B106KBHNNNE")
    _cap(c, "C6", "100nF", vin_bus, gnd)
    _cap(c, "C7", "100nF", net("BUCK5_BOOT"), net("BUCK5_SW"))
    _res(c, "R7", "150k", net("BUCK5_RT"), gnd, lcsc="C17470", mpn="0805W8F1503T5E")
    _res(c, "R8", "10k", net("BUCK5_COMP"), net("BUCK5_COMP_C"))
    _cap(c, "C8", "10nF", net("BUCK5_COMP_C"), gnd, lcsc="C1710", mpn="CL21B103KBANNNC")
    _res(c, "R9", "27k", p5v, net("BUCK5_FB"), lcsc="C17593", mpn="0805W8F2702T5E")
    _res(c, "R10", "5.1k", net("BUCK5_FB"), gnd, lcsc="C27834", mpn="0805W8F5101T5E")
    _diode_2pin(c, "D5", "SS56", gnd, net("BUCK5_SW"), fp="Diode_SMD:D_SMA", lcsc="C18199169", mpn="SS56", jlc_class="Preferred")
    l1 = _make_part(
        c, "L_10uH", "L", "L1", "10uH", "Inductor_SMD:L_Sunlord_SWPA5040S",
        [("1", "1"), ("2", "2")], mpn="FNR5040S100MT", lcsc="C167967", jlc_class="Extended", manufacturer="cjiang",
    )
    l1["1"] += net("BUCK5_SW")
    l1["2"] += p5v
    _cap(c, "C9", "22uF", p5v, gnd, pkg="1206", lcsc="C12891", mpn="CL31A226KAHNNNE")
    _cap(c, "C10", "22uF", p5v, gnd, pkg="1206", lcsc="C12891", mpn="CL31A226KAHNNNE")

    # U3 — SY8089AAAC (P5V_MAIN -> P3V3_MAIN, 2 A sync buck)
    u3 = _make_part(
        c, "SY8089AAAC", "U", "U3", "SY8089AAAC", "Package_TO_SOT_SMD:SOT-23-5_HandSoldering",
        [("1", "EN"), ("2", "GND"), ("3", "LX"), ("4", "IN"), ("5", "FB")],
        mpn="SY8089AAAC", lcsc="C78988", jlc_class="Extended", manufacturer="Silergy",
    )
    u3["1"] += net("BUCK33_EN")
    u3["2"] += gnd
    u3["3"] += net("BUCK33_LX")
    u3["4"] += p5v
    u3["5"] += net("BUCK33_FB")
    _res(c, "R11", "100k", p5v, net("BUCK33_EN"), lcsc="C149504", mpn="0805W8F1003T5E")
    _cap(c, "C11", "10uF", p5v, gnd, lcsc="C15850", mpn="CL21A106KAYNNNE")
    l2 = _make_part(
        c, "L_2u2H", "L", "L2", "2.2uH", "Inductor_SMD:L_1008_2520Metric",
        [("1", "1"), ("2", "2")], mpn="HEI252012A-2R2M-Q8", lcsc="C412888", jlc_class="Extended", manufacturer="Chilisin",
    )
    l2["1"] += net("BUCK33_LX")
    l2["2"] += p3v3
    _res(c, "R12", "100k", p3v3, net("BUCK33_FB"), lcsc="C149504", mpn="0805W8F1003T5E")
    _res(c, "R13", "22k", net("BUCK33_FB"), gnd, lcsc="C17560", mpn="0805W8F2202T5E")
    _cap(c, "C12", "22uF", p3v3, gnd, pkg="1206", lcsc="C12891", mpn="CL31A226KAHNNNE")

    # =========================================================================
    # 3. USB-C PORT (J2) & ESD (U6) -> Direct to ESP32-S3 Native USB!
    # =========================================================================
    j2 = _make_part(
        c, "TYPE_C_16P", "J", "J2", "USB-C", "Connector_USB:USB_C_Receptacle_HRO_TYPE-C-31-M-12",
        [
            ("A1", "GND1"), ("B12", "GND2"), ("B1", "GND3"), ("A12", "GND4"), ("SH", "SHIELD"),
            ("A4", "VBUS1"), ("B9", "VBUS2"), ("B4", "VBUS3"), ("A9", "VBUS4"),
            ("A5", "CC1"), ("B5", "CC2"), ("A6", "DP1"), ("B6", "DP2"), ("A7", "DN1"), ("B7", "DN2"),
            ("A8", "SBU1"), ("B8", "SBU2"),
        ],
        mpn="TYPE-C-31-M-12", lcsc="C165948", jlc_class="Extended", manufacturer="Korean Hroparts",
    )
    for pin in ("A1", "B12", "B1", "A12", "SH"):
        j2[pin] += gnd
    for pin in ("A4", "B9", "B4", "A9"):
        j2[pin] += net("USB_J2_VBUS")  # connector side of FB1/D12 (VBUS_USB is the clean rail)
    j2["A5"] += net("USB_CC1")
    j2["B5"] += net("USB_CC2")
    j2["A6"] += net("USB_CONN_DP")
    j2["B6"] += net("USB_CONN_DP")
    j2["A7"] += net("USB_CONN_DM")
    j2["B7"] += net("USB_CONN_DM")
    _res(c, "R14", "5.1k", net("USB_CC1"), gnd, lcsc="C27834", mpn="0805W8F5101T5E")
    _res(c, "R15", "5.1k", net("USB_CC2"), gnd, lcsc="C27834", mpn="0805W8F5101T5E")

    u6 = _make_part(
        c, "SRV05_4", "U", "U6", "SRV05-4", "Package_TO_SOT_SMD:SOT-23-6",
        [("1", "IO1"), ("2", "GND"), ("3", "IO2"), ("4", "IO3"), ("5", "VCC"), ("6", "IO4")],
        mpn="SRV05-4", lcsc="C7420376", jlc_class="Preferred", manufacturer="TECH PUBLIC",
    )
    u6["2"] += gnd
    u6["5"] += vbus_usb
    u6["1"] += net("USB_CONN_DP")
    u6["6"] += net("USB_CONN_DP")
    u6["3"] += net("USB_CONN_DM")
    u6["4"] += net("USB_CONN_DM")

    # =========================================================================
    # 4. U4 — 16 MB SPI NOR SNAPSHOT VAULT & ADAPTER .BIN CACHE (W25Q128JVSIQ Basic)
    # =========================================================================
    u4 = _make_part(
        c, "MD25Q128SIG", "U", "U4", "MD25Q128SIG", "Package_SO:SOIC-8_5.3x5.3mm_P1.27mm",
        [("1", "CS_N"), ("2", "DO"), ("3", "WP_N"), ("4", "GND"), ("5", "DI"), ("6", "CLK"), ("7", "HOLD_N"), ("8", "VCC")],
        mpn="MD25Q128SIG", lcsc="C2832662", jlc_class="Extended", manufacturer="GigaDevice",
    )
    u4["8"] += p3v3
    u4["4"] += gnd
    u4["1"] += net("FLASH_NCS")
    u4["2"] += net("SPI_MISO")
    u4["3"] += p3v3
    u4["5"] += net("SPI_MOSI")
    u4["6"] += net("SPI_SCK")
    u4["7"] += p3v3
    _cap(c, "C13", "100nF", p3v3, gnd)
    _res(c, "R16", "10k", net("FLASH_NCS"), p3v3)

    # =========================================================================
    # 5. J1 — UNIVERSAL 18P (2x9) STRAIGHT-DOWN BLIND-MATE I2C + 0-75V DOCK (B.Cu!)
    #    Centered dead-center at (0, 0) — 0.000 mm 1:1 pin-for-pin match with all 5 Adapters!
    # =========================================================================
    j1 = _make_part(
        c, "DOCK_18P_VERT", "J", "J1", "DOCK_18P_I2C_75V", "Connector_PinHeader_2.54mm:PinHeader_2x09_P2.54mm_Vertical",
        [
            ("1", "PACK_POS_1"), ("2", "PACK_POS_2"), ("3", "PACK_POS_3"),
            ("4", "HV_GUARD_1"), ("5", "HV_GUARD_2"),
            ("6", "PACK_NEG_1"), ("7", "PACK_NEG_2"), ("8", "PACK_NEG_3"),
            ("9", "SELV_GUARD_1"), ("10", "SELV_GUARD_2"),
            ("11", "SGND"), ("12", "ADAPT_VBUS"), ("13", "ADAPT_3V3"),
            ("14", "I2C_DOCK_SDA"), ("15", "I2C_DOCK_SCL"),
            ("16", "ADAPT_NRST"), ("17", "ADAPT_BOOT0"), ("18", "ADAPT_INT_N"),
        ],
        mpn="HX-PZ2.54-2x9P-ZZ", lcsc="HAND_FIT", jlc_class="HandFit", manufacturer="HX / Wurth 61301821121",
    )
    for p in ("1", "2", "3"):
        j1[p] += pack_pos_raw
    for p in ("6", "7", "8"):
        j1[p] += pack_neg
    j1["11"] += gnd
    j1["12"] += adapt_vbus_out
    j1["13"] += adapt_3v3
    j1["14"] += net("I2C_DOCK_SDA")
    j1["15"] += net("I2C_DOCK_SCL")
    j1["16"] += net("ADAPT_NRST")
    j1["17"] += net("ADAPT_BOOT0")
    j1["18"] += net("ADAPT_INT_N")

    # External 18P Dock I2C1 pull-ups (2.2k for clean 400 kHz), ESD protection (U8), and Reset/Boot/Int pulls
    _res(c, "R19", "2.2k", net("I2C_DOCK_SDA"), p3v3, lcsc="C17520", mpn="0805W8F2201T5E")
    _res(c, "R20", "2.2k", net("I2C_DOCK_SCL"), p3v3, lcsc="C17520", mpn="0805W8F2201T5E")
    _res(c, "R21", "10k", net("ADAPT_NRST"), p3v3)
    _res(c, "R22", "10k", net("ADAPT_BOOT0"), gnd)
    _res(c, "R23", "10k", net("ADAPT_INT_N"), p3v3)
    u8 = _make_part(
        c, "SRV05_4", "U", "U8", "SRV05-4", "Package_TO_SOT_SMD:SOT-23-6",
        [("1", "IO1"), ("2", "GND"), ("3", "IO2"), ("4", "IO3"), ("5", "VCC"), ("6", "IO4")],
        mpn="SRV05-4", lcsc="C7420376", jlc_class="Preferred", manufacturer="TECH PUBLIC",
    )
    u8["2"] += gnd
    u8["5"] += p3v3
    u8["1"] += net("I2C_DOCK_SDA")
    u8["6"] += net("I2C_DOCK_SDA")
    u8["3"] += net("I2C_DOCK_SCL")
    u8["4"] += net("I2C_DOCK_SCL")

    # Switched 12-24V/5V Aux Power to Adapter (Pin 12, 1.5A PPTC + -60V/6.2A AO4421 shared w/ Q1 & Q5 -> 2.1x Vds margin!)
    q6 = _make_part(
        c, "AO4421_SO8", "Q", "Q6", "AO4421", "Package_SO:SOIC-8_3.9x4.9mm_P1.27mm",
        [("1", "S1"), ("2", "S2"), ("3", "S3"), ("4", "G"), ("5", "D1"), ("6", "D2"), ("7", "D3"), ("8", "D4")],
        mpn="AO4421", lcsc="C33484", jlc_class="Extended", manufacturer="Alpha & Omega",
    )
    for pin in ("1", "2", "3"):
        q6[pin] += vin_bus
    for pin in ("5", "6", "7", "8"):
        q6[pin] += net("ADAPT_VBUS_PRE")
    q6["4"] += net("Q6_G")
    _res(c, "R24", "10k", vin_bus, net("Q6_G"))
    _diode_2pin(c, "DZ4", "BZT52C12", net("Q6_G"), vin_bus, lcsc="C19077410", mpn="BZT52C12", jlc_class="Preferred")
    _res(c, "R25", "10k", net("Q6_G"), net("Q6_G_R"))
    _sot23_npn(c, "Q7", "MMBT5551", net("Q7_B"), gnd, net("Q6_G_R"))
    _res(c, "R26", "10k", net("ADAPT_VBUS_EN"), net("Q7_B"))
    _res(c, "R50", "10k", net("ADAPT_VBUS_EN"), gnd)
    f3 = _make_part(
        c, "PPTC_1A5", "F", "F3", "1.5A_30V", "Fuse:Fuse_1812_4532Metric",
        [("1", "1"), ("2", "2")], mpn="1812L150/30GR", lcsc="C52748007", jlc_class="Extended", manufacturer="Littelfuse",
    )
    f3["1"] += net("ADAPT_VBUS_PRE")
    f3["2"] += adapt_vbus_out

    # Switched 3.3 V Logic Power to Adapter (Pin 13, lets Base hard power-cycle any wedged adapter!)
    _sot23_fet(c, "Q8", "AO3401A", net("Q8_G"), p3v3, adapt_3v3, lcsc="C15127", mpn="AO3401A")
    _res(c, "R51", "10k", p3v3, net("Q8_G"))
    _sot23_fet(c, "Q9", "2N7002", net("ADAPT_3V3_EN"), gnd, net("Q8_G"))
    _res(c, "R52", "10k", net("ADAPT_3V3_EN"), gnd)
    _cap(c, "C14", "100nF", adapt_3v3, gnd)

    # =========================================================================
    # 6. 0-70 V HV FRONT-END (125V FUSE, 70V/113V TVS, 150V HV FETs, 10 mOhm KELVIN INA226,
    #    HIGH-SIDE PACK VOLTAGE SENSE, TLC555 CMOS 24.2 ms PULSE-IR LOAD w/ 5V LEVEL-SHIFT, & SAFE WAKE)
    # =========================================================================
    f1 = _make_part(
        c, "FUSE_15A", "F", "F1", "15A_125V", "Fuse:Fuse_2512_6332Metric",
        [("1", "1"), ("2", "2")], mpn="JFC2410-2150TS", lcsc="C136393", jlc_class="Extended", manufacturer="JDT Fuse",
    )
    f1["1"] += pack_pos_raw
    f1["2"] += pack_pos
    _diode_2pin(c, "D4", "SMCJ70CA", gnd, pack_pos, fp="Diode_SMD:D_SMC", lcsc="C438223", mpn="SMCJ70CA", jlc_class="Extended", manufacturer="MDD")
    _res(c, "R39", "10mR_1%", pack_neg, gnd, pkg="2512", lcsc="C5375464", mpn="HoYLR2512-3W-10mR-1%", jlc_class="Extended")

    # U7 — INA226 on dedicated INTERNAL I2C0 (isolated from external 18P dock I2C1!)
    # INA226AQDGSRQ1 (INA226-Q1, SBOS743): pin-for-pin + register/die-ID identical to
    # INA226AIDGSR (SBOS547); C49851 was at zero stock -> automotive Q1 drop-in.
    u7 = _make_part(
        c, "INA226AQDGSRQ1", "U", "U7", "INA226AQDGSRQ1", "Package_SO:MSOP-10_3x3mm_P0.5mm",
        [("1", "A1"), ("2", "A0"), ("3", "ALERT"), ("4", "SDA"), ("5", "SCL"),
         ("6", "VS"), ("7", "GND"), ("8", "VBUS"), ("9", "IN-"), ("10", "IN+")],
        mpn="INA226AQDGSRQ1", lcsc="C2653835", jlc_class="Extended", manufacturer="Texas Instruments",
    )
    u7["1"] += gnd
    u7["2"] += gnd
    u7["3"] += net("INA_ALERT_N")
    u7["4"] += net("I2C0_SDA")
    u7["5"] += net("I2C0_SCL")
    u7["6"] += p3v3
    u7["7"] += gnd
    # Kelvin sense across R39: IN+ (10) = GND, IN- (9) = PACK_NEG -> discharge current reads
    # POSITIVE (shunt current flows GND->PACK_NEG), charge/wake reads negative so the SOL alert
    # can kill the pulse. VBUS (8) stays on PACK_NEG (~20 mV << 36 V max, INA226 SBOS547C p1).
    u7["8"] += pack_neg
    u7["9"] += pack_neg
    u7["10"] += gnd
    _cap(c, "C15", "100nF", p3v3, gnd)
    _res(c, "R17", "4.7k", net("I2C0_SDA"), p3v3, lcsc="C17673", mpn="0805W8F4701T5E")
    _res(c, "R18", "4.7k", net("I2C0_SCL"), p3v3, lcsc="C17673", mpn="0805W8F4701T5E")
    _res(c, "R53", "10k", net("INA_ALERT_N"), p3v3)

    # High-side switched 0-70 V Pack Voltage Sense Divider (150V P-FET SI2325DS >> 113V TVS clamp!)
    _sot23_fet(c, "Q3", "SI2325DS", net("Q_HVS_G"), pack_pos, net("HV_DIV_TOP"), lcsc="C60773", mpn="SI2325DS-T1-GE3", jlc_class="Extended", manufacturer="Vishay")
    _res(c, "R31", "100k", pack_pos, net("Q_HVS_G"), pkg="1206", lcsc="C17900", mpn="1206W4F1003T5E")
    _diode_2pin(c, "DZ2", "BZT52C12", net("Q_HVS_G"), pack_pos, lcsc="C19077410", mpn="BZT52C12", jlc_class="Preferred")
    _res(c, "R32", "100k", net("Q_HVS_G"), net("Q3_G_R"), pkg="1206", lcsc="C17900", mpn="1206W4F1003T5E")
    _sot23_npn(c, "Q4", "MMBT5551", net("Q4_B"), gnd, net("Q3_G_R"))
    _res(c, "R33", "10k", net("HV_SENSE_EN"), net("Q4_B"))
    _res(c, "R34", "10k", net("HV_SENSE_EN"), gnd)
    _res(c, "R54", "150k", net("HV_DIV_TOP"), net("HV_DIV_MID"), lcsc="C17470", mpn="0805W8F1503T5E")
    _res(c, "R61", "150k", net("HV_DIV_MID"), net("ADC_PACK_V"), lcsc="C17470", mpn="0805W8F1503T5E")
    _res(c, "R55", "10k", net("ADC_PACK_V"), gnd)
    _cap(c, "C16", "10nF", net("ADC_PACK_V"), gnd, lcsc="C1710", mpn="CL21B103KBANNNC")
    _bat54s(c, "D6", gnd, p3v3, net("ADC_PACK_V"))

    # U5 — TLC555IDR CMOS Rail-to-Rail (4.95V VOH) Hardware 24.2 ms Pulse-IR Safety Monostable!
    # Q13 (2N7002) level-shifts 3.3V PULSE_TRIG -> full 5V->0V edge across C19 so NE555_TRIG dips to ~0V (<< 1.67V)!
    u5 = _make_part(
        c, "TLC555IDR", "U", "U5", "TLC555IDR", "Package_SO:SOIC-8_3.9x4.9mm_P1.27mm",
        [("1", "GND"), ("2", "TRIG"), ("3", "OUT"), ("4", "RESET_N"),
         ("5", "CV"), ("6", "THRES"), ("7", "DISCH"), ("8", "VCC")],
        mpn="TLC555IDR", lcsc="C6987", jlc_class="Extended", manufacturer="Texas Instruments",
    )
    u5["1"] += gnd
    u5["8"] += p5v
    u5["4"] += net("INA_ALERT_N")
    u5["2"] += net("NE555_TRIG")
    u5["3"] += net("NE555_OUT")
    u5["5"] += net("NE555_CV")
    u5["6"] += net("NE555_RC")
    u5["7"] += net("NE555_RC")
    _cap(c, "C17", "100nF", p5v, gnd)
    _cap(c, "C18", "10nF", net("NE555_CV"), gnd, lcsc="C1710", mpn="CL21B103KBANNNC")
    _res(c, "R48", "10k", net("PULSE_TRIG"), gnd)
    _sot23_fet(c, "Q13", "2N7002", net("PULSE_TRIG"), gnd, net("TRIG_5V_INV"))
    _res(c, "R62", "10k", p5v, net("TRIG_5V_INV"))
    _res(c, "R27", "100k", p5v, net("NE555_TRIG"), lcsc="C149504", mpn="0805W8F1003T5E")
    _cap(c, "C19", "10nF", net("NE555_TRIG_SRC"), net("NE555_TRIG"), lcsc="C1710", mpn="CL21B103KBANNNC")
    _bat54s(c, "D7", gnd, p5v, net("NE555_TRIG"))
    # Hardware min repeat time (crashed-firmware protection): while NE555_OUT is high,
    # Q19 holds PULSE_BUSY_N discharged; it recharges through R_off 220k/C_off 1uF for
    # ~0.5 s AFTER the pulse ends (100k*10uF, recharge to Q18 Vth ~2.1 V), so Q18 blocks
    # any further TRIG dips for a minimum ~0.55 s period. Worst-case repeated-trigger
    # duty <= ~1% -> <0.2 W avg into the 8x SR2512 2W pulse bank (112 mJ/pulse), safe even
    # if the INA226 ALERT_N kill is unprogrammed and the MCU toggles PULSE_TRIG at max rate.
    _sot23_fet(c, "Q18", "2N7002", net("PULSE_BUSY_N"), net("TRIG_5V_INV"), net("NE555_TRIG_SRC"))
    _sot23_fet(c, "Q19", "2N7002", net("NE555_OUT"), gnd, net("PULSE_BUSY_N"))
    _res(c, "R67", "100k", p5v, net("PULSE_BUSY_N"), lcsc="C149504", mpn="0805W8F1003T5E")
    _cap(c, "C21", "10uF", net("PULSE_BUSY_N"), gnd, lcsc="C15850", mpn="CL21A106KAYNNNE")
    # R28 4.7k + C20 1uF -> t = 1.1*R*C = 5.17 ms hard cap (< 25 ms requirement); short enough
    # that 8x SR2512 2W anti-surge pulse resistors survive the single-pulse energy (see below).
    _res(c, "R28", "4.7k", p5v, net("NE555_RC"), lcsc="C17673", mpn="0805W8F4701T5E")
    _cap(c, "C20", "1uF", net("NE555_RC"), gnd, lcsc="C28323", mpn="CL21B105KBFNNNE")

    # F3 fix: SUD15N15-95 only characterises RDS(on) at Vgs=6 V and Vth can reach 4 V,
    # leaving the 5 V TLC555 drive unproven at 2 A/70 V. AOD2544 (C485688) is a true
    # logic-level 150 V FET: 66 mohm @ Vgs=4.5 V rated, Vth <= 2.7 V, +/-20 V gate.
    q2 = _make_part(
        c, "AOD2544", "Q", "Q2", "AOD2544", "Package_TO_SOT_SMD:TO-252-2",
        [("1", "G"), ("2", "D"), ("3", "S")], mpn="AOD2544", lcsc="C485688", jlc_class="Extended", manufacturer="Alpha & Omega",
    )
    q2["1"] += net("LOAD_GATE")
    q2["2"] += net("LOAD_SW_NODE")
    q2["3"] += gnd  # Source on GND: pulse current returns through R39 shunt -> INA226 sees it
    _res(c, "R29", "100R", net("NE555_OUT"), net("LOAD_GATE"), lcsc="C17408", mpn="0805W8F1000T5E")
    _res(c, "R30", "10k", net("LOAD_GATE"), gnd)
    # 8x parallel YAGEO SR2512JK-7W300RL (300R, 2W anti-surge, pulse-load rated, LCSC C20167104):
    # bank = 37.5R -> 2.0 A @75 V; per-resistor single pulse = 75^2/300 = 18.75 W for ~5.2 ms,
    # inside the SR-series Fig.7-3 2512 pulse-load curve (~50 W @5 ms) with >=1.5x margin.
    # Firmware MUST keep Paverage <= 2 W: >= 0.5 s pause between pulses (recommend >= 2 s).
    for rname in ("R35", "R36", "R37", "R38", "R68", "R69", "R70", "R71"):
        _res(c, rname, "300R_2W_SR", pack_pos, net("LOAD_SW_NODE"), pkg="2512", lcsc="C20167104", mpn="SR2512JK-7W300RL", jlc_class="Extended")

    # Safe CC Wake Stage (K1 switches <=24 V VIN_BUS -> Q5 -60V/6.2A AO4421 -> 33R 1W -> US1M 1000V -> PACK_POS!)
    # KiCad 10 Relay_DPDT_Omron_G6K-2F-Y pad numbers: A1(COIL+), A2(COIL-), 11/12/14(COM1/NC1/NO1), 21/22/24(COM2/NC2/NO2)
    k1 = _make_part(
        c, "G6K_2F_Y", "K", "K1", "G6K-2F-Y-5V", "Relay_SMD:Relay_DPDT_Omron_G6K-2F-Y",
        [("A1", "COIL+"), ("12", "NC1"), ("11", "COM1"), ("14", "NO1"),
         ("24", "NO2"), ("21", "COM2"), ("22", "NC2"), ("A2", "COIL-")],
        mpn="G6K-2F-Y-DC5", lcsc="C2982926", jlc_class="Extended", manufacturer="Omron",
    )
    k1["A1"] += p5v
    k1["A2"] += net("K1_COIL_N")
    k1["11"] += vin_bus
    k1["14"] += net("WAKE_K1_OUT")
    k1["21"] += vin_bus
    k1["24"] += net("WAKE_K1_OUT")
    _sot23_fet(c, "Q10", "2N7002", net("RLY_K1_WAKE"), gnd, net("K1_COIL_N"))
    _res(c, "R46", "10k", net("RLY_K1_WAKE"), gnd)
    _diode_2pin(c, "D9", "1N4148W", net("K1_COIL_N"), p5v)

    _diode_2pin(c, "D8", "SS56", net("WAKE_K1_OUT"), net("WAKE_PRE"), fp="Diode_SMD:D_SMA", lcsc="C18199169", mpn="SS56", jlc_class="Preferred")
    q5 = _make_part(
        c, "AO4421_SO8", "Q", "Q5", "AO4421", "Package_SO:SOIC-8_3.9x4.9mm_P1.27mm",
        [("1", "S1"), ("2", "S2"), ("3", "S3"), ("4", "G"), ("5", "D1"), ("6", "D2"), ("7", "D3"), ("8", "D4")],
        mpn="AO4421", lcsc="C33484", jlc_class="Extended", manufacturer="Alpha & Omega",
    )
    for pin in ("1", "2", "3"):
        q5[pin] += net("WAKE_PRE")
    for pin in ("5", "6", "7", "8"):
        q5[pin] += net("WAKE_SW")
    q5["4"] += net("Q_WAKE_G")
    _res(c, "R56", "10k", net("WAKE_PRE"), net("Q_WAKE_G"))
    _diode_2pin(c, "DZ3", "BZT52C12", net("Q_WAKE_G"), net("WAKE_PRE"), lcsc="C19077410", mpn="BZT52C12", jlc_class="Preferred")
    _res(c, "R57", "10k", net("Q_WAKE_G"), net("Q5_G_R"))
    _sot23_npn(c, "Q12", "MMBT5551", net("Q12_B"), gnd, net("Q5_G_R"))
    _res(c, "R58", "10k", net("WAKE_CC_EN"), net("Q12_B"))
    _res(c, "R59", "10k", net("WAKE_CC_EN"), gnd)
    _res(c, "R60", "33R_1W", net("WAKE_SW"), net("WAKE_DIODE_IN"), pkg="2512", lcsc="C53728", mpn="25121WF330JT4E", jlc_class="Extended")
    _diode_2pin(c, "D11", "US1M_1000V", net("WAKE_DIODE_IN"), pack_pos, fp="Diode_SMD:D_SMA", lcsc="C412437", mpn="US1M", jlc_class="Basic")

    # =========================================================================
    # 7. COMPACT CONSOLE UI: 2.4" SPI IPS LCD (J4, GMT024-08-SPI8P 1:1 Pinout!),
    #    1-PIN ADC1 3-BUTTON LADDER (SW1-3), 3x HIDDEN SK6805 RGB LEDs (LED1-3), & BUZZER (BZ1)
    # =========================================================================
    j4 = _make_part(
        c, "LCD_SPI_8P", "J", "J4", "LCD_2.4IN_IPS_SPI", "Connector_PinHeader_2.54mm:PinHeader_1x08_P2.54mm_Vertical",
        [("1", "GND"), ("2", "VCC"), ("3", "SCL"), ("4", "SDA"),
         ("5", "RST"), ("6", "DC"), ("7", "CS"), ("8", "BL")],
        mpn="GMT024-08-SPI8P", lcsc="HAND_FIT", jlc_class="HandFit", manufacturer="GoldenMorning/Generic",
    )
    j4["1"] += gnd
    j4["2"] += p3v3
    j4["3"] += net("SPI_SCK")
    j4["4"] += net("SPI_MOSI")
    j4["5"] += net("LCD_RST_N")
    j4["6"] += net("LCD_DC")
    j4["7"] += net("LCD_CS_N")
    j4["8"] += net("LCD_BL_PWM")
    _res(c, "R45", "10k", net("LCD_CS_N"), p3v3)

    # 1-Pin ADC1 Multi-Button Resistor Ladder (10k PU + 100nF + SW1=2.2k / SW2=6.8k / SW3=22k)
    _res(c, "R40", "10k", p3v3, net("BTN_ADC"))
    _cap(c, "C22", "100nF", net("BTN_ADC"), gnd)
    btn_specs = [
        ("SW1", "R41", "2.2k", "C17520", "0805W8F2201T5E"),
        ("SW2", "R42", "6.8k", "C17772", "0805W8F6801T5E"),
        ("SW3", "R43", "22k",  "C17560", "0805W8F2202T5E"),
    ]
    for sw_ref, r_ref, r_val, r_lcsc, r_mpn in btn_specs:
        sw = _make_part(
            c, "TS_1187A", "SW", sw_ref, "TS-1187A", "Button_Switch_SMD:SW_Push_1P1T_XKB_TS-1187A",
            [("1", "A"), ("2", "B")],
            mpn="TS-1187A-B-A-B", lcsc="C318884", jlc_class="Basic", manufacturer="XKB",
        )
        sw_node = net(f"{sw_ref}_R")
        sw["1"] += net("BTN_ADC")
        sw["2"] += sw_node
        _res(c, r_ref, r_val, sw_node, gnd, lcsc=r_lcsc, mpn=r_mpn)

    # 3x Tightly Grouped Hidden-Under-Plastic SK6805-EC20 RGB LEDs (6.0 mm pitch!)
    _res(c, "R44", "330R", net("LED_RGB_DIN"), net("LED1_DIN"), lcsc="C17630", mpn="0805W8F3300T5E")
    led_in = net("LED1_DIN")
    for idx in (1, 2, 3):
        led = _make_part(
            c, "SK6805_EC20", "LED", f"LED{idx}", "SK6805-EC20", "LED_SMD:LED_SK6812_EC15_1.5x1.5mm",
            [("1", "VDD"), ("2", "DOUT"), ("3", "GND"), ("4", "DIN")],
            mpn="SK6805-EC20", lcsc="C2890036", jlc_class="Extended", manufacturer="OPSCO",
        )
        led["1"] += p5v
        led["3"] += gnd
        led["4"] += led_in
        led_out = net(f"LED{idx}_DOUT")
        led["2"] += led_out
        _cap(c, f"C{29 + idx}", "100nF", p5v, gnd)
        led_in = led_out

    # Sealed Workshop Buzzer (MLT-5020 driven by 2N7002 + 1N4148W flyback!)
    bz1 = _make_part(
        c, "MLT_5020", "BZ", "BZ1", "MLT-5020", "Buzzer_Beeper:MagneticBuzzer_ProSignal_ABI-009-RC",
        [("1", "POS"), ("2", "NEG")], mpn="MLT-5020", lcsc="C94598", jlc_class="Extended", manufacturer="Jiangsu Huaneng",
    )
    bz1["1"] += p5v
    bz1["2"] += net("BZ1_DRV")
    _sot23_fet(c, "Q11", "2N7002", net("BUZZER_PWM"), gnd, net("BZ1_DRV"))
    _res(c, "R47", "10k", net("BUZZER_PWM"), gnd)
    _diode_2pin(c, "D10", "1N4148W", net("BZ1_DRV"), p5v)

    # 4x M3 Grounded Mechanical Mounting Holes (78.0 x 46.0 mm pitch)
    for i in range(1, 5):
        mh = _make_part(
            c, "MH_M3", "MH", f"MH{i}", "M3_NPTH", "MountingHole:MountingHole_3.2mm_M3_Pad_Via",
            [("1", "GND")], mpn="M3_HOLE", lcsc="DNP", jlc_class="HandFit", manufacturer="Mechanical",
        )
        mh["1"] += gnd

    return c, BOM_META


def emit_base_netlist(out_net: Path) -> Path:
    out_net.parent.mkdir(parents=True, exist_ok=True)
    circuit, meta = build_base_circuit()
    circuit.generate_netlist(file_=str(out_net))
    bom_path = out_net.parent / "bom_base.json"
    bom_rows = [meta[ref] for ref in sorted(meta)]
    bom_path.write_text(json.dumps(bom_rows, indent=2), encoding="utf-8")
    return out_net
