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
import silkscreen  # noqa: E402
import stored_layout  # noqa: E402
import track_joints  # noqa: E402

FP_ROOT = Path("/usr/share/kicad/footprints")
NET_PATH = BUILD / "cellbridge_base.net"
PCB_PATH = BUILD / "cellbridge_base.kicad_pcb"
DRU_PATH = EDA_DIR / "cellbridge.kicad_dru"
ZONES_PATH = EDA_DIR / "layout_zones.yaml"
# Frozen committed layout (placement + copper). If present, the board is
# reproduced 1:1 from it and the non-repeatable router is never invoked.
LAYOUT_PATH = ROOT / "hardware" / "layout" / "base" / "cellbridge_base.kicad_pcb"

POWER_NETS = {"PACK_POS_RAW", "PACK_POS", "PACK_NEG", "LOAD_SW_NODE", "WAKE_DIODE_IN", "VIN_RAW", "VIN_FUSED", "VIN_EXT", "VIN_BUS", "P5V_MAIN", "P3V3_MAIN", "ADAPT_VBUS_OUT", "ADAPT_3V3"}
HV_NETS = {"PACK_POS_RAW", "PACK_POS", "WAKE_DIODE_IN", "LOAD_SW_NODE", "HV_DIV_TOP", "Q_HVS_G", "Q_WAKE_G"}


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
    """Scrap ALL old/stock silk and redraw crisp pad-joining lines, Pin-1 dots & clean short RefDes labels."""
    stats = silkscreen.redraw_clean_silkscreen(
        board,
        bw,
        bh,
        legends=[
            ("CellBridge RevB 0-75V", "F", 0.0, 24.5, 0.90),
            ("CellBridge RevB 18P-I2C", "B", 0.0, -24.5, 0.90),
        ],
    )
    print(
        f"  Silkscreen redrawn: labels={stats['labels_placed']}/{stats['labels_total']}, "
        f"2-pin joined={stats['passive_joined']}/{stats['passive_total']}, dots={stats['dots_placed']}"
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
        lib_path = (EDA_DIR / "footprints" if lib_name == "cellbridge" else FP_ROOT) / f"{lib_name}.pretty"
        fp = pcbnew.FootprintLoad(str(lib_path), fp_name)
        assert fp is not None, f"Missing KiCad stock footprint: {fp_spec}"
        fp.SetReference(ref)
        fp.SetValue(cinfo.value)
        # Ensure stock footprint local overrides inherit board/netclass rules cleanly
        if fp.GetLocalClearance() is not None and fp.GetLocalClearance() > pcbnew.FromMM(0.15):
            fp.SetLocalClearance(None)
        for pad in fp.Pads():
            # Keep stock RF module thermal PTH drills >= JLCPCB free 0.25 mm standard drill
            if pad.GetAttribute() == pcbnew.PAD_ATTRIB_PTH and pad.GetDrillSize().x < pcbnew.FromMM(0.25):
                pad.SetDrillSize(pcbnew.VECTOR2I(pcbnew.FromMM(0.25), pcbnew.FromMM(0.25)))
                if pad.GetSize().x < pcbnew.FromMM(0.45):
                    pad.SetSize(pcbnew.VECTOR2I(pcbnew.FromMM(0.45), pcbnew.FromMM(0.45)))
            pnum = pad.GetNumber()
            if (ref, pnum) in pin_to_net:
                pad.SetNet(net_objs[pin_to_net[(ref, pnum)]])
        # Trim stock WROOM's 15mm off-board free-air halo courtyard/zone to physical module + antenna nose
        if "WROOM" in fp_spec.upper():
            for item in list(fp.GraphicalItems()):
                if item.GetLayer() in (pcbnew.F_CrtYd, pcbnew.B_CrtYd):
                    fp.Remove(item)
            for z in list(fp.Zones()):
                fp.Remove(z)
            # Draw exact physical 18.4 x 25.8 mm module F.CrtYd (pads y=[-5.26..12.50], antenna y=[-12.8..-5.26])
            cpts = [(-9.2, -12.8), (9.2, -12.8), (9.2, 13.0), (-9.2, 13.0)]
            for i in range(4):
                p0, p1 = cpts[i], cpts[(i + 1) % 4]
                seg = pcbnew.PCB_SHAPE(fp)
                seg.SetShape(pcbnew.SHAPE_T_SEGMENT)
                seg.SetLayer(pcbnew.F_CrtYd)
                seg.SetWidth(pcbnew.FromMM(0.05))
                seg.SetStart(pcbnew.VECTOR2I(pcbnew.FromMM(p0[0]), pcbnew.FromMM(p0[1])))
                seg.SetEnd(pcbnew.VECTOR2I(pcbnew.FromMM(p1[0]), pcbnew.FromMM(p1[1])))
                fp.Add(seg)
            # Add exact physical antenna-only 4-layer copper keepout (y=[-12.8..-5.5])
            az = pcbnew.ZONE(fp)
            az.SetIsRuleArea(True)
            for meth in ("SetDoNotAllowCopperPour", "SetDoNotAllowPour", "SetDoNotAllowCopperPours"):
                if hasattr(az, meth):
                    getattr(az, meth)(True)
            az.SetDoNotAllowTracks(True)
            az.SetDoNotAllowVias(True)
            lset = pcbnew.LSET()
            for lyr in (pcbnew.F_Cu, pcbnew.In1_Cu, pcbnew.In2_Cu, pcbnew.B_Cu):
                lset.AddLayer(lyr)
            az.SetLayerSet(lset)
            poly = az.Outline()
            poly.NewOutline()
            for x, y in [(-9.0, -12.8), (9.0, -12.8), (9.0, -5.8), (-9.0, -5.8)]:
                poly.Append(pcbnew.FromMM(x), pcbnew.FromMM(y))
            fp.Add(az)
        board.Add(fp)

    if LAYOUT_PATH.exists():
        # Frozen layout: placement + copper come from hardware/layout/base/.
        # apply_stored_layout raises if the circuit's pad nets differ.
        # The .kicad_dru must exist BEFORE the board is reloaded so the zone
        # filler honors the HV clearance rules (matches the routed flow, where
        # the SES-imported board is LoadBoard()'ed with the DRU alongside).
        (BUILD / "cellbridge_base.kicad_dru").write_text(DRU_PATH.read_text())
        board.Save(str(PCB_PATH))
        board = pcbnew.LoadBoard(str(PCB_PATH))
        stored_layout.apply_stored_layout(board, LAYOUT_PATH)
        _apply_klc_silkscreen_hygiene(board, bw, bh)
        board.Save(str(PCB_PATH))
        n_err, n_unc, drc_data = _run_drc(PCB_PATH)
        stats = track_joints.track_stats(board)
        print(
            f"FINAL PCB (frozen layout): DRC errors={n_err}, unrouted={n_unc}, "
            f"traces={stats['traces']}, vias={stats['vias']}, len={stats['total_length_mm']} mm"
        )
        if n_err > 0 or n_unc > 0:
            for v in drc_data.get("violations", [])[:15]:
                if v.get("severity") == "error":
                    print(f"  DRC ERR [{v.get('type')}]: {v.get('description')}")
            for u in drc_data.get("unconnected_items", [])[:10]:
                print(f"  UNROUTED: {u.get('description')}")
            return 1
        return 0

    # Run deterministic 2-stage Google OR-Tools CP-SAT placement
    placed = place_cpsat.place_board_cpsat(board, zones_cfg)
    print(f"CP-SAT placed {len(placed)} footprints cleanly across F.Cu & B.Cu.")

    # IO0 (ESP_BOOT_N) + GND recovery test-pad pair: deterministic post-place scan for a free
    # 2.54 mm-pitch slot on F.Cu near the board edge (lid-open reach). Anchoring them would
    # saturate CP-SAT Stage 1, so the pair is seated here with the same pad-box clearance rule.
    _fps = {fp.GetReference(): fp for fp in board.Footprints()}
    _bw = float(zones_cfg["board"]["width_mm"])
    _bh = float(zones_cfg["board"]["height_mm"])
    _mgn = float(zones_cfg["board"].get("edge_margin_mm", 1.5))
    _x0, _x1 = -_bw / 2 + _mgn + 1.2, _bw / 2 - _mgn - 1.2 - 2.54
    _y0, _y1 = -_bh / 2 + _mgn + 1.2, _bh / 2 - _mgn - 1.2

    def _pair_clashes(px: float, py: float) -> bool:
        for ref, fp in _fps.items():
            if ref in ("TP3", "TP4"):
                continue
            if fp.IsFlipped() and not place_cpsat._is_tht(fp):
                continue  # B.Cu SMD parts don't share the F.Cu plane (THT spans all layers)
            dx0, dy0, w, h = place_cpsat._fp_pad_box_rel_mm(fp, margin_mm=0.45)
            ox, oy = pcbnew.ToMM(fp.GetPosition().x), pcbnew.ToMM(fp.GetPosition().y)
            for cx in (px, px + 2.54):
                if ox + dx0 - 0.5 < cx < ox + dx0 + w + 0.5 and oy + dy0 - 0.5 < py < oy + dy0 + h + 0.5:
                    return True
        return False

    _tp_seat = None
    for xi in range(int((_x1 - _x0) / 0.25), -1, -1):  # scan right edge first, deterministic
        for yi in range(0, int((_y1 - _y0) / 0.25) + 1):
            px, py = _x0 + xi * 0.25, _y0 + yi * 0.25
            if not _pair_clashes(px, py):
                _tp_seat = (px, py)
                break
        if _tp_seat:
            break
    assert _tp_seat, "No free F.Cu slot for TP3/TP4 recovery pair"
    for tp_ref, dx in (("TP3", 0.0), ("TP4", 2.54)):
        fp = _fps[tp_ref]
        if fp.IsFlipped():
            fp.Flip(fp.GetPosition(), False)
        fp.SetOrientationDegrees(0.0)
        fp.SetPosition(pcbnew.VECTOR2I(pcbnew.FromMM(_tp_seat[0] + dx), pcbnew.FromMM(_tp_seat[1])))
    print(f"TP3/TP4 IO0+GND recovery pads seated on F.Cu at {_tp_seat} (+2.54 mm).")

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
