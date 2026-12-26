#!/usr/bin/env python3
"""Generate real, routed, DRC=0 KiCad 10 2-layer Smart-Edge PCBs + Gerbers + BOM + CPL + 200% SVGs
for ALL 5 CellBridge Brand Adapters (Makita LXT, Milwaukee M18, HiKOKI MultiVolt,
DeWalt 20V/60V FlexVolt, Dyson V7/V8) + Order-Elsewhere Vendor Connectors CSV!

Clean-Sheet Vendor-Isolated Smart-Edge Architecture (60.0 x 38.0 mm, 0805 Basic SMDs):
  - J1   : Upward-facing (+Z) 18P (2x9) vertical blind-mate socket dead-center at (0, 0)
           matching Base PCB J1 1:1 (0.000 mm): PACK+/-, 2x NC HV/SELV Guards, SGND, ADAPT_VBUS,
           ADAPT_3V3, I2C_DOCK_SDA/SCL, ADAPT_NRST, ADAPT_BOOT0, ADAPT_INT_N.
  - U1   : STM32G031F8P6 (TSSOP-20, DS12992) — owns 100% of that brand's timings, protocols,
           cell taps, and safety limits; flashed automatically in-dock over I2C1 (PB6/PB7)
           via ST Factory ROM AN4221 Bootloader (BOOT0=PA14, NRST=PF2) — ZERO ST-Link needed!
  - U2   : AT24C02N-SH-T (SOIC-8, Basic C6200, I2C 0x50) — Hardware Brand ID & Calibration EEPROM
           so Base auto-identifies blank cartridges and flashes the matching brand .bin image!
  - P1/P2: Heavy 14 AWG (2.5 mm^2, Ø2.4 mm plated cup) power lugs w/ built-in NPTH strain relief.
  - J2   : Keyed JST-XH (2.50 mm) shrouded signal plug to clamped OEM terminal block.
"""

from __future__ import annotations

import csv
import json
import shutil
import subprocess
import sys
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pcbnew
import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(REPO_ROOT / "hardware" / "eda"))

from hardware.eda.render_board import (  # noqa: E402
    BoardCanvas,
    ERR_TEXT,
    HEADER,
    MARGIN,
    MASK,
    MASK_COPPER,
    OK_TEXT,
    SILK,
    VIA_RING,
    _draw_board_outline,
    _draw_copper,
    _draw_fab_bodies,
    _draw_pads_and_holes,
    _draw_silk,
    _draw_vias,
    _mm,
)

ADAPTER_BUILD_DIR = REPO_ROOT / "hardware" / "build" / "adapters"
ADAPTER_REL_DIR = REPO_ROOT / "hardware" / "releases" / "evt-reva" / "adapters"
VENDOR_BOM_YAML = REPO_ROOT / "hardware" / "product" / "vendor_connectors_bom.yaml"
FP_LIB_DIR = Path("/usr/share/kicad/footprints")


def _render_adapter_layer(
    board: pcbnew.BOARD,
    layer: int,
    silk_layer: int,
    fab_layer: int,
    title: str,
    out_svg: Path,
    mirror: bool,
    drc_errs: int,
    unconn: int,
) -> None:
    bb = board.GetBoardEdgesBoundingBox()
    bounds = (_mm(bb.GetLeft()), _mm(bb.GetTop()), _mm(bb.GetRight()), _mm(bb.GetBottom()))
    c = BoardCanvas(bounds, mirror=mirror)
    _draw_board_outline(c, board, MASK)
    _draw_copper(c, board, layer, MASK_COPPER, opacity=0.94)
    _draw_vias(c, board, layer, VIA_RING)
    _draw_pads_and_holes(c, board, layer)
    _draw_fab_bodies(c, board, fab_layer)
    _draw_silk(c, board, silk_layer)
    badge_col = OK_TEXT if (drc_errs == 0 and unconn == 0) else ERR_TEXT
    c.text(MARGIN, HEADER * 0.55, title, SILK, 1.60, absolute=True, anchor="start")
    c.text(c.w - MARGIN, HEADER * 0.55, f"DRC: {drc_errs} err / {unconn} open (200%)", badge_col, 1.50, absolute=True, anchor="end")
    c.save(out_svg.with_suffix(""))


@dataclass(frozen=True)
class AdapterSpec:
    slug: str
    title: str
    brand_code: int
    vendor_mpn: str
    sig_pins: list[tuple[str, str]]
    kind: str  # "makita" | "milwaukee" | "hikoki" | "dewalt" | "dyson"
    width_mm: float = 60.0
    height_mm: float = 38.0


ADAPTER_SPECS: list[AdapterSpec] = [
    AdapterSpec(
        slug="makita_lxt",
        title="Makita 18V LXT",
        brand_code=0x01,
        vendor_mpn="643832-8 / DC18RC (Full 6P Charger-Side)",
        kind="makita",
        sig_pins=[
            ("1", "MAK_1W"),
            ("2", "MAK_STAR"),
            ("3", "MAK_CHG_EN"),
            ("4", "MAK_TH"),
        ],
    ),
    AdapterSpec(
        slug="milwaukee_m18",
        title="Milwaukee M18",
        brand_code=0x02,
        vendor_mpn="4931465347 (Full 5P)",
        kind="milwaukee",
        sig_pins=[
            ("1", "MIL_J1_WAKE"),
            ("2", "MIL_J2_HVUART"),
            ("3", "MIL_TH_ID"),
        ],
    ),
    AdapterSpec(
        slug="hikoki_multivolt",
        title="HiKOKI 18V/36V MV",
        brand_code=0x03,
        vendor_mpn="339383 (Full 5P)",
        kind="hikoki",
        sig_pins=[
            ("1", "HV_WAKE_OUT"),
            ("2", "HIK_T_NTC"),
            ("3", "HIK_LD_DATA"),
        ],
        width_mm=64.0,
        height_mm=42.0,
    ),
    AdapterSpec(
        slug="dewalt_20v_60v",
        title="DeWalt 20V/60V FV",
        brand_code=0x04,
        vendor_mpn="N438683 (Full 8P + FlexVolt)",
        kind="dewalt",
        sig_pins=[
            ("1", "DW_C1"),
            ("2", "DW_C2"),
            ("3", "DW_C3"),
            ("4", "DW_C4"),
            ("5", "DW_ID"),
            ("6", "DW_TH"),
        ],
        width_mm=64.0,
        height_mm=42.0,
    ),
    AdapterSpec(
        slug="dyson_v6_v15",
        title="Dyson V7/V8",
        brand_code=0x05,
        vendor_mpn="967834-02 (Full 4P + 6S Probe)",
        kind="dyson",
        sig_pins=[
            ("1", "DYS_DATA"),
            ("2", "DYS_TH"),
        ],
    ),
]


ADAPTER_JLC_ROT_OFFSET: dict[str, float] = {
    "C529334": 270.0,   # STM32G031F8P6 TSSOP-20
    "C7562": 270.0,     # M24C02-RMN6TP SOIC-8
    "C194371": 270.0,   # TJA1027T SOIC-8
    "C7420376": 270.0,  # SRV05-4 SOT-23-6L
    "C8545": 180.0,     # 2N7002 SOT-23
    "C15127": 180.0,    # AO3401A SOT-23
    "C7420333": 180.0,  # BAT54S SOT-23
    "C412437": 0.0,     # US1M SMA
    "C237304": 0.0,     # SS310 SMA
    "C73332": 0.0,      # XL6019E1 TO-263-5
}


def _load_fp(lib_colon_name: str, ref: str, val: str, x: float, y: float, rot: float = 0.0) -> pcbnew.FOOTPRINT:
    lib, name = lib_colon_name.split(":", 1)
    fp = pcbnew.FootprintLoad(str(FP_LIB_DIR / f"{lib}.pretty"), name)
    assert fp is not None, f"Footprint not found: {lib_colon_name}"
    fp.SetReference(ref)
    fp.SetValue(val)
    fp.SetPosition(pcbnew.VECTOR2I(pcbnew.FromMM(x), pcbnew.FromMM(y)))
    fp.SetOrientationDegrees(rot)
    fp.Value().SetVisible(False)
    return fp


def build_single_adapter_pcb(spec: AdapterSpec) -> dict[str, Any]:
    out_build = ADAPTER_BUILD_DIR / spec.slug
    out_rel = ADAPTER_REL_DIR / spec.slug
    out_build.mkdir(parents=True, exist_ok=True)
    out_rel.mkdir(parents=True, exist_ok=True)

    board = pcbnew.BOARD()
    board.SetCopperLayerCount(2)
    ds = board.GetDesignSettings()
    ds.SetCopperLayerCount(2)
    ds.m_TrackMinWidth = pcbnew.FromMM(0.15)
    ds.m_ViasMinSize = pcbnew.FromMM(0.50)
    ds.m_ViasMinDrill = pcbnew.FromMM(0.30)
    ds.m_MinClearance = pcbnew.FromMM(0.15)
    ds.m_CopperEdgeClearance = pcbnew.FromMM(0.35)
    ds.m_SilkClearance = pcbnew.FromMM(0.12)

    hw, hh = spec.width_mm / 2.0, spec.height_mm / 2.0
    corners = [(-hw, -hh), (hw, -hh), (hw, hh), (-hw, hh)]
    for (x0, y0), (x1, y1) in zip(corners, corners[1:] + corners[:1]):
        seg = pcbnew.PCB_SHAPE(board)
        seg.SetShape(pcbnew.SHAPE_T_SEGMENT)
        seg.SetLayer(pcbnew.Edge_Cuts)
        seg.SetWidth(pcbnew.FromMM(0.15))
        seg.SetStart(pcbnew.VECTOR2I(pcbnew.FromMM(x0), pcbnew.FromMM(y0)))
        seg.SetEnd(pcbnew.VECTOR2I(pcbnew.FromMM(x1), pcbnew.FromMM(y1)))
        board.Add(seg)

    nets: dict[str, pcbnew.NETINFO_ITEM] = {}

    def get_net(name: str) -> pcbnew.NETINFO_ITEM:
        if name not in nets:
            ni = pcbnew.NETINFO_ITEM(board, name)
            board.Add(ni)
            nets[name] = ni
        return nets[name]

    bom_rows: list[dict[str, str]] = []
    cpl_rows: list[dict[str, Any]] = []

    def place_part(
        lib_fp: str,
        ref: str,
        val: str,
        x: float,
        y: float,
        rot: float,
        pin_nets: dict[str, str],
        mpn: str,
        lcsc: str,
        source: str = "JLCPCB SMT",
        flip_b: bool = False,
    ) -> pcbnew.FOOTPRINT:
        fp = _load_fp(lib_fp, ref, val, x, y, rot)
        board.Add(fp)
        if flip_b:
            fp.Flip(pcbnew.VECTOR2I(pcbnew.FromMM(x), pcbnew.FromMM(y)), False)
            fp.SetOrientationDegrees(rot)
        for pad in fp.Pads():
            pnum = pad.GetNumber()
            if pnum in pin_nets:
                pad.SetNet(get_net(pin_nets[pnum]))
        fp.Reference().SetVisible(False)
        for item in list(fp.GraphicalItems()):
            if item.GetLayer() in (pcbnew.F_SilkS, pcbnew.B_SilkS):
                item.SetLayer(pcbnew.B_Fab if flip_b else pcbnew.F_Fab)
        bom_rows.append({"Designator": ref, "Value": val, "Footprint": lib_fp.split(":")[1], "MPN": mpn, "LCSC": lcsc, "Source": source})
        if source == "JLCPCB SMT":
            cpl_rows.append({
                "Designator": ref, "Val": val, "Package": lib_fp.split(":")[1],
                "Mid X": f"{x:.3f}mm", "Mid Y": f"{-y:.3f}mm",
                "Rotation": f"{rot:.1f}", "Layer": "bottom" if flip_b else "top",
            })
        return fp

    # 1. 4x M2.5 Adapter PCB Mounting Holes
    for idx, (mx, my) in enumerate([(-hw + 3.8, -hh + 3.8), (hw - 3.8, -hh + 3.8), (-hw + 3.8, hh - 3.8), (hw - 3.8, hh - 3.8)], 1):
        place_part("MountingHole:MountingHole_2.7mm_M2.5", f"MH{idx}", "M2.5", mx, my, 0.0, {}, "M2.5_HOLE", "DNP", "Mechanical")

    # 2. J1 — Upward-Facing (+Z) Universal 18P (2x9) Blind-Mate Socket dead-center at (0, 0)!
    #    EXACT 0.000 mm 1:1 pin-for-pin match with Base PCB J1 (B.Cu, x=-10.16, y=-1.27, rot=270)!
    dock_pin_map = {
        "1": "PACK_POS", "2": "PACK_POS", "3": "PACK_POS",
        # 4, 5 = NC HV Guard #1
        "6": "PACK_NEG", "7": "PACK_NEG", "8": "PACK_NEG",
        # 9, 10 = NC SELV Barrier #2
        "11": "SGND", "12": "ADAPT_VBUS", "13": "ADAPT_3V3",
        "14": "I2C_DOCK_SDA", "15": "I2C_DOCK_SCL",
        "16": "ADAPT_NRST", "17": "ADAPT_BOOT0", "18": "ADAPT_INT_N",
    }
    place_part(
        "Connector_PinSocket_2.54mm:PinSocket_2x09_P2.54mm_Vertical",
        "J1", "DOCK_18P_SOCKET", -10.16, -1.27, 90.0, dock_pin_map,
        "HC-PM254-8.5H-2x9PZ", "C22373914", "HandFit / Order-Elsewhere",
    )

    # 3. Hardened Battery Harness: P1/P2 14AWG Power Lugs w/ NPTH Strain-Relief + Keyed JST-XH J2
    lug_y = hh - 6.0
    place_part(
        "Connector_Wire:SolderWire-2.5sqmm_1x01_D2.4mm_OD3.6mm_Relief",
        "P1", "B+_14AWG", -hw + 11.5, lug_y, 0.0, {"1": "PACK_POS"},
        "14AWG-SILICONE-RED-35MM", "HAND_FIT", "Hardened 14AWG Power Pigtail (OEM B+)",
    )
    place_part(
        "Connector_Wire:SolderWire-2.5sqmm_1x01_D2.4mm_OD3.6mm_Relief",
        "P2", "B-_14AWG", hw - 16.0, lug_y, 0.0, {"1": "PACK_NEG"},
        "14AWG-SILICONE-BLK-35MM", "HAND_FIT", "Hardened 14AWG Power Pigtail (OEM B-)",
    )
    nsig = len(spec.sig_pins)
    jst_lcsc = {2: "C158012", 3: "C144394", 4: "C144395", 6: "C144397", 7: "C144398"}.get(nsig, "C144394")
    j_sig_fp = f"Connector_JST:JST_XH_B{nsig}B-XH-A_1x0{nsig}_P2.50mm_Vertical"
    j_sig_x0 = -2.0 - (nsig - 1) * 2.50 / 2.0
    place_part(
        j_sig_fp, "J2", f"B{nsig}B-XH-A", j_sig_x0, hh - 5.5, 0.0,
        dict(spec.sig_pins), f"B{nsig}B-XH-A ({spec.vendor_mpn.split()[0]})", jst_lcsc, "HandFit (Keyed Signal Harness)",
    )

    # 4. Universal Smart-Edge Core: U1 (STM32G031F8P6 TSSOP-20, DS12992) + U2 (M24C02 Preferred I2C ID EEPROM)
    #    Verified ST DS12992 + AN2606 pinout:
    #      Pin 1 (PB7) = I2C1_SDA (AN4221 ROM Bootloader), Pin 20 (PB6) = I2C1_SCL (AN4221 ROM Bootloader)
    #      Pin 3 (PC15) = ADAPT_INT_N, Pin 4 = VDD, Pin 5 = VSS, Pin 6 = PF2-NRST, Pin 19 = PA14-BOOT0
    u1_pins: dict[str, str] = {
        "1": "I2C_DOCK_SDA",
        "3": "ADAPT_INT_N",
        "4": "ADAPT_3V3",
        "5": "SGND",
        "6": "ADAPT_NRST",
        "19": "ADAPT_BOOT0",
        "20": "I2C_DOCK_SCL",
    }

    # 5. Brand-Specific Encapsulated Circuits (Zero cross-brand knowledge!)
    if spec.kind == "makita":
        # Makita 18V LXT: 1-Wire open-drain TX (Q1), switchable 5V/470R Strong Pull-Up (Q2+R2), Star, CHG_EN, TH
        u1_pins.update({"7": "MAK_TH", "8": "MAK_1W_RX", "9": "MAK_1W_TX", "10": "MAK_SPU_EN", "11": "MAK_STAR", "12": "MAK_CHG_EN"})
        place_part("Package_TO_SOT_SMD:SOT-23", "Q1", "2N7002", 8.0, -11.5, 0.0, {"1": "MAK_1W_TX", "2": "SGND", "3": "MAK_1W"}, "2N7002", "C8545")
        place_part("Resistor_SMD:R_0805_2012Metric", "R1", "4.7k", 14.5, -12.0, 0.0, {"1": "ADAPT_3V3", "2": "MAK_1W"}, "0805W8F4701T5E", "C17673")
        place_part("Resistor_SMD:R_0805_2012Metric", "R4", "1k", 14.5, -8.5, 0.0, {"1": "MAK_1W", "2": "MAK_1W_RX"}, "0805W8F1001T5E", "C17513")
        place_part("Package_TO_SOT_SMD:SOT-23", "Q2", "AO3401A", 21.0, -11.5, 0.0, {"1": "MAK_SPU_EN", "2": "ADAPT_3V3", "3": "MAK_SPU_SW"}, "AO3401A", "C15127")
        place_part("Resistor_SMD:R_0805_2012Metric", "R2", "470R", 21.0, -6.0, 0.0, {"1": "MAK_SPU_SW", "2": "MAK_1W"}, "0805W8F4700T5E", "C17710")
        place_part("Resistor_SMD:R_0805_2012Metric", "R3", "10k", 21.0, -2.0, 0.0, {"1": "ADAPT_3V3", "2": "MAK_TH"}, "0805W8F1002T5E", "C17414")
        place_part("Diode_SMD:D_SOD-123", "D1", "SMF24A", 21.0, 3.0, 0.0, {"1": "MAK_1W", "2": "SGND"}, "SMF24A", "C19077514")
        # DZ1: 3.6 V clamp on MAK_1W_RX (pin side of R4 1k); strong pull-up R2/Q2 stays on line side
        place_part("Diode_SMD:D_SOD-123", "DZ1", "BZT52C3V6", 14.5, -4.5, 0.0, {"1": "MAK_1W_RX", "2": "SGND"}, "BZT52C3V6", "C2113")

    elif spec.kind == "milwaukee":
        # Milwaukee M18: Dedicated TJA1027T 12V HV Single-Wire UART transceiver (U3) + J1 wake + TH/ID divider!
        u1_pins.update({"7": "MIL_TH_ID", "9": "MIL_TXD", "10": "MIL_RXD", "11": "MIL_SLP_N", "12": "MIL_J1_WAKE"})
        place_part(
            "Package_SO:SOIC-8_3.9x4.9mm_P1.27mm", "U3", "TJA1027T", 15.0, -10.5, 0.0,
            {"1": "MIL_RXD", "2": "MIL_SLP_N", "3": "MIL_SLP_N", "4": "MIL_TXD", "5": "SGND", "6": "MIL_J2_HVUART", "7": "ADAPT_VBUS"},
            "TJA1027T/20", "C194371",
        )
        place_part("Capacitor_SMD:C_0805_2012Metric", "C4", "100nF", 22.0, -11.5, 0.0, {"1": "ADAPT_VBUS", "2": "SGND"}, "CL21B104KBCNNNC", "C1711")
        place_part("Resistor_SMD:R_0805_2012Metric", "R1", "4.7k", 22.0, -7.5, 0.0, {"1": "ADAPT_3V3", "2": "MIL_RXD"}, "0805W8F4701T5E", "C17673")
        place_part("Resistor_SMD:R_0805_2012Metric", "R2", "10k", 22.0, -3.5, 0.0, {"1": "ADAPT_3V3", "2": "MIL_TH_ID"}, "0805W8F1002T5E", "C17414")
        place_part("Diode_SMD:D_SOD-123", "D1", "SMF24A", 22.0, 1.5, 0.0, {"1": "MIL_J2_HVUART", "2": "SGND"}, "SMF24A", "C19077514")

    elif spec.kind == "hikoki":
        # HiKOKI 18V/36V MultiVolt: STM32-gated XL6019 42.5V wake boost (C+) + LD UART + T NTC!
        u1_pins.update({"7": "HIK_T_NTC", "9": "HIK_LD_DATA_MCU", "11": "BST_EN"})
        # HIK_LD_DATA protection: 1k series + BZT52C3V6 clamp on the STM32 pin side (VDD=0 safe)
        place_part("Resistor_SMD:R_0805_2012Metric", "R5", "1k", 5.5, -5.5, 0.0, {"1": "HIK_LD_DATA", "2": "HIK_LD_DATA_MCU"}, "0805W8F1001T5E", "C17513")
        place_part("Diode_SMD:D_SOD-123", "DZ1", "BZT52C3V6", 15.5, -1.5, 0.0, {"1": "HIK_LD_DATA_MCU", "2": "SGND"}, "BZT52C3V6", "C2113")
        # XL6019 datasheet circuit wants ~220uF in/out. B.Cu bay free height under the
        # adapter PCB is only ~2.65 mm (PCB fixed at Z=-10.25, carrier floor -14.5), so
        # 7.7/10 mm SMD electrolytics collide -> use low-profile MLCC banks instead
        # (1206 max h 1.8 mm -> 0.85 mm floor clearance):
        # 6x 10uF/50V 1206 = 60 uF nominal at VIN (+C6 1uF) and
        # 8x 4.7uF/100V 1206 = 37.6 uF nominal at HV_WAKE_OUT (+C4 4.7uF/100V, >=1.25*42.5V).
        for des, cx, cy in (("C5", 17.0, -4.0), ("C7", 22.0, -4.0), ("C8", 27.0, -4.0),
                            ("C9", 17.0, -7.5), ("C10", 22.0, -7.5), ("C11", 27.0, -7.5)):
            place_part("Capacitor_SMD:C_1206_3216Metric", des, "10uF_50V", cx, cy, 0.0, {"1": "SGND", "2": "ADAPT_VBUS"}, "CL31A106KBHNNNE", "C13585", flip_b=True)
        place_part("Capacitor_SMD:C_0805_2012Metric", "C6", "1uF", 0.0, -16.5, 0.0, {"1": "ADAPT_VBUS", "2": "SGND"}, "CL21B105KBFNNNE", "C28323")
        place_part("Capacitor_SMD:C_1206_3216Metric", "C4", "4.7uF_100V", 27.0, 2.0, 0.0, {"1": "HV_WAKE_OUT", "2": "SGND"}, "GRM31CC72A475KE11L", "C237304", flip_b=True)
        for j, (cx, cy) in enumerate(((2.0, -11.5), (7.0, -11.5), (12.0, -11.5), (17.0, -11.5),
                                      (2.0, -15.5), (7.0, -15.5), (12.0, -15.5), (17.0, -15.5))):
            place_part("Capacitor_SMD:C_1206_3216Metric", f"C{12 + j}", "4.7uF_100V", cx, cy, 0.0, {"1": "SGND", "2": "HV_WAKE_OUT"}, "GRM31CC72A475KE11L", "C237304", flip_b=True)
        place_part(
            "Package_TO_SOT_SMD:TO-263-5_TabPin3", "U3", "XL6019_42V", 17.5, -13.0, 0.0,
            {"1": "SGND", "2": "BST_EN", "3": "BST_SW", "4": "ADAPT_VBUS", "5": "BST_FB"},
            "XL6019E1", "C73018",
        )
        place_part("Inductor_SMD:L_Sunlord_SWPA6045S", "L1", "47uH", 25.0, 2.0, 0.0, {"1": "ADAPT_VBUS", "2": "BST_SW"}, "FNR6045S470MT", "C168087")
        place_part("Diode_SMD:D_SMA", "D2", "SS310", 25.0, 9.0, 0.0, {"1": "HV_WAKE_OUT", "2": "BST_SW"}, "SS310", "C7420364")
        place_part("Resistor_SMD:R_0805_2012Metric", "R1", "33k", 16.5, 5.0, 0.0, {"1": "HV_WAKE_OUT", "2": "BST_FB"}, "0805W8F3302T5E", "C17633")
        place_part("Resistor_SMD:R_0805_2012Metric", "R2", "1k", 16.5, 9.0, 0.0, {"1": "BST_FB", "2": "SGND"}, "0805W8F1001T5E", "C17513")
        place_part("Resistor_SMD:R_0805_2012Metric", "R3", "10k", 5.5, -13.5, 0.0, {"1": "ADAPT_3V3", "2": "HIK_T_NTC"}, "0805W8F1002T5E", "C17414")
        place_part("Resistor_SMD:R_0805_2012Metric", "R4", "10k", 5.5, -9.5, 0.0, {"1": "BST_EN", "2": "SGND"}, "0805W8F1002T5E", "C17414")

    elif spec.kind == "dewalt":
        # DeWalt 20V XR & 60V FlexVolt ONLY: Local 5S C1-C4 HV Sense Dividers + 4x 2N7002 Bleed FETs
        # + FlexVolt SW1 Interlock + XL6019 50.2V Wake Boost + TH/ID! (Zero DeWalt logic on Base or Milwaukee!)
        u1_pins.update({
            "7": "ADC_C1", "8": "ADC_C2", "9": "ADC_C3", "10": "ADC_C4",
            "11": "BLD_1", "12": "BLD_2", "13": "BLD_3", "14": "BLD_4",
            "15": "DW_FV_SW", "16": "DW_TH", "17": "DW_ID", "2": "BST_EN",
        })
        # 4x C1..C4 sense dividers & bleed FETs cleanly on B.Cu (200k/10k Basic 0805 -> 60V maps to 2.86V < 3.3V!)
        for idx in range(1, 5):
            bx = -22.5 + (idx - 1) * 9.5
            place_part("Resistor_SMD:R_0805_2012Metric", f"R{idx}", "200k", bx, 6.2, 0.0, {"1": f"DW_C{idx}", "2": f"ADC_C{idx}"}, "0805W8F2003T5E", "C17539", flip_b=True)
            place_part("Resistor_SMD:R_0805_2012Metric", f"R{idx + 4}", "10k", bx, 9.8, 0.0, {"1": f"ADC_C{idx}", "2": "SGND"}, "0805W8F1002T5E", "C17414", flip_b=True)
            place_part("Package_TO_SOT_SMD:SOT-23", f"Q{idx}", "2N7002", bx, -14.0, 0.0, {"1": f"BLD_{idx}", "2": "SGND", "3": f"BLD_D{idx}"}, "2N7002", "C8545", flip_b=True)
            place_part("Resistor_SMD:R_0805_2012Metric", f"R{idx + 8}", "1k", bx, -9.5, 0.0, {"1": f"DW_C{idx}", "2": f"BLD_D{idx}"}, "0805W8F1001T5E", "C17513", flip_b=True)
        place_part("Resistor_SMD:R_0805_2012Metric", "R13", "10k", 14.0, -14.0, 0.0, {"1": "ADAPT_3V3", "2": "DW_TH"}, "0805W8F1002T5E", "C17414", flip_b=True)
        place_part("Resistor_SMD:R_0805_2012Metric", "R14", "10k", 14.0, -10.0, 0.0, {"1": "ADAPT_3V3", "2": "DW_ID"}, "0805W8F1002T5E", "C17414", flip_b=True)
        # FlexVolt mechanical interlock switch (F.Cu left bay, exact TS-1187A Basic footprint!)
        place_part(
            "Button_Switch_SMD:SW_Push_1P1T_XKB_TS-1187A", "SW1", "FLEXVOLT_SW", -23.5, 2.0, 0.0,
            {"1": "DW_FV_SW", "2": "SGND"}, "TS-1187A-B-A-B", "C318884",
        )
        # Local 50.2 V wake boost stage (F.Cu right bay; 1.25 * (1 + 47k / 1.2k) = 50.21 V, 100% Basic passives!)
        place_part(
            "Package_TO_SOT_SMD:TO-263-5_TabPin3", "U3", "XL6019_50V", 17.5, -13.0, 0.0,
            {"1": "SGND", "2": "BST_EN", "3": "BST_SW", "4": "ADAPT_VBUS", "5": "BST_FB"},
            "XL6019E1", "C73018",
        )
        place_part("Inductor_SMD:L_Sunlord_SWPA6045S", "L1", "47uH", 25.0, 2.0, 0.0, {"1": "ADAPT_VBUS", "2": "BST_SW"}, "FNR6045S470MT", "C168087")
        place_part("Diode_SMD:D_SMA", "D2", "SS310", 25.0, 9.0, 0.0, {"1": "HV_WAKE_OUT", "2": "BST_SW"}, "SS310", "C7420364")
        place_part("Capacitor_SMD:C_1206_3216Metric", "C4", "4.7uF_100V", 27.0, 2.0, 0.0, {"1": "HV_WAKE_OUT", "2": "SGND"}, "GRM31CC72A475KE11L", "C237304", flip_b=True)
        place_part("Resistor_SMD:R_0805_2012Metric", "R15", "47k", 16.5, 5.0, 0.0, {"1": "HV_WAKE_OUT", "2": "BST_FB"}, "0805W8F4702T5E", "C17713")
        place_part("Resistor_SMD:R_0805_2012Metric", "R16", "1.2k", 16.5, 9.0, 0.0, {"1": "BST_FB", "2": "SGND"}, "0805W8F1201T5E", "C17379")
        # XL6019 bulk rails as MLCC banks (B.Cu bay free height ~2.65 mm -> <=1.85 mm parts only):
        # 6x 10uF/50V 1206 = 60 uF nominal at VIN (+C6 1uF); 7x 4.7uF/100V 1206 = 32.9 uF nominal
        # at HV_WAKE_OUT (+C4 4.7uF/100V, >=1.25*50.2V).
        for des, cx, cy in (("C5", 18.0, -3.0), ("C7", 23.0, -3.0), ("C8", 28.0, -3.0),
                            ("C9", 18.0, -6.5), ("C10", 23.0, -6.5), ("C11", 28.0, -6.5)):
            place_part("Capacitor_SMD:C_1206_3216Metric", des, "10uF_50V", cx, cy, 0.0, {"1": "SGND", "2": "ADAPT_VBUS"}, "CL31A106KBHNNNE", "C13585", flip_b=True)
        place_part("Capacitor_SMD:C_0805_2012Metric", "C6", "1uF", 0.0, -16.5, 0.0, {"1": "ADAPT_VBUS", "2": "SGND"}, "CL21B105KBFNNNE", "C28323")
        for j, (cx, cy) in enumerate(((10.0, -8.3), (10.0, -11.5), (18.5, -11.5), (24.0, -11.5),
                                      (10.5, -16.2), (18.5, -15.5), (24.0, -15.5))):
            place_part("Capacitor_SMD:C_1206_3216Metric", f"C{12 + j}", "4.7uF_100V", cx, cy, 0.0, {"1": "SGND", "2": "HV_WAKE_OUT"}, "GRM31CC72A475KE11L", "C237304", flip_b=True)
        # Route 50.2 V wake boost safely onto PACK_POS (B+) through 1k 2512/1W current-limit
        # (was 100R/0.25W -> ~10 W fault with 18-20 V pack attached!) + US1M 1000V reverse-block.
        # Firmware gates BST_EN on FlexVolt switch; wake current now ~50 mA.
        place_part("Resistor_SMD:R_2512_6332Metric", "R17", "1k_1W", 13.5, 10.5, 0.0, {"1": "HV_WAKE_OUT", "2": "DW_WAKE_R"}, "25121WF1001T4E", "C54315", flip_b=True)
        place_part("Diode_SMD:D_SMA", "D3", "US1M", 17.5, 6.0, 0.0, {"1": "PACK_POS", "2": "DW_WAKE_R"}, "US1M", "C412437", flip_b=True)

    elif spec.kind == "dyson":
        # Dyson V7/V8: Single-wire comms + TH/TRIG + Optional 6S Internal Service Probe (J3) into STM32 ADC!
        # DYS_C1..C5 raw taps (up to ~21 V at C5) MUST NOT hit STM32 TTa pins directly:
        # 200k top + 27k bottom + 10 nF at the pin -> 21 V * 27/227 = 2.50 V <= VDD+0.3.
        u1_pins.update({"7": "DYS_TH", "8": "DYS_DATA_MCU", "9": "DYS_C1_SNS", "10": "DYS_C2_SNS", "11": "DYS_C3_SNS", "12": "DYS_C4_SNS", "13": "DYS_C5_SNS"})
        place_part("Resistor_SMD:R_0805_2012Metric", "R1", "4.7k", 22.0, -4.0, 0.0, {"1": "ADAPT_3V3", "2": "DYS_DATA"}, "0805W8F4701T5E", "C17673")
        place_part("Resistor_SMD:R_0805_2012Metric", "R2", "10k", 22.0, 0.0, 0.0, {"1": "ADAPT_3V3", "2": "DYS_TH"}, "0805W8F1002T5E", "C17414")
        place_part("Diode_SMD:D_SOD-123", "D1", "SMF24A", 22.0, 4.5, 0.0, {"1": "DYS_DATA", "2": "SGND"}, "SMF24A", "C19077514")
        # DYS_DATA protection: 1k series + BZT52C3V6 clamp on STM32 pin side (pull-up R1 stays on line side)
        place_part("Resistor_SMD:R_0805_2012Metric", "R15", "1k", 21.5, -17.5, 0.0, {"1": "DYS_DATA", "2": "DYS_DATA_MCU"}, "0805W8F1001T5E", "C17513")
        place_part("Diode_SMD:D_SOD-123", "DZ1", "BZT52C3V6", 26.5, -11.0, 0.0, {"1": "DYS_DATA_MCU", "2": "SGND"}, "BZT52C3V6", "C2113")
        # 5x cell-tap dividers on B.Cu bottom bay: R5..R9 = 200k top, R10..R14 = 27k bottom, C5..C9 = 10nF at pin
        for i in range(1, 6):
            xt = -22.0 + (i - 1) * 4.5   # 200k row: x = -22..-4
            place_part("Resistor_SMD:R_0805_2012Metric", f"R{4 + i}", "200k", xt, 9.0, 0.0, {"1": f"DYS_C{i}", "2": f"DYS_C{i}_SNS"}, "0805W8F2003T5E", "C17539", flip_b=True)
            place_part("Resistor_SMD:R_0805_2012Metric", f"R{9 + i}", "27k", xt, 6.9, 0.0, {"1": f"DYS_C{i}_SNS", "2": "SGND"}, "0805W8F2702T5E", "C17593", flip_b=True)
            xc = 2.0 + (i - 1) * 4.5     # 10nF row: x = 2..20
            place_part("Capacitor_SMD:C_0805_2012Metric", f"C{4 + i}", "10nF", xc, 4.6, 0.0, {"1": f"DYS_C{i}_SNS", "2": "SGND"}, "CL21B103KBANNNC", "C1710", flip_b=True)
        place_part(
            "Connector_JST:JST_XH_B7B-XH-A_1x07_P2.50mm_Vertical", "J3", "DYSON_6S_PROBE", 2.5, -12.0, 0.0,
            {"1": "PACK_NEG", "2": "DYS_C1", "3": "DYS_C2", "4": "DYS_C3", "5": "DYS_C4", "6": "DYS_C5", "7": "PACK_POS"},
            "B7B-XH-A", "C144398", "HandFit",
        )

    # Place U1 (STM32G031F8P6), U2 (M24C02 Preferred $0), and 0805 decoupling caps cleanly in top-left smart-edge bay!
    place_part(
        "Package_SO:TSSOP-20_4.4x6.5mm_P0.65mm", "U1", "STM32G031F8P6", -18.5, -10.5, 90.0,
        u1_pins, "STM32G031F8P6", "C529334",
    )
    place_part(
        "Package_SO:SOIC-8_3.9x4.9mm_P1.27mm", "U2", f"M24C02_0x{spec.brand_code:02X}", -4.5, -11.5, 0.0,
        {"1": "SGND", "2": "SGND", "3": "SGND", "4": "SGND", "5": "I2C_DOCK_SDA", "6": "I2C_DOCK_SCL", "7": "SGND", "8": "ADAPT_3V3"},
        "M24C02-WMN6TP", "C7562",
    )
    place_part("Capacitor_SMD:C_0805_2012Metric", "C1", "100nF", -11.5, -14.0, 0.0, {"1": "ADAPT_3V3", "2": "SGND"}, "CL21B104KBCNNNC", "C1711")
    place_part("Capacitor_SMD:C_0805_2012Metric", "C2", "1uF", -11.5, -10.5, 0.0, {"1": "ADAPT_3V3", "2": "SGND"}, "CL21B105KBFNNNE", "C28323")
    place_part("Capacitor_SMD:C_0805_2012Metric", "C3", "100nF", -11.5, -7.0, 0.0, {"1": "ADAPT_NRST", "2": "SGND"}, "CL21B104KBCNNNC", "C1711")

    # Assign strict 0.65 mm HV_75V + heavy 0.80 mm power netclasses BEFORE Specctra DSN export!
    ds.m_TrackMinWidth = pcbnew.FromMM(0.15)
    ds.m_MinClearance = pcbnew.FromMM(0.20)
    ns = ds.m_NetSettings
    nc_def = ns.GetDefaultNetclass()
    nc_def.SetTrackWidth(pcbnew.FromMM(0.20))
    nc_def.SetClearance(pcbnew.FromMM(0.22))
    nc_hv = pcbnew.NETCLASS("HV_75V")
    nc_hv.SetTrackWidth(pcbnew.FromMM(0.80))
    nc_hv.SetViaDiameter(pcbnew.FromMM(0.85))
    nc_hv.SetViaDrill(pcbnew.FromMM(0.40))
    nc_hv.SetClearance(pcbnew.FromMM(0.65))
    ns.SetNetclass("HV_75V", nc_hv)
    nc_pwr = pcbnew.NETCLASS("PWR_RET")
    nc_pwr.SetTrackWidth(pcbnew.FromMM(0.80))
    nc_pwr.SetViaDiameter(pcbnew.FromMM(0.85))
    nc_pwr.SetViaDrill(pcbnew.FromMM(0.40))
    nc_pwr.SetClearance(pcbnew.FromMM(0.30))
    ns.SetNetclass("PWR_RET", nc_pwr)
    for hv_name in ("PACK_POS", "HV_WAKE_OUT", "BST_SW"):
        if hv_name in nets:
            ns.SetNetclassPatternAssignment(hv_name, "HV_75V")
    if "PACK_NEG" in nets:
        ns.SetNetclassPatternAssignment("PACK_NEG", "PWR_RET")

    pcb_path = out_build / f"adapter_{spec.slug}.kicad_pcb"
    dru_path = out_build / f"adapter_{spec.slug}.kicad_dru"
    dru_path.write_text(
        '(version 1)\n'
        '(rule "adapter_hv_clearance"\n'
        '  (constraint clearance (min 0.60mm))\n'
        '  (condition "A.NetName == \'PACK_POS\' || A.NetName == \'HV_WAKE_OUT\' || A.NetName == \'BST_SW\'")\n'
        ')\n',
        encoding="utf-8",
    )
    dsn_path = out_build / f"adapter_{spec.slug}.dsn"
    ses_path = out_build / f"adapter_{spec.slug}.ses"
    pcbnew.SaveBoard(str(pcb_path), board)
    pcbnew.ExportSpecctraDSN(board, str(dsn_path))
    subprocess.run(
        [
            "fastroute",
            "-de", str(dsn_path),
            "-do", str(ses_path),
            "--max-time=45",
            "--multi-start=3",
            "--router.fanout.enabled=false",
            "--router.min_trace_width_um=200",
            "--router.copper_to_edge_clearance_um=450",
        ],
        check=False, capture_output=True, text=True,
    )
    if ses_path.exists() and ses_path.stat().st_size > 100:
        pcbnew.ImportSpecctraSES(board, str(ses_path))

    import silkscreen  # noqa: E402

    silkscreen.redraw_clean_silkscreen(
        board,
        spec.width_mm,
        spec.height_mm,
        legends=[(f"CB {spec.title} 18P-I2C", "F", -6.0, -hh + 2.0, 0.80)],
    )
    pcbnew.SaveBoard(str(pcb_path), board)

    drc_json = out_build / "drc.json"
    subprocess.run(
        ["kicad-cli", "pcb", "drc", "--format", "json", "--severity-all", "-o", str(drc_json), str(pcb_path)],
        check=False, capture_output=True, text=True,
    )
    drc_data = json.loads(drc_json.read_text()) if drc_json.exists() else {}
    drc_errs = [v for v in drc_data.get("violations", []) if v.get("severity") == "error"]
    unconn = drc_data.get("unconnected_items", [])

    # Ship exact source artifacts in the release dir: .kicad_pcb/.kicad_pro/.kicad_dru + drc.json
    shutil.copy2(pcb_path, out_rel / pcb_path.name)
    pro_src = pcb_path.with_suffix(".kicad_pro")
    if not pro_src.exists():
        pro_src.write_text('{"board":{"design_settings":{}},"boards":[],"cvpcb":{},"libraries":{},"nets":{},"schematic_new":""}', encoding="utf-8")
    shutil.copy2(pro_src, out_rel / pro_src.name)
    if dru_path.exists():
        shutil.copy2(dru_path, out_rel / dru_path.name)
    if drc_json.exists():
        shutil.copy2(drc_json, out_rel / "drc.json")

    gdir = out_build / "gerbers"
    gdir.mkdir(exist_ok=True)
    for old_f in gdir.iterdir():
        old_f.unlink()
    subprocess.run(
        ["kicad-cli", "pcb", "export", "gerbers", "--layers", "F.Cu,B.Cu,F.SilkS,B.SilkS,F.Mask,B.Mask,Edge.Cuts", "-o", str(gdir), str(pcb_path)],
        check=True, capture_output=True,
    )
    subprocess.run(["kicad-cli", "pcb", "export", "drill", "-o", f"{gdir}/", str(pcb_path)], check=True, capture_output=True)
    gz_path = out_rel / f"adapter_{spec.slug}_gerbers.zip"
    with zipfile.ZipFile(gz_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for f in sorted(gdir.iterdir()):
            if f.is_file():
                zf.write(f, f.name)

    with (out_rel / f"adapter_{spec.slug}_bom.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["Designator", "Value", "Footprint", "MPN", "LCSC", "Source"])
        w.writeheader()
        w.writerows(bom_rows)
    # Grouped JLCPCB SMT BOM (strictly 1 row per unique LCSC Part #, excluding HandFit/THT parts!)
    grouped: dict[str, dict] = {}
    for row in bom_rows:
        lc = row["LCSC"]
        if not lc or lc in ("HAND_FIT", "DNP") or "HandFit" in row["Source"] or "Hardened" in row["Source"]:
            continue
        if lc not in grouped:
            grouped[lc] = {"comment": row["Value"], "footprint": row["Footprint"], "refs": []}
        elif len(row["Value"]) < len(grouped[lc]["comment"]):
            grouped[lc]["comment"] = row["Value"]
        grouped[lc]["refs"].append(row["Designator"])
    with (out_rel / f"adapter_{spec.slug}_bom_jlc.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["Comment", "Designator", "Footprint", "LCSC Part #"])
        for lc, g in sorted(grouped.items()):
            w.writerow([g["comment"], ",".join(sorted(g["refs"])), g["footprint"], lc])
    # Export JLCPCB CPL with true copper pad-bbox centroid, Top/Bottom layer case, B.Cu 180-deg flip & JLC offsets!
    smt_lcsc = {
        row["Designator"]: row["LCSC"]
        for row in bom_rows
        if row["LCSC"] and row["LCSC"] not in ("HAND_FIT", "DNP") and "HandFit" not in row["Source"] and "Hardened" not in row["Source"]
    }
    cpl_csv = out_rel / f"adapter_{spec.slug}_cpl_jlc.csv"
    bom_jlc_csv = out_rel / f"adapter_{spec.slug}_bom_jlc.csv"
    with cpl_csv.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["Designator", "Mid X", "Mid Y", "Layer", "Rotation"])
        for fp in sorted(board.Footprints(), key=lambda x: x.GetReference()):
            ref = fp.GetReference()
            if ref not in smt_lcsc:
                continue
            lcsc = smt_lcsc[ref]
            cu_pads = [p for p in fp.Pads() if p.GetAttribute() != pcbnew.PAD_ATTRIB_NPTH]
            if cu_pads:
                xs = [pcbnew.ToMM(p.GetPosition().x) for p in cu_pads]
                ys = [pcbnew.ToMM(p.GetPosition().y) for p in cu_pads]
                x_mm = (min(xs) + max(xs)) / 2.0
                y_mm = -((min(ys) + max(ys)) / 2.0)
            else:
                pos = fp.GetPosition()
                x_mm = pcbnew.ToMM(pos.x)
                y_mm = -pcbnew.ToMM(pos.y)
            flipped = fp.IsFlipped()
            kicad_rot = fp.GetOrientationDegrees()
            base_rot = (180.0 - kicad_rot) % 360.0 if flipped else (kicad_rot % 360.0)
            rot = (base_rot + ADAPTER_JLC_ROT_OFFSET.get(lcsc, 0.0)) % 360.0
            w.writerow([ref, f"{x_mm:.3f}mm", f"{y_mm:.3f}mm", "Bottom" if flipped else "Top", f"{rot:.1f}"])
    # Hard JLCPCB CPL audit gate on EVERY Adapter PCB (0 FAILs required!)
    cpl_audit = subprocess.run(
        [sys.executable, str(Path(__file__).resolve().parent.parent.parent / "scripts" / "jlc_cpl_audit.py"), str(pcb_path), str(bom_jlc_csv), str(cpl_csv)],
        check=False, capture_output=True, text=True,
    )
    if cpl_audit.returncode != 0:
        raise RuntimeError(f"Adapter [{spec.slug}] jlc_cpl_audit FAILED:\n{cpl_audit.stdout}\n{cpl_audit.stderr}")

    _render_adapter_layer(
        board, pcbnew.F_Cu, pcbnew.F_SilkS, pcbnew.F_Fab,
        f"{spec.title} Smart-Edge Adapter — TOP (F.Cu + F.SilkS)",
        out_rel / f"adapter_{spec.slug}_top.svg", mirror=False, drc_errs=len(drc_errs), unconn=len(unconn),
    )
    _render_adapter_layer(
        board, pcbnew.B_Cu, pcbnew.B_SilkS, pcbnew.B_Fab,
        f"{spec.title} Smart-Edge Adapter — BOTTOM (B.Cu + B.SilkS)",
        out_rel / f"adapter_{spec.slug}_bottom.svg", mirror=True, drc_errs=len(drc_errs), unconn=len(unconn),
    )
    return {"slug": spec.slug, "drc_errors": len(drc_errs), "unconnected": len(unconn), "parts": len(bom_rows)}


def export_order_elsewhere_csv() -> Path:
    data = yaml.safe_load(VENDOR_BOM_YAML.read_text())
    ADAPTER_REL_DIR.mkdir(parents=True, exist_ok=True)
    out_csv = ADAPTER_REL_DIR / "order_elsewhere_vendor_connectors.csv"
    with out_csv.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["Adapter ID", "Brand", "Part Role", "OEM MPN", "Alt MPNs", "Pins", "Rating", "Est EUR", "Order From"])
        for row in data["vendor_connectors"]:
            w.writerow([
                row["adapter_id"], row["brand"], row["part_role"], row["oem_mpn"],
                "; ".join(row.get("alt_mpns", [])), row["pins"],
                f"{row['voltage_rating_v']}V / {row['current_rating_a']}A",
                f"{row['est_unit_price_eur']:.2f}", " | ".join(row["order_from"]),
            ])
    return out_csv


def main() -> int:
    csv_path = export_order_elsewhere_csv()
    print(f"Wrote Order-Elsewhere vendor connectors list: {csv_path}")
    results = []
    for spec in ADAPTER_SPECS:
        res = build_single_adapter_pcb(spec)
        results.append(res)
        print(f"Adapter PCB [{res['slug']}]: parts={res['parts']} drc_errors={res['drc_errors']} unconnected={res['unconnected']}")
    bad = [r for r in results if r["drc_errors"] > 0 or r["unconnected"] > 0]
    if bad:
        print(f"WARNING: {len(bad)} adapter PCBs had DRC/unconnected issues: {bad}")
        return 1
    print(f"ALL {len(results)} SMART-EDGE ADAPTER PCBs BUILT, ROUTED & VERIFIED (DRC=0, 0 UNCONNECTED)!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
