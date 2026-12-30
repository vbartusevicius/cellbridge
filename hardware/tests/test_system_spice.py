"""Base + adapter ngspice tests on decks emitted from the released boards (hardware/tests/spice/cbsim.py).

strict xfail = confirmed open design fault (gate-EVT-2026-12-26.md); remove the marker only with the fix.
Models are datasheet-fitted approximations: a pass is not bench evidence."""
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent / "spice"))
from cbsim import BRANDS, Deck, copper_r, fixture_mohm, num

ONE_SHOT = "PULSE(0 3.3 2m 1u 1u 1m 10)"
fault = lambda why: pytest.mark.xfail(strict=True, raises=AssertionError, reason=f"OPEN DESIGN FAULT: {why}")


def brick(d, v, t_on=None, lead_h=1.5e-6):
    d.add(f"Vpsu brk 0 DC {v}", "Rpsu brk j5a 0.08", f"Lpsu j5a j5b {lead_h}", "Rpl j5a j5b 300")
    if t_on is None:
        return d.add("Rplug j5b vin_raw 5m")
    return d.add(".model SWP SW(Ron=5m Roff=1e8 Vt=0.5 Vh=0.1)", f"Vplug plg 0 PWL(0 0 {t_on} 0 {t_on + 2e-7} 1 1 1)", "Splug j5b vin_raw plg 0 SWP")


def usb_port(d, can_sink):
    return d.add("Vhost h0 0 DC 5.1", "Rhs h0 h1 0.06" if can_sink else "Dhost h0 h1 D_SS56", "Chost h1 0 120u", "Rhc h1 h2 0.15", "Lhc h2 usb_j2_vbus 0.8u")


def pulse(brand, volts, wave=ONE_SHOT, *, r_pack=0.08, vtn=1.8, end="12m", step="5u", extra=(), drop=frozenset()):
    d = Deck(brand, vtn=vtn, drop=drop).rails().quiet("PULSE_TRIG", "HV_SENSE_EN").gpio("HV_SENSE_EN", "DC 3.3").gpio("PULSE_TRIG", wave)
    r = d.relay_k1().pack(volts, r_pack).add("Vvb vin_bus 0 DC 12", *extra).run(f".tran {step} {end} 0 {step}")
    return r, r.v("0", "pack_neg") / 0.01


def on_ms(r, i, level=0.2):
    on = r.x[i > level]
    return 1e3 * (on[-1] - on[0]) if len(on) else 0.0


# --- coverage --------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("brand", BRANDS)
def test_every_part_is_modelled_or_listed_external(brand):
    d = Deck(brand)
    refs = {pre + r for pre, b in d.boards.items() for r in b.parts}
    assert refs == d.modelled | d.external
    active = {r for r in d.external if r.lstrip("a_")[0] in "UQD"}
    assert active == {"U1", "U2", "U4", "U6", "U8", "a_U1", "a_U2"}, active


def test_power_path_copper_resistance():
    assert copper_r(None, "PACK_POS_RAW", ("J1", {"1", "2", "3"}), ("F1", {"1"})) < 0.035
    assert copper_r(None, "PACK_NEG", ("J1", {"6", "7", "8"}), ("R39", {"1"})) < 0.025
    for b in BRANDS:
        assert copper_r(b, "PACK_POS", ("P1", {"1"}), ("J1", {"1", "2", "3"})) < 0.015
        assert copper_r(b, "PACK_NEG", ("P2", {"1"}), ("J1", {"6", "7", "8"})) < 0.040


# --- pulse load ------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("brand,volts", [("makita_lxt", 21), ("dewalt_20v_60v", 63)])
def test_pulse_is_one_shot_limited_and_safe(brand, volts):
    r, i = pulse(brand, volts)
    assert i.max() == pytest.approx(volts / 37.7, rel=0.03)
    assert 4.5 < on_ms(r, i) < 6.5
    assert r.v("load_sw_node").max() < 120
    assert r.win(i, 0, 1.9e-3).max() < 0.01
    assert i.max() ** 2 * 300 / 64 < 40


def test_pulse_survives_stuck_gpio_and_lockout_blocks_retrigger():
    r, i = pulse("makita_lxt", 21, "PULSE(0 3.3 2m 1u 1u 200 400)", end="700m")
    assert on_ms(r, i) < 6.5
    for vtn in (1.0, 2.5):
        r, i = pulse("makita_lxt", 21, "PULSE(0 3.3 2m 1u 1u 1m 12m)", end="900m", vtn=vtn)
        t = r.x[1:][np.diff((i > 0.2).astype(int)) == 1]
        assert len(t) >= 2 and np.diff(t).min() > 0.10, t


def test_mutation_timing_capacitor_x10_breaks_the_25ms_cap():
    r, i = pulse("makita_lxt", 21, extra=("Cmut ne555_rc 0 9u",), end="80m", step="20u")
    assert on_ms(r, i) > 25


@pytest.mark.parametrize("delay", [1.24e-3, 2.48e-3])
def test_ina228_alert_cuts_an_overcurrent_pulse(delay):
    latch = ("Rflt pack_pos load_sw_node 25",
             "Bal al_i 0 V = time < 1m ? 0 : (v(pack_neg) < -25m ? 1 : (v(al_l) > 0.5 ? 1 : 0))", "Ral al_i al_l 1k",
             f"Cal al_l 0 {delay / 0.693 / 1e3:.3g}", "Bald ina_alert_n 0 I = v(al_l) > 0.5 ? v(ina_alert_n)/50 : 0")
    r, i = pulse("dewalt_20v_60v", 63, extra=latch)
    assert i.max() > 2.5 and on_ms(r, i) < delay * 1e3 + 0.3


K_BUS = 0.50826            # INA228 VBUS pin / pack voltage, same constant as the firmware
ADC_MULT = 31.48           # pack voltage / ESP32 ADC pin
# mOhm the firmware subtracts per cartridge (wires, dock, fuse, copper, shunt); from fixture_mohm(), calibrate on the bench
FIXTURE_MOHM = {"makita_lxt": 105, "milwaukee_m18": 105, "hikoki_multivolt": 106, "dewalt_20v_60v": 105, "makita_xgt": 105}


@pytest.mark.parametrize("brand", BRANDS)
def test_fixture_resistance_constant_matches_the_released_copper(brand):
    assert FIXTURE_MOHM[brand] == pytest.approx(fixture_mohm(brand), abs=2)


def test_shunt_is_sensed_at_its_own_pads():
    """The load current must not share copper with the INA228 sense lines: 1 mOhm would be a 10 % error on 10 mOhm."""
    path = ("PACK_NEG", ("J1", {"6", "7", "8"}), ("R39", {"1"}))
    shared = copper_r(None, *path) - copper_r(None, *path, probe=("U7", "9"))
    assert shared < 0.2e-3, f"{shared * 1e3:.1f} mOhm of load copper in the shunt reading"


@pytest.mark.parametrize("brand,volts", [("makita_lxt", 18), ("makita_lxt", 12.5), ("dewalt_20v_60v", 54)])
@pytest.mark.parametrize("mohm", [30, 100, 300])
def test_pulse_measures_pack_resistance(brand, volts, mohm):
    """INA228 at HV_DIV_MID (195.3 uV steps) before the pulse and 2.5-4.3 ms into it; 1 uV-class shunt reading."""
    r, _ = pulse(brand, volts, r_pack=mohm / 1e3)
    lsb = 195.3125e-6
    bus = r.v("hv_div_mid")
    drop = (round(r.avg(bus, 0.5e-3, 1.9e-3) / lsb) - round(r.avg(bus, 4.5e-3, 6.3e-3) / lsb)) * lsb / K_BUS
    amps = round(r.avg(r.v("0", "pack_neg"), 4.5e-3, 6.3e-3) / 312.5e-9) * 312.5e-9 / 0.010
    assert drop / amps * 1e3 - FIXTURE_MOHM[brand] == pytest.approx(mohm, abs=max(4, 0.03 * mohm))


# --- measurement -----------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("brand,volts", [("makita_lxt", 8), ("makita_lxt", 21), ("dewalt_20v_60v", 63)])
def test_pack_voltage_sense(brand, volts):
    d = Deck(brand).rails().quiet("HV_SENSE_EN").gpio("HV_SENSE_EN", "DC 3.3").relay_k1().pack(volts).add("Vvb vin_bus 0 DC 12")
    r = d.run(".op")
    assert r.v("adc_pack_v")[-1] * ADC_MULT == pytest.approx(volts, rel=0.01)
    assert r.v("hv_div_mid")[-1] / K_BUS == pytest.approx(volts, rel=0.01) and r.v("hv_div_mid")[-1] < 85


def cells(brand, net, n):
    d = Deck(brand, only_adapter=True).add("V3 a_adapt_3v3 0 DC 3.3", "Rs a_sgnd 0 0.01", "Vb a_adapt_vbus 0 DC 0")
    return d.add(*[f"Vc{i} a_{net}{i} 0 DC {4.2 * i}" for i in range(1, n + 1)])


def test_cell_taps_scale_and_stay_inside_the_adc_range():
    r = cells("dewalt_20v_60v", "dw_c", 4).run(".op")
    assert [r.v(f"a_adc_c{i}")[-1] for i in range(1, 5)] == pytest.approx([4.2 * i * 27 / 227 for i in range(1, 5)], rel=0.01)


def adapter(brand, *lines, mcu_on=True):
    """The adapter alone on its pack, as before docking when `mcu_on` is false."""
    d = Deck(brand, only_adapter=True).add("Rs a_sgnd 0 0.01", "Rn a_pack_neg 0 0.02", "Vb a_adapt_vbus 0 DC 0")
    return d.add("V3 a_adapt_3v3 0 DC 3.3" if mcu_on else "Roff a_adapt_3v3 0 1e6", *lines)


def test_dewalt_bleed_resistors_inside_rating():
    r = cells("dewalt_20v_60v", "dw_c", 4).add(*[f"Vb{i} a_bld_{i} 0 DC 3.3" for i in range(1, 5)]).run(".op")
    ohm = [num(Deck("dewalt_20v_60v", only_adapter=True).boards["a_"].parts[f"R{i + 8}"]["v"]) for i in range(1, 5)]
    w = [float((r.v(f"a_dw_c{i}")[-1] - r.v(f"a_bld_d{i}")[-1]) ** 2 / o) for i, o in zip(range(1, 5), ohm)]
    assert max(w) <= 0.6 * 0.125, w


@pytest.mark.parametrize("volts", [12.0, 21.0])
@pytest.mark.parametrize("ntc_ohm", [3.3e3, 10e3, 33e3])
def test_dewalt_thermistor_from_the_ratio_of_two_readings(volts, ntc_ohm):
    """The thermistor hangs between B+ and TH; the firmware's formula must give it back at any pack voltage."""
    r = adapter("dewalt_20v_60v", f"Vpk a_pack_pos 0 DC {volts}", f"Rntc a_pack_pos a_dw_th {ntc_ohm}").run(".op")
    pack, th = r.v("a_dw_bp_sns")[-1], r.v("a_dw_th_sns")[-1]
    assert 29.2e3 * (pack / th - 1) == pytest.approx(ntc_ohm, rel=0.03)
    assert pack < 2.0


# --- every pack contact ----------------------------------------------------------------------------------------------
CONTACTS = {
    "milwaukee_m18": (21.0, ("mil_j1", "mil_j2")),
    "hikoki_multivolt": (42.0, ("hik_t", "hik_v", "hik_ls", "hik_ld")),
    "dewalt_20v_60v": (21.0, ("dw_c1", "dw_c2", "dw_c3", "dw_c4", "dw_th")),
    "makita_xgt": (42.0, ("xgt_tr", "xgt_ds")),
}
NOT_MCU_IO = {"4", "5", "6"}  # supply, ground, reset
RESISTOR_WATTS = {"R_0805_2012Metric": 0.125, "R_1206_3216Metric": 0.25, "R_2512_6332Metric": 2.0}


@pytest.mark.parametrize("brand", CONTACTS)
@pytest.mark.parametrize("mcu_on", [True, False])
@pytest.mark.parametrize("driven", [0.0, 3.3])
def test_full_pack_voltage_on_every_contact_is_survived(brand, mcu_on, driven):
    """STM32G031 abs. max. (DS12992 table 21): VDD 4.0 V, and an analog-capable pin at most 4.0 V."""
    if driven and not mcu_on:
        pytest.skip("a dead MCU drives nothing")
    if driven and brand == "dewalt_20v_60v":
        pytest.skip("the firmware refuses a bleed at such a tap: testBleedLockoutOnAnyTapAboveItsCells in firmware/tests")
    volts, contacts = CONTACTS[brand]
    d = adapter(brand, f"Vpk a_pack_pos 0 DC {volts}", *(f"Vc{c} a_{c} 0 DC {volts}" for c in contacts), mcu_on=mcu_on)
    board = d.boards["a_"].parts
    outputs = {net for net in board["U1"]["p"].values() if net.endswith(("_TX", "_TXD")) or net.startswith("BLD_")}
    if mcu_on:
        d.add(*(f"Vo{net} {d.n('a_', net)} 0 DC {driven}" for net in outputs))
    r = d.run(".op")
    simulated = {net for net in board["U1"]["p"].values() if f"v({d.n('a_', net)})" in r.d}  # the dock bus has no parts on the adapter
    pins = {net: float(r.v(d.n("a_", net))[-1]) for number, net in board["U1"]["p"].items() if net in simulated and number not in NOT_MCU_IO}
    assert {net for net in board["U1"]["p"].values() if net.endswith(("_RX", "_RXD", "_SNS")) or net.startswith("ADC_C")} <= pins.keys()
    assert max(pins.values()) < 4.0 and min(pins.values()) > -0.3, pins
    assert r.v("a_adapt_3v3")[-1] < 4.0
    watts = {
        ref: float((r.v(d.n("a_", part["p"]["1"]), d.n("a_", part["p"]["2"]))[-1]) ** 2 / num(part["v"]) / RESISTOR_WATTS[part["f"]])
        for ref, part in board.items() if ref.startswith("R")
    }
    assert max(watts.values()) < 0.8, watts


@pytest.mark.parametrize("contact", ["t", "v", "ls", "ld"])
def test_hikoki_contacts_idle_high_and_read_both_levels(contact):
    """Thresholds of the STM32G031: 0.3 and 0.7 of its supply."""
    r = adapter("hikoki_multivolt", "Vq1 a_hik_v_tx 0 DC 0", "Vq2 a_hik_ls_tx 0 DC 0").run(".op")
    assert r.v(f"a_hik_{contact}_rx")[-1] > 0.7 * 3.3
    r = adapter("hikoki_multivolt", "Vq1 a_hik_v_tx 0 DC 0", "Vq2 a_hik_ls_tx 0 DC 0", f"Rl a_hik_{contact} 0 100").run(".op")
    assert r.v(f"a_hik_{contact}_rx")[-1] < 0.3 * 3.3


def test_hikoki_t_reads_high_with_the_pack_load_that_the_published_reader_accepts():
    """PocketOBI-BSL reads real packs with 4.7k to 3.3 V, which stays above 0.7 VDD down to about 14k in the pack."""
    r = adapter("hikoki_multivolt", "Vq1 a_hik_v_tx 0 DC 0", "Vq2 a_hik_ls_tx 0 DC 0", "Rpack a_hik_t 0 15k").run(".op")
    assert r.v("a_hik_t_rx")[-1] > 0.7 * 3.3


# --- plugging things in ----------------------------------------------------------------------------------------------
@pytest.mark.parametrize("volts", [12, 25.2])
@pytest.mark.parametrize("lead_h", [0.5e-6, 3e-6])
def test_barrel_hot_plug_overshoot(volts, lead_h):
    d = brick(Deck(None).rails().quiet().relay_k1().add("Rl vin_bus 0 60"), volts, 5e-6, lead_h)
    r = d.run(".tran 50n 150u 0 50n")
    assert r.v("vin_bus").max() < 45, "C5 is 50 V, TPS54360/AO4421/LM74700 60 V"
    assert np.abs(r.v("q1_gate", "vin_ext")).max() < 16


@pytest.mark.parametrize("can_sink", [True, False])
def test_barrel_plugged_while_on_usb_does_not_reach_the_pc(can_sink):
    d = usb_port(brick(Deck(None).rails(4.9).quiet().relay_k1().add("Rl vin_bus 0 12"), 24, 2e-5), can_sink)
    r = d.run(".tran 50n 400u 0 50n")
    assert r.v("vin_bus")[-1] > 22
    assert r.v("usb_j2_vbus").max() < 5.5 and r.v("h1").max() < 5.5


@pytest.mark.parametrize("brand,volts", [("makita_lxt", 21), ("dewalt_20v_60v", 63)])
def test_pack_hot_plug_overshoot(brand, volts):
    d = Deck(brand).rails().quiet().relay_k1().pack(f"PWL(0 0 10u 0 10.02u {volts} 1 {volts})", l_h=1.5e-6).add("Vvb vin_bus 0 DC 12")
    r = d.run(".tran 20n 60u 0 20n")
    assert r.v("pack_pos").max() < 120 and r.v("load_sw_node").max() < 120
    assert r.v("load_gate").max() < 1.5, "plug-in must not turn the pulse FET on"
    assert np.abs(r.v("q_hvs_g", "pack_pos")).max() < 16


# --- supplies --------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("v_usb", [5.1, 4.75])
def test_usb_only_supply_holds_3v3(v_usb):
    r = Deck(None).buck5(0.5).quiet().relay_k1().add(f"Vh usb_j2_vbus 0 PWL(0 0 5m {v_usb} 1 {v_usb})").run(".tran 5u 12m 0 5u")
    assert r.v("p3v3_main")[-1] > 3.2 and r.v("p5v_main")[-1] > 4.4


@pytest.mark.parametrize("brand", BRANDS)
@pytest.mark.parametrize("volts", [5.1, 24])
def test_adapter_supply_switch_on_does_not_brown_out_the_base(brand, volts):
    d = Deck(brand).rails(4.9).quiet("ADAPT_VBUS_EN").gpio("ADAPT_VBUS_EN", "PWL(0 0 20u 0 21u 3.3 1 3.3)").relay_k1()
    d.add(f"Rl vin_bus 0 {volts**2 / 2.2:.1f}")
    r = (usb_port(d, False) if volts < 6 else brick(d, volts)).run(".tran 2u 15m 0 2u")
    assert r.v("vin_bus").min() > 4.5
    assert np.abs(r.i("vq6d")).max() < 6.2, "AO4421 continuous drain current"
    assert r.v("a_adapt_vbus")[-1] > 0.97 * r.v("vin_bus")[-1]


@pytest.mark.parametrize("brand", BRANDS)
def test_adapter_logic_supply_and_i2c_edges(brand):
    d = Deck(brand).rails().quiet("ADAPT_3V3_EN").gpio("ADAPT_3V3_EN", "PWL(0 0 20u 0 21u 3.3 1 3.3)").relay_k1()
    r = d.add("Vvb vin_bus 0 DC 12", "Rmcu a_adapt_3v3 0 330", "Rmain p3v3_main 0 10").run(".tran 50n 300u 0 50n")
    assert r.v("p3v3_main").min() > 3.0 and r.v("a_adapt_3v3")[-1] > 3.2
    d = Deck(brand).rails().quiet("ADAPT_3V3_EN").gpio("ADAPT_3V3_EN", "DC 3.3").relay_k1()
    d.add("Vvb vin_bus 0 DC 12", "Cb1 i2c_dock_sda 0 60p", "Cb2 a_i2c_dock_sda 0 40p", ".model SWI SW(Ron=20 Roff=1e9 Vt=.5 Vh=.1)",
          "Vi ic 0 PWL(0 1 2u 1 2.01u 0 1 0)", "Si i2c_dock_sda 0 ic 0 SWI")
    r = d.run(".tran 2n 5u 0 2n")
    w = r.v("i2c_dock_sda")
    t = [r.x[(r.x > 2e-6) & (w > th)][0] for th in (0.99, 2.31)]
    assert t[1] - t[0] < 300e-9


# --- wake path -------------------------------------------------------------------------------------------------------
def wake(vin, vpack, r_pack=0.08):
    """(current into the pack, watts in R60)"""
    d = Deck("makita_lxt").rails().quiet("RLY_K1_WAKE", "WAKE_CC_EN").gpio("RLY_K1_WAKE", "DC 3.3").gpio("WAKE_CC_EN", "DC 3.3")
    r = d.relay_k1().pack(vpack, r_pack).add(f"Vvb vin_bus 0 DC {vin}", "Vtx a_mak_1w_tx 0 DC 0").run(".op")
    v, ohm = r.v("wake_sw")[-1] - r.v("wake_diode_in")[-1], num(d.boards[""].parts["R60"]["v"])
    return v / ohm, v * v / ohm


def test_wake_path_reaches_a_low_pack_and_never_backfeeds():
    assert wake(24, 12.5)[0] > 0.025 and abs(wake(12, 21)[0]) < 1e-3


def test_wake_resistor_survives_a_dead_short_forever():
    assert wake(25.2, 0.0)[1] < 2.0 and wake(25.2, 12.5)[1] < 1.0


def test_wake_current_into_a_full_pack_is_trickle_only():
    """The converter can't be voltage-limited in hardware, so the current is: below C/200 of a 2 Ah pack even with the
    firmware limits (10 s, 4.1 V/cell, watchdog reset) failed.  They are tested in firmware/tests testWakeSupervisor."""
    assert wake(24, 21)[0] < 0.010
    assert 10 * wake(24, 20.5)[0] / 3600 < 1e-4, "charge delivered in one 10 s wake (Ah)"


# --- data lines ------------------------------------------------------------------------------------------------------
MAK_OFF = "Vtx a_mak_1w_tx 0 DC 0"


def test_idle_data_line_reads_high():
    r = adapter("makita_lxt", MAK_OFF).run(".op")
    assert r.v("a_mak_1w_rx")[-1] > 0.7 * 3.3 + 0.15


def test_data_pin_shorted_to_pack_plus_does_not_lift_the_logic_supply_makita():
    for logic_on in (0, 1):
        d = Deck("makita_lxt").rails().quiet("ADAPT_3V3_EN").gpio("ADAPT_3V3_EN", f"DC {3.3 * logic_on}").relay_k1().pack(21)
        r = d.add("Vvb vin_bus 0 DC 12", "Rmcu a_adapt_3v3 0 660", "Vf a_mak_1w 0 DC 21", MAK_OFF).run(".op")
        assert r.v("a_adapt_3v3")[-1] < 3.6 and r.v("p3v3_main")[-1] < 3.6 and r.v("a_mak_1w_rx")[-1] < 5.5


MIL_BIT = 208e-6  # 4800 baud


@pytest.mark.parametrize("volts", [12.0, 21.0])
def test_milwaukee_data_levels_and_edges(volts):
    """4800 baud with 1 nF of pack and cable. J1 comes back at pack voltage. m18-protocol measured
    8.8 V on J2 behind a pull-up to B+. With the usual 10 kOhm there, the pack's input is about 10 kOhm (inferred)."""
    d = adapter("milwaukee_m18", f"Vpk a_pack_pos 0 DC {volts}", "Cw2 a_mil_j2 0 1n", "Rp a_mil_j2 0 10k",
                f"Vtxd a_mil_txd 0 PULSE(0 3.3 {MIL_BIT} 1u 1u {MIL_BIT} {2 * MIL_BIT})",
                f"Vj1 j1s 0 PULSE({volts} 0 {MIL_BIT} 1u 1u {MIL_BIT} {2 * MIL_BIT})", "Rj1 j1s a_mil_j1 1k", "Cw1 a_mil_j1 0 1n")
    r = d.run(f".tran 1u {4 * MIL_BIT} 0 1u")
    j2, rx = r.v("a_mil_j2"), r.v("a_mil_rxd")
    middle = lambda bit: (bit + 0.5) * MIL_BIT
    assert 0.45 * volts < r.at(j2, middle(1)) < 12.0 and r.at(j2, middle(2)) < 0.3
    assert r.at(rx, middle(1)) < 0.3 * 3.3 and r.at(rx, middle(2)) > 0.7 * 3.3
    falling = r.x[(r.x > 2 * MIL_BIT) & (j2 < 0.1 * volts)][0] - 2 * MIL_BIT
    assert falling < 0.25 * MIL_BIT, f"J2 falls in {falling * 1e6:.0f} us"


XGT_BIT = 104e-6  # 9600 baud


def xgt(*lines, vbus=12.0):
    d = Deck("makita_xgt", only_adapter=True).add("Rs a_sgnd 0 0.01", "Rn a_pack_neg 0 0.02", "V3 a_adapt_3v3 0 DC 3.3")
    return d.add(f"Vb a_adapt_vbus 0 DC {vbus}", *lines)


@pytest.mark.parametrize("vbus", [4.7, 12.0, 24.0])
def test_xgt_sends_5v_pulses_and_releases_the_line(vbus):
    """The line falls through our pull-down only. 1 nF of pack and cable. Low is 0.3 VDD of a 3.3 V CMOS input.
    Both are assumptions: Makita publishes neither the pack's input nor its capacitance."""
    r = xgt(f"Vtx a_xgt_tr_tx 0 PULSE(0 3.3 {XGT_BIT} 1u 1u {XGT_BIT} {2 * XGT_BIT})", "Cw a_xgt_tr 0 1n", vbus=vbus)
    r = r.run(f".tran 1u {4 * XGT_BIT} 0 1u")
    tr, rx = r.v("a_xgt_tr"), r.v("a_xgt_tr_rx")
    middle = lambda bit: (bit + 0.5) * XGT_BIT
    assert 3.6 < r.at(tr, middle(1)) < 5.1 and r.at(tr, middle(2)) < 0.3 * 3.3
    assert r.at(rx, middle(1)) > 0.7 * 3.3 and r.at(rx, middle(2)) < 0.3 * 3.3


def test_xgt_reads_the_answer_of_the_pack():
    r = xgt("Vtx a_xgt_tr_tx 0 DC 0", f"Vp p 0 PULSE(0 5 {XGT_BIT} 1u 1u {XGT_BIT} {2 * XGT_BIT})", "Rp p a_xgt_tr 1k", "Cw a_xgt_tr 0 1n")
    r = r.run(f".tran 1u {4 * XGT_BIT} 0 1u")
    rx = r.v("a_xgt_tr_rx")
    assert r.at(rx, 1.5 * XGT_BIT) > 0.7 * 3.3 and r.at(rx, 2.5 * XGT_BIT) < 0.3 * 3.3


def test_xgt_line_is_released_in_the_bootloader_and_with_an_open_pin():
    """The ROM bootloader may drive PA2 high (USART2_TX, AN2606); the base takes ADAPT_VBUS away first."""
    assert xgt("Vbl a_xgt_tr_tx 0 DC 3.3", vbus=0).run(".op").v("a_xgt_tr")[-1] < 0.3
    assert xgt("Ropen a_xgt_tr_tx 0 10Meg").run(".op").v("a_xgt_tr")[-1] < 0.3


def test_xgt_survives_an_open_b_minus_during_a_load_pulse():
    """The load pulls B- of a full pack 42 V below SGND, and TR with it."""
    r = xgt("Vtx a_xgt_tr_tx 0 DC 0", "Vtr a_xgt_tr 0 DC -42").run(".op")
    assert r.v("a_xgt_5v")[-1] - r.v("a_xgt_tr_5v")[-1] < 0.8 * 60  # Si2309CDS: 60 V
    assert abs(r.v("a_xgt_tr_drv")[-1] + 42) < 0.05  # nothing flows through R4 into the pack
    assert r.v("a_xgt_tr_rx")[-1] > -0.4


def test_milwaukee_j2_is_low_with_a_blank_or_dead_mcu():
    """J2 held high tells the pack that a charger is there."""
    bootloader = "Rbl a_adapt_3v3 a_mil_txd 25k"  # weakest pull-up of the ROM bootloader on PA2
    for d in (adapter("milwaukee_m18", "Vpk a_pack_pos 0 DC 21", bootloader), adapter("milwaukee_m18", "Vpk a_pack_pos 0 DC 21", mcu_on=False)):
        assert d.run(".op").v("a_mil_j2")[-1] < 1.0


def test_values_parse():
    assert num("10mR_1%") == 0.01 and num("10uF_50V") == pytest.approx(1e-5) and num("49.9k") == 49900
