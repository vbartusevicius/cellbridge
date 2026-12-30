"""Companion Workbench, 10 YAML Vendor Packs, Multi-Vendor HIL Simulator & WebUI Asset Tests."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "software"))
sys.path.insert(0, str(ROOT / "software" / "webui"))

import pytest
from cellbridge.hil_simulator import MultiVendorHilBench
from cellbridge.workbench import PackSnapshot, Verdict, evaluate_pack, load_vendor_packs
from pack_web_assets import pack_assets


def test_all_ten_yaml_vendor_packs_loaded_and_valid() -> None:
    packs = load_vendor_packs()
    assert len(packs) == 10
    expected = {
        "makita_lxt_18v",
        "milwaukee_m18",
        "hikoki_multivolt",
        "dewalt_20v_xr",
        "dewalt_60v_flexvolt",
        "bosch_pro_18v",
        "makita_xgt_40v",
        "dyson_v6_v15",
        "ego_56v_arc",
        "hilti_nuron_ro",
    }
    assert set(packs.keys()) == expected
    assert packs["dewalt_60v_flexvolt"].capabilities.hv_60v_plus is False
    assert packs["dewalt_60v_flexvolt"].series_cells == 5
    assert packs["hilti_nuron_ro"].capabilities.read_only_legal_guard is True
    assert packs["hilti_nuron_ro"].capabilities.soft_lockout_reset is False


@pytest.mark.parametrize("vendor_id", ["milwaukee_m18", "hikoki_multivolt", "dyson_v6_v15"])
def test_voltage_only_adapters_claim_no_data_balance_or_reset(vendor_id: str) -> None:
    capabilities = load_vendor_packs()[vendor_id].capabilities
    assert not capabilities.digital_telemetry
    assert not capabilities.external_balancing
    assert not capabilities.soft_lockout_reset


def test_hil_bench_multi_vendor_safety_and_balancing() -> None:
    bench = MultiVendorHilBench()

    # 1. Makita LXT healthy soft-lock -> reset allowed
    res_mak = bench.simulate_scenario(
        PackSnapshot("makita_lxt_18v", "MK-001", (3850, 3860, 3855, 3845, 3850), 23.0, 28.0, 110, soft_locked=True)
    )
    assert res_mak.reset_executed is True

    # 2. Makita LXT dendrite hazard (<2.5V) -> HARD RED BLOCK
    res_fire = bench.simulate_scenario(
        PackSnapshot("makita_lxt_18v", "MK-BAD", (3800, 3800, 1850, 3800, 3800), 23.0, 45.0, 120, soft_locked=True)
    )
    assert res_fire.report.verdict == Verdict.RED_HAZARD
    assert res_fire.reset_executed is False

    # 3. A FlexVolt pack in its 60 V state does not belong on the 20 V adapter -> RED BLOCK
    fv_60v = evaluate_pack(
        bench.vendors["dewalt_60v_flexvolt"],
        PackSnapshot("dewalt_60v_flexvolt", "DW-60V", tuple([4000] * 15), 24.0, 35.0, 40),
    )
    assert fv_60v.verdict == Verdict.RED_HAZARD
    assert fv_60v.balance_allowed is False

    # 4. DeWalt 5S 300mV drift -> external balance reduces the spread
    res_dewalt = bench.simulate_scenario(
        PackSnapshot("dewalt_20v_xr", "DW-01", (3650, 3960, 3955, 3950, 3945), 22.0, 42.0, 210),
        balance_steps=15,
    )
    assert res_dewalt.report.balance_allowed is True
    assert res_dewalt.post_balance_spread_mv < 200

    # 5. Hilti Nuron -> strictly read-only legal guard
    res_hilti = bench.simulate_scenario(
        PackSnapshot("hilti_nuron_ro", "HL-01", (3900, 3900, 3900, 3900, 3900, 3900), 24.0, 18.0, 60, soft_locked=True)
    )
    assert res_hilti.reset_executed is False
    assert "READ-ONLY" in res_hilti.report.headline


def test_offline_webui_gzip_asset_packing() -> None:
    raw_len, gz_len = pack_assets()
    assert raw_len > 2000
    assert gz_len < raw_len
    assert (ROOT / "firmware" / "include" / "cellbridge" / "WebAssets.hpp").exists()
