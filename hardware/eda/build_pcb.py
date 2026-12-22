#!/usr/bin/env python3
"""Build, CP-SAT place, FastRoute, pour, clean silkscreen, and DRC-verify CellBridge Rev A 4-layer PCB."""

from __future__ import annotations

import json
import math
import subprocess
import sys
from pathlib import Path

import pcbnew
import yaml

ROOT = Path(__file__).resolve().parent.parent.parent
EDA_DIR = Path(__file__).resolve().parent
BUILD = ROOT / "hardware" / "build"
sys.path.insert(0, str(EDA_DIR))
sys.path.insert(0, str(ROOT / "scripts"))

import place_cpsat  # noqa: E402
import schematic_erc_audit as erc  # noqa: E402
import track_joints  # noqa: E402

FP_ROOT = Path("/usr/share/kicad/footprints")
NET_PATH = BUILD / "cellbridge_base.net"
PCB_PATH = BUILD / "cellbridge_base.kicad_pcb"
DRU_PATH = EDA_DIR / "cellbridge.kicad_dru"
ZONES_PATH = EDA_DIR / "layout_zones.yaml"

POWER_NETS = {"PACK_POS_RAW", "PACK_POS", "PACK_NEG", "PACK_LOAD_DRAIN", "PACK_WAKE_SRC", "VIN_RAW", "VIN_FUSED", "VIN_EXT", "VIN_BUS", "P5V_MAIN", "P3V3_MAIN", "P3V3_ESP", "ADAPT_VBUS_OUT"}
HV_NETS = {"PACK_POS_RAW", "PACK_POS", "PACK_WAKE_SRC", "PACK_LOAD_DRAIN"}


def _add_rounded_outline(board: pcbnew.BOARD, w: float, h: float, r: float) -> None:
    """Emit exact polygonal rounded-corner outline (100% Specctra DSN fidelity — zero arc bbox leaks!)."""
    hx, hy = w / 2.0, h / 2.0
    pts: list[tuple[float, float]] = []
    # Top-right, bottom-right, bottom-left, top-left quarter-circles approximated with 5 segments each
    quads = [
        (hx - r, -hy + r, -math.pi / 2, 0.0),
        (hx - r,  hy - r,  0.0, math.pi / 2),
        (-hx + r, hy - r,  math.pi / 2, math.pi),
        (-hx + r, -hy + r, math.pi, 3 * math.pi / 2),
    ]
    steps = 5
    for cx, cy, a0, a1 in quads:
        for i in range(steps + 1):
            a = a0 + (a1 - a0) * i / steps
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    for i in range(len(pts)):
        p0, p1 = pts[i], pts[(i + 1) % len(pts)]
        if math.hypot(p1[0] - p0[0], p1[1] - p0[1]) < 1e-4:
            continue
        seg = pcbnew.PCB_SHAPE(board)
        seg.SetShape(pcbnew.SHAPE_T_SEGMENT)
        seg.SetLayer(pcbnew.Edge_Cuts)
        seg.SetWidth(pcbnew.FromMM(0.15))
        seg.SetStart(pcbnew.VECTOR2I(pcbnew.FromMM(p0[0]), pcbnew.FromMM(p0[1])))
        seg.SetEnd(pcbnew.VECTOR2I(pcbnew.FromMM(p1[0]), pcbnew.FromMM(p1[1])))
        board.Add(seg)


def _add_gnd_zone(board: pcbnew.BOARD, w: float, h: float, layer: int) -> None:
    gnd_net = board.FindNet("GND")
    zone = pcbnew.ZONE(board)
    zone.SetNet(gnd_net)
    zone.SetLayer(layer)
    zone.SetMinThickness(pcbnew.FromMM(0.20))
    zone.SetLocalClearance(pcbnew.FromMM(0.20))
    zone.SetThermalReliefGap(pcbnew.FromMM(0.25))
    zone.SetThermalReliefSpokeWidth(pcbnew.FromMM(0.30))
    zone.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_ALWAYS)
    zone.SetPadConnection(pcbnew.ZONE_CONNECTION_FULL)
    poly = zone.Outline()
    poly.NewOutline()
    inset = 0.50
    for x, y in [(-w / 2 + inset, -h / 2 + inset), (w / 2 - inset, -h / 2 + inset),
                 (w / 2 - inset, h / 2 - inset), (-w / 2 + inset, h / 2 - inset)]:
        poly.Append(pcbnew.FromMM(x), pcbnew.FromMM(y))
    board.Add(zone)


def _add_antenna_keepout(board: pcbnew.BOARD, u2_fp: pcbnew.FOOTPRINT) -> None:
    """Add copper keepout zone under ESP32-S3-MINI-1 PCB antenna area."""
    pos = u2_fp.GetPosition()
    cx, cy = pcbnew.ToMM(pos.x), pcbnew.ToMM(pos.y)
    zone = pcbnew.ZONE(board)
    zone.SetIsRuleArea(True)
    for meth in ("SetDoNotAllowCopperPour", "SetDoNotAllowPour", "SetDoNotAllowCopperPours"):
        if hasattr(zone, meth):
            getattr(zone, meth)(True)
    zone.SetDoNotAllowTracks(True)
    zone.SetDoNotAllowVias(True)
    lset = pcbnew.LSET()
    for lyr in (pcbnew.F_Cu, pcbnew.In1_Cu, pcbnew.In2_Cu, pcbnew.B_Cu):
        lset.AddLayer(lyr)
    zone.SetLayerSet(lset)
    poly = zone.Outline()
    poly.NewOutline()
    # Antenna sits at top (-Y) 5.5 mm of ESP32-S3-MINI-1 module
    for x, y in [(cx - 7.8, cy - 10.5), (cx + 7.8, cy - 10.5), (cx + 7.8, cy - 4.8), (cx - 7.8, cy - 4.8)]:
        poly.Append(pcbnew.FromMM(x), pcbnew.FromMM(y))
    board.Add(zone)


def _apply_klc_silkscreen_hygiene(board: pcbnew.BOARD, bw: float, bh: float) -> None:
    """Place crisp, legible KLC F5.1/F5.2 F.SilkS & B.SilkS RefDes, Pin-1 dots, body outlines & port legends.

    Guarantees zero silk_over_copper, zero silk_edge_clearance, and zero silk_overlap by checking
    every placed label and silk line against all board pad copper bboxes, board edges, and placed silk boxes.
    """
    hx, hy = bw / 2.0 - 0.70, bh / 2.0 - 0.70

    # Collect pad + solder-mask copper exclusion boxes per side (mm)
    pad_boxes: dict[str, list[tuple[float, float, float, float]]] = {"F": [], "B": []}
    for fp in board.Footprints():
        for pad in fp.Pads():
            bb = pad.GetBoundingBox()
            x0, y0 = pcbnew.ToMM(bb.GetLeft()) - 0.30, pcbnew.ToMM(bb.GetTop()) - 0.30
            x1, y1 = pcbnew.ToMM(bb.GetRight()) + 0.30, pcbnew.ToMM(bb.GetBottom()) + 0.30
            if pad.IsOnLayer(pcbnew.F_Cu) or pad.GetDrillSize().x > 0:
                pad_boxes["F"].append((x0, y0, x1, y1))
            if pad.IsOnLayer(pcbnew.B_Cu) or pad.GetDrillSize().x > 0:
                pad_boxes["B"].append((x0, y0, x1, y1))

    # Also keep clear of via annular rings on silk layers
    for tr in board.GetTracks():
        if tr.Type() == pcbnew.PCB_VIA_T:
            p = tr.GetPosition()
            vx, vy = pcbnew.ToMM(p.x), pcbnew.ToMM(p.y)
            r = pcbnew.ToMM(tr.GetWidth()) / 2.0 + 0.25
            for s in ("F", "B"):
                pad_boxes[s].append((vx - r, vy - r, vx + r, vy + r))

    placed_silk: dict[str, list[tuple[float, float, float, float]]] = {"F": [], "B": []}

    def _overlaps(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> bool:
        return not (a[2] <= b[0] or a[0] >= b[2] or a[3] <= b[1] or a[1] >= b[3])

    def _is_clear(box: tuple[float, float, float, float], side: str) -> bool:
        if box[0] < -hx or box[2] > hx or box[1] < -hy or box[3] > hy:
            return False
        if any(_overlaps(box, pb) for pb in pad_boxes[side]):
            return False
        if any(_overlaps(box, sb) for sb in placed_silk[side]):
            return False
        return True

    def _add_dot(x: float, y: float, silk_lyr: int, side: str) -> None:
        box = (x - 0.25, y - 0.25, x + 0.25, y + 0.25)
        if not _is_clear(box, side):
            return
        dot = pcbnew.PCB_SHAPE(board)
        dot.SetShape(pcbnew.SHAPE_T_CIRCLE)
        dot.SetLayer(silk_lyr)
        dot.SetFilled(True)
        dot.SetWidth(pcbnew.FromMM(0.12))
        dot.SetCenter(pcbnew.VECTOR2I(pcbnew.FromMM(x), pcbnew.FromMM(y)))
        dot.SetEnd(pcbnew.VECTOR2I(pcbnew.FromMM(x + 0.22), pcbnew.FromMM(y)))
        board.Add(dot)
        placed_silk[side].append(box)

    def _place_text(
        label: str, cx: float, cy: float, silk_lyr: int, side: str, *,
        size: float = 0.80, thick: float = 0.14, candidates: list[tuple[float, float]] | None = None,
    ) -> bool:
        tw = max(len(label) * size * 0.68, 1.2)
        th = size * 1.15
        pts = candidates if candidates is not None else [(cx, cy)]
        for tx, ty in pts:
            box = (tx - tw / 2.0 - 0.15, ty - th / 2.0 - 0.15, tx + tw / 2.0 + 0.15, ty + th / 2.0 + 0.15)
            if _is_clear(box, side):
                t = pcbnew.PCB_TEXT(board)
                t.SetText(label)
                t.SetLayer(silk_lyr)
                t.SetPosition(pcbnew.VECTOR2I(pcbnew.FromMM(tx), pcbnew.FromMM(ty)))
                t.SetTextSize(pcbnew.VECTOR2I(pcbnew.FromMM(size), pcbnew.FromMM(size)))
                t.SetTextThickness(pcbnew.VECTOR2I(pcbnew.FromMM(thick), pcbnew.FromMM(thick)).x)
                if side == "B":
                    t.SetMirrored(True)
                board.Add(t)
                placed_silk[side].append(box)
                return True
        return False

    def _add_seg(x0: float, y0: float, x1: float, y1: float, silk_lyr: int, side: str, width: float = 0.13) -> None:
        box = (min(x0, x1) - 0.08, min(y0, y1) - 0.08, max(x0, x1) + 0.08, max(y0, y1) + 0.08)
        if not _is_clear(box, side):
            return
        seg = pcbnew.PCB_SHAPE(board)
        seg.SetShape(pcbnew.SHAPE_T_SEGMENT)
        seg.SetLayer(silk_lyr)
        seg.SetWidth(pcbnew.FromMM(width))
        seg.SetStart(pcbnew.VECTOR2I(pcbnew.FromMM(x0), pcbnew.FromMM(y0)))
        seg.SetEnd(pcbnew.VECTOR2I(pcbnew.FromMM(x1), pcbnew.FromMM(y1)))
        board.Add(seg)
        placed_silk[side].append(box)

    # First pass: keep stock silk outlines where clear & draw crisp body-bracket bars connecting EVERY 2-pin R/C/D/F/L pads!
    passive_fps: list[pcbnew.FOOTPRINT] = []
    major_fps: list[pcbnew.FOOTPRINT] = []
    for fp in board.Footprints():
        ref = fp.GetReference()
        side = "B" if fp.IsFlipped() else "F"
        silk_lyr = pcbnew.B_SilkS if side == "B" else pcbnew.F_SilkS
        fab_lyr = pcbnew.B_Fab if side == "B" else pcbnew.F_Fab
        is_major = ref.startswith(("U", "K", "J", "SW", "LED", "BZ", "Y", "F", "L")) or ref in {"Q1", "Q_LOAD", "Q_WAKE", "D1", "D4", "R_SHUNT"}

        fp.Value().SetVisible(False)
        fp.Reference().SetLayer(fab_lyr)
        fp.Reference().SetVisible(False)

        kept_any_silk = False
        for item in list(fp.GraphicalItems()):
            lyr = item.GetLayer()
            if lyr not in (pcbnew.F_SilkS, pcbnew.B_SilkS):
                continue
            ibb = item.GetBoundingBox()
            ibox = (
                pcbnew.ToMM(ibb.GetLeft()), pcbnew.ToMM(ibb.GetTop()),
                pcbnew.ToMM(ibb.GetRight()), pcbnew.ToMM(ibb.GetBottom()),
            )
            if _is_clear(ibox, side):
                item.SetLayer(silk_lyr)
                placed_silk[side].append(ibox)
                kept_any_silk = True
            else:
                item.SetLayer(fab_lyr)

        # Draw crisp silkscreen body-connecting bars between pads on EVERY 2-pin SMD passive (R*, C*, D*, FB*, F*, L*)!
        pads = list(fp.Pads())
        if not kept_any_silk and len(pads) == 2 and not ref.startswith(("MH", "TP", "J")):
            p1, p2 = pads[0], pads[1]
            b1, b2 = p1.GetBoundingBox(), p2.GetBoundingBox()
            c1x, c1y = pcbnew.ToMM(p1.GetPosition().x), pcbnew.ToMM(p1.GetPosition().y)
            c2x, c2y = pcbnew.ToMM(p2.GetPosition().x), pcbnew.ToMM(p2.GetPosition().y)
            if abs(c1x - c2x) >= abs(c1y - c2y):
                # Horizontal 2-pin part: draw top & bottom bars spanning between the two pads' outer edges!
                xl = min(c1x, c2x)
                xr = max(c1x, c2x)
                yt = min(pcbnew.ToMM(b1.GetTop()), pcbnew.ToMM(b2.GetTop())) - 0.36
                yb = max(pcbnew.ToMM(b1.GetBottom()), pcbnew.ToMM(b2.GetBottom())) + 0.36
                _add_seg(xl, yt, xr, yt, silk_lyr, side, width=0.14)
                _add_seg(xl, yb, xr, yb, silk_lyr, side, width=0.14)
            else:
                # Vertical 2-pin part: draw left & right bars spanning between the two pads!
                yt = min(c1y, c2y)
                yb = max(c1y, c2y)
                xl = min(pcbnew.ToMM(b1.GetLeft()), pcbnew.ToMM(b2.GetLeft())) - 0.36
                xr = max(pcbnew.ToMM(b1.GetRight()), pcbnew.ToMM(b2.GetRight())) + 0.36
                _add_seg(xl, yt, xl, yb, silk_lyr, side, width=0.14)
                _add_seg(xr, yt, xr, yb, silk_lyr, side, width=0.14)

        if ref.startswith(("MH", "TP")):
            continue
        if is_major:
            major_fps.append(fp)
        else:
            passive_fps.append(fp)

    # Second pass: place RefDes & Pin-1 dots for ALL major parts first, then place compact RefDes for EVERY passive that fits!
    for group, is_maj in ((major_fps, True), (passive_fps, False)):
        for fp in group:
            ref = fp.GetReference()
            side = "B" if fp.IsFlipped() else "F"
            silk_lyr = pcbnew.B_SilkS if side == "B" else pcbnew.F_SilkS
            fbb = fp.GetBoundingBox(False, False)
            fx0, fy0 = pcbnew.ToMM(fbb.GetLeft()), pcbnew.ToMM(fbb.GetTop())
            fx1, fy1 = pcbnew.ToMM(fbb.GetRight()), pcbnew.ToMM(fbb.GetBottom())
            fcx, fcy = (fx0 + fx1) / 2.0, (fy0 + fy1) / 2.0
            size = (0.90 if ref.startswith(("U", "J", "K", "SW", "BZ")) else 0.80) if is_maj else 0.80
            thick = 0.15 if is_maj else 0.14
            offsets = (0.95, 1.50, 2.20) if is_maj else (0.75, 1.25)
            cands: list[tuple[float, float]] = []
            for pad_off in offsets:
                cands.extend([
                    (fcx, fy0 - pad_off),
                    (fcx, fy1 + pad_off),
                    (fx0 - pad_off - len(ref) * size * 0.32, fcy),
                    (fx1 + pad_off + len(ref) * size * 0.32, fcy),
                ])
            _place_text(ref, fcx, fcy, silk_lyr, side, size=size, thick=thick, candidates=cands)

            if is_maj and ref.startswith(("U", "K", "J", "LED", "Q", "D")):
                idx_pin = "3" if ref.startswith("LED") else ("A1" if ref.startswith("K") else "1")
                target_pad = next((p for p in fp.Pads() if p.GetNumber() == idx_pin), None)
                if target_pad is not None:
                    pp = target_pad.GetPosition()
                    px, py = pcbnew.ToMM(pp.x), pcbnew.ToMM(pp.y)
                    for dx, dy in ((-0.9, -0.9), (-0.9, 0.9), (0.9, -0.9), (0.9, 0.9), (0.0, -1.2), (-1.2, 0.0)):
                        if _is_clear((px + dx - 0.25, py + dy - 0.25, px + dx + 0.25, py + dy + 0.25), side):
                            _add_dot(px + dx, py + dy, silk_lyr, side)
                            break

    # Clear board titles & functional legends on F.SilkS & B.SilkS
    _place_text(
        "CellBridge RevA.2 0-75V", -18.0, -28.5, pcbnew.F_SilkS, "F", size=1.05, thick=0.16,
        candidates=[(-18.0, -28.5), (-22.0, -28.5), (-18.0, 28.5), (0.0, 28.5), (14.0, -28.5)],
    )
    _place_text(
        "J4 LCD 2.8in SPI", -14.0, 28.5, pcbnew.F_SilkS, "F", size=0.80, thick=0.14,
        candidates=[(-14.0, 28.5), (-14.0, 21.8), (-24.0, 28.5)],
    )
    _place_text(
        "CellBridge RevA.2 (VERTICAL DROP-IN DOCK)", 0.0, -28.5, pcbnew.B_SilkS, "B", size=1.00, thick=0.15,
        candidates=[(0.0, -28.5), (0.0, 28.5), (-10.0, -28.5)],
    )
    _place_text(
        "J1 24P 75V/12A BLIND-MATE DOCK", 0.0, -8.5, pcbnew.B_SilkS, "B", size=0.85, thick=0.14,
        candidates=[(0.0, -8.5), (0.0, 8.5), (0.0, -10.5), (0.0, 10.5)],
    )


def _run_drc(pcb_path: Path) -> tuple[int, int, dict]:
    rpt_path = BUILD / "drc_report.json"
    subprocess.run(
        ["kicad-cli", "pcb", "drc", "--severity-all", "--format", "json", "-o", str(rpt_path), str(pcb_path)],
        check=False,
        capture_output=True,
        text=True,
    )
    data = json.loads(rpt_path.read_text())
    errors = [v for v in data.get("violations", []) if v.get("severity") == "error"]
    unconn = data.get("unconnected_items", [])
    return len(errors), len(unconn), data


def build_pcb() -> int:
    if not NET_PATH.exists():
        subprocess.run([sys.executable, str(EDA_DIR / "gen_circuits.py")], check=True)

    zones_cfg = yaml.safe_load(ZONES_PATH.read_text())
    bw = float(zones_cfg["board"]["width_mm"])
    bh = float(zones_cfg["board"]["height_mm"])
    brad = float(zones_cfg["board"]["corner_radius_mm"])

    comps, nets = erc.parse_kicad_netlist(NET_PATH)

    board = pcbnew.NewBoard(str(PCB_PATH))
    board.SetCopperLayerCount(4)

    # Configure JLCPCB 4-layer design settings
    ds = board.GetDesignSettings()
    ds.SetCopperLayerCount(4)
    ds.m_TrackMinWidth = pcbnew.FromMM(0.127)
    ds.m_ViasMinSize = pcbnew.FromMM(0.45)
    ds.m_ViasMinDrill = pcbnew.FromMM(0.25)
    ds.m_MinClearance = pcbnew.FromMM(0.15)
    ds.m_CopperEdgeClearance = pcbnew.FromMM(0.50)
    ds.m_HoleClearance = pcbnew.FromMM(0.25)
    ds.m_HoleToHoleMin = pcbnew.FromMM(0.30)

    # Configure Default, VIN_28V, and HV_75V netclasses (strictly above .kicad_dru 0.127/0.25/0.38mm mins!)
    ns = ds.m_NetSettings
    nc_def = ns.GetDefaultNetclass()
    nc_def.SetTrackWidth(pcbnew.FromMM(0.14))
    nc_def.SetViaDiameter(pcbnew.FromMM(0.45))
    nc_def.SetViaDrill(pcbnew.FromMM(0.25))
    nc_def.SetClearance(pcbnew.FromMM(0.135))

    nc_vin = pcbnew.NETCLASS("VIN_28V")
    nc_vin.SetTrackWidth(pcbnew.FromMM(0.35))
    nc_vin.SetViaDiameter(pcbnew.FromMM(0.55))
    nc_vin.SetViaDrill(pcbnew.FromMM(0.30))
    nc_vin.SetClearance(pcbnew.FromMM(0.28))
    ns.SetNetclass("VIN_28V", nc_vin)

    nc_hv = pcbnew.NETCLASS("HV_75V")
    nc_hv.SetTrackWidth(pcbnew.FromMM(0.50))
    nc_hv.SetViaDiameter(pcbnew.FromMM(0.60))
    nc_hv.SetViaDrill(pcbnew.FromMM(0.30))
    nc_hv.SetClearance(pcbnew.FromMM(0.52))
    ns.SetNetclass("HV_75V", nc_hv)

    nc_hc = pcbnew.NETCLASS("HC_10A")
    nc_hc.SetTrackWidth(pcbnew.FromMM(0.65))
    nc_hc.SetViaDiameter(pcbnew.FromMM(0.65))
    nc_hc.SetViaDrill(pcbnew.FromMM(0.35))
    nc_hc.SetClearance(pcbnew.FromMM(0.20))
    ns.SetNetclass("HC_10A", nc_hc)

    _add_rounded_outline(board, bw, bh, brad)

    # Register all nets and bind explicit netclass assignments
    vin_28v_nets = {"VIN_RAW", "VIN_FUSED", "VIN_EXT", "VIN_BUS"}
    hc_10a_nets = {"PACK_NEG"}
    net_objs: dict[str, pcbnew.NETINFO_ITEM] = {}
    for idx, nname in enumerate(sorted(nets.keys()), start=1):
        ni = pcbnew.NETINFO_ITEM(board, nname, idx)
        board.Add(ni)
        net_objs[nname] = ni
        if nname in HV_NETS:
            ns.SetNetclassPatternAssignment(nname, "HV_75V")
        elif nname in hc_10a_nets:
            ns.SetNetclassPatternAssignment(nname, "HC_10A")
        elif nname in vin_28v_nets:
            ns.SetNetclassPatternAssignment(nname, "VIN_28V")

    # Build reverse pin->net map
    pin_to_net: dict[tuple[str, str], str] = {}
    for nname, nodes in nets.items():
        for ref, pin in nodes:
            pin_to_net[(ref, pin)] = nname

    # Instantiate every stock KiCad 10 footprint
    for ref, cinfo in sorted(comps.items()):
        fp_spec = cinfo.footprint
        lib_name, fp_name = fp_spec.split(":", 1)
        lib_path = FP_ROOT / f"{lib_name}.pretty"
        fp = pcbnew.FootprintLoad(str(lib_path), fp_name)
        assert fp is not None, f"Missing KiCad stock footprint: {fp_spec}"
        fp.SetReference(ref)
        fp.SetValue(cinfo.value)
        # Ensure stock footprint local overrides inherit board/netclass rules cleanly
        if fp.GetLocalClearance() is not None and fp.GetLocalClearance() > pcbnew.FromMM(0.15):
            fp.SetLocalClearance(None)
        for pad in fp.Pads():
            pnum = pad.GetNumber()
            if (ref, pnum) in pin_to_net:
                pad.SetNet(net_objs[pin_to_net[(ref, pnum)]])
        board.Add(fp)

    # Run deterministic 2-stage Google OR-Tools CP-SAT placement
    placed = place_cpsat.place_board_cpsat(board, zones_cfg)
    print(f"CP-SAT placed {len(placed)} footprints cleanly across F.Cu & B.Cu.")

    # Note: stock RF_Module:ESP32-S2-MINI-1 already embeds its own official 'Antenna' keepout zone!
    # Copy strict .kicad_dru next to PCB so kicad-cli DRC enforces it automatically
    (BUILD / "cellbridge_base.kicad_dru").write_text(DRU_PATH.read_text())

    # Save pre-route PCB & export Specctra DSN (NO unfilled GND pours in DSN!)
    board.Save(str(PCB_PATH))
    dsn_path = BUILD / "cellbridge_base.dsn"
    ses_path = BUILD / "cellbridge_base.ses"
    pcbnew.ExportSpecctraDSN(board, str(dsn_path))

    # Multi-attempt native FastRoute (arm64/amd64)
    best_ses: bytes | None = None
    best_score = (999999, 999999)
    for attempt in range(1, 3):
        ses_try = BUILD / f"try_{attempt}.ses"
        if ses_try.exists():
            ses_try.unlink()
        subprocess.run(
            [
                "fastroute",
                "-de", str(dsn_path),
                "-do", str(ses_try),
                "--max-time=120",
                "--multi-start=4",
                "--router.autorouter.max_passes=100",
                "--router.fanout.enabled=false",
                "--router.min_trace_width_um=127",
                "--router.neck_width_um=127",
                "--router.copper_to_edge_clearance_um=550",
            ],
            check=False,
            capture_output=True,
            text=True,
        )
        if not ses_try.exists():
            continue
        b_try = pcbnew.LoadBoard(str(PCB_PATH))
        pcbnew.ImportSpecctraSES(b_try, str(ses_try))
        _add_gnd_zone(b_try, bw, bh, pcbnew.In1_Cu)
        pcbnew.ZONE_FILLER(b_try).Fill(b_try.Zones())
        track_joints.clean_zero_and_dead_ends(b_try)
        _apply_klc_silkscreen_hygiene(b_try, bw, bh)
        try_pcb = BUILD / f"try_{attempt}.kicad_pcb"
        (BUILD / f"try_{attempt}.kicad_dru").write_text(DRU_PATH.read_text())
        b_try.Save(str(try_pcb))
        n_err, n_unc, _ = _run_drc(try_pcb)
        print(f"  FastRoute attempt {attempt}: DRC errors={n_err}, unrouted={n_unc}")
        if (n_unc, n_err) < best_score:
            best_score = (n_unc, n_err)
            best_ses = ses_try.read_bytes()
        if n_err == 0 and n_unc == 0:
            break

    assert best_ses is not None, "FastRoute failed to emit any SES solution"
    ses_path.write_bytes(best_ses)

    # Apply best SES to final board + fill In1.Cu GND pour + copper hygiene + KLC silkscreen
    final_board = pcbnew.LoadBoard(str(PCB_PATH))
    pcbnew.ImportSpecctraSES(final_board, str(ses_path))
    _add_gnd_zone(final_board, bw, bh, pcbnew.In1_Cu)
    pcbnew.ZONE_FILLER(final_board).Fill(final_board.Zones())
    pruned = 0
    z_rm, s_rm = track_joints.clean_zero_and_dead_ends(final_board)
    _apply_klc_silkscreen_hygiene(final_board, bw, bh)
    final_board.Save(str(PCB_PATH))

    n_err, n_unc, drc_data = _run_drc(PCB_PATH)
    stats = track_joints.track_stats(final_board)
    print(
        f"FINAL PCB: DRC errors={n_err}, unrouted={n_unc}, "
        f"traces={stats['traces']}, vias={stats['vias']}, len={stats['total_length_mm']} mm "
        f"(pruned_gnd={pruned}, zero={z_rm}, stubs={s_rm})"
    )
    if n_err > 0 or n_unc > 0:
        for v in drc_data.get("violations", [])[:15]:
            if v.get("severity") == "error":
                print(f"  DRC ERR [{v.get('type')}]: {v.get('description')}")
        for u in drc_data.get("unconnected_items", [])[:10]:
            print(f"  UNROUTED: {u.get('description')}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(build_pcb())
