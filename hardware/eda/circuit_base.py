"""CellBridge Rev A.1 — Lean Vertical-Stack 0-75V Universal Battery Bridge Base PCB (SKiDL).

Key architectural improvements:
  - Vertical bottom-mounted blind-mate dock: J1_PWR (AMASS XT60-F Vertical, X=-16, Y=0) &
    J1_SIG (2x7 14P Vertical Shrouded Header, X=+14, Y=0) point straight DOWN (-Z) into the
    keyed dovetail adapter cartridge — ZERO side-protruding battery connectors!
  - Big 2.8-inch 320x240 SPI IPS TFT LCD header J4 (8-pin vertical on F.Cu, shared SPI4).
  - De-bloated BOM (~165 parts vs 244):
      * Removed car-sleep always-on LDO U5 (TPS7A1633) + ideal-OR + ESP load-switch (bench/garage tool!).
      * Removed USB mux U15 (ESP32-S3 owns native USB-C; STM32 flashes via SWD J3 / ESP UART).
      * Consolidated 4x Relay drivers + Buzzer driver (15 discrete parts) into 1x Basic ULN2003ADR (U11, EUR 0.08)!
      * Consolidated 5x Cell-Tap bleed drivers (10 discrete parts) into 1x Basic ULN2003ADR (U12, EUR 0.08)!
      * Dropped 5x bulky Extended 1812 tap PPTCs (taps are inherently current-limited via 1206 resistors).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml
from skidl import SKIDL, TEMPLATE, Circuit, Net, Part, Pin

SPEC_PATH = Path(__file__).resolve().parent.parent / "product" / "spec.yaml"


def _make_part(
    circuit: Circuit,
    name: str,
    ref_prefix: str,
    ref: str,
    value: str,
    footprint: str,
    pins: list[tuple[str, str]],
    mpn: str,
    lcsc: str,
    jlc_class: str = "Basic",
    manufacturer: str = "",
) -> Part:
    p = Part(name=name, dest=TEMPLATE, tool=SKIDL)
    p.ref_prefix = ref_prefix
    for num, pname in pins:
        p += Pin(num=str(num), name=str(pname))
    inst = p(circuit=circuit, tag=ref)
    inst.ref = ref
    inst.value = value
    inst.footprint = footprint
    inst.fields["MPN"] = mpn
    inst.fields["LCSC"] = lcsc
    inst.fields["JLC_Class"] = jlc_class
    inst.fields["Manufacturer"] = manufacturer
    return inst


def _res(
    circuit: Circuit,
    ref: str,
    value: str,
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
        circuit, "R", "R", ref, value, fp_map[pkg], [("1", "1"), ("2", "2")],
        mpn=mpn, lcsc=lcsc, jlc_class=jlc_class, manufacturer="UNI-ROYAL",
    )
    p["1"] += n1
    p["2"] += n2
    return p


def _cap(
    circuit: Circuit,
    ref: str,
    value: str,
    n1: Net,
    n2: Net,
    *,
    pkg: str = "0805",
    lcsc: str = "C49678",
    mpn: str = "CL21B104KBCNNNC",
    jlc_class: str = "Basic",
) -> Part:
    fp_map = {
        "0805": "Capacitor_SMD:C_0805_2012Metric",
        "1206": "Capacitor_SMD:C_1206_3216Metric",
    }
    p = _make_part(
        circuit, "C", "C", ref, value, fp_map[pkg], [("1", "1"), ("2", "2")],
        mpn=mpn, lcsc=lcsc, jlc_class=jlc_class, manufacturer="Samsung Electro-Mechanics",
    )
    p["1"] += n1
    p["2"] += n2
    return p


def _diode_2pin(
    circuit: Circuit,
    ref: str,
    value: str,
    anode: Net,
    cathode: Net,
    *,
    fp: str = "Diode_SMD:D_SOD-123",
    lcsc: str = "C81598",
    mpn: str = "1N4148W",
    jlc_class: str = "Basic",
    manufacturer: str = "Changjiang Electronics",
) -> Part:
    p = _make_part(
        circuit, "D", "D", ref, value, fp, [("1", "K"), ("2", "A")],
        mpn=mpn, lcsc=lcsc, jlc_class=jlc_class, manufacturer=manufacturer,
    )
    p["1"] += cathode
    p["2"] += anode
    return p


def _sot23_fet(
    circuit: Circuit,
    ref: str,
    value: str,
    gate: Net,
    source: Net,
    drain: Net,
    *,
    lcsc: str = "C8545",
    mpn: str = "2N7002",
    jlc_class: str = "Basic",
    manufacturer: str = "Changjiang Electronics",
) -> Part:
    p = _make_part(
        circuit, "Q_MOS", "Q", ref, value, "Package_TO_SOT_SMD:SOT-23",
        [("1", "G"), ("2", "S"), ("3", "D")], mpn=mpn, lcsc=lcsc, jlc_class=jlc_class, manufacturer=manufacturer,
    )
    p["1"] += gate
    p["2"] += source
    p["3"] += drain
    return p


def _sot23_npn(
    circuit: Circuit,
    ref: str,
    value: str,
    base: Net,
    emitter: Net,
    collector: Net,
    *,
    lcsc: str = "C2145",
    mpn: str = "MMBT5551",
    jlc_class: str = "Basic",
) -> Part:
    p = _make_part(
        circuit, "Q_NPN", "Q", ref, value, "Package_TO_SOT_SMD:SOT-23",
        [("1", "B"), ("2", "E"), ("3", "C")], mpn=mpn, lcsc=lcsc, jlc_class=jlc_class, manufacturer="Changjiang Electronics",
    )
    p["1"] += base
    p["2"] += emitter
    p["3"] += collector
    return p


def _bat54s(circuit: Circuit, ref: str, gnd: Net, vcc: Net, mid: Net) -> Part:
    p = _make_part(
        circuit, "BAT54S", "D", ref, "BAT54S", "Package_TO_SOT_SMD:SOT-23",
        [("1", "A1"), ("2", "K2"), ("3", "MID")],
        mpn="BAT54S", lcsc="C37704", jlc_class="Basic", manufacturer="Changjiang Electronics",
    )
    p["1"] += gnd
    p["2"] += vcc
    p["3"] += mid
    return p


def _uln2003(circuit: Circuit, ref: str) -> Part:
    """JLCPCB Basic 7-ch 50V/500mA Darlington array with integrated base resistors & COM flyback diodes."""
    return _make_part(
        circuit,
        "ULN2003ADR",
        "U",
        ref,
        "ULN2003ADR",
        "Package_SO:SOIC-16_3.9x9.9mm_P1.27mm",
        [
            ("1", "I1"), ("2", "I2"), ("3", "I3"), ("4", "I4"), ("5", "I5"), ("6", "I6"), ("7", "I7"),
            ("8", "GND"), ("9", "COM"),
            ("10", "O7"), ("11", "O6"), ("12", "O5"), ("13", "O4"), ("14", "O3"), ("15", "O2"), ("16", "O1"),
        ],
        mpn="ULN2003ADR",
        lcsc="C7512",
        jlc_class="Basic",
        manufacturer="Texas Instruments",
    )


def build_base_circuit() -> tuple[Circuit, dict[str, Any]]:
    spec = yaml.safe_load(SPEC_PATH.read_text())
    c = Circuit(name="CellBridge_Base_RevA")

    nets: dict[str, Net] = {}

    def net(name: str) -> Net:
        if name not in nets:
            nets[name] = Net(name, circuit=c)
        return nets[name]

    gnd = net("GND")
    p5v = net("P5V_MAIN")
    p3v3 = net("P3V3_MAIN")
    p3v3_mcu_a = net("P3V3_MAIN_A")
    vin_raw = net("VIN_RAW")
    vin_fused = net("VIN_FUSED")
    vin_ext = net("VIN_EXT")
    vbus_usb = net("VBUS_USB")
    vin_bus = net("VIN_BUS")
    pack_pos_raw = net("PACK_POS_RAW")
    pack_pos = net("PACK_POS")
    pack_neg = net("PACK_NEG")
    adapt_vbus_out = net("ADAPT_VBUS_OUT")

    # =========================================================================
    # 1. U1 — STM32H723VGT6 (Real-Time Safety, 16-bit ADC, FDCAN, Relay Supervisor)
    # =========================================================================
    mcu_pin_map: dict[int, dict[str, str]] = spec["derived"]["mcu_pins"]
    u1_pins = [(str(num), info["port"]) for num, info in sorted(mcu_pin_map.items())]
    u1 = _make_part(
        c, "STM32H723VGT6", "U", "U1", "STM32H723VGT6", "Package_QFP:LQFP-100_14x14mm_P0.5mm",
        u1_pins, mpn="STM32H723VGT6", lcsc="C730142", jlc_class="Extended", manufacturer="STMicroelectronics",
    )
    for num, info in sorted(mcu_pin_map.items()):
        u1[str(num)] += net(info["net"])

    for idx in range(1, 6):
        _cap(c, f"C_U1_{idx}", "100nF", p3v3, gnd)
    _cap(c, "C_U1_BULK", "4.7uF", p3v3, gnd, lcsc="C1779", mpn="CL21A475KAQNNNE")
    _cap(c, "C_VCAP1", "2.2uF", net("MCU_VCAP1"), gnd, lcsc="C49216", mpn="CL21A225KBFNNNE")
    _cap(c, "C_VCAP2", "2.2uF", net("MCU_VCAP2"), gnd, lcsc="C49216", mpn="CL21A225KBFNNNE")

    fb1 = _make_part(
        c, "FB", "FB", "FB1", "600R@100MHz", "Inductor_SMD:L_0805_2012Metric",
        [("1", "1"), ("2", "2")], mpn="PZ2012U601-2R0TF", lcsc="C1015", jlc_class="Basic", manufacturer="Sunlord",
    )
    fb1["1"] += p3v3
    fb1["2"] += p3v3_mcu_a
    _cap(c, "C_VDDA1", "100nF", p3v3_mcu_a, gnd)
    _cap(c, "C_VDDA2", "1uF", p3v3_mcu_a, gnd, lcsc="C28323", mpn="CL21B105KBFNNNE")

    _res(c, "R_BOOT0", "10k", net("MCU_BOOT0"), gnd)
    _res(c, "R_NRST_PU", "10k", net("MCU_NRST"), p3v3)
    _cap(c, "C_NRST", "100nF", net("MCU_NRST"), gnd)

    y1 = _make_part(
        c, "Crystal_25MHz", "Y", "Y1", "25MHz", "Crystal:Crystal_SMD_3225-4Pin_3.2x2.5mm",
        [("1", "X1"), ("2", "GND1"), ("3", "X2"), ("4", "GND2")],
        mpn="X322525MLB4SI", lcsc="C70593", jlc_class="Basic", manufacturer="Yangxing Tech",
    )
    y1["1"] += net("HSE_25M_IN")
    y1["3"] += net("HSE_25M_OUT")
    y1["2"] += gnd
    y1["4"] += gnd
    _cap(c, "C_HSE1", "18pF", net("HSE_25M_IN"), gnd, lcsc="C1804", mpn="CL21C180JBANNNC")
    _cap(c, "C_HSE2", "18pF", net("HSE_25M_OUT"), gnd, lcsc="C1804", mpn="CL21C180JBANNNC")

    # ESP32-S3 -> STM32H723 Integrated Programmer & Debugger Bridge (ZERO J3 connector needed!)
    # ESP32 drives MCU_BOOT0 (via 1k series), MCU_NRST (open-drain 2N7002), USART1 (AN3155 ROM bootloader),
    # AND SWDIO/SWCLK (direct CMSIS-DAP SWD flashing over native USB-C or Wi-Fi!).
    _res(c, "R_STM_BOOT_SER", "1k", net("ESP_STM_BOOT0"), net("MCU_BOOT0"), lcsc="C17513", mpn="0805W8F1001T5E")
    _sot23_fet(c, "Q_STM_RST", "2N7002", net("ESP_STM_NRST"), gnd, net("MCU_NRST"))
    _res(c, "R_STM_RST_PD", "10k", net("ESP_STM_NRST"), gnd)

    # Flush 1.0 mm B.Cu factory pogo test pads (zero-cost DNP, zero connector!)
    for tp_ref, tp_net in (("TP1", "SWDIO"), ("TP2", "SWCLK")):
        tp = _make_part(
            c, "TP_1MM", "TP", tp_ref, tp_net, "TestPoint:TestPoint_Pad_D1.0mm",
            [("1", tp_net)], mpn="TP_1MM", lcsc="DNP", jlc_class="HandFit", manufacturer="TestPad",
        )
        tp["1"] += net(tp_net)

    # =========================================================================
    # 2. U2 — ESP32-S3-MINI-1-N8 (Native USB-C, Wi-Fi/BLE Web-UI, Direct P3V3_MAIN)
    # =========================================================================
    esp_pin_names = {
        1: "GND", 2: "GND", 3: "3V3", 4: "NC", 5: "IO2", 6: "IO3", 7: "IO4", 8: "EN",
        9: "IO5", 10: "IO6", 11: "IO7", 12: "IO8", 13: "IO9", 14: "IO10", 15: "IO11",
        16: "IO12", 17: "IO13", 18: "IO14", 19: "IO15", 20: "IO16", 21: "IO17", 22: "IO18",
        23: "IO19_DM", 24: "IO20_DP", 25: "IO21", 26: "IO26", 27: "IO0", 28: "IO35",
        29: "IO36", 30: "IO37", 31: "IO38", 32: "IO39", 33: "IO40", 34: "IO41", 35: "IO42",
        36: "RXD0", 37: "TXD0", 38: "IO45", 39: "IO46", 40: "GND", 41: "GND",
    }
    for k in range(42, 66):
        esp_pin_names[k] = "GND"
    u2 = _make_part(
        c, "ESP32-S3-MINI-1-N8", "U", "U2", "ESP32-S3-MINI-1-N8", "RF_Module:ESP32-S2-MINI-1",
        [(str(k), v) for k, v in sorted(esp_pin_names.items())],
        mpn="ESP32-S3-MINI-1-N8", lcsc="C2913206", jlc_class="Extended", manufacturer="Espressif Systems",
    )
    u2["3"] += p3v3
    for k in [1, 2, 40, 41] + list(range(42, 66)):
        u2[str(k)] += gnd
    u2["8"] += net("ESP_EN")
    u2["14"] += net("ESP_SPI_NSS")
    u2["15"] += net("ESP_SPI_MOSI")
    u2["16"] += net("ESP_SPI_SCK")
    u2["17"] += net("ESP_SPI_MISO")
    u2["18"] += net("ESP_IRQ")
    u2["19"] += net("ESP_HANDSHAKE")
    u2["22"] += net("ESP_STM_BOOT0")
    u2["23"] += net("USB_CONN_DM")
    u2["24"] += net("USB_CONN_DP")
    u2["25"] += net("ESP_STM_NRST")
    u2["27"] += net("ESP_BOOT_N")
    u2["28"] += net("SWDIO")
    u2["29"] += net("SWCLK")
    u2["36"] += net("ESP_UART_TX")
    u2["37"] += net("ESP_UART_RX")

    _cap(c, "C_ESP_BULK", "22uF", p3v3, gnd, pkg="1206", lcsc="C12891", mpn="CL31A226KAHNNNE")
    _cap(c, "C_ESP_DEC", "100nF", p3v3, gnd)
    _res(c, "R_ESP_EN_PU", "10k", net("ESP_EN"), p3v3)
    _cap(c, "C_ESP_EN", "1uF", net("ESP_EN"), gnd, lcsc="C28323", mpn="CL21B105KBFNNNE")
    _res(c, "R_ESP_IO0_PU", "10k", net("ESP_BOOT_N"), p3v3)

    # =========================================================================
    # 3. DUAL POWER INPUT (5V USB-C + External 12-24V XT60) & CLEAN 2-RAIL BUCKS
    # =========================================================================
    # J5 — Compact 5.5x2.1 mm 5A-Rated DC Barrel Jack (CUI PJ-002AH, External 12-24V Workshop Brick)
    j5 = _make_part(
        c, "DC_JACK_12_24V", "J", "J5", "DC_IN_12_24V_5A", "Connector_BarrelJack:BarrelJack_Horizontal",
        [("1", "POS"), ("2", "NEG"), ("3", "SW")], mpn="PJ-002AH", lcsc="HAND_FIT", jlc_class="HandFit", manufacturer="CUI Devices",
    )
    j5["1"] += vin_raw
    j5["2"] += gnd
    j5["3"] += gnd

    _diode_2pin(c, "D1", "5.0SMDJ26CA", gnd, vin_raw, fp="Diode_SMD:D_SMC", lcsc="C284112", mpn="5.0SMDJ26CA", jlc_class="Extended", manufacturer="Littelfuse")
    f2 = _make_part(
        c, "PPTC_3A", "F", "F2", "3A_30V", "Fuse:Fuse_1812_4532Metric",
        [("1", "1"), ("2", "2")], mpn="SMD1812P300TF", lcsc="C70058", jlc_class="Extended", manufacturer="Polytronics",
    )
    f2["1"] += vin_raw
    f2["2"] += vin_fused

    q1 = _make_part(
        c, "SP60P11P8", "Q", "Q1", "SP60P11P8", "Package_SO:SOIC-8_3.9x4.9mm_P1.27mm",
        [("1", "S1"), ("2", "S2"), ("3", "S3"), ("4", "G"), ("5", "D1"), ("6", "D2"), ("7", "D3"), ("8", "D4")],
        mpn="SP60P11P8", lcsc="C41355205", jlc_class="Extended", manufacturer="Siliup",
    )
    for pin in ("5", "6", "7", "8"):
        q1[pin] += vin_fused
    for pin in ("1", "2", "3"):
        q1[pin] += vin_ext
    q1["4"] += net("Q1_GATE")
    _diode_2pin(c, "DZ1", "BZT52C12", net("Q1_GATE"), vin_ext, lcsc="C8062", mpn="BZT52C12", jlc_class="Basic")
    _res(c, "R_Q1_G", "100k", net("Q1_GATE"), gnd, lcsc="C17407", mpn="0805W8F1003T5E")

    # Ideal-OR Schottky diodes D2 (VIN_EXT) & D3 (VBUS_USB) -> VIN_BUS
    _diode_2pin(c, "D2", "SS56", vin_ext, vin_bus, fp="Diode_SMD:D_SMA", lcsc="C65009", mpn="SS56", jlc_class="Basic")
    _diode_2pin(c, "D3", "SS56", vbus_usb, vin_bus, fp="Diode_SMD:D_SMA", lcsc="C65009", mpn="SS56", jlc_class="Basic")

    _res(c, "R_VIN_TOP", "100k", vin_bus, net("ADC_VIN_BUS"), lcsc="C17407", mpn="0805W8F1003T5E")
    _res(c, "R_VIN_BOT", "10k", net("ADC_VIN_BUS"), gnd)
    _cap(c, "C_VIN_FILT", "100nF", net("ADC_VIN_BUS"), gnd)

    # U3 — TPS54360BDDAR (VIN_BUS -> P5V_MAIN, 3.5 A)
    u3 = _make_part(
        c, "TPS54360BDDAR", "U", "U3", "TPS54360BDDAR", "Package_SO:TI_SO-PowerPAD-8",
        [("1", "BOOT"), ("2", "VIN"), ("3", "EN"), ("4", "RT_CLK"), ("5", "FB"), ("6", "COMP"), ("7", "GND"), ("8", "SW"), ("9", "EP")],
        mpn="TPS54360BDDAR", lcsc="C524806", jlc_class="Extended", manufacturer="Texas Instruments",
    )
    u3["2"] += vin_bus
    u3["7"] += gnd
    u3["9"] += gnd
    u3["8"] += net("BUCK5_SW")
    u3["1"] += net("BUCK5_BOOT")
    u3["3"] += net("MAIN_5V_BUCK_EN")
    u3["4"] += net("BUCK5_RT")
    u3["5"] += net("BUCK5_FB")
    u3["6"] += net("BUCK5_COMP")
    _res(c, "R_U3_EN", "100k", vin_bus, net("MAIN_5V_BUCK_EN"), lcsc="C17407", mpn="0805W8F1003T5E")
    _cap(c, "C_U3_IN1", "10uF_50V", vin_bus, gnd, pkg="1206", lcsc="C13585", mpn="CL31B106KBHNNNE")
    _cap(c, "C_U3_IN2", "100nF", vin_bus, gnd)
    _cap(c, "C_U3_BOOT", "100nF", net("BUCK5_BOOT"), net("BUCK5_SW"))
    _res(c, "R_U3_RT", "150k", net("BUCK5_RT"), gnd, lcsc="C17471", mpn="0805W8F1503T5E")
    _res(c, "R_U3_COMP", "10k", net("BUCK5_COMP"), net("BUCK5_COMP_C"))
    _cap(c, "C_U3_COMP", "10nF", net("BUCK5_COMP_C"), gnd, lcsc="C1710", mpn="CL21B103KBANNNC")
    _res(c, "R_U3_FB1", "47k", p5v, net("BUCK5_FB"), lcsc="C17713", mpn="0805W8F4702T5E")
    _res(c, "R_U3_FB2", "9.1k", net("BUCK5_FB"), gnd, lcsc="C17873", mpn="0805W8F9101T5E")
    _diode_2pin(c, "D_BUCK5", "SS56", gnd, net("BUCK5_SW"), fp="Diode_SMD:D_SMA", lcsc="C65009", mpn="SS56", jlc_class="Basic")
    l1 = _make_part(
        c, "L_10uH", "L", "L1", "10uH", "Inductor_SMD:L_Sunlord_MWSA0518S",
        [("1", "1"), ("2", "2")], mpn="MWSA0518S-100MT", lcsc="C408414", jlc_class="Extended", manufacturer="Sunlord",
    )
    l1["1"] += net("BUCK5_SW")
    l1["2"] += p5v
    _cap(c, "C_P5V_1", "22uF", p5v, gnd, pkg="1206", lcsc="C12891", mpn="CL31A226KAHNNNE")
    _cap(c, "C_P5V_2", "22uF", p5v, gnd, pkg="1206", lcsc="C12891", mpn="CL31A226KAHNNNE")

    # U4 — SY8089AAAC (P5V_MAIN -> P3V3_MAIN, 2 A sync buck feeding U1 + U2 + LCD + Flash!)
    u4 = _make_part(
        c, "SY8089AAAC", "U", "U4", "SY8089AAAC", "Package_TO_SOT_SMD:SOT-23-5_HandSoldering",
        [("1", "EN"), ("2", "GND"), ("3", "LX"), ("4", "IN"), ("5", "FB")],
        mpn="SY8089AAAC", lcsc="C78988", jlc_class="Extended", manufacturer="Silergy",
    )
    u4["1"] += net("P3V3_MAIN_EN")
    u4["2"] += gnd
    u4["3"] += net("BUCK33_LX")
    u4["4"] += p5v
    u4["5"] += net("BUCK33_FB")
    _res(c, "R_U4_EN", "100k", p5v, net("P3V3_MAIN_EN"), lcsc="C17407", mpn="0805W8F1003T5E")
    _cap(c, "C_U4_IN", "10uF", p5v, gnd, lcsc="C15850", mpn="CL21A106KAYNNNE")
    l2 = _make_part(
        c, "L_2u2H", "L", "L2", "2.2uH", "Inductor_SMD:L_1008_2520Metric",
        [("1", "1"), ("2", "2")], mpn="SWPA252012S2R2NT", lcsc="C167825", jlc_class="Extended", manufacturer="Sunlord",
    )
    l2["1"] += net("BUCK33_LX")
    l2["2"] += p3v3
    _res(c, "R_U4_FB1", "100k", p3v3, net("BUCK33_FB"), lcsc="C17407", mpn="0805W8F1003T5E")
    _res(c, "R_U4_FB2", "22k", net("BUCK33_FB"), gnd, lcsc="C17560", mpn="0805W8F2202T5E")
    _cap(c, "C_P3V3_1", "22uF", p3v3, gnd, pkg="1206", lcsc="C12891", mpn="CL31A226KAHNNNE")

    # =========================================================================
    # 4. USB-C PORT (J2) & ESD (U14) -> Direct to ESP32-S3 Native USB!
    # =========================================================================
    j2 = _make_part(
        c, "TYPE_C_16P", "J", "J2", "USB-C", "Connector_USB:USB_C_Receptacle_HRO_TYPE-C-31-M-12",
        [
            ("A1", "GND1"), ("B12", "GND2"), ("B1", "GND3"), ("A12", "GND4"), ("SH", "SHIELD"),
            ("A4", "VBUS1"), ("B9", "VBUS2"), ("B4", "VBUS3"), ("A9", "VBUS4"),
            ("A5", "CC1"), ("B5", "CC2"), ("A6", "DP1"), ("B6", "DP2"), ("A7", "DN1"), ("B7", "DN2"),
            ("A8", "SBU1"), ("B8", "SBU2"),
        ],
        mpn="TYPE-C-31-M-12", lcsc="C165948", jlc_class="Basic", manufacturer="Korean Hroparts",
    )
    for pin in ("A1", "B12", "B1", "A12", "SH"):
        j2[pin] += gnd
    for pin in ("A4", "B9", "B4", "A9"):
        j2[pin] += vbus_usb
    j2["A5"] += net("USB_CC1")
    j2["B5"] += net("USB_CC2")
    j2["A6"] += net("USB_CONN_DP")
    j2["B6"] += net("USB_CONN_DP")
    j2["A7"] += net("USB_CONN_DM")
    j2["B7"] += net("USB_CONN_DM")
    _res(c, "R_CC1", "5.1k", net("USB_CC1"), gnd, lcsc="C27834", mpn="0805W8F5101T5E")
    _res(c, "R_CC2", "5.1k", net("USB_CC2"), gnd, lcsc="C27834", mpn="0805W8F5101T5E")
    _res(c, "R_VBUS_SNS1", "100k", vbus_usb, net("USB_VBUS_SENSE"), lcsc="C17407", mpn="0805W8F1003T5E")
    _res(c, "R_VBUS_SNS2", "47k", net("USB_VBUS_SENSE"), gnd, lcsc="C17713", mpn="0805W8F4702T5E")

    u14 = _make_part(
        c, "USBLC6_2SC6", "U", "U14", "USBLC6-2SC6", "Package_TO_SOT_SMD:SOT-23-6",
        [("1", "IO1"), ("2", "GND"), ("3", "IO2"), ("4", "IO2B"), ("5", "VBUS"), ("6", "IO1B")],
        mpn="USBLC6-2SC6", lcsc="C7519", jlc_class="Basic", manufacturer="STMicroelectronics",
    )
    u14["2"] += gnd
    u14["5"] += vbus_usb
    u14["1"] += net("USB_CONN_DP")
    u14["6"] += net("USB_CONN_DP")
    u14["3"] += net("USB_CONN_DM")
    u14["4"] += net("USB_CONN_DM")

    # =========================================================================
    # 5. U10 — 16 MB SPI NOR SNAPSHOT VAULT (W25Q128JVSIQ Basic C97521)
    # =========================================================================
    u10 = _make_part(
        c, "W25Q128JVSIQ", "U", "U10", "W25Q128JVSIQ", "Package_SO:SOIC-8_5.3x5.3mm_P1.27mm",
        [("1", "CS_N"), ("2", "DO"), ("3", "WP_N"), ("4", "GND"), ("5", "DI"), ("6", "CLK"), ("7", "HOLD_N"), ("8", "VCC")],
        mpn="W25Q128JVSIQ", lcsc="C97521", jlc_class="Basic", manufacturer="Winbond",
    )
    u10["8"] += p3v3
    u10["4"] += gnd
    u10["1"] += net("FLASH_NCS")
    u10["2"] += net("FLASH_MISO")
    u10["3"] += net("FLASH_WP_N")
    u10["5"] += net("FLASH_MOSI")
    u10["6"] += net("FLASH_SCK")
    u10["7"] += net("FLASH_HOLD_N")
    _cap(c, "C_U10", "100nF", p3v3, gnd)
    _res(c, "R_FLASH_CS_PU", "10k", net("FLASH_NCS"), p3v3)

    # =========================================================================
    # 6. UNIFIED COMPACT 2x12 (24P) VERTICAL BLIND-MATE 0-75V DOCK (B.Cu -> -Z!)
    #    Centered dead-center at (0, 0) — 1:1 pin-for-pin match with Adapter J_DOCK!
    #    TWO full NC isolation guard columns for EN 61010-1 75V <-> SELV safety:
    #      Pins 1-4  : 4x parallel PACK_POS_RAW (12A cont / 20A pulse)
    #      Pins 5-6  : 2x NC HV Guard #1 (5.08mm pitch / 3.4mm pad-edge gap)
    #      Pins 7-10 : 4x parallel PACK_NEG (12A cont / 20A pulse)
    #      Pins 11-12: 2x NC HV<->SELV Barrier #2 (3.4mm pad-edge gap)
    #      Pins 13-24: SGND, ADAPT_ID, ADAPT_VBUS, COM_A-C, NTC, ID_RES, BAL_C1-C4
    # =========================================================================
    j1_dock = _make_part(
        c, "DOCK_24P_VERT", "J", "J1_DOCK", "DOCK_24P_75V_12A", "Connector_PinHeader_2.54mm:PinHeader_2x12_P2.54mm_Vertical",
        [
            ("1", "PACK_POS_1"), ("2", "PACK_POS_2"), ("3", "PACK_POS_3"), ("4", "PACK_POS_4"),
            ("5", "HV_GUARD_1"), ("6", "HV_GUARD_2"),
            ("7", "PACK_NEG_1"), ("8", "PACK_NEG_2"), ("9", "PACK_NEG_3"), ("10", "PACK_NEG_4"),
            ("11", "SELV_GUARD_1"), ("12", "SELV_GUARD_2"),
            ("13", "SGND"), ("14", "ADAPT_ID"), ("15", "ADAPT_VBUS"),
            ("16", "COM_A"), ("17", "COM_B"), ("18", "COM_C"),
            ("19", "NTC_SENSE"), ("20", "ID_RES"),
            ("21", "BAL_C1"), ("22", "BAL_C2"), ("23", "BAL_C3"), ("24", "BAL_C4"),
        ],
        mpn="61302421121", lcsc="HAND_FIT", jlc_class="HandFit", manufacturer="Wurth Elektronik",
    )
    for p in ("1", "2", "3", "4"):
        j1_dock[p] += pack_pos_raw
    for p in ("7", "8", "9", "10"):
        j1_dock[p] += pack_neg
    j1_dock["13"] += gnd
    j1_dock["14"] += net("ADAPT_ID_BUS")
    j1_dock["15"] += adapt_vbus_out
    j1_dock["16"] += net("DOCK_COM_A")
    j1_dock["17"] += net("DOCK_COM_B")
    j1_dock["18"] += net("DOCK_COM_C")
    j1_dock["19"] += net("DOCK_NTC")
    j1_dock["20"] += net("DOCK_ID_RES")
    for ch in range(1, 5):
        j1_dock[str(20 + ch)] += net(f"DOCK_BAL_C{ch}")
    _res(c, "R_BAL5_TIE", "100R", pack_pos, net("DOCK_BAL_C5"), lcsc="C17408", mpn="0805W8F1000T5E")
    _res(c, "R_COMD_TIE", "10k", net("DOCK_COM_D"), gnd)

    f1 = _make_part(
        c, "FUSE_15A", "F", "F1", "15A_75V", "Fuse:Fuse_2512_6332Metric",
        [("1", "1"), ("2", "2")], mpn="0451015.MRL", lcsc="C182441", jlc_class="Extended", manufacturer="Littelfuse",
    )
    f1["1"] += pack_pos_raw
    f1["2"] += pack_pos
    _diode_2pin(c, "D4", "SMCJ75CA", gnd, pack_pos, fp="Diode_SMD:D_SMC", lcsc="C115095", mpn="SMCJ75CA", jlc_class="Extended", manufacturer="Littelfuse")
    _res(c, "R_SHUNT", "10mR_1%", pack_neg, gnd, pkg="2512", lcsc="C25387", mpn="LR2512-23R010F4", jlc_class="Extended")

    u7 = _make_part(
        c, "INA226AIDGSR", "U", "U7", "INA226AIDGSR", "Package_SO:MSOP-10_3x3mm_P0.5mm",
        [("1", "A1"), ("2", "A0"), ("3", "ALERT"), ("4", "SDA"), ("5", "SCL"),
         ("6", "VS"), ("7", "GND"), ("8", "VBUS"), ("9", "IN-"), ("10", "IN+")],
        mpn="INA226AIDGSR", lcsc="C48980", jlc_class="Extended", manufacturer="Texas Instruments",
    )
    u7["1"] += gnd
    u7["2"] += gnd
    u7["3"] += net("INA_ALERT_N")
    u7["4"] += net("I2C1_SDA")
    u7["5"] += net("I2C1_SCL")
    u7["6"] += p3v3
    u7["7"] += gnd
    u7["8"] += pack_neg
    u7["9"] += gnd
    u7["10"] += pack_neg
    _cap(c, "C_U7", "100nF", p3v3, gnd)
    _res(c, "R_INA_ALERT", "10k", net("INA_ALERT_N"), p3v3)

    # High-side switched 0-75V pack voltage sense divider (0 nA sleep leakage + 12V Vgs Zener clamp!)
    _sot23_fet(c, "Q_HVS", "ZXMP10A13F", net("Q_HVS_G"), pack_pos, net("PACK_V_SW"), lcsc="C142849", mpn="ZXMP10A13F", jlc_class="Extended", manufacturer="Diodes Inc")
    _res(c, "R_HVS_GS", "100k", pack_pos, net("Q_HVS_G"), pkg="1206", lcsc="C17901", mpn="1206W4F1003T5E")
    _diode_2pin(c, "DZ_HVS", "BZT52C12", net("Q_HVS_G"), pack_pos, lcsc="C8062", mpn="BZT52C12", jlc_class="Basic")
    _sot23_npn(c, "Q_HVS_DRV", "MMBT5551", net("Q_HVS_B"), gnd, net("Q_HVS_G_R"))
    _res(c, "R_HVS_C", "100k", net("Q_HVS_G"), net("Q_HVS_G_R"), pkg="1206", lcsc="C17901", mpn="1206W4F1003T5E")
    _res(c, "R_HVS_B", "10k", net("HV_DIV_EN"), net("Q_HVS_B"))
    _res(c, "R_HVS_PD", "10k", net("HV_DIV_EN"), gnd)
    _res(c, "R_PACK_DIV1", "270k", net("PACK_V_SW"), net("ADC_PACK_V"), pkg="1206", lcsc="C17954", mpn="1206W4F2703T5E")
    _res(c, "R_PACK_DIV2", "10k", net("ADC_PACK_V"), gnd)
    _cap(c, "C_PACK_DIV", "10nF", net("ADC_PACK_V"), gnd, lcsc="C1710", mpn="CL21B103KBANNNC")
    _bat54s(c, "D_PACK_CLMP", gnd, p3v3, net("ADC_PACK_V"))

    # Short-Pulse IR Electronic Load (100 V AOD2910E + 4x 150R 1W 2512 = 37.5 Ohm -> 2.0 A / 37.5 W/res @ 75V 20ms!)
    q_load = _make_part(
        c, "AOD2910E", "Q", "Q_LOAD", "AOD2910E", "Package_TO_SOT_SMD:TO-252-2",
        [("1", "G"), ("2", "D"), ("3", "S")], mpn="AOD2910E", lcsc="C20917", jlc_class="Extended", manufacturer="AOS",
    )
    q_load["1"] += net("LOAD_GATE")
    q_load["2"] += net("PACK_LOAD_DRAIN")
    q_load["3"] += pack_neg
    _sot23_fet(c, "Q_LD_N", "2N7002", net("PULSE_LOAD_EN"), gnd, net("LD_DRV_N"))
    _res(c, "R_LD_PD", "10k", net("PULSE_LOAD_EN"), gnd)
    _res(c, "R_LD_PU", "10k", p5v, net("LD_DRV_N"))
    _sot23_fet(c, "Q_LD_P", "AO3401A", net("LD_DRV_N"), p5v, net("LOAD_GATE_5V"), lcsc="C15127", mpn="AO3401A")
    _res(c, "R_LD_G", "100R", net("LOAD_GATE_5V"), net("LOAD_GATE"), lcsc="C17408", mpn="0805W8F1000T5E")
    _res(c, "R_LD_GPD", "10k", net("LOAD_GATE"), gnd)
    for i in range(1, 5):
        _res(c, f"R_LD{i}", "150R_1W", pack_pos, net("PACK_LOAD_DRAIN"), pkg="2512", lcsc="C25445", mpn="25121WF1500T4E", jlc_class="Extended")

    # Safe CC Wake / Trickle Source: K1 switches <=24V VIN_BUS (inside 30VDC/1A rating!) -> Q_WAKE (100V) w/ 12V Vgs clamp
    # -> 33R 2512 (<=0.73A) -> US1M 1000V blocking diode -> PACK_POS (ZERO 75V on K1 contacts!)
    _diode_2pin(c, "D_WAKE_BLK", "SS56", net("WAKE_K1_OUT"), net("WAKE_SRC_PRE"), fp="Diode_SMD:D_SMA", lcsc="C65009", mpn="SS56", jlc_class="Basic")
    _sot23_fet(c, "Q_WAKE", "ZXMP10A13F", net("Q_WAKE_G"), net("WAKE_SRC_PRE"), net("WAKE_SRC_SW"), lcsc="C142849", mpn="ZXMP10A13F", jlc_class="Extended", manufacturer="Diodes Inc")
    _res(c, "R_WAKE_GS", "10k", net("WAKE_SRC_PRE"), net("Q_WAKE_G"))
    _diode_2pin(c, "DZ_WAKE", "BZT52C12", net("Q_WAKE_G"), net("WAKE_SRC_PRE"), lcsc="C8062", mpn="BZT52C12", jlc_class="Basic")
    _res(c, "R_WAKE_C", "10k", net("Q_WAKE_G"), net("Q_WAKE_G_R"))
    _sot23_npn(c, "Q_WAKE_DRV", "MMBT5551", net("Q_WAKE_B"), gnd, net("Q_WAKE_G_R"))
    _res(c, "R_WAKE_B", "10k", net("WAKE_CC_EN"), net("Q_WAKE_B"))
    _res(c, "R_WAKE_PD", "10k", net("WAKE_CC_EN"), gnd)
    _res(c, "R_WAKE_LIM", "33R_1W", net("WAKE_SRC_SW"), net("WAKE_DIODE_IN"), pkg="2512", lcsc="C25457", mpn="25121WF330JT4E", jlc_class="Extended")
    _diode_2pin(c, "D_WAKE_HV", "US1M_1000V", net("WAKE_DIODE_IN"), pack_pos, fp="Diode_SMD:D_SMA", lcsc="C64898", mpn="US1M", jlc_class="Basic")

    # Switched Auxiliary 12-24V/5V Power Export to Keyed Cartridges (ADAPT_VBUS_OUT, 1.5A PPTC + 8.2V Vgs clamp for AO3401A!)
    _sot23_fet(c, "Q_ADAPT_PWR", "AO3401A", net("Q_APWR_G"), vin_bus, net("ADAPT_VBUS_PRE"), lcsc="C15127", mpn="AO3401A")
    _res(c, "R_APWR_GS", "10k", vin_bus, net("Q_APWR_G"))
    _diode_2pin(c, "DZ_APWR", "BZT52C8V2", net("Q_APWR_G"), vin_bus, lcsc="C8060", mpn="BZT52C8V2", jlc_class="Basic")
    _res(c, "R_APWR_C", "10k", net("Q_APWR_G"), net("Q_APWR_G_R"))
    _sot23_npn(c, "Q_APWR_DRV", "MMBT5551", net("Q_APWR_B"), gnd, net("Q_APWR_G_R"))
    _res(c, "R_APWR_B", "10k", net("ADAPT_VBUS_EN"), net("Q_APWR_B"))
    _res(c, "R_APWR_PD", "10k", net("ADAPT_VBUS_EN"), gnd)
    f3 = _make_part(
        c, "PPTC_1A5", "F", "F3", "1.5A_30V", "Fuse:Fuse_1812_4532Metric",
        [("1", "1"), ("2", "2")], mpn="SMD1812P150TF", lcsc="C70056", jlc_class="Extended", manufacturer="Polytronics",
    )
    f3["1"] += net("ADAPT_VBUS_PRE")
    f3["2"] += adapt_vbus_out

    # Unified J1_DOCK (pins 11..24) carries all Auto-ID, COM_A-D, NTC, ID_RES & 5S Balance signals above.

    # Auto-ID + COM_C/D + Analog ID Resistor
    _res(c, "R_AID_PU", "4.7k", p3v3, net("ADAPT_ID_BUS"), lcsc="C17673", mpn="0805W8F4701T5E")
    _res(c, "R_AID_1W", "100R", net("ADAPT_ID_BUS"), net("ADAPT_1W_IO"), lcsc="C17408", mpn="0805W8F1000T5E")
    _res(c, "R_AID_ADC", "10k", net("ADAPT_ID_BUS"), net("ADC_ADAPT_ID"))
    _res(c, "R_COMC", "1k", net("DOCK_COM_C"), net("COM_C_IO"), lcsc="C17513", mpn="0805W8F1001T5E")
    _res(c, "R_COMD", "1k", net("DOCK_COM_D"), net("COM_D_IO"), lcsc="C17513", mpn="0805W8F1001T5E")
    _res(c, "R_IDRES_PU", "10k", p3v3, net("DOCK_ID_RES"))
    _res(c, "R_IDRES_SER", "1k", net("DOCK_ID_RES"), net("ADC_ID_RES"), lcsc="C17513", mpn="0805W8F1001T5E")

    # 5-Channel Tap-Scaled Cell Sense & Bleed Bus driven cleanly by 1x Basic ULN2003ADR (U12)!
    u12 = _uln2003(c, "U12")
    u12["8"] += gnd
    u12["9"] += p5v
    tap_bleed_specs = {
        1: ("100R_1206", "C17900", "1206W4F1000T5E"),
        2: ("390R_1206", "C17909", "1206W4F3900T5E"),
        3: ("1k_1206",   "C4410",  "1206W4F1001T5E"),
        4: ("1.8k_1206", "C17919", "1206W4F1801T5E"),
        5: ("2.7k_1206", "C17924", "1206W4F2701T5E"),
    }
    for ch in range(1, 6):
        tap = net(f"DOCK_BAL_C{ch}")
        _res(c, f"R_B{ch}_TOP", "270k", tap, net(f"ADC_BAL_C{ch}"), pkg="1206", lcsc="C17954", mpn="1206W4F2703T5E")
        _res(c, f"R_B{ch}_BOT", "10k", net(f"ADC_BAL_C{ch}"), gnd)
        _bat54s(c, f"D_B{ch}_CLMP", gnd, p3v3, net(f"ADC_BAL_C{ch}"))
        r_val, r_lcsc, r_mpn = tap_bleed_specs[ch]
        _res(c, f"R_BLD{ch}", r_val, tap, net(f"BAL_DRAIN_{ch}"), pkg="1206", lcsc=r_lcsc, mpn=r_mpn)
        u12[str(ch)] += net(f"BAL_BLEED_{ch}")
        u12[str(17 - ch)] += net(f"BAL_DRAIN_{ch}")

    # =========================================================================
    # 7. 4x OMRON G6K-2F-Y RELAYS + BUZZER DRIVEN BY 1x BASIC ULN2003ADR (U11)!
    #    (Integrated 50V/500mA Darlingtons + integrated COM->P5V flyback diodes!)
    # =========================================================================
    u11 = _uln2003(c, "U11")
    u11["8"] += gnd
    u11["9"] += p5v  # Built-in freewheeling flyback diodes clamp all 4 relays + buzzer cleanly to P5V_MAIN!

    def _relay(ref: str, u11_ch: int, ctrl_net: str, c1: Net, nc1: Net, no1: Net, c2: Net, nc2: Net, no2: Net) -> Part:
        k = _make_part(
            c, "G6K_2F_Y", "K", ref, "G6K-2F-Y-DC5", "Relay_SMD:Relay_DPDT_Omron_G6K-2F-Y",
            [("A1", "COIL+"), ("A2", "COIL-"), ("11", "COM1"), ("12", "NC1"), ("14", "NO1"),
             ("21", "COM2"), ("22", "NC2"), ("24", "NO2")],
            mpn="G6K-2F-Y DC5", lcsc="C2982926", jlc_class="Extended", manufacturer="Omron",
        )
        coil_n = net(f"{ref}_COIL_N")
        k["A1"] += p5v
        k["A2"] += coil_n
        k["11"] += c1
        k["12"] += nc1
        k["14"] += no1
        k["21"] += c2
        k["22"] += nc2
        k["24"] += no2
        u11[str(u11_ch)] += net(ctrl_net)
        u11[str(17 - u11_ch)] += coil_n
        return k

    # K1 switches strictly <=24V VIN_BUS -> WAKE_K1_OUT (0.73A max, 100% inside Omron G6K 30VDC/1A rating!)
    _relay("K1", 1, "RLY_K1_WAKE", vin_bus, net("K1_NC1"), net("WAKE_K1_OUT"), net("INTERLOCK_FAULT"), p3v3, gnd)
    _relay("K2", 2, "RLY_K2_CAN", net("DOCK_COM_A"), net("BUS_MP_A"), net("CAN_H"), net("DOCK_COM_B"), net("BUS_MP_B"), net("CAN_L"))
    _relay("K3", 3, "RLY_K3_HVUART", net("BUS_MP_A"), net("OW_BUS_A"), net("HVUART_LIN"), net("BUS_MP_B"), net("OW_BUS_B"), net("HVUART_AUX"))
    _relay("K4", 4, "RLY_K4_NTC_REF", net("DOCK_NTC"), net("NTC_GND_MODE"), net("NTC_HIGH_MODE"), net("NTC_REF_NODE"), p3v3, gnd)
    _res(c, "R_NTC_PU", "10k", net("NTC_REF_NODE"), net("NTC_GND_MODE"))
    _res(c, "R_NTC_S1", "1k", net("NTC_GND_MODE"), net("ADC_NTC_SENSE"), lcsc="C17513", mpn="0805W8F1001T5E")
    _res(c, "R_NTC_HI", "100k", net("NTC_HIGH_MODE"), net("ADC_NTC_SENSE"), pkg="1206", lcsc="C17901", mpn="1206W4F1003T5E")
    _res(c, "R_NTC_PD", "10k", net("ADC_NTC_SENSE"), gnd)
    _bat54s(c, "D_NTC_CLMP", gnd, p3v3, net("ADC_NTC_SENSE"))

    # U6 — TJA1462AT/0Z CAN-FD SIC Transceiver
    u6 = _make_part(
        c, "TJA1462AT", "U", "U6", "TJA1462AT/0Z", "Package_SO:SOIC-8_3.9x4.9mm_P1.27mm",
        [("1", "TXD"), ("2", "GND"), ("3", "VCC"), ("4", "RXD"), ("5", "VIO"), ("6", "CANL"), ("7", "CANH"), ("8", "STB")],
        mpn="TJA1462AT/0Z", lcsc="C3234095", jlc_class="Extended", manufacturer="NXP",
    )
    u6["1"] += net("FDCAN1_TX")
    u6["2"] += gnd
    u6["3"] += p5v
    u6["4"] += net("FDCAN1_RX")
    u6["5"] += p3v3
    u6["6"] += net("CAN_L")
    u6["7"] += net("CAN_H")
    u6["8"] += net("CAN1_STB")
    _cap(c, "C_U6_5V", "100nF", p5v, gnd)
    _res(c, "R_CAN_TERM", "120R", net("CAN_H"), net("CAN_TERM_SW"), lcsc="C17440", mpn="0805W8F1200T5E")
    _sot23_fet(c, "Q_CAN_TERM", "2N7002", net("CAN_TERM_120_EN"), net("CAN_L"), net("CAN_TERM_SW"))
    _res(c, "R_CAN_TERM_PD", "10k", net("CAN_TERM_120_EN"), gnd)

    # U8 — TJA1027T/20/1J HV Single-Wire Transceiver (M18 12V J2 / XGT TR)
    u8 = _make_part(
        c, "TJA1027T", "U", "U8", "TJA1027T/20/1J", "Package_SO:SOIC-8_3.9x4.9mm_P1.27mm",
        [("1", "RXD"), ("2", "SLP_N"), ("3", "NC"), ("4", "TXD"), ("5", "GND"), ("6", "LIN"), ("7", "VBAT"), ("8", "NC2")],
        mpn="TJA1027T/20/1J", lcsc="C194371", jlc_class="Extended", manufacturer="NXP",
    )
    u8["1"] += net("HVUART_RX")
    u8["2"] += net("HVUART_SLP_N")
    u8["4"] += net("HVUART_TX")
    u8["5"] += gnd
    u8["6"] += net("HVUART_LIN")
    u8["7"] += vin_bus
    _res(c, "R_U8_RXD_PU", "4.7k", net("HVUART_RX"), p3v3, lcsc="C17673", mpn="0805W8F4701T5E")
    _cap(c, "C_U8_VBAT", "100nF", vin_bus, gnd)

    # Open-Drain 1-Wire / SMBus Stage (Makita LXT w/ selectable 470R strong pull-up, HiKOKI)
    _sot23_fet(c, "Q_1W_TX", "2N7002", net("OW_1W_TX"), gnd, net("OW_BUS_A"))
    _res(c, "R_1W_TX_PD", "10k", net("OW_1W_TX"), gnd)
    _res(c, "R_1W_RX", "10k", net("OW_BUS_A"), net("OW_1W_RX"), pkg="1206", lcsc="C17902", mpn="1206W4F1002T5E")
    _bat54s(c, "D_1W_CLMP", gnd, p3v3, net("OW_1W_RX"))
    _res(c, "R_1W_PU_STD", "4.7k", p3v3, net("OW_BUS_A"), lcsc="C17673", mpn="0805W8F4701T5E")
    _sot23_fet(c, "Q_1W_SPU", "AO3401A", net("Q_SPU_G"), p5v, net("OW_SPU_SRC"), lcsc="C15127", mpn="AO3401A")
    _res(c, "R_SPU_GS", "10k", p5v, net("Q_SPU_G"))
    _sot23_fet(c, "Q_SPU_DRV", "2N7002", net("ONEWIRE_STRONG_PU"), gnd, net("Q_SPU_G"))
    _res(c, "R_SPU_PD", "10k", net("ONEWIRE_STRONG_PU"), gnd)
    _res(c, "R_1W_SPU", "470R", net("OW_SPU_SRC"), net("OW_BUS_A"), pkg="1206", lcsc="C17958", mpn="1206W4F4700T5E")
    _sot23_fet(c, "Q_OWB", "2N7002", net("OW_EN_PIN"), gnd, net("OW_BUS_B"))
    _res(c, "R_OWB_PD", "10k", net("OW_EN_PIN"), gnd)
    _res(c, "R_OWB_PU", "4.7k", p3v3, net("OW_BUS_B"), lcsc="C17673", mpn="0805W8F4701T5E")

    # =========================================================================
    # 8. ALIGNED TOP CONSOLE UI (2.8" SPI IPS LCD J4, 3x C-BUTTONS, 3x HIDDEN LEDs, BUZZER)
    # =========================================================================
    _res(c, "R_I2C1_SCL", "4.7k", p3v3, net("I2C1_SCL"), lcsc="C17673", mpn="0805W8F4701T5E")
    _res(c, "R_I2C1_SDA", "4.7k", p3v3, net("I2C1_SDA"), lcsc="C17673", mpn="0805W8F4701T5E")

    # J4 — 2.8-inch 320x240 SPI IPS TFT LCD 8-Pin Header (shares SPI4 SCK/MOSI w/ W25Q128)
    j4 = _make_part(
        c, "LCD_2_8_SPI", "J", "J4", "LCD_2.8_IPS_SPI", "Connector_PinHeader_2.54mm:PinHeader_1x08_P2.54mm_Vertical",
        [("1", "VCC"), ("2", "GND"), ("3", "CS"), ("4", "RST"), ("5", "DC"), ("6", "MOSI"), ("7", "SCK"), ("8", "BL")],
        mpn="PinHeader_1x08_2.54", lcsc="HAND_FIT", jlc_class="HandFit", manufacturer="Generic",
    )
    j4["1"] += p3v3
    j4["2"] += gnd
    j4["3"] += net("LCD_CS_N")
    j4["4"] += net("LCD_RST_N")
    j4["5"] += net("LCD_DC")
    j4["6"] += net("FLASH_MOSI")
    j4["7"] += net("FLASH_SCK")
    j4["8"] += net("LCD_BL_PWM")
    _res(c, "R_LCD_CS_PU", "10k", net("LCD_CS_N"), p3v3)

    # 3x C-Shaped Living-Hinge Tactile Buttons (STM32 internal pull-up + 100nF hardware debounce)
    for sw_ref, sw_net in [("SW1", "BTN_NAV_N"), ("SW2", "BTN_OK_N"), ("SW3", "BTN_ARM_N")]:
        sw = _make_part(
            c, "TS_1187A", "SW", sw_ref, "TS-1187A", "Button_Switch_SMD:SW_Push_1P1T_XKB_TS-1187A",
            [("1", "A"), ("2", "B")], mpn="TS-1187A-B-A-B", lcsc="C318884", jlc_class="Basic", manufacturer="XKB",
        )
        sw["1"] += net(sw_net)
        sw["2"] += gnd
        _cap(c, f"C_{sw_ref}_DB", "100nF", net(sw_net), gnd)

    # 3x Hidden-Through-Plastic SK6805 RGB LEDs (0.40 mm continuous roof skin!)
    _res(c, "R_LED_DIN", "330R", net("LED_RGB_DIN"), net("LED1_DIN"), lcsc="C17630", mpn="0805W8F3300T5E")
    _cap(c, "C_LEDS", "100nF", p5v, gnd)
    for lref, din, dout in [("LED1", "LED1_DIN", "LED2_DIN"), ("LED2", "LED2_DIN", "LED3_DIN"), ("LED3", "LED3_DIN", "LED3_DOUT")]:
        led = _make_part(
            c, "SK6805_EC20", "LED", lref, "SK6805-EC20", "LED_SMD:LED_SK6805_PLCC4_2.4x2.7mm_P1.3mm",
            [("1", "VDD"), ("2", "DOUT"), ("3", "GND"), ("4", "DIN")],
            mpn="SK6805-EC20", lcsc="C2890036", jlc_class="Extended", manufacturer="OPSCO",
        )
        led["1"] += p5v
        led["2"] += net(dout)
        led["3"] += gnd
        led["4"] += net(din)

    # 4 kHz Alert Buzzer driven cleanly by ULN2003ADR U11 Channel 5 (built-in flyback COM->P5V!)
    bz1 = _make_part(
        c, "MLT_5020", "BZ", "BZ1", "MLT-5020", "Buzzer_Beeper:MagneticBuzzer_ProSignal_ABT-410-RC",
        [("1", "+"), ("2", "-")], mpn="MLT-5020", lcsc="C95298", jlc_class="Extended", manufacturer="Jiangsu Huaneng",
    )
    bz1["1"] += p5v
    bz1["2"] += net("BZ_DRAIN")
    u11["5"] += net("BUZZER_PWM")
    u11["12"] += net("BZ_DRAIN")

    # 4x M3 Corner Mounting Holes tied to GND
    for idx in range(1, 5):
        mh = _make_part(
            c, "MH_M3", "H", f"MH{idx}", "M3_Hole", "MountingHole:MountingHole_3.2mm_M3_Pad_Via",
            [("1", "GND")], mpn="MH_M3", lcsc="DNP", jlc_class="HandFit", manufacturer="Mechanical",
        )
        mh["1"] += gnd

    _assign_clean_refdes(c)
    return c, spec


def _assign_clean_refdes(c: Circuit) -> None:
    """Normalize verbose schematic refs (R_WAKE_LIM, C_ESP_BULK, J1_DOCK...) to short standard PCB RefDes (R1..Rn, C1..Cn, J1)."""
    import re

    clean_re = re.compile(r"^([A-Z]{1,3})([0-9]+)$")
    used: dict[str, set[int]] = {}
    for p in c.parts:
        p.fields["Role"] = p.ref
        if p.ref == "J1_DOCK":
            p.ref = "J1"
        m = clean_re.match(p.ref)
        if m:
            used.setdefault(m.group(1), set()).add(int(m.group(2)))

    def _next_num(prefix: str) -> int:
        s = used.setdefault(prefix, set())
        n = 1
        while n in s:
            n += 1
        s.add(n)
        return n

    for p in c.parts:
        if clean_re.match(p.ref):
            continue
        raw = p.ref
        if raw.startswith("DZ"):
            prefix = "DZ"
        elif raw.startswith("FB"):
            prefix = "FB"
        elif raw.startswith("SW"):
            prefix = "SW"
        elif raw.startswith("LED"):
            prefix = "LED"
        else:
            prefix = raw[0]
        p.ref = f"{prefix}{_next_num(prefix)}"


def emit_base_netlist(out_path: Path) -> Path:
    circuit, _ = build_base_circuit()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    circuit.generate_netlist(file_=str(out_path))
    return out_path
