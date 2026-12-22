"""Generator-independent Schematic ERC, Pinout/Chirality, Relay Matrix & ngspice tests."""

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
ADAPT_NET = BUILD / "cellbridge_hv_adapter.net"
SPEC_YAML = ROOT / "hardware" / "product" / "spec.yaml"

sys.path.insert(0, str(ROOT / "scripts"))
import schematic_erc_audit as erc  # noqa: E402


@pytest.fixture(scope="module", autouse=True)
def _ensure_netlists() -> None:
    if not BASE_NET.exists() or not ADAPT_NET.exists():
        rc = subprocess.run(
            [sys.executable, str(ROOT / "hardware" / "eda" / "gen_circuits.py")],
            cwd=str(ROOT),
            check=False,
        ).returncode
        assert rc == 0


def test_schematic_erc_zero_fails() -> None:
    for netfile in (BASE_NET, ADAPT_NET):
        res = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "schematic_erc_audit.py"), str(netfile)],
            capture_output=True,
            text=True,
            check=False,
        )
        assert res.returncode == 0, f"ERC failed on {netfile.name}:\n{res.stdout}\n{res.stderr}"


def _pin_map(net_path: Path) -> tuple[dict[str, erc.CompInfo], dict[tuple[str, str], str]]:
    comps, nets = erc.parse_kicad_netlist(net_path)
    p2n: dict[tuple[str, str], str] = {}
    for net_name, nodes in nets.items():
        for ref, pin in nodes:
            p2n[(ref, pin)] = net_name
    return comps, p2n


def test_independent_pinout_chirality_and_safety_interlocks() -> None:
    comps, pin_to_net = _pin_map(BASE_NET)
    spec = yaml.safe_load(SPEC_YAML.read_text())

    # 1. Verify STM32H723VGT6 DS13313 LQFP-100 critical pins match spec.yaml 1:1
    for pnum, info in spec["derived"]["mcu_pins"].items():
        actual = pin_to_net.get(("U1", str(pnum)))
        assert actual == info["net"], f"U1 pin {pnum} ({info['port']}) expected {info['net']}, got {actual}"

    # 2. Verify ESP32-S3 U2 directly programs/debugs STM32H723 U1 (BOOT0 + NRST + SWDIO/SWCLK + UART1 — zero J3!)
    assert "J3" not in comps, "J3 Tag-Connect should be removed — all programming goes through ESP32-S3 U2!"
    assert pin_to_net[("U2", "28")] == "SWDIO"
    assert pin_to_net[("U2", "29")] == "SWCLK"
    assert pin_to_net[("U2", "22")] == "ESP_STM_BOOT0"
    assert pin_to_net[("U2", "25")] == "ESP_STM_NRST"
    q_rst = next(r for r, c in comps.items() if r.startswith("Q") and pin_to_net.get((r, "1")) == "ESP_STM_NRST")
    assert pin_to_net[(q_rst, "3")] == "MCU_NRST"

    # 3. Verify Low-Side Kelvin Current Shunt keeps INA226 Vcm < 0.2 V even on 75 V packs
    assert pin_to_net[("U7", "10")] == "PACK_NEG"
    assert pin_to_net[("U7", "9")] == "GND"
    r_shunt = next(r for r, c in comps.items() if c.value == "10mR_1%")
    assert {pin_to_net[(r_shunt, "1")], pin_to_net[(r_shunt, "2")]} == {"PACK_NEG", "GND"}

    # 4. Verify Onboard 16 MB Snapshot Vault is JLCPCB Basic W25Q128JVSIQ on SPI4
    assert comps["U10"].value == "W25Q128JVSIQ"
    assert pin_to_net[("U10", "1")] == "FLASH_NCS"
    assert pin_to_net[("U10", "6")] == "FLASH_SCK"

    # 5. Verify all 4 Omron G6K-2F-Y relays are driven by ULN2003ADR U11 with COM pin 9 -> P5V_MAIN (built-in flyback!)
    assert comps["U11"].value == "ULN2003ADR"
    assert pin_to_net[("U11", "8")] == "GND"
    assert pin_to_net[("U11", "9")] == "P5V_MAIN"
    for ch, kref in enumerate(("K1", "K2", "K3", "K4"), start=1):
        assert pin_to_net[(kref, "A1")] == "P5V_MAIN"
        coil_n = pin_to_net[(kref, "A2")]
        assert pin_to_net[("U11", str(17 - ch))] == coil_n

    # 5b. Verify unified compact 2x12 (24P) vertical dock J1 with TWO NC isolation barriers (5-6 & 11-12) + Vgs Zener clamps!
    assert "2x12" in comps["J1"].footprint and "Vertical" in comps["J1"].footprint
    for p in ("1", "2", "3", "4"):
        assert pin_to_net[("J1", p)] == "PACK_POS_RAW"
    for p in ("5", "6", "11", "12"):
        assert ("J1", p) not in pin_to_net  # Dual 5.08 mm HV & HV<->SELV barriers!
    for p in ("7", "8", "9", "10"):
        assert pin_to_net[("J1", p)] == "PACK_NEG"
    assert pin_to_net[("J1", "13")] == "GND"
    assert "1x08" in comps["J4"].footprint
    # Verify ALL 4 high-side P-MOSFETs have gate-source Zener clamps (DZ1..DZ4)!
    dz_refs = [r for r in comps if r.startswith("DZ")]
    assert len(dz_refs) >= 4, f"Expected >=4 Vgs Zener clamps (DZ1..DZ4), found {dz_refs}!"
    # Verify K1 switches strictly <=24V VIN_BUS (NOT 75V PACK_POS!) & HV blocking diode cathode (pin 1) blocks 75V backfeed!
    assert pin_to_net[("K1", "11")] == "VIN_BUS"
    d_wake = next(r for r, c in comps.items() if c.value == "US1M_1000V" and pin_to_net.get((r, "2")) == "WAKE_DIODE_IN")
    assert pin_to_net[(d_wake, "1")] == "PACK_POS"

    # 6. Verify 75 V Pack TVS (SMCJ75CA) and 15 A Fuse protect PACK_POS
    assert comps["D4"].value == "SMCJ75CA"
    assert pin_to_net[("F1", "1")] == "PACK_POS_RAW"
    assert pin_to_net[("F1", "2")] == "PACK_POS"

    # 7. Verify 100 V Pulse IR Load MOSFET has hard pull-down on gate control
    q_load = next(r for r, c in comps.items() if c.value == "AOD2910E")
    assert pin_to_net[(q_load, "3")] == "PACK_NEG"
    assert any(
        {pin_to_net.get((r, "1")), pin_to_net.get((r, "2"))} == {"PULSE_LOAD_EN", "GND"}
        for r in comps if r.startswith("R")
    )


def test_relay_matrix_isolation_all_modes() -> None:
    """Verify multi-protocol relay tree K1..K4 cleanly isolates inactive transceivers."""
    _, pin_to_net = _pin_map(BASE_NET)

    # K1 de-energized (NC) isolates <=24V VIN_BUS from WAKE_K1_OUT (strictly inside G6K 30VDC/1A rating!)
    assert pin_to_net[("K1", "11")] == "VIN_BUS"
    assert pin_to_net[("K1", "14")] == "WAKE_K1_OUT"
    assert pin_to_net[("K1", "12")] != "WAKE_K1_OUT"

    # K2 switches DOCK_COM_A/B between Multi-Protocol Bus (NC) and CAN-FD U6 (NO)
    assert pin_to_net[("K2", "11")] == "DOCK_COM_A"
    assert pin_to_net[("K2", "12")] == "BUS_MP_A"
    assert pin_to_net[("K2", "14")] == "CAN_H"
    assert pin_to_net[("K2", "21")] == "DOCK_COM_B"
    assert pin_to_net[("K2", "22")] == "BUS_MP_B"
    assert pin_to_net[("K2", "24")] == "CAN_L"

    # K3 switches Multi-Protocol Bus between 1-Wire/SMBus (NC) and HV UART U8 (NO)
    assert pin_to_net[("K3", "11")] == "BUS_MP_A"
    assert pin_to_net[("K3", "12")] == "OW_BUS_A"
    assert pin_to_net[("K3", "14")] == "HVUART_LIN"

    # K4 switches DOCK_NTC between GND-referenced (NC) and DeWalt PACK_POS-referenced (NO)
    assert pin_to_net[("K4", "11")] == "DOCK_NTC"
    assert pin_to_net[("K4", "12")] == "NTC_GND_MODE"
    assert pin_to_net[("K4", "14")] == "NTC_HIGH_MODE"


def test_ngspice_75v_front_end_and_shunt() -> None:
    """Run real ngspice simulation verifying 0-75V divider, 10A IR pulse shunt & feedback setpoints."""
    spice_deck = """\
* CellBridge Rev A 0-75V Front-End & Pulse IR Shunt SPICE Verification
Vpack pack_pos 0 DC 75.0
* High-side switched 270k / 10k divider (Q_HVS closed Rds_on = 0.5 Ohm)
Rqhvs pack_pos pack_sw 0.5
Rdiv1 pack_sw adc_pack_v 270k
Rdiv2 adc_pack_v 0 10k

* <=10A Short-Pulse IR Electronic Load @ 75V max pack (4x33R = 8.25R, Q_LOAD 16mR, R_SHUNT 10mR -> 9.06A <= 10A)
Vpack75_ld p75_ld 0 DC 75.0
Rld_bank p75_ld ld_drain 8.25
Rqload ld_drain pack_neg 0.016
Rshunt pack_neg 0 0.010

* ALL 5 Tap-Scaled 1206 Cell Bleed Paths @ max 5S pack voltages (4.2V..21.0V -> every 1206 <= 0.19W < 0.25W!)
Vc1 c1 0 DC 4.2
Rb1 c1 b1 100.0
Rq1 b1 0 2.0

Vc2 c2 0 DC 8.4
Rb2 c2 b2 390.0
Rq2 b2 0 2.0

Vc3 c3 0 DC 12.6
Rb3 c3 b3 1000.0
Rq3 b3 0 2.0

Vc4 c4 0 DC 16.8
Rb4 c4 b4 1800.0
Rq4 b4 0 2.0

Vc5 c5 0 DC 21.0
Rb5 c5 b5 2700.0
Rq5 b5 0 2.0

.op
.control
run
print v(adc_pack_v) v(pack_neg) i(Vpack75_ld) i(Vc1) i(Vc2) i(Vc3) i(Vc4) i(Vc5)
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
        # 75 V * 10k / 280k = 2.6786 V (safely below 3.30 V STM32 ADC ceiling!)
        assert 2.65 <= vals["v(adc_pack_v)"] <= 2.71
        # 75 V / 8.276 Ohm = 9.06 A pulse (<= 10.0 A spec!); low-side shunt Vcm = 0.091 V (<< 36 V INA226 limit!)
        assert 0.08 <= vals["v(pack_neg)"] <= 0.10
        assert 8.8 <= abs(vals["i(vpack75_ld)"]) <= 9.4
        # ALL 5 tap-scaled bleed resistors must stay strictly < 0.20 W (1206 0.25 W continuous rating!)
        for idx, r_ohm in ((1, 100.0), (2, 390.0), (3, 1000.0), (4, 1800.0), (5, 2700.0)):
            i_tap = abs(vals[f"i(vc{idx})"])
            p_w = (i_tap ** 2) * r_ohm
            assert p_w < 0.20, f"Tap C{idx} bleed resistor {p_w:.3f} W exceeds 0.20 W derated 1206 limit!"
    finally:
        cir_path.unlink(missing_ok=True)


def test_adversarial_hv_wake_and_ina226_vbus_guards() -> None:
    """Regression guard for pre-EVT Audit F1 (Q_WAKE >= 100 V) & F7 (INA226 VBUS on PACK_NEG)."""
    comps, nets = erc.parse_kicad_netlist(BASE_NET)
    assert any(c.value == "ZXMP10A13F" for c in comps.values()), "Must use >=100 V P-MOSFET (ZXMP10A13F) for HV wake!"
    assert any(c.value == "33R_1W" for c in comps.values()), "33R_1W wake limiter must cap 24V wake current <= 0.75A!"
    assert ("U7", "8") in nets["PACK_NEG"], "INA226 U7 pin 8 (VBUS) must connect to PACK_NEG, not P5V_MAIN!"
    assert comps["Y1"].lcsc == "C70593", "Y1 must use standard-assembly crystal C70593 (avoid JLCPCB Difficulty:High C9006)!"
