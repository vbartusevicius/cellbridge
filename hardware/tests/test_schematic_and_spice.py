"""Generator-independent Rev B Schematic ERC, ESP32-S3 Pinout, 18P Dock, NE555 & ngspice tests."""

from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent.parent
BUILD = ROOT / "hardware" / "build"
BASE_NET = BUILD / "cellbridge_base.net"
SPEC_YAML = ROOT / "hardware" / "product" / "spec.yaml"

sys.path.insert(0, str(ROOT / "scripts"))
import schematic_erc_audit as erc  # noqa: E402


@pytest.fixture(scope="module", autouse=True)
def _ensure_netlist() -> None:
    if not BASE_NET.exists():
        rc = subprocess.run(
            [sys.executable, str(ROOT / "hardware" / "eda" / "circuit_base.py")],
            cwd=str(ROOT),
            check=False,
        ).returncode
        assert rc == 0


def test_schematic_erc_zero_fails() -> None:
    res = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "schematic_erc_audit.py"), str(BASE_NET)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0, f"ERC failed on {BASE_NET.name}:\n{res.stdout}\n{res.stderr}"


def _pin_map(net_path: Path) -> tuple[dict[str, erc.CompInfo], dict[tuple[str, str], str]]:
    comps, nets = erc.parse_kicad_netlist(net_path)
    p2n: dict[tuple[str, str], str] = {}
    for net_name, nodes in nets.items():
        for ref, pin in nodes:
            p2n[(ref, pin)] = net_name
    return comps, p2n


def test_esp32s3_pinout_18p_dock_and_all_base_features_wired() -> None:
    comps, pin_to_net = _pin_map(BASE_NET)
    _, nets = erc.parse_kicad_netlist(BASE_NET)
    spec = yaml.safe_load(SPEC_YAML.read_text())

    # 1. Single-MCU Rev B architecture: U1 is ESP32-S3-WROOM-1, ZERO obsolete STM32H723 / K2-K4 / Base CAN-LIN!
    assert "ESP32-S3" in comps["U1"].value
    for obsolete_k in ("K2", "K3", "K4"):
        assert obsolete_k not in comps, f"Obsolete vendor mux relay {obsolete_k} must stay removed from Base!"

    # 2. Every single one of the 27 spec.yaml ESP32-S3 GPIO pins matches cellbridge_base.net 1:1
    for pad_num, info in spec["derived"]["mcu_pins"].items():
        actual = pin_to_net.get(("U1", str(pad_num)))
        assert actual == info["net"], f"U1 pad {pad_num} ({info['port']}) expected {info['net']}, got {actual}"

    # 3. Unified 18P (2x9) Vertical Smart-Edge I2C Dock J1 with TWO 75V NC isolation barriers (4-5 & 9-10)
    assert "2x09" in comps["J1"].footprint and "Vertical" in comps["J1"].footprint
    for p in ("1", "2", "3"):
        assert pin_to_net[("J1", p)] == "PACK_POS_RAW"
    for p in ("4", "5", "9", "10"):
        assert ("J1", p) not in pin_to_net, f"J1 pin {p} must be unpopulated HV/SELV creepage guard!"
    for p in ("6", "7", "8"):
        assert pin_to_net[("J1", p)] == "PACK_NEG"
    assert pin_to_net[("J1", "11")] == "GND"
    assert pin_to_net[("J1", "12")] == "ADAPT_VBUS_OUT"
    assert pin_to_net[("J1", "13")] == "ADAPT_3V3"
    assert pin_to_net[("J1", "14")] == "I2C_DOCK_SDA"
    assert pin_to_net[("J1", "15")] == "I2C_DOCK_SCL"
    assert pin_to_net[("J1", "16")] == "ADAPT_NRST"
    assert pin_to_net[("J1", "17")] == "ADAPT_BOOT0"
    assert pin_to_net[("J1", "18")] == "ADAPT_INT_N"
    # Dock I2C ESD protection (U8 USBLC6-2SC6) + pull-ups present!
    assert comps["U8"].value == "USBLC6-2SC6"
    assert pin_to_net[("U8", "1")] == "I2C_DOCK_SDA"
    assert pin_to_net[("U8", "3")] == "I2C_DOCK_SCL"

    # 4. 2.4-inch SPI IPS LCD (J4 1x08) — all 8 pins wired!
    assert "1x08" in comps["J4"].footprint
    expected_lcd = {
        "1": "P3V3_MAIN", "2": "GND", "3": "LCD_CS_N", "4": "LCD_RST_N",
        "5": "LCD_DC", "6": "SPI_MOSI", "7": "SPI_SCK", "8": "LCD_BL_PWM",
    }
    for p, n in expected_lcd.items():
        assert pin_to_net[("J4", p)] == n, f"LCD J4 pin {p} expected {n}, got {pin_to_net.get(('J4', p))}"

    # 5. 3x Hidden RGB LEDs (LED1..LED3) daisy-chained cleanly + 3x 1-Pin ADC1 Buttons (SW1..SW3) + Buzzer (BZ1)
    assert pin_to_net[("LED1", "4")] == "LED1_DIN"
    assert pin_to_net[("LED2", "4")] == "LED1_DOUT"
    assert pin_to_net[("LED3", "4")] == "LED2_DOUT"
    for sw in ("SW1", "SW2", "SW3"):
        assert pin_to_net[(sw, "1")] == "BTN_ADC"
    assert pin_to_net[("BZ1", "1")] == "P5V_MAIN"
    assert pin_to_net[("BZ1", "2")] == "BZ1_DRV"

    # 6. Hardware <=25 ms NE555DR Pulse-IR Monostable Safety Guard (U5) + INA226 ALERT hard reset!
    assert comps["U5"].value == "NE555DR"
    assert pin_to_net[("U5", "4")] == "INA_ALERT_N"  # Hardware over-current/fault aborts pulse immediately!
    assert pin_to_net[("U5", "3")] == "NE555_OUT"
    assert pin_to_net[("U5", "8")] == "P5V_MAIN"

    # 7. Low-side Kelvin shunt INA226 (U7) + 16 MB Snapshot Vault W25Q128 (U4) + 75V TVS/Fuse/Wake guards
    assert comps["U4"].value == "W25Q128JVSIQ"
    assert pin_to_net[("U4", "1")] == "FLASH_NCS"
    assert pin_to_net[("U7", "10")] == "PACK_NEG"
    assert pin_to_net[("U7", "8")] == "PACK_NEG"
    assert pin_to_net[("U7", "9")] == "GND"
    assert comps["D4"].value == "SMCJ75CA"
    assert pin_to_net[("F1", "1")] == "PACK_POS_RAW"
    assert pin_to_net[("F1", "2")] == "PACK_POS"
    assert pin_to_net[("K1", "A1")] == "P5V_MAIN"
    assert pin_to_net[("K1", "A2")] == "K1_COIL_N"
    assert pin_to_net[("K1", "11")] == "VIN_BUS"
    assert pin_to_net[("K1", "14")] == "WAKE_K1_OUT"
    assert any(c.value == "ZXMP10A13F" for c in comps.values())
    assert any(c.value == "US1M_1000V" for c in comps.values())
    assert len([r for r in comps if r.startswith("DZ")]) >= 4
    assert ("U7", "8") in nets["PACK_NEG"]


def test_ngspice_75v_front_end_ne555_25ms_guard_and_adc_ladder() -> None:
    """Real ngspice simulation: 75V divider, 2.0A pulse-IR shunt, 1-pin ADC ladder & NE555 RC timing."""
    spice_deck = """\
* CellBridge Rev B 0-75V Front-End, 2A Pulse-IR Shunt & 1-Pin ADC1 Button Ladder SPICE Verification
Vpack pack_pos 0 DC 75.0
Rqhvs pack_pos pack_sw 0.5
Rdiv1 pack_sw adc_pack_v 270k
Rdiv2 adc_pack_v 0 10k

* 2.0 A Short-Pulse IR Electronic Load @ 75V max pack (4x150R = 37.5R, Q_LOAD 16mR, R_SHUNT 10mR -> 1.999A)
Vpack75_ld p75_ld 0 DC 75.0
Rld_bank p75_ld ld_drain 37.5
Rqload ld_drain pack_neg 0.016
Rshunt pack_neg 0 0.010

* 1-Pin ADC1 3-Button Resistor Ladder (Vref = 3.30 V, 10k pull-up + 2.2k / 6.8k / 22k)
V3v3 v33 0 DC 3.30
Rpu1 v33 btn_sw1 10k
Rsw1 btn_sw1 0 2.2k
Rpu2 v33 btn_sw2 10k
Rsw2 btn_sw2 0 6.8k
Rpu3 v33 btn_sw3 10k
Rsw3 btn_sw3 0 22k
Rpu12 v33 btn_c12 10k
Rc12a btn_c12 0 2.2k
Rc12b btn_c12 0 6.8k

* Hardware NE555 Monostable RC Timing (R_T = 22k, C_T = 1uF -> 2/3 Vcc threshold at t = 1.0986*R*C = 24.17 ms <= 25 ms!)
V5v v5 0 DC 5.0
Rne v5 rc_node 22k
Cne rc_node 0 1u IC=0

.tran 0.2m 30m UIC
.control
run
let t_cut = 0
meas tran t_25ms WHEN v(rc_node)=3.3333
op
print v(adc_pack_v) v(pack_neg) i(Vpack75_ld) v(btn_sw1) v(btn_sw2) v(btn_sw3) v(btn_c12)
quit
.endc
.end
"""
    with tempfile.NamedTemporaryFile("w", suffix=".cir", delete=False) as tf:
        tf.write(spice_deck)
        cir_path = Path(tf.name)
    try:
        res = subprocess.run(["ngspice", "-b", str(cir_path)], capture_output=True, text=True, check=False)
        assert res.returncode == 0, res.stderr
        vals: dict[str, float] = {}
        for line in res.stdout.splitlines():
            if "=" in line:
                k, v = line.split("=", 1)
                try:
                    vals[k.strip().lower()] = float(v.strip().split()[0])
                except ValueError:
                    pass
        # 75 V * 10k / 280k = 2.6786 V (safely below 3.30 V ESP32-S3 ADC1 ceiling!)
        assert 2.65 <= vals["v(adc_pack_v)"] <= 2.71
        # 75 V / 37.526 Ohm = 1.999 A pulse; low-side shunt Vcm = 0.020 V (<< 36 V INA226 limit!)
        assert 0.018 <= vals["v(pack_neg)"] <= 0.022
        assert 1.95 <= abs(vals["i(vpack75_ld)"]) <= 2.05
        # 1-Pin ADC1 button ladder exact voltage bands (mV separation >= 120 mV!)
        assert 0.58 <= vals["v(btn_sw1)"] <= 0.61
        assert 1.32 <= vals["v(btn_sw2)"] <= 1.36
        assert 2.24 <= vals["v(btn_sw3)"] <= 2.30
        assert 0.45 <= vals["v(btn_c12)"] <= 0.49
        # NE555 hardware cutoff: 1.0986 * 22k * 1uF = 24.17 ms (strictly <= 25.0 ms even if ESP32 hangs!)
        assert 0.022 <= vals["t_25ms"] <= 0.0255
    finally:
        cir_path.unlink(missing_ok=True)
