"""CellBridge Rev A — Reference Swappable HV Brand Adapter Cartridge (SKiDL).

Demonstrates the vendor-specific cartridge architecture:
  - Mates to Base Universal Dock (`J1_PWR` XT60 + `J1_SIG` 2x7 14-pin keyed header)
  - Mandatory `DS28E07` 1-Wire Auto-ID EEPROM + precision ID resistor (`ADAPT_ID`)
  - Vendor-local 12 V open-drain driver for Milwaukee M18 `J2` / Makita XGT `TR`
    (with 36 V TVS protection against counterfeit XGT clones)
  - DeWalt FlexVolt 60 V mechanical slide-switch interlock (`SW_FV`) routed to `COM_C`
  - Optional vendor-local 24V->63V boost module header fed from `ADAPT_VBUS_OUT`
"""

from __future__ import annotations

from pathlib import Path

from skidl import Circuit, Net, generate_netlist

from circuit_base import _cap, _diode_2pin, _make_part, _res, _sot23_fet


def build_hv_adapter_circuit() -> Circuit:
    c = Circuit(name="CellBridge_HV_Adapter_Ref_RevA")
    gnd = Net("GND", circuit=c)
    pack_pos = Net("PACK_POS", circuit=c)
    pack_neg = Net("PACK_NEG", circuit=c)
    adapt_vbus = Net("ADAPT_VBUS_IN", circuit=c)
    adapt_id = Net("ADAPT_ID", circuit=c)
    com_a = Net("COM_A", circuit=c)
    com_b = Net("COM_B", circuit=c)
    com_c = Net("COM_C", circuit=c)
    com_d = Net("COM_D", circuit=c)
    ntc = Net("NTC_SENSE", circuit=c)
    id_res = Net("ID_RES_SENSE", circuit=c)

    # Base Dock mating connectors
    j_pwr = _make_part(
        c, "XT60PW_M", "J", "J_DOCK_PWR", "DOCK_PWR_M",
        "Connector_AMASS:AMASS_XT60PW-M_1x02_P7.20mm_Horizontal",
        [("1", "NEG"), ("2", "POS")], mpn="XT60PW-M", lcsc="HAND_FIT", jlc_class="HandFit", manufacturer="AMASS",
    )
    j_pwr["1"] += pack_neg
    j_pwr["2"] += pack_pos

    j_sig = _make_part(
        c, "DOCK_14P_M", "J", "J_DOCK_SIG", "DOCK_SIG_14P",
        "Connector_PinHeader_2.54mm:PinHeader_2x07_P2.54mm_Horizontal",
        [(str(i), f"P{i}") for i in range(1, 15)],
        mpn="PinSocket_2x07_2.54", lcsc="HAND_FIT", jlc_class="HandFit", manufacturer="Generic",
    )
    j_sig["1"] += adapt_id
    j_sig["2"] += adapt_vbus
    j_sig["3"] += com_a
    j_sig["4"] += com_b
    j_sig["5"] += com_c
    j_sig["6"] += com_d
    j_sig["7"] += ntc
    j_sig["8"] += id_res
    for ch in range(1, 6):
        j_sig[str(8 + ch)] += Net(f"BAL_C{ch}", circuit=c)
    j_sig["14"] += gnd

    # Mandatory Auto-ID 1-Wire EEPROM (DS28E07) + Precision Analog ID Signature Resistor
    u_id = _make_part(
        c, "DS28E07", "U", "U_ID", "DS28E07P+", "Package_TO_SOT_SMD:SOT-23-6",
        [("1", "IO"), ("2", "GND"), ("3", "NC1"), ("4", "NC2"), ("5", "NC3"), ("6", "NC4")],
        mpn="DS28E07P+T", lcsc="C132312", jlc_class="Extended", manufacturer="Analog Devices",
    )
    u_id["1"] += adapt_id
    u_id["2"] += gnd
    _res(c, "R_CART_ID", "10k", adapt_id, gnd)

    # Vendor-Local HV Open-Drain Level Shifter (e.g., Milwaukee M18 12V J2 TX / XGT 36V Guard)
    hv_com_b = Net("BATT_HV_COM_B", circuit=c)
    _sot23_fet(c, "Q_HV_TX", "2N7002", com_b, gnd, hv_com_b)
    _res(c, "R_HV_TX_PD", "10k", com_b, gnd)
    _res(c, "R_HV_TX_PU", "4.7k", adapt_vbus, hv_com_b, pkg="1206", lcsc="C17958", mpn="1206W4F4701T5E")
    _diode_2pin(c, "D_XGT_TVS", "SMBJ36CA", gnd, hv_com_b, fp="Diode_SMD:D_SMA", lcsc="C382524", mpn="SMBJ36CA", jlc_class="Extended")
    _cap(c, "C_ADAPT_IN", "100nF", adapt_vbus, gnd)

    # DeWalt 60V FlexVolt Mechanical Slide-Switch Interlock (must close to GND before 60V mode!)
    sw_fv = _make_part(
        c, "SW_FLEXVOLT", "SW", "SW_FV", "FLEXVOLT_INTERLOCK", "Button_Switch_SMD:SW_Push_1P1T_XKB_TS-1187A",
        [("1", "A"), ("2", "B")], mpn="TS-1187A-B-A-B", lcsc="C318884", jlc_class="Basic", manufacturer="XKB",
    )
    sw_fv["1"] += com_c
    sw_fv["2"] += gnd

    # Vendor-Local Step-Up Boost Module Option Header (24V -> 63V for 60V+ FlexVolt / EGO packs)
    j_boost = _make_part(
        c, "BOOST_OPT", "J", "J_BOOST_HV", "OPT_BOOST_24_TO_63V",
        "Connector_PinHeader_2.54mm:PinHeader_1x04_P2.54mm_Vertical",
        [("1", "VIN"), ("2", "GND"), ("3", "VOUT_HV"), ("4", "EN")],
        mpn="PinHeader_1x04_2.54", lcsc="HAND_FIT", jlc_class="HandFit", manufacturer="Generic",
    )
    j_boost["1"] += adapt_vbus
    j_boost["2"] += gnd
    j_boost["3"] += pack_pos
    j_boost["4"] += com_d

    # Battery Pack Blade Output Header (10-pin brand contact block)
    j_batt = _make_part(
        c, "BATT_BLADES", "J", "J_BATT", "BRAND_BLADE_BLOCK",
        "Connector_PinHeader_2.54mm:PinHeader_2x07_P2.54mm_Horizontal",
        [(str(i), f"B{i}") for i in range(1, 15)],
        mpn="BRAND_BLADES", lcsc="HAND_FIT", jlc_class="HandFit", manufacturer="Custom",
    )
    j_batt["1"] += pack_pos
    j_batt["2"] += pack_neg
    j_batt["3"] += com_a
    j_batt["4"] += hv_com_b
    j_batt["5"] += ntc
    j_batt["6"] += id_res
    for ch in range(1, 6):
        j_batt[str(6 + ch)] += Net(f"BAL_C{ch}", circuit=c)
    j_batt["12"] += com_c
    j_batt["13"] += com_d
    j_batt["14"] += gnd

    return c


def emit_hv_adapter_netlist(out_path: Path) -> Path:
    circuit = build_hv_adapter_circuit()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    circuit.generate_netlist(file_=str(out_path))
    return out_path
