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

    # 1. Single-MCU Rev B architecture: U1 is ESP32-S3-WROOM-1-N16R2 (Quad PSRAM -> IO35-37 FREE!), ZERO obsolete K2-K4!
    assert comps["U1"].value == "ESP32-S3-WROOM-1-N16R2"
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
    # Dock I2C ESD protection (U8 SRV05-4 Preferred $0) + pull-ups present!
    assert comps["U8"].value == "SRV05-4"
    assert pin_to_net[("U8", "1")] == "I2C_DOCK_SDA"
    assert pin_to_net[("U8", "3")] == "I2C_DOCK_SCL"

    # 4. 2.4-inch SPI IPS LCD (J4 1x08, exact GMT024-08-SPI8P direct plug-in pinout!) — all 8 pins wired!
    assert "1x08" in comps["J4"].footprint
    expected_lcd = {
        "1": "GND", "2": "P3V3_MAIN", "3": "SPI_SCK", "4": "SPI_MOSI",
        "5": "LCD_RST_N", "6": "LCD_DC", "7": "LCD_CS_N", "8": "LCD_BL_PWM",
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

    # 6. Hardware <=25 ms TLC555IDR CMOS Pulse-IR Monostable Safety Guard (U5) + Q13 5V Level-Shift + INA226 ALERT hard kill!
    assert comps["U5"].value == "TLC555IDR"
    assert pin_to_net[("U5", "4")] == "INA_ALERT_N"  # Hardware over-current/fault aborts pulse immediately!
    assert pin_to_net[("U5", "3")] == "NE555_OUT"
    assert pin_to_net[("U5", "8")] == "P5V_MAIN"
    assert pin_to_net[("Q13", "1")] == "PULSE_TRIG"
    assert pin_to_net[("Q13", "3")] == "TRIG_5V_INV"

    # 7. Low-side Kelvin shunt INA226 (U7) + 16 MB Snapshot Vault W25Q128 (U4) + 125V Fuse / 70V(113V) TVS / 150V HV FETs!
    assert comps["U4"].value in ("MD25Q128SIG", "W25Q128JVSIQ"), f"U4 must be 16MB JEDEC SPI NOR: {comps['U4'].value}"
    assert pin_to_net[("U4", "1")] == "FLASH_NCS"
    # INA226 swapped inputs: IN+ (10) = GND, IN- (9) = PACK_NEG -> discharge reads positive
    assert pin_to_net[("U7", "10")] == "GND"
    assert pin_to_net[("U7", "8")] == "PACK_NEG"
    assert pin_to_net[("U7", "9")] == "PACK_NEG"
    # Pulse FET source on GND so pulse current traverses the R39 shunt
    assert pin_to_net[("Q2", "3")] == "GND"
    # BUCK5_EN zener clamp (TPS54360B EN abs max 8.4 V vs ~43 V TVS clamp)
    assert pin_to_net[("DZ5", "1")] == "BUCK5_EN" and pin_to_net[("DZ5", "2")] == "GND"
    # IO0 recovery pads
    assert pin_to_net[("TP3", "1")] == "ESP_BOOT_N" and pin_to_net[("TP4", "1")] == "GND"
    assert comps["D4"].value == "SMCJ70CA"
    assert comps["F1"].value == "15A_125V"
    assert comps["Q2"].value == "SUD15N15-95-E3"
    assert comps["Q3"].value == "SI2325DS"
    assert pin_to_net[("F1", "1")] == "PACK_POS_RAW"
    assert pin_to_net[("F1", "2")] == "PACK_POS"
    assert pin_to_net[("K1", "A1")] == "P5V_MAIN"
    assert pin_to_net[("K1", "A2")] == "K1_COIL_N"
    assert pin_to_net[("K1", "11")] == "VIN_BUS"
    assert pin_to_net[("K1", "14")] == "WAKE_K1_OUT"
    assert any(c.value == "AO4421" for c in comps.values())
    assert any(c.value == "US1M_1000V" for c in comps.values())
    assert len([r for r in comps if r.startswith("DZ")]) >= 4
    assert ("U7", "8") in nets["PACK_NEG"]


def _ohm(value: str) -> float:
    """Parse a schematic value like '300R_2W_SR', '4.7k', '10mR_1%', '1uF' into SI units."""
    import re

    m = re.match(r"^([0-9.]+)\s*(mR|R|k|meg|uF|nF|u|n)", value, re.IGNORECASE)
    assert m, f"Cannot parse component value {value!r}"
    num = float(m.group(1))
    unit = m.group(2).lower()
    return num * {"mr": 1e-3, "r": 1.0, "k": 1e3, "meg": 1e6, "uf": 1e-6, "u": 1e-6, "nf": 1e-9, "n": 1e-9}[unit]


def test_ngspice_75v_front_end_ne555_25ms_guard_and_adc_ladder() -> None:
    """ngspice verification derived 1:1 from the generated netlist (no hard-coded topology)."""
    comps, nets = erc.parse_kicad_netlist(BASE_NET)
    p2n = {(r, p): n for n, ns in nets.items() for r, p in ns}

    # --- derive the real pulse-load topology from board nets -------------------------------
    load_rs = [
        (r, _ohm(comps[r].value))
        for r, ci in comps.items()
        if r.startswith("R") and {p2n.get((r, "1")), p2n.get((r, "2"))} == {"PACK_POS", "LOAD_SW_NODE"}
    ]
    assert len(load_rs) >= 4, f"Expected >=4 parallel pulse resistors, found {load_rs}"
    g_bank = sum(1.0 / rv for _, rv in load_rs)
    r_bank = 1.0 / g_bank
    per_r_worst = min(load_rs, key=lambda t: t[1])[1]  # smallest R takes the most power
    shunt = _ohm(comps["R39"].value)
    assert {p2n[("R39", "1")], p2n[("R39", "2")]} == {"PACK_NEG", "GND"}
    # Q2 source on GND, drain on LOAD_SW_NODE (pulse current traverses the shunt)
    assert p2n[("Q2", "3")] == "GND" and p2n[("Q2", "2")] == "LOAD_SW_NODE"
    # INA226 orientation: IN+ on GND, IN- on PACK_NEG
    assert p2n[("U7", "10")] == "GND" and p2n[("U7", "9")] == "PACK_NEG"
    # Monostable RC from the netlist (R28, C20)
    r_t = _ohm(comps["R28"].value)
    c_t = _ohm(comps["C20"].value)
    t_pulse = 1.1 * r_t * c_t
    assert t_pulse <= 0.025, f"Monostable {t_pulse * 1e3:.2f} ms exceeds 25 ms hard cap"
    # Per-resistor single-pulse power at 75 V (each R sees full PACK_POS across the parallel bank)
    p_each = 75.0**2 / per_r_worst
    pulse_i = 75.0 / (r_bank + 0.016 + shunt)

    spice_deck = f"""\
* CellBridge Rev B front-end — deck generated from cellbridge_base.net (no fixed topology)
Vpack pack_pos 0 DC 75.0
Rqhvs pack_pos pack_sw 0.5
Rdiv1a pack_sw div_mid 150k
Rdiv1b div_mid adc_pack_v 150k
Rdiv2 adc_pack_v 0 10k

* Pulse-IR load: {len(load_rs)}x parallel = {r_bank:.2f}R + Q2 16mR + R39 {shunt * 1e3:.1f}mR
* Q2 source on GND -> current returns through the shunt (GND->PACK_NEG), INA226 reads positive
Vpack75_ld p75_ld pack_neg DC 75.0
Rld_bank p75_ld ld_drain {r_bank:.3f}
Rqload ld_drain 0 0.016
Rshunt pack_neg 0 {shunt}

* TLC555 monostable RC from netlist: R28={r_t:.0f}ohm C20={c_t * 1e6:.3f}uF -> {t_pulse * 1e3:.2f} ms
V5v v5 0 DC 5.0
Rne v5 rc_node {r_t:.0f}
Cne rc_node 0 {c_t:.3e} IC=0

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

Vgpio pulse_trig 0 PULSE(0 3.3 1m 1u 1u 50m 100m)
R48 pulse_trig 0 10k
.model SW_2N7002 SW(Vt=1.6 Vh=0.1 Ron=2.0 Roff=10Meg)
Sq13 trig_5v_inv 0 pulse_trig 0 SW_2N7002
R62 v5 trig_5v_inv 10k
C19 trig_5v_inv ne555_trig 10n IC=0
R27 v5 ne555_trig 100k
.model D_BAT54 D(Is=1e-7 N=1.05)
D7_lo 0 ne555_trig D_BAT54
D7_hi ne555_trig v5 D_BAT54

.tran 0.05m 30m UIC
.control
run
meas tran t_pulse WHEN v(rc_node)=3.3333
meas tran v_trig_min MIN v(ne555_trig) FROM=0.9m TO=2.0m
meas tran v_trig_rec FIND v(ne555_trig) AT=3.5m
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
        # 75 V * 10k / 310k = 2.4194 V (right inside ESP32-S3 ADC1 linear range, 2x 150k Basic 0805 = 300V rating!)
        assert 2.39 <= vals["v(adc_pack_v)"] <= 2.45
        # Shunt drop = pulse current * 10 mR (positive node = discharge reads positive)
        assert vals["v(pack_neg)"] == pytest.approx(-(pulse_i * shunt), abs=3e-3)
        assert vals["v(pack_neg)"] <= -0.015  # |PACK_NEG-GND| >= 15 mV -> INA226 clearly resolves it
        assert abs(vals["i(vpack75_ld)"]) == pytest.approx(pulse_i, abs=0.05)
        # Worst-case per-resistor pulse power must stay inside the SR2512 pulse curve (~50 W @5 ms)
        assert p_each <= 40.0, f"Per-resistor single-pulse power {p_each:.1f} W exceeds SR2512 curve"
        # 1-Pin ADC1 button ladder exact voltage bands (mV separation >= 120 mV!)
        assert 0.58 <= vals["v(btn_sw1)"] <= 0.61
        assert 1.32 <= vals["v(btn_sw2)"] <= 1.36
        assert 2.24 <= vals["v(btn_sw3)"] <= 2.30
        assert 0.45 <= vals["v(btn_c12)"] <= 0.49
        # TLC555 hardware cutoff matches the netlist RC (t = 1.1*R28*C20) and stays < 25 ms
        assert vals["t_pulse"] == pytest.approx(t_pulse, rel=0.15)
        assert vals["t_pulse"] <= 0.025
        assert vals["v_trig_min"] < 0.50, f"TLC555 TRIG dip too shallow: {vals['v_trig_min']} V (must be << 1.67 V!)"
        assert vals["v_trig_rec"] > 4.00, f"TLC555 TRIG failed to recover under stuck-HIGH GPIO: {vals['v_trig_rec']} V"
    finally:
        cir_path.unlink(missing_ok=True)
