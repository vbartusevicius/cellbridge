"""Base + adapter ngspice tests on decks emitted from the released boards (hardware/tests/spice/cbsim.py).

strict xfail = confirmed open design fault (gate-EVT-2026-12-26.md); remove the marker only with the fix.
Models are datasheet-fitted approximations: a pass is not bench evidence."""
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent / "spice"))
from cbsim import BIAS, BRANDS, Deck, copper_r, fixture_mohm, num  # noqa: E402

BOOST = {"dewalt_20v_60v": dict(nfet="q6", zener="dz1", pfet="q5", wake="a_dw_wake_r", vout=49.92),
         "hikoki_multivolt": dict(nfet="q5", zener="dz2", pfet="q4", wake="a_hik_wake_r", vout=42.58)}
ONE_SHOT = "PULSE(0 3.3 2m 1u 1u 1m 10)"
fault = lambda why: pytest.mark.xfail(strict=True, raises=AssertionError, reason=f"OPEN DESIGN FAULT: {why}")  # noqa: E731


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
    d = Deck(brand, boost=True)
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
FIXTURE_MOHM = {"makita_lxt": 118, "milwaukee_m18": 118, "hikoki_multivolt": 133, "dewalt_20v_60v": 138, "dyson_v6_v15": 131}


@pytest.mark.parametrize("brand", BRANDS)
def test_fixture_resistance_constant_matches_the_released_copper(brand):
    assert FIXTURE_MOHM[brand] == pytest.approx(fixture_mohm(brand), abs=2)


def test_shunt_is_sensed_at_its_own_pads():
    """The load current must not share copper with the INA228 sense lines: 1 mOhm would be a 10 % error on 10 mOhm."""
    for net, start, pad, sense in (("PACK_NEG", ("J1", {"6", "7", "8"}), ("R39", {"1"}), ("U7", "9")),
                                   ("GND", ("Q2", {"3"}), ("R39", {"2"}), ("U7", "10"))):
        shared = copper_r(None, net, start, pad) - copper_r(None, net, start, pad, probe=sense)
        assert shared < 0.2e-3, f"{net}: {shared * 1e3:.1f} mOhm of load copper in the shunt reading"


@pytest.mark.parametrize("brand,volts", [("makita_lxt", 18), ("makita_lxt", 12.5), ("dewalt_20v_60v", 54)])
@pytest.mark.parametrize("mohm", [30, 100, 300])
def test_pulse_measures_pack_resistance(brand, volts, mohm):
    """INA228 at HV_DIV_MID (195.3 uV steps) before the pulse and 2.5-4.3 ms into it; 1 uV-class shunt reading."""
    r, i = pulse(brand, volts, r_pack=mohm / 1e3)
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
    assert [r.v(f"a_adc_c{i}")[-1] for i in range(1, 5)] == pytest.approx([4.2 * i / 21 for i in range(1, 5)], rel=0.01)
    r = cells("dyson_v6_v15", "dys_c", 5).run(".op")
    v = [r.v(f"a_dys_c{i}_sns")[-1] for i in range(1, 6)]
    assert v == pytest.approx([4.2 * i * 27 / 227 for i in range(1, 6)], rel=0.01) and max(v) < 3.0


def test_dewalt_bleed_resistors_inside_rating():
    r = cells("dewalt_20v_60v", "dw_c", 4).add(*[f"Vb{i} a_bld_{i} 0 DC 3.3" for i in range(1, 5)]).run(".op")
    ohm = [num(Deck("dewalt_20v_60v", only_adapter=True).boards["a_"].parts[f"R{i + 8}"]["v"]) for i in range(1, 5)]
    w = [float((r.v(f"a_dw_c{i}")[-1] - r.v(f"a_bld_d{i}")[-1]) ** 2 / o) for i, o in zip(range(1, 5), ohm)]
    assert max(w) <= 0.6 * 0.125, w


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
    r = (usb_port(d, False) if volts < 6 else brick(d, volts)).run(".tran 0.2u 600u 0 0.2u")
    assert r.v("vin_bus").min() > 4.5
    assert np.abs(r.i("vq6d")).max() < 40, "AO4421 IDM / PPTC Imax"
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


# --- adapter boost ---------------------------------------------------------------------------------------------------
def gate_net(brand, vbus, vtn):
    b = BOOST[brand]
    r = Deck(brand, only_adapter=True, vtn=vtn).add("V3 a_adapt_3v3 0 DC 3.3", "Rs a_sgnd 0 0.01", f"Vb a_adapt_vbus 0 DC {vbus}", "Ven a_bst_en 0 DC 3.3").run(".op")
    return (abs(r.i(f"va_{b['zener']}")[-1]) * r.v("a_adapt_vbus", "a_bst_pg")[-1], abs(r.i(f"va_{b['nfet']}d")[-1]) * r.v("a_bst_pgd", "a_sgnd")[-1])


@pytest.mark.parametrize("brand", BOOST)
def test_boost_gate_network_ok_at_12v(brand):
    z, q = gate_net(brand, 12, 1.8)
    assert z < 0.35 and q < 0.225


@pytest.mark.parametrize("vtn", [1.0, 1.8, 2.5])
@pytest.mark.parametrize("brand", BOOST)
def test_boost_gate_network_survives_26v(brand, vtn):
    z, q = gate_net(brand, 26, vtn)
    assert z < 0.35 and q < 0.225, f"zener {z:.2f} W (0.35), 2N7002 {q:.2f} W (0.225)"


def boost_switch_on(brand, volts, mutate=False):
    """BST_EN on at 1 ms (converter not switching): coil peak, PFET peak, zener watts; mutate shorts the gate resistor"""
    b = BOOST[brand]
    d = Deck(brand, bias={k: 1.0 for k in BIAS}).rails().quiet("ADAPT_VBUS_EN", "ADAPT_3V3_EN")
    d.gpio("ADAPT_VBUS_EN", "DC 3.3").gpio("ADAPT_3V3_EN", "DC 3.3").relay_k1()
    d.add(f"Rl vin_bus 0 {volts**2 / 2.2:.1f}", "Ven ens 0 PWL(0 0 1m 0 1.001m 3.3 1 3.3)", "Ren ens a_bst_en 50", "Rbl a_hv_wake_out 0 100k")
    if mutate:
        d.add("Rmut a_bst_pg a_bst_pgd 0.01")
    r = brick(d, volts).run(".tran 5u 60m 0 5u")
    vz = r.v("a_adapt_vbus", "a_bst_pg")
    return r.i("va_l1").max(), np.abs(r.i(f"va_{b['pfet']}d")).max(), (vz * np.abs(r.i(f"va_{b['zener']}"))).max()


@pytest.mark.parametrize("brand", BOOST)
@pytest.mark.parametrize("volts", [12, 26])
def test_boost_input_switch_on_current(brand, volts):
    coil, fet, zener = boost_switch_on(brand, volts)
    assert coil < 3.3 and fet < 3.3 and zener < 0.1, (coil, fet, zener)


@pytest.mark.parametrize("brand", BOOST)
def test_mutation_shorted_gate_resistor_is_caught(brand):
    coil, fet, zener = boost_switch_on(brand, 20, mutate=True)
    assert zener > 0.35 and coil > 3.3, (coil, fet, zener)


@pytest.mark.parametrize("brand", BOOST)
def test_adapter_supply_step_does_not_turn_the_boost_switch_on(brand):
    d = Deck(brand).rails().quiet("ADAPT_VBUS_EN").gpio("ADAPT_VBUS_EN", "PWL(0 0 100u 0 101u 3.3 1 3.3)").relay_k1()
    r = brick(d.add("Rl vin_bus 0 260", "Rbl a_hv_wake_out 0 100k"), 24).run(".tran 5u 30m 0 5u")
    assert r.v("a_adapt_vbus")[-1] > 22 and r.v("a_bst_vin").max() < 3.0


@pytest.mark.parametrize("brand", BOOST)
def test_boost_stops_at_once_when_bst_en_falls(brand):
    """The PFET gate decays over ~100 ms; D4/D5 must already hold EN/UVLO below 1.45 V."""
    d = Deck(brand, only_adapter=True).add("V3 a_adapt_3v3 0 DC 3.3", "Rs a_sgnd 0 0.01", "Vb a_adapt_vbus 0 DC 26", "Rbl a_hv_wake_out 0 100k",
                                           "Ven ens 0 PWL(0 0 1m 0 1.001m 3.3 200m 3.3 200.001m 0 1 0)", "Ren ens a_bst_en 50")
    r = d.run(".tran 20u 230m 0 20u")
    assert r.at(r.v("a_bst_enuv"), 0.199) > 1.6 and r.at(r.v("a_bst_vin"), 0.202) > 20
    assert r.win(r.v("a_bst_enuv"), 0.2001, 0.23).max() < 1.0


@pytest.mark.parametrize("brand,volts,ilim", [("dewalt_20v_60v", 12, 1.63), ("dewalt_20v_60v", 20, 2.12), ("hikoki_multivolt", 12, 1.63), ("hikoki_multivolt", 20, 2.12)])
def test_boost_switching_start_up_and_regulation(brand, volts, ilim):
    b = BOOST[brand]
    d = Deck(brand, boost=True, only_adapter=True).add("V3 a_adapt_3v3 0 DC 3.3", "Rs a_sgnd 0 0.01", "Rn a_pack_neg 0 0.02", f"Vb vb 0 DC {volts}", "Rb vb a_adapt_vbus 0.25",
                                                       "Ven ens 0 PWL(0 0 20u 0 21u 3.3 1 3.3)", "Ren ens a_bst_en 50", "Vpk a_pack_pos 0 DC 18",
                                                       f".ic v(a_bst_pg)={volts - 1.7}")   # skip the first ~10 ms of the gate ramp
    if "hikoki" in brand:
        d.add("Vcp a_hik_c_plus 0 DC 18")
    r = d.run(".tran 50n 24m 0 50n", ilim=ilim, reltol=5e-3, opts="chgtol=1e-12 trtol=7")
    out, t1 = r.v("a_hv_wake_out"), r.x[-1]
    assert r.avg(out, t1 - 5e-4, t1) == pytest.approx(b["vout"], rel=0.03)
    assert out.max() < 1.08 * b["vout"] and r.v("a_bst_sw").max() < 76.5
    over, longest = 0.0, 0.0            # ns-long node-discharge spikes at turn-on are blanked in the IC
    for hot, dt in zip(r.i("va_u3sw") > ilim + 0.15, np.diff(r.x, prepend=0)):
        over = over + dt if hot else 0.0
        longest = max(longest, over)
    assert longest < 50e-9, f"switch over its current limit for {longest * 1e9:.0f} ns"
    ohm = num(next(q["v"] for q in d.boards["a_"].parts.values() if q["v"].endswith("k_2W")))
    assert 0.015 < r.avg(r.v("a_hv_wake_out", b["wake"]) / ohm, t1 - 5e-4, t1) < 0.035
    assert (1.02 * b["vout"]) ** 2 / ohm < 2.0, "wake resistor survives a pack at 0 V"


# --- data lines ------------------------------------------------------------------------------------------------------
LINE = {"makita_lxt": ("a_mak_1w", "a_mak_1w_rx"), "hikoki_multivolt": ("a_hik_ld_data", "a_hik_ld_data_mcu"), "dyson_v6_v15": ("a_dys_data", "a_dys_data_mcu")}


@pytest.mark.parametrize("brand", LINE)
def test_idle_data_line_reads_high(brand):
    r = Deck(brand, z_n=8, only_adapter=True).add("V3 a_adapt_3v3 0 DC 3.3", "Rs a_sgnd 0 0.01", "Vb a_adapt_vbus 0 DC 0", *(["Vtx a_mak_1w_tx 0 DC 0"] if "makita" in brand else [])).run(".op")
    assert r.v(LINE[brand][1])[-1] > 0.7 * 3.3 + 0.15


def test_milwaukee_line_levels_and_edges():
    """J2 single-wire UART at 4800 baud (208 us bits) with 1 nF of pack + cable: clean levels both ways, edges << 1 bit."""
    d = Deck("milwaukee_m18", only_adapter=True).add("V3 a_adapt_3v3 0 DC 3.3", "Rs a_sgnd 0 0.01", "Vb a_adapt_vbus 0 DC 12", "Vslp a_mil_slp_n 0 DC 3.3",
                                                     "Cpack a_mil_j2_hvuart 0 1n", "Vtxd a_mil_txd 0 PULSE(3.3 0 100u 1u 1u 208u 416u)")
    r = d.run(".tran 1u 1200u 0 1u")
    bus, rx = r.v("a_mil_j2_hvuart"), r.v("a_mil_rxd")
    lo, hi = r.at(bus, 290e-6), r.at(bus, 505e-6)
    assert lo < 0.2 * 12 and hi > 0.8 * (12 - 1.0), (lo, hi)
    assert r.at(rx, 290e-6) < 0.5 and r.at(rx, 505e-6) > 3.0
    t_rx = r.x[(r.x > 308e-6) & (rx > 2.31)][0] - 308e-6
    assert t_rx < 0.25 * 208e-6, f"receive edge {t_rx * 1e6:.0f} us late"


@pytest.mark.parametrize("brand", LINE)
@pytest.mark.parametrize("logic_on", [0, 1])
def test_data_pin_shorted_to_pack_plus_does_not_lift_the_logic_supply(brand, logic_on):
    d = Deck(brand).rails().quiet("ADAPT_3V3_EN").gpio("ADAPT_3V3_EN", f"DC {3.3 * logic_on}").relay_k1().pack(21)
    d.add("Vvb vin_bus 0 DC 12", "Rmcu a_adapt_3v3 0 660", f"Vf {LINE[brand][0]} 0 DC 21", *(["Vtx a_mak_1w_tx 0 DC 0"] if "makita" in brand else []))
    r = d.run(".op")
    assert r.v("a_adapt_3v3")[-1] < 3.6 and r.v("p3v3_main")[-1] < 3.6 and r.v(LINE[brand][1])[-1] < 5.5


def test_values_parse():
    assert num("10mR_1%") == 0.01 and num("4.7uF_100V") == pytest.approx(4.7e-6) and num("49.9k") == 49900
