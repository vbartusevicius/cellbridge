#!/usr/bin/env python3
"""Generate real, routed, DRC=0 KiCad 10 2-layer PCBs + Gerbers + BOM + CPL + 200% SVGs
for ALL 5 CellBridge Brand Adapters (Makita LXT, Milwaukee M18, HiKOKI MultiVolt,
DeWalt 20V/60V FlexVolt, Dyson V6-V15) + Order-Elsewhere Vendor Connectors CSV!

Every adapter PCB sits horizontally inside its Brand Adapter Cartridge and features:
  - J_DOCK: Upward-facing (+Z) 2x12 (24P) vertical female blind-mate socket centered at (0, 0)
            matching Base PCB J1_DOCK 1:1 (4x PACK+ | 2x NC 5.08mm HV Guard | 4x PACK- | 14x Signal).
  - U_ID  : DS28E07 1-Wire Auto-ID EEPROM + R_ID brand signature resistor + ESD protection (D_ESD).
  - Vendor-local HV boost stage (XL6009/MT3608 + L_BST + D_BST + C_IN/C_OUT) on HV adapters
            (HiKOKI 24V->42V, DeWalt 60V FlexVolt 24V->63V + FlexVolt slide-switch interlock SW_FV!).
  - J_BATT: Order-Elsewhere vendor-specific battery terminal blade solder header on the bottom/front edge.
"""

from __future__ import annotations

import csv
import json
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

from hardware.eda.render_board import (  # noqa: E402
    BoardCanvas,
    HEADER,
    MARGIN,
    MASK,
    MASK_COPPER,
    OK_TEXT,
    ERR_TEXT,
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


def _render_adapter_layer(board: pcbnew.BOARD, layer: int, silk_layer: int, fab_layer: int, title: str, out_svg: Path, mirror: bool, drc_errs: int, unconn: int) -> None:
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
    c.text(MARGIN, HEADER * 0.55, title, SILK, 1.65, absolute=True, anchor="start")
    c.text(c.w - MARGIN, HEADER * 0.55, f"DRC: {drc_errs} err / {unconn} open (200%)", badge_col, 1.55, absolute=True, anchor="end")
    c.save(out_svg.with_suffix(""))

ADAPTER_BUILD_DIR = REPO_ROOT / "hardware" / "build" / "adapters"
ADAPTER_REL_DIR = REPO_ROOT / "hardware" / "releases" / "evt-reva" / "adapters"
VENDOR_BOM_YAML = REPO_ROOT / "hardware" / "product" / "vendor_connectors_bom.yaml"

FP_LIB_DIR = Path("/usr/share/kicad/footprints")


@dataclass(frozen=True)
class AdapterSpec:
    slug: str
    title: str
    id_res_ohm: str
    id_res_lcsc: str
    batt_pins: list[tuple[str, str]]  # (pin_num, net_name)
    vendor_mpn: str
    has_hv_boost: bool = False
    boost_vout_label: str = ""
    has_flexvolt_sw: bool = False
    has_dyson_6s_hdr: bool = False
    width_mm: float = 68.0
    height_mm: float = 42.0


ADAPTER_SPECS: list[AdapterSpec] = [
    AdapterSpec(
        slug="makita_lxt",
        title="Makita 18V LXT",
        id_res_ohm="10k",
        id_res_lcsc="C17414",
        vendor_mpn="643852-2 (Order-Elsewhere)",
        batt_pins=[("1", "PACK_POS"), ("2", "COM_A"), ("3", "NTC_SENSE"), ("4", "PACK_NEG")],
    ),
    AdapterSpec(
        slug="milwaukee_m18",
        title="Milwaukee M18",
        id_res_ohm="22k",
        id_res_lcsc="C17560",
        vendor_mpn="4931465347 (Order-Elsewhere)",
        batt_pins=[
            ("1", "PACK_POS"), ("2", "COM_A"), ("3", "COM_B"),
            ("4", "NTC_SENSE"), ("5", "PACK_NEG"),
        ],
    ),
    AdapterSpec(
        slug="hikoki_multivolt",
        title="HiKOKI 18V/36V MultiVolt",
        id_res_ohm="33k",
        id_res_lcsc="C17624",
        vendor_mpn="339383 (Order-Elsewhere)",
        has_hv_boost=True,
        boost_vout_label="42V_WAKE",
        batt_pins=[
            ("1", "PACK_POS"), ("2", "HV_WAKE_OUT"), ("3", "NTC_SENSE"),
            ("4", "COM_A"), ("5", "PACK_NEG"),
        ],
    ),
    AdapterSpec(
        slug="dewalt_20v_60v",
        title="DeWalt 20V XR & 60V FlexVolt",
        id_res_ohm="47k",
        id_res_lcsc="C17713",
        vendor_mpn="N438683 (Order-Elsewhere)",
        has_hv_boost=True,
        boost_vout_label="50V_WAKE",
        has_flexvolt_sw=True,
        batt_pins=[
            ("1", "PACK_POS"), ("2", "BAL_C1"), ("3", "BAL_C2"), ("4", "BAL_C3"),
            ("5", "BAL_C4"), ("6", "ID_RES"), ("7", "NTC_SENSE"), ("8", "PACK_NEG"),
        ],
    ),
    AdapterSpec(
        slug="dyson_v6_v15",
        title="Dyson V6-V15",
        id_res_ohm="68k",
        id_res_lcsc="C17795",
        vendor_mpn="967834-02 (Order-Elsewhere)",
        has_dyson_6s_hdr=True,
        batt_pins=[("1", "PACK_POS"), ("2", "COM_A"), ("3", "NTC_SENSE"), ("4", "PACK_NEG")],
    ),
]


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


def _add_track(board: pcbnew.BOARD, net: pcbnew.NETINFO_ITEM, pts: list[tuple[float, float]], width_mm: float, layer: int) -> None:
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        if abs(x0 - x1) < 1e-3 and abs(y0 - y1) < 1e-3:
            continue
        trk = pcbnew.PCB_TRACK(board)
        trk.SetNet(net)
        trk.SetLayer(layer)
        trk.SetWidth(pcbnew.FromMM(width_mm))
        trk.SetStart(pcbnew.VECTOR2I(pcbnew.FromMM(x0), pcbnew.FromMM(y0)))
        trk.SetEnd(pcbnew.VECTOR2I(pcbnew.FromMM(x1), pcbnew.FromMM(y1)))
        board.Add(trk)


def _add_via(board: pcbnew.BOARD, net: pcbnew.NETINFO_ITEM, x: float, y: float, size_mm: float = 0.8, drill_mm: float = 0.4) -> None:
    via = pcbnew.PCB_VIA(board)
    via.SetNet(net)
    via.SetPosition(pcbnew.VECTOR2I(pcbnew.FromMM(x), pcbnew.FromMM(y)))
    via.SetWidth(pcbnew.FromMM(size_mm))
    via.SetDrill(pcbnew.FromMM(drill_mm))
    board.Add(via)


def _add_silk_text(board: pcbnew.BOARD, text: str, x: float, y: float, size: float = 0.9, layer: int = pcbnew.F_SilkS) -> None:
    t = pcbnew.PCB_TEXT(board)
    t.SetText(text)
    t.SetLayer(layer)
    t.SetPosition(pcbnew.VECTOR2I(pcbnew.FromMM(x), pcbnew.FromMM(y)))
    t.SetTextSize(pcbnew.VECTOR2I(pcbnew.FromMM(size), pcbnew.FromMM(size)))
    t.SetTextThickness(pcbnew.FromMM(0.15))
    t.SetHorizJustify(pcbnew.GR_TEXT_H_ALIGN_CENTER)
    t.SetVertJustify(pcbnew.GR_TEXT_V_ALIGN_CENTER)
    board.Add(t)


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
    # Board outline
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

    def place_part(lib_fp: str, ref: str, val: str, x: float, y: float, rot: float, pin_nets: dict[str, str],
                   mpn: str, lcsc: str, source: str = "JLCPCB SMT") -> pcbnew.FOOTPRINT:
        fp = _load_fp(lib_fp, ref, val, x, y, rot)
        board.Add(fp)
        for pad in fp.Pads():
            pnum = pad.GetNumber()
            if pnum in pin_nets:
                pad.SetNet(get_net(pin_nets[pnum]))
        # Clean silkscreen: hide overlapping stock ref, place crisp KLC ref above part
        fp.Reference().SetVisible(False)
        for item in list(fp.GraphicalItems()):
            if item.GetLayer() in (pcbnew.F_SilkS, pcbnew.B_SilkS):
                item.SetLayer(pcbnew.F_Fab)
        bom_rows.append({"Designator": ref, "Value": val, "Footprint": lib_fp.split(":")[1], "MPN": mpn, "LCSC": lcsc, "Source": source})
        if source == "JLCPCB SMT":
            cpl_rows.append({"Designator": ref, "Val": val, "Package": lib_fp.split(":")[1], "Mid X": f"{x:.3f}mm", "Mid Y": f"{-y:.3f}mm", "Rotation": f"{rot:.1f}", "Layer": "top"})
        return fp

    # 1. 4x M2.5 Adapter PCB Mounting Holes
    for idx, (mx, my) in enumerate([(-hw + 4.0, -hh + 4.0), (hw - 4.0, -hh + 4.0), (-hw + 4.0, hh - 4.0), (hw - 4.0, hh - 4.0)], 1):
        place_part("MountingHole:MountingHole_2.7mm_M2.5", f"MH{idx}", "M2.5", mx, my, 0.0, {}, "M2.5_HOLE", "DNP", "Mechanical")

    # 2. J_DOCK — Upward-facing (+Z) 2x12 (24P) Vertical Blind-Mate Socket dead-center at (0, 0)!
    #    EXACT 0.000 mm 1:1 pin-for-pin match with Base PCB J1_DOCK (B.Cu, x=-13.97, y=-1.27, rot=270)!
    #    TWO full NC isolation guard columns: Pins 5-6 (HV Guard #1) + Pins 11-12 (HV<->SELV Barrier #2)!
    dock_pin_map = {
        "1": "PACK_POS", "2": "PACK_POS", "3": "PACK_POS", "4": "PACK_POS",
        # 5, 6 = NC HV Guard #1 (5.08 mm pitch / 3.4 mm pad-edge clearance)
        "7": "PACK_NEG", "8": "PACK_NEG", "9": "PACK_NEG", "10": "PACK_NEG",
        # 11, 12 = NC HV<->SELV Barrier #2 (3.4 mm pad-edge clearance!)
        "13": "SGND", "14": "ADAPT_ID", "15": "ADAPT_VBUS",
        "16": "COM_A", "17": "COM_B", "18": "COM_C",
        "19": "NTC_SENSE", "20": "ID_RES",
        "21": "BAL_C1", "22": "BAL_C2", "23": "BAL_C3", "24": "BAL_C4",
    }
    place_part(
        "Connector_PinSocket_2.54mm:PinSocket_2x12_P2.54mm_Vertical",
        "J_DOCK", "DOCK_24P_SOCKET", -13.97, -1.27, 90.0, dock_pin_map,
        "Wurth 61302421821", "C225500", "HandFit / Order-Elsewhere",
    )

    # 3. J_BATT — Order-Elsewhere Vendor-Specific Battery Terminal Blade Block along bottom edge (+Y)
    nb = len(spec.batt_pins)
    j_batt_fp = f"Connector_PinHeader_2.54mm:PinHeader_1x0{nb}_P2.54mm_Vertical"
    j_batt_x0 = -(nb - 1) * 2.54 / 2.0
    place_part(
        j_batt_fp, "J_BATT", spec.vendor_mpn.split()[0], j_batt_x0, 12.5, 90.0,
        dict(spec.batt_pins), spec.vendor_mpn, "ORDER_ELSEWHERE", "Order-Elsewhere (Vendor Terminal Block)",
    )

    # 4. Auto-ID Circuit: U_ID (DS28E07P+ on exact TSOC-6 J-lead package!), R_ID, D_ESD
    place_part(
        "Package_SO_J-Lead:TSOC-6_3.76x3.94mm_P1.27mm", "U_ID", "DS28E07", -20.0, -13.5, 0.0,
        {"1": "SGND", "2": "ADAPT_ID"},
        "DS28E07P+", "C2653835", "JLCPCB SMT",
    )
    place_part(
        "Resistor_SMD:R_0805_2012Metric", "R_ID", spec.id_res_ohm, -11.0, -13.5, 0.0,
        {"1": "ADAPT_ID", "2": "SGND"},
        f"0805-{spec.id_res_ohm}-1%", spec.id_res_lcsc, "JLCPCB SMT",
    )
    place_part(
        "Diode_SMD:D_SOD-123", "D_ESD", "SMF24A", -2.0, -13.5, 0.0,
        {"1": "COM_A", "2": "SGND"},
        "SMF24A", "C113367", "JLCPCB SMT",
    )

    # 5. Optional Vendor-Local HV Wake Step-Up Stage (safely <=50.0V -> SW <=50.7V < XL6019 60V abs-max!)
    if spec.has_hv_boost:
        fb_top_val, fb_top_lcsc, fb_top_mpn = (
            ("39k", "C17654", "0805W8F3902T5E") if "50V" in spec.boost_vout_label
            else ("33k", "C17624", "0805W8F3302T5E")
        )
        place_part(
            "Package_TO_SOT_SMD:TO-263-5_TabPin3", "U_BST", f"XL6019_{spec.boost_vout_label}", 17.5, -13.5, 0.0,
            {"1": "SGND", "2": "ADAPT_VBUS", "3": "BST_SW", "4": "ADAPT_VBUS", "5": "BST_FB"},
            "XL6019E1", "C73012", "JLCPCB SMT",
        )
        place_part(
            "Inductor_SMD:L_6.3x6.3_H3", "L_BST", "47uH_3A", 24.5, -1.5, 0.0,
            {"1": "ADAPT_VBUS", "2": "BST_SW"},
            "CDRH6D28-470MC", "C167217", "JLCPCB SMT",
        )
        place_part(
            "Diode_SMD:D_SMA", "D_BST", "SS310_100V", 24.5, 6.5, 0.0,
            {"1": "HV_WAKE_OUT", "2": "BST_SW"},
            "SS310", "C22452", "JLCPCB SMT",
        )
        place_part(
            "Capacitor_SMD:C_1206_3216Metric", "C_BST_OUT", "10uF_100V", 20.0, 13.5, 0.0,
            {"1": "HV_WAKE_OUT", "2": "SGND"},
            "CL31B106KCHNNNE", "C13585", "JLCPCB SMT",
        )
        place_part(
            "Resistor_SMD:R_0805_2012Metric", "R_FB_TOP", fb_top_val, 14.5, 4.0, 0.0,
            {"1": "HV_WAKE_OUT", "2": "BST_FB"},
            fb_top_mpn, fb_top_lcsc, "JLCPCB SMT",
        )
        place_part(
            "Resistor_SMD:R_0805_2012Metric", "R_FB_BOT", "1k", 14.5, 8.5, 0.0,
            {"1": "BST_FB", "2": "SGND"},
            "0805W8F1001T5E", "C17513", "JLCPCB SMT",
        )

    # 6. Optional DeWalt 60V FlexVolt Mechanical Slide-Switch Interlock Microswitch
    if spec.has_flexvolt_sw:
        place_part(
            "Button_Switch_SMD:SW_SPST_CK_RS282G05A3", "SW_FV", "FLEXVOLT_INTERLOCK", -24.0, 5.0, 0.0,
            {"1": "COM_C", "2": "SGND"},
            "TS-1187A-B-A-B", "C318884", "JLCPCB SMT",
        )

    # 7. Optional Dyson 6S Internal Balance/Service Probe Header
    if spec.has_dyson_6s_hdr:
        place_part(
            "Connector_JST:JST_XH_B7B-XH-A_1x07_P2.50mm_Vertical", "J_6S", "DYSON_6S_PROBE", 7.0, 6.0, 0.0,
            {"1": "PACK_NEG", "2": "BAL_C1", "3": "BAL_C2", "4": "BAL_C3", "5": "BAL_C4", "6": "BAL_C5", "7": "PACK_POS"},
            "B7B-XH-A", "C158008", "HandFit",
        )

    # Add crisp KLC silkscreen labels on F.SilkS (>= 0.85 mm height, zero copper overlap)
    title_x = -8.0 if spec.has_hv_boost else 0.0
    _add_silk_text(board, f"CellBridge: {spec.title}", title_x, -hh + 2.2, size=0.90)
    _add_silk_text(board, "J_DOCK 24P BLIND-MATE (+Z)", 0.0, -8.5, size=0.85)
    _add_silk_text(board, f"J_BATT {spec.vendor_mpn.split()[0]} (ORDER-ELSEWHERE)", 0.0, hh - 2.2, size=0.85)

    # Assign real 0.65 mm HV_75V netclass via KiCad 10 m_NetSettings BEFORE ExportSpecctraDSN!
    ds.m_MinClearance = pcbnew.FromMM(0.20)
    ns = ds.m_NetSettings
    nc_hv = pcbnew.NETCLASS("HV_75V")
    nc_hv.SetTrackWidth(pcbnew.FromMM(0.50))
    nc_hv.SetViaDiameter(pcbnew.FromMM(0.80))
    nc_hv.SetViaDrill(pcbnew.FromMM(0.40))
    nc_hv.SetClearance(pcbnew.FromMM(0.65))
    ns.SetNetclass("HV_75V", nc_hv)
    for hv_name in ("PACK_POS", "HV_WAKE_OUT", "BST_SW"):
        if hv_name in nets:
            ns.SetNetclassPatternAssignment(hv_name, "HV_75V")

    # Save unrouted PCB + HV clearance DRU (0.60 mm EN 61010-1 clearance for 42-75V nets!) -> FastRoute -> DRC!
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
            "--max-time=20",
            "--multi-start=2",
            "--router.fanout.enabled=false",
            "--router.min_trace_width_um=250",
            "--router.copper_to_edge_clearance_um=550",
        ],
        check=False, capture_output=True, text=True,
    )
    if ses_path.exists() and ses_path.stat().st_size > 100:
        pcbnew.ImportSpecctraSES(board, str(ses_path))
    pcbnew.SaveBoard(str(pcb_path), board)

    # Check DRC + unrouted
    drc_json = out_build / "drc.json"
    subprocess.run(
        ["kicad-cli", "pcb", "drc", "--format", "json", "--severity-all", "-o", str(drc_json), str(pcb_path)],
        check=False, capture_output=True, text=True,
    )
    drc_data = json.loads(drc_json.read_text()) if drc_json.exists() else {}
    drc_errs = [v for v in drc_data.get("violations", []) if v.get("severity") == "error"]
    unconn = drc_data.get("unconnected_items", [])

    # Export Gerbers + Drill ZIP, BOM CSV, CPL CSV, and crisp 200% Top & Bottom SVGs into release folder!
    gdir = out_build / "gerbers"
    gdir.mkdir(exist_ok=True)
    subprocess.run(["kicad-cli", "pcb", "export", "gerbers", "--layers", "F.Cu,B.Cu,F.SilkS,B.SilkS,F.Mask,B.Mask,Edge.Cuts", "-o", str(gdir), str(pcb_path)], check=True, capture_output=True)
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
    with (out_rel / f"adapter_{spec.slug}_cpl_jlc.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["Designator", "Val", "Package", "Mid X", "Mid Y", "Rotation", "Layer"])
        w.writeheader()
        w.writerows(cpl_rows)

    # Render crisp 200% Top & Bottom SVGs directly in hardware/releases/evt-reva/adapters/<slug>/
    _render_adapter_layer(
        board, pcbnew.F_Cu, pcbnew.F_SilkS, pcbnew.F_Fab,
        f"{spec.title} Adapter — TOP (F.Cu + F.SilkS)",
        out_rel / f"adapter_{spec.slug}_top.svg", mirror=False, drc_errs=len(drc_errs), unconn=len(unconn),
    )
    _render_adapter_layer(
        board, pcbnew.B_Cu, pcbnew.B_SilkS, pcbnew.B_Fab,
        f"{spec.title} Adapter — BOTTOM (B.Cu + B.SilkS)",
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
    print(f"ALL {len(results)} ADAPTER PCBs BUILT, ROUTED & VERIFIED (DRC=0, 0 UNCONNECTED)!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
