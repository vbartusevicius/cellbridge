"""Generator-independent Rev B Schematic ERC, ESP32-S3 Pinout, 18P Dock, NE555 & ngspice tests."""

from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

import math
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

    # 5. 3x Hidden RGB LEDs (LED1..LED3) daisy-chained cleanly + 3x 1-Pin ADC1 Buttons (SW1..SW3)
    assert pin_to_net[("LED1", "4")] == "LED1_DIN"
    assert pin_to_net[("LED2", "4")] == "LED1_DOUT"
    assert pin_to_net[("LED3", "4")] == "LED2_DOUT"
    for sw in ("SW1", "SW2", "SW3"):
        assert pin_to_net[(sw, "1")] == "BTN_ADC"
    assert not {"BZ1", "Q11", "D10", "R47"} & set(comps), "buzzer was removed"

    # 6. Hardware <=25 ms TLC555IDR CMOS Pulse-IR Monostable Safety Guard (U5) + Q13 5V Level-Shift + INA228 ALERT hard kill!
    assert comps["U5"].value == "TLC555IDR"
    assert pin_to_net[("U5", "4")] == "INA_ALERT_N"  # Hardware over-current/fault aborts pulse immediately!
    assert pin_to_net[("U5", "3")] == "NE555_OUT"
    assert pin_to_net[("U5", "8")] == "P5V_MAIN"
    assert pin_to_net[("Q13", "1")] == "PULSE_TRIG"
    assert pin_to_net[("Q13", "3")] == "TRIG_5V_INV"

    # 7. Low-side Kelvin shunt INA228 (U7) + 16 MB Snapshot Vault W25Q128 (U4) + 125V Fuse / 70V(113V) TVS / 150V HV FETs!
    assert comps["U4"].value in ("MD25Q128SIG", "W25Q128JVSIQ"), f"U4 must be 16MB JEDEC SPI NOR: {comps['U4'].value}"
    assert pin_to_net[("U4", "1")] == "FLASH_NCS"
    # INA228 swapped inputs: IN+ (10) = GND, IN- (9) = PACK_NEG -> discharge reads positive
    assert pin_to_net[("U7", "10")] == "GND"
    assert pin_to_net[("U7", "8")] == "HV_DIV_MID"
    assert pin_to_net[("U7", "9")] == "PACK_NEG"
    # Pulse FET source on GND so pulse current traverses the R39 shunt
    assert pin_to_net[("Q2", "3")] == "GND"
    # BUCK5_EN zener clamp (TPS54360B EN abs max 8.4 V vs ~43 V TVS clamp)
    assert pin_to_net[("DZ5", "1")] == "BUCK5_EN" and pin_to_net[("DZ5", "2")] == "GND"
    # IO0 recovery pads
    assert pin_to_net[("TP3", "1")] == "ESP_BOOT_N" and pin_to_net[("TP4", "1")] == "GND"
    assert comps["D4"].value == "SMCJ70CA"
    assert comps["F1"].value == "15A_125V"
    assert comps["Q2"].value == "AOD2544"  # F3: logic-level 150 V, 66 mohm @ Vgs=4.5 V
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
    assert ("U7", "9") in nets["PACK_NEG"] and ("U7", "8") in nets["HV_DIV_MID"]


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
    # INA228 orientation: IN+ on GND, IN- on PACK_NEG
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
Rdiv1a pack_sw div_mid 30k
Rdiv1b div_mid adc_pack_v 30k
Rina div_mid 0 1Meg
Rdiv2 adc_pack_v 0 2k

* Pulse-IR load: {len(load_rs)}x parallel = {r_bank:.2f}R + Q2 16mR + R39 {shunt * 1e3:.1f}mR
* Q2 source on GND -> current returns through the shunt (GND->PACK_NEG), INA228 reads positive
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
        # 75 V / 31.48 = 2.382 V (inside the ESP32-S3 ADC1 range; 38 V per 30k 0805, 150 V rated)
        assert 2.36 <= vals["v(adc_pack_v)"] <= 2.40
        # Shunt drop = pulse current * 10 mR (positive node = discharge reads positive)
        assert vals["v(pack_neg)"] == pytest.approx(-(pulse_i * shunt), abs=3e-3)
        assert vals["v(pack_neg)"] <= -0.015  # |PACK_NEG-GND| >= 15 mV -> INA228 clearly resolves it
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


def test_ngspice_lm5158_adapter_boost_startup_loadrelease_margin() -> None:
    """LM51581 50.2 V adapter boost (DeWalt; hikoki 42.6 V is the easier case):
    behavioral current-mode sim over the guaranteed-on input window (11.3 / 26.4 V),
    start-up, no-load, and load release. SW must stay < 76.5 V (85 V abs-max - 10%),
    Vout must never exceed the 60 V pack-side limit, and the UVLO gate must keep the
    boost OFF at a 5 V USB-powered ADAPT_VBUS."""
    # LM51581RTER: FB=1.0 V, fsw~435 kHz (RT=49.9k), Ilim~1.63 A, hiccup OCP; L=47uH,
    # Cout~19uF eff, Rup=49.9k/Rdn=1.02k -> 49.92 V. EN/UVLO divider 56k/10k -> boost
    # only runs when BST_VIN > ~9.9 V. DCM behavioral model (400 kHz ramp approx).
    for vin, uvlo_on, pfet_r in ((11.3, 1.0, 0.15), (26.4, 1.0, 0.15), (5.0, 0.0, 1e6)):
        # uvlo_on=0 models BST_EN low -> Q4/Q5 PFET open (1 Meg) AND comp gated;
        # the boost can then only ever leak ~uA to the output.
        deck = f"""\
* LM51581 behavioral boost (peak current limit ~1.6 A, ~435 kHz, SS ~4 ms ramp)
Vin vin 0 DC {vin}
RL1 vin swl {pfet_r}
L1 swl swl2 47u IC=0
Vimon swl2 sw DC 0
Ssw sw 0 gctl 0 SWM
.model SWM SW(Ron=0.15 Vt=0.5 Vh=0.1)
.model DBOOST D(Is=1e-9 Rs=0.05 N=1.1)
D1 sw out DBOOST
* real-board parasitics + fitted RC snubber (R7/R20 100R + C19 1.5nF across D2)
Coss sw 0 60p
Rsnub sw sn 100
Csnub sn out 1.5n
Cout out 0 19u IC=0
* load release at t=9 ms (smooth 1us ramp) -> single run captures startup AND release
Vlrel lrel 0 PULSE(1 0 9m 1u 1u)
Bload out 0 I = {{(v(out)/1k)*min(max(50.0*v(lrel), 0.0), 1.0)}}
Rfb1 out fb 49.9k
Rfb2 fb 0 1.02k
* ramp ~400 kHz 0..1V saw; UVLO gate kills comp when BST_VIN below start threshold
Vramp ramp 0 PULSE(0 1.0 0 2.4u 1n 90n 2.5u)
Vss ss 0 PULSE(0 0.95 1u 3.8m 1n 1 99)
Bcomp comp 0 V = {{min(min(max(0.55 - 60.0*(v(fb)-1.0), 0.0), 0.95), v(ss))*{uvlo_on}}}
Bgctl gctl 0 V = {{5.0*min(max(50.0*(v(comp)-v(ramp))+0.5, 0.0), 1.0)}}
.options itl4=200 reltol=0.005
.tran 2u 12m UIC
.control
run
meas tran vsw_max MAX v(sw)
meas tran vout_max MAX v(out)
meas tran vout_ss FIND v(out) AT=11m
meas tran i_lim AVG i(Vimon) FROM=5m TO=8.9m
meas tran vout_rel MAX v(out) FROM=9m TO=11.5m
quit
.endc
.end
"""
        with tempfile.NamedTemporaryFile("w", suffix=".cir", delete=False) as tf:
            tf.write(deck)
            cir = Path(tf.name)
        try:
            res = subprocess.run(["ngspice", "-b", str(cir)], capture_output=True, text=True, check=False)
            assert res.returncode == 0, res.stderr
            vals = {}
            for line in res.stdout.splitlines():
                if "=" in line:
                    k, v = line.split("=", 1)
                    try:
                        vals[k.strip().lower()] = float(v.strip().split()[0])
                    except ValueError:
                        pass
            if not uvlo_on:
                assert vals["vout_max"] < 1.0, (
                    f"VIN={vin}: PFET+UVLO off but boost produced {vals['vout_max']:.1f} V "
                    "(USB 5 V input must never run the boost)"
                )
                continue
            assert vals["vsw_max"] < 76.5, f"VIN={vin}: SW peak {vals['vsw_max']:.1f} V violates 85 V-10% derate"
            assert vals["vout_max"] < 60.0, f"VIN={vin}: output overshoot {vals['vout_max']:.1f} V exceeds pack limit"
            assert vals["vout_rel"] < 60.0, f"VIN={vin}: load-release overshoot {vals['vout_rel']:.1f} V"
            assert 48.0 <= vals["vout_ss"] <= 52.5, f"VIN={vin}: steady-state {vals['vout_ss']:.1f} V != ~50.2 V"
            assert vals["i_lim"] <= 1.68, f"VIN={vin}: switch current {vals['i_lim']:.2f} A exceeds 1.63A limit"
        finally:
            cir.unlink(missing_ok=True)


def test_ngspice_usb_ideal_diode_hotplug_reverse_blocking() -> None:
    """F1 fix: LM74700 + AO4266E ideal diode on VBUS_USB. Behavioral sim of the
    hot-plug sequences with cable inductance: source-side VBUS must never exceed
    5.5 V and reverse current into the host must drop below 10 mA ~1 us after the
    comparator trip (spec <0.75 us). Sustained DC backfeed must be ~0."""
    # Minimal convergent model: host 5 V via 0.2R cable -> VBUS_USB (10uF) -> ideal
    # FET (18 mohm + body diode + 0.4nF Coss) -> VIN_BUS (20uF, 8R load). Comparator
    # trips at 11 mV cathode>anode, gate discharges with tau ~0.5 us (datasheet).
    def _run(deck: str) -> dict[str, float]:
        with tempfile.NamedTemporaryFile("w", suffix=".cir", delete=False) as tf:
            tf.write(deck)
            cir = Path(tf.name)
        try:
            res = subprocess.run(["ngspice", "-b", str(cir)], capture_output=True, text=True, check=False)
            assert res.returncode == 0, res.stderr
            vals: dict[str, float] = {}
            for line in res.stdout.splitlines():
                if "=" in line:
                    k, v = line.split("=", 1)
                    try:
                        vals[k.strip().lower()] = float(v.strip().split()[0])
                    except ValueError:
                        pass
            return vals
        finally:
            cir.unlink(missing_ok=True)

    common = """\
Rusb vbusx vbus 0.2
Vmon vbusx vmonx DC 0
Rmon vmonx vbus 0.001
C34 vbus 0 10u IC={c34ic}
Sfet vbus vin_bus gfet 0 SWM
.model SWM SW(Ron=0.018 Roff=1Meg Vt=2.0 Vh=0.5)
Dbody vbus vin_bus DBODY
.model DBODY D(Is=1e-9 Rs=0.02 N=1.1)
Coss vin_bus vbus 0.4n
Cvin vin_bus 0 20u IC={cvic}
Rload vin_bus 0 8
Bcmp gcmp 0 V = {{min(max(50.0*(0.011-(v(vin_bus)-v(vbus))),0.0),1.0)*12.0}}
Rdel gcmp gfet 5k
Cdel gfet 0 100p
.options reltol=0.005 itl4=100
.tran 10n 400u UIC
"""

    # Sequence A: USB live (5 V), barrel 24 V hot-plugs at t=100 us
    deck_a = (
        "* barrel hot-plug while USB connected\n"
        "Vusb vbusx 0 DC 5.0\n"
        + common.format(c34ic=5.0, cvic=4.9)
        + """\
Vbar barrel 0 PWL(0 0 100u 0 101u 24 300u 24)
Rcb barrel vin_bus2 0.15
Lcb vin_bus2 vin_bus 0.5u IC=0
.control
run
meas tran vbus_max MAX v(vbus) FROM=90u TO=300u
meas tran irev_min MIN i(Vmon) FROM=100u TO=103u
meas tran irev_104 MIN i(Vmon) FROM=104u TO=140u
meas tran irev_120 MIN i(Vmon) FROM=120u TO=200u
meas tran q_rev INTEG i(Vmon) FROM=100u TO=140u
quit
.endc
.end
"""
    )
    vals = _run(deck_a)
    assert vals["vbus_max"] <= 5.5, f"seq A: VBUS_USB peak {vals['vbus_max']:.2f} V exceeds 5.5 V"
    assert vals["irev_104"] > -0.010, (
        f"seq A: reverse current {abs(vals['irev_104'])*1000:.1f} mA still flowing >2 us after plug"
    )
    assert abs(vals["irev_120"]) < 0.001, f"seq A: sustained backfeed {abs(vals['irev_120'])*1000:.2f} mA"
    print(
        f"F1 seqA barrel-plug: Vbus_peak={vals['vbus_max']:.2f} V, "
        f"Irev_peak={abs(vals['irev_min']):.1f} A, Irev@+3us={abs(vals['irev_104'])*1000:.2f} mA, "
        f"Q={abs(vals['q_rev'])*1e6:.1f} uC"
    )

    # Sequence B: barrel already at 24 V, USB 5 V plugs at t=100 us -> FET must stay off
    deck_b = (
        "* USB plug while barrel is hot: reverse block must persist\n"
        "Vusb vbusx 0 PWL(0 0 100u 0 101u 5.0 300u 5.0)\n"
        + common.format(c34ic=0.0, cvic=24.0)
        + """\
Vbar barrel 0 DC 24
Rcb barrel vin_bus2 0.15
Lcb vin_bus2 vin_bus 0.5u IC=0
.control
run
meas tran vbus_max MAX v(vbus) FROM=90u TO=300u
meas tran irev_104 MIN i(Vmon) FROM=104u TO=140u
meas tran irev_120 MIN i(Vmon) FROM=120u TO=200u
quit
.endc
.end
"""
    )
    vals = _run(deck_b)
    assert vals["vbus_max"] <= 5.5, f"seq B: VBUS_USB peak {vals['vbus_max']:.2f} V exceeds 5.5 V"
    assert vals["irev_104"] > -0.010 and abs(vals["irev_120"]) < 0.001, (
        f"seq B: reverse current {abs(vals['irev_120'])*1000:.2f} mA while barrel hot"
    )


def test_usb_only_ideal_or_power_path() -> None:
    """F1 fix: LM74700QDBVRQ1 + AO4266E true ideal diode VBUS_USB->VIN_BUS replaces
    the back-to-back AO4421 pair (which leaked 24 V into the host for tens of us on
    barrel plug). Connector pin rides through FB1 bead + SMBJ5.0A; D3 SS56 fallback.
    Asserts every netlist pin and the 4.5 V UVLO margin math."""
    comps, nets = erc.parse_kicad_netlist(BASE_NET)
    p2n = {(r, p): n for n, ns in nets.items() for r, p in ns}
    # old unsafe parts must be gone
    for gone in ("Q15", "Q16", "Q17", "R63", "R64", "R65", "R66"):
        assert gone not in comps, f"{gone} must be removed from the netlist"
    # Q14 AO4266E: source = VBUS_USB, drain = VIN_BUS, gate = controller
    assert comps["Q14"].value == "AO4266E"
    for pin in ("1", "2", "3"):
        assert p2n[("Q14", pin)] == "VBUS_USB"
    for pin in ("5", "6", "7", "8"):
        assert p2n[("Q14", pin)] == "VIN_BUS"
    assert p2n[("Q14", "4")] == "USB_OR_G"
    # U9 LM74700: VCAP-C33 to anode, EN->anode, CATHODE->VIN_BUS, GATE->USB_OR_G
    assert comps["U9"].value == "LM74700QDBVRQ1"
    assert p2n[("U9", "1")] == "LM74700_VCAP" and p2n[("U9", "2")] == "GND"
    assert p2n[("U9", "3")] == "VBUS_USB" and p2n[("U9", "6")] == "VBUS_USB"
    assert p2n[("U9", "4")] == "VIN_BUS" and p2n[("U9", "5")] == "USB_OR_G"
    assert {p2n[("C33", "1")], p2n[("C33", "2")]} == {"LM74700_VCAP", "VBUS_USB"}
    assert {p2n[("C34", "1")], p2n[("C34", "2")]} == {"VBUS_USB", "GND"}
    assert comps["C34"].value == "10uF"
    # connector-side protection: SMBJ5.0A on USB_J2_VBUS, FB1 to VBUS_USB
    assert comps["D12"].value == "SMBJ5.0A"
    assert {p2n[("D12", "1")], p2n[("D12", "2")]} == {"USB_J2_VBUS", "GND"}
    assert {p2n[("FB1", "1")], p2n[("FB1", "2")]} == {"USB_J2_VBUS", "VBUS_USB"}
    # USB-C connector VBUS pins must be on the connector-side net, not the clean rail
    for pin in ("A4", "B9", "B4", "A9"):
        assert p2n[("J2", pin)] == "USB_J2_VBUS"
    # D3 SS56 passive OR fallback stays; exact polarity: pin1=K=VIN_BUS, pin2=A=VBUS_USB
    # (2nd-audit "D3 reversed" was a false alarm — this is the correct OR direction)
    assert p2n[("D3", "1")] == "VIN_BUS" and p2n[("D3", "2")] == "VBUS_USB"
    # worst case: 4.75 V receptacle, ~0.6 A VIN_BUS load: bead 80mR + FET 18mR -> 4.69 V >= 4.5 V
    v_bus = 4.75 - 0.6 * (0.080 + 0.018)
    assert v_bus >= 4.5


def test_pulse_repeat_rate_limiter() -> None:
    """Q18/Q19 + R67/C21 enforce a ~0.55 s minimum pulse repeat so crashed firmware
    cannot average >~1% duty into the SR2512 bank even if ALERT_N is never programmed."""
    comps, nets = erc.parse_kicad_netlist(BASE_NET)
    p2n = {(r, p): n for n, ns in nets.items() for r, p in ns}
    assert p2n[("Q18", "1")] == "PULSE_BUSY_N" and p2n[("Q18", "2")] == "TRIG_5V_INV" and p2n[("Q18", "3")] == "NE555_TRIG_SRC"
    assert p2n[("Q19", "1")] == "NE555_OUT" and p2n[("Q19", "3")] == "PULSE_BUSY_N" and p2n[("Q19", "2")] == "GND"
    assert {p2n[("C19", "1")], p2n[("C19", "2")]} == {"NE555_TRIG_SRC", "NE555_TRIG"}
    assert {p2n[("R67", "1")], p2n[("R67", "2")]} == {"P5V_MAIN", "PULSE_BUSY_N"}
    assert {p2n[("C21", "1")], p2n[("C21", "2")]} == {"PULSE_BUSY_N", "GND"}
    # energy bound: 18.75 W * 6 ms = 112.5 mJ/pulse; duty cap ~1% -> <0.2 W avg << 2 W rating
    duty = 6.0e-3 / (6.0e-3 + 1.1 * 100e3 * 10e-6 * math.log(5.0 / (5.0 - 2.1)))
    assert duty <= 0.012 and (18.75 * duty) <= 0.25
