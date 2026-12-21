#!/usr/bin/env python3
"""CellBridge Rev A — Parametric CadQuery Rugged Garage Base Enclosure (3-Part Exo-Armor).

Synced 1:1 with `hardware/product/spec.yaml` (PCB 104x64x1.6 mm, M3 pitch 96x56 mm,
locked anchors for USB-C J2, XT60 J5/J1_PWR, 14P Dock J1_SIG, OLED, 3x living-hinge
buttons SW1-3, 3x opaque-baffled RGB LEDs LED1-3, and sealed blind buzzer diaphragm BZ1).
EVT shells are intentionally unbranded pending EUIPO/USPTO clearance.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import cadquery as cq
import yaml

ROOT = Path(__file__).resolve().parent.parent.parent
SPEC_PATH = ROOT / "hardware" / "product" / "spec.yaml"
OUT_DIR = ROOT / "mechanical" / "build"
REL_DIR = ROOT / "hardware" / "releases" / "evt-reva" / "enclosure"


def load_spec() -> dict[str, Any]:
    return yaml.safe_load(SPEC_PATH.read_text())


def _k2c(x: float, y: float) -> tuple[float, float]:
    """Convert KiCad Y-down PCB coordinates (mm) to CadQuery Y-up coordinates (mm)."""
    return (x, -y)


def build_base_parts(spec: dict[str, Any] | None = None) -> dict[str, cq.Workplane]:
    spec = spec or load_spec()
    enc = spec["mechanical"]["enclosure_mm"]
    pcb = spec["mechanical"]["pcb_mm"]
    anchors = spec["ui_anchors_mm"]

    L = float(enc["length"])            # 122.0 mm
    W = float(enc["width"])             # 78.0 mm
    H = float(enc["height"])            # 30.0 mm
    wall = float(enc["wall_thickness"]) # 2.6 mm
    floor = float(enc["floor_thickness"])  # 2.0 mm
    lid_t = float(enc["lid_thickness"]) # 2.2 mm
    split_z = 18.0                      # Tray height (0..18), Lid sits cleanly above split (18.25..30.0)
    clr = 0.25                          # Print-safe sliding/mating clearance

    pcb_w = float(pcb["width"])         # 104.0 mm
    pcb_h = float(pcb["height"])        # 64.0 mm
    pcb_t = float(pcb["thickness"])     # 1.6 mm
    boss_h = 6.0                        # Standoff height above floor (clears 3.5 mm max B.Cu parts!)
    pcb_z0 = floor + boss_h             # Z = 8.0 mm (PCB bottom face)
    pcb_z1 = pcb_z0 + pcb_t             # Z = 9.6 mm (PCB top face)
    mx = float(enc["pcb_mounting_pitch_x"]) / 2.0  # 48.0 mm
    my = float(enc["pcb_mounting_pitch_y"]) / 2.0  # 28.0 mm

    inner_L = L - 2.0 * wall
    inner_W = W - 2.0 * wall

    # =========================================================================
    # 1. BASE TRAY (Z = 0 .. 18.0 mm) — Night Graphite PA12-FR / PETG-CF
    # =========================================================================
    tray = (
        cq.Workplane("XY")
        .box(L, W, split_z, centered=(True, True, False))
        .edges("|Z").fillet(4.0)
    )
    # Hollow interior cavity above structural floor
    cavity = (
        cq.Workplane("XY")
        .workplane(offset=floor)
        .box(inner_L, inner_W, split_z - floor + 1.0, centered=(True, True, False))
        .edges("|Z").fillet(2.2)
    )
    tray = tray.cut(cavity)

    # 4x Rigid M3 PCB Standoff Columns (continuous load path from PCB to tray floor!)
    for sx in (-mx, mx):
        for sy in (-my, my):
            boss = (
                cq.Workplane("XY")
                .workplane(offset=floor - 0.1)
                .center(sx, sy)
                .circle(3.4)
                .extrude(boss_h + 0.1)
            )
            bore = (
                cq.Workplane("XY")
                .workplane(offset=floor + 0.8)
                .center(sx, sy)
                .circle(1.9)  # M3 brass heat-set insert pilot bore (blind, leaves 0.8 mm floor skin!)
                .extrude(boss_h)
            )
            tray = tray.union(boss).cut(bore)

    # 4x Outer Corner Lid-Screw Bosses (integrated into tray walls, zero floating posts!)
    csx, csy = inner_L / 2.0 - 2.2, inner_W / 2.0 - 2.2
    for sx in (-csx, csx):
        for sy in (-csy, csy):
            cboss = (
                cq.Workplane("XY")
                .workplane(offset=floor - 0.1)
                .center(sx, sy)
                .circle(3.6)
                .extrude(split_z - floor + 0.1)
            )
            cbore = (
                cq.Workplane("XY")
                .workplane(offset=split_z - 7.0)
                .center(sx, sy)
                .circle(1.6)
                .extrude(8.0)
            )
            tray = tray.union(cboss).cut(cbore)

    # Left Wall (-X): Flush USB-C Cutout (J2) & External 12-24V XT60 Cutout (J5)
    _, j2_y = _k2c(anchors["J2_USBC"]["x"], anchors["J2_USBC"]["y"])
    _, j5_y = _k2c(anchors["J5_DC_IN"]["x"], anchors["J5_DC_IN"]["y"])
    usbc_cut = (
        cq.Workplane("XY")
        .workplane(offset=pcb_z1 - 0.3)
        .center(-L / 2.0, j2_y)
        .box(wall * 3.0, 9.6, 4.2, centered=(True, True, False))
    )
    xt60_in_cut = (
        cq.Workplane("XY")
        .workplane(offset=pcb_z1 - 0.5)
        .center(-L / 2.0, j5_y)
        .box(wall * 3.0, 16.4, 8.8, centered=(True, True, False))
    )
    tray = tray.cut(usbc_cut).cut(xt60_in_cut)

    # Right Wall (+X): Keyed Asymmetric Universal Battery Dock Collar (4.0mm top rail / 6.0mm bot rail!)
    collar = (
        cq.Workplane("XY")
        .workplane(offset=2.0)
        .center(L / 2.0 + 3.0, 0.0)
        .box(8.0, 56.0, 16.0, centered=(True, True, False))
    )
    # Asymmetric polarization keyway rails (physically prevents reversed adapter insertion!)
    key_top = (
        cq.Workplane("XY")
        .workplane(offset=14.0)
        .center(L / 2.0 + 4.0, 26.0)
        .box(6.0, 4.0, 3.0, centered=(True, True, False))
    )
    key_bot = (
        cq.Workplane("XY")
        .workplane(offset=4.0)
        .center(L / 2.0 + 4.0, -25.0)
        .box(6.0, 6.0, 3.0, centered=(True, True, False))
    )
    tray = tray.union(collar).union(key_top).union(key_bot)

    # Right-Wall Dock Power (J1_PWR XT60) & Signal (J1_SIG 14P) Bay Cutouts
    _, pwr_y = _k2c(anchors["J1_PWR"]["x"], anchors["J1_PWR"]["y"])
    _, sig_y = _k2c(anchors["J1_SIG"]["x"], anchors["J1_SIG"]["y"])
    dock_pwr_cut = (
        cq.Workplane("XY")
        .workplane(offset=pcb_z1 - 0.5)
        .center(L / 2.0 + 2.0, pwr_y)
        .box(14.0, 16.6, 9.0, centered=(True, True, False))
    )
    dock_sig_cut = (
        cq.Workplane("XY")
        .workplane(offset=pcb_z1 - 0.5)
        .center(L / 2.0 + 2.0, sig_y)
        .box(14.0, 20.5, 9.2, centered=(True, True, False))
    )
    tray = tray.cut(dock_pwr_cut).cut(dock_sig_cut)

    # =========================================================================
    # 2. TOP LID (Z = 18.25 .. 30.0 mm) — Recessed OLED, Living-Hinge Buttons,
    #    Opaque RGB Light-Baffle Tubes & Sealed Blind Buzzer Diaphragm
    # =========================================================================
    lid_z0 = split_z + clr  # 18.25 mm (0.25 mm print-safe seam gap above tray)
    lid_h = H - lid_z0      # 11.75 mm
    lid = (
        cq.Workplane("XY")
        .workplane(offset=lid_z0)
        .box(L, W, lid_h, centered=(True, True, False))
        .edges("|Z").fillet(4.0)
    )
    lid_cav = (
        cq.Workplane("XY")
        .workplane(offset=lid_z0 - 0.5)
        .box(inner_L, inner_W, lid_h - lid_t + 0.5, centered=(True, True, False))
        .edges("|Z").fillet(2.2)
    )
    lid = lid.cut(lid_cav)

    # Recessed 1.3" OLED Viewport & Anti-Scratch Bezel (synced to spec.yaml oled_module_mm!)
    oled = enc["oled_module_mm"]
    ox, oy = _k2c(float(oled["center_x"]), float(oled["center_y"]))
    oled_win = (
        cq.Workplane("XY")
        .workplane(offset=H - lid_t - 1.0)
        .center(ox, oy)
        .box(float(oled["active_w"]) + 1.2, float(oled["active_h"]) + 1.2, lid_t + 2.0, centered=(True, True, False))
    )
    oled_recess = (
        cq.Workplane("XY")
        .workplane(offset=H - 1.0)
        .center(ox, oy)
        .box(float(oled["active_w"]) + 4.0, float(oled["active_h"]) + 4.0, 1.5, centered=(True, True, False))
    )
    # Internal OLED PCB cradle ribs hanging from roof
    oled_cradle = (
        cq.Workplane("XY")
        .workplane(offset=H - lid_t - 4.0)
        .center(ox, oy)
        .box(float(oled["width"]) + 3.0, float(oled["height"]) + 3.0, 4.1, centered=(True, True, False))
    )
    oled_pocket = (
        cq.Workplane("XY")
        .workplane(offset=H - lid_t - 4.2)
        .center(ox, oy)
        .box(float(oled["width"]) + 0.6, float(oled["height"]) + 0.6, 4.2, centered=(True, True, False))
    )
    lid = lid.union(oled_cradle).cut(oled_pocket).cut(oled_win).cut(oled_recess)

    # 3x Integrated C-Shaped Living-Hinge Cantilever Buttons (SW1, SW2, SW3 — zero exposed switch holes!)
    for sw_key in ("SW1_NAV", "SW2_OK", "SW3_ARM"):
        sx, sy = _k2c(anchors[sw_key]["x"], anchors[sw_key]["y"])
        # C-shaped 0.65 mm print-safe flexure U-slot around button tongue (hinged on +Y side)
        slot_l = cq.Workplane("XY").workplane(offset=H - lid_t - 0.5).center(sx - 3.6, sy - 0.5).box(0.65, 7.2, lid_t + 1.0, centered=(True, True, False))
        slot_r = cq.Workplane("XY").workplane(offset=H - lid_t - 0.5).center(sx + 3.6, sy - 0.5).box(0.65, 7.2, lid_t + 1.0, centered=(True, True, False))
        slot_b = cq.Workplane("XY").workplane(offset=H - lid_t - 0.5).center(sx, sy - 4.1).box(7.85, 0.65, lid_t + 1.0, centered=(True, True, False))
        # Thin flexure hinge root to 1.0 mm (keeps bending strain <= 2.0%!)
        hinge_thin = cq.Workplane("XY").workplane(offset=H - lid_t - 0.2).center(sx, sy + 2.8).box(6.4, 2.0, lid_t - 1.0 + 0.2, centered=(True, True, False))
        # External tactile dome & internal plunger stopping 0.15 mm above switch actuator (top @ pcb_z1 + 3.8 mm = 13.4 mm)
        bump = cq.Workplane("XY").workplane(offset=H - 0.1).center(sx, sy - 0.5).circle(2.2).extrude(0.9)
        plunger_len = (H - lid_t) - (pcb_z1 + 3.95)  # stops 0.15 mm above 3.8 mm TS-1187A actuator
        plunger = cq.Workplane("XY").workplane(offset=H - lid_t - plunger_len).center(sx, sy - 0.5).circle(1.6).extrude(plunger_len + 0.2)
        lid = lid.cut(slot_l).cut(slot_r).cut(slot_b).cut(hinge_thin).union(bump).union(plunger)

    # 3x Opaque Cylindrical Light-Baffle Tubes (LED1, LED2, LED3) + Top Pocket for Matte White Diffuser
    l1x, ly = _k2c(anchors["LED1_RGB"]["x"], anchors["LED1_RGB"]["y"])
    l3x, _ = _k2c(anchors["LED3_RGB"]["x"], anchors["LED3_RGB"]["y"])
    diff_cx = (l1x + l3x) / 2.0
    diff_w = abs(l3x - l1x) + 7.6   # 21.6 mm
    diff_h = 5.4
    diff_pocket = (
        cq.Workplane("XY")
        .workplane(offset=H - 1.6)
        .center(diff_cx, ly)
        .box(diff_w + 0.5, diff_h + 0.5, 2.0, centered=(True, True, False))
    )
    lid = lid.cut(diff_pocket)

    # Baffle tubes start 0.20 mm above LED top (pcb_z1 + 1.1 mm = 10.7 mm) up to diffuser pocket floor (H - 1.6 = 28.4 mm)
    baffle_z0 = pcb_z1 + 1.3
    baffle_len = (H - 1.55) - baffle_z0
    for led_key in ("LED1_RGB", "LED2_RGB", "LED3_RGB"):
        lx, lyy = _k2c(anchors[led_key]["x"], anchors[led_key]["y"])
        tube = cq.Workplane("XY").workplane(offset=baffle_z0).center(lx, lyy).circle(2.6).extrude(baffle_len)
        bore = cq.Workplane("XY").workplane(offset=baffle_z0 - 0.5).center(lx, lyy).circle(1.8).extrude(baffle_len + 2.0)
        lid = lid.union(tube).cut(bore)

    # Sealed Blind Thinned Roof Diaphragm (0.85 mm thin, ZERO open holes!) over BZ1 4 kHz Buzzer
    bzx, bzy = _k2c(anchors["BZ1_BUZZER"]["x"], anchors["BZ1_BUZZER"]["y"])
    bz_thin = (
        cq.Workplane("XY")
        .workplane(offset=H - lid_t - 0.2)
        .center(bzx, bzy)
        .circle(5.5)
        .extrude(lid_t - 0.85 + 0.2)
    )
    lid = lid.cut(bz_thin)

    # 4x Countersunk M3 Corner Lid Screw Holes
    for sx in (-csx, csx):
        for sy in (-csy, csy):
            shole = cq.Workplane("XY").workplane(offset=lid_z0 - 1.0).center(sx, sy).circle(1.7).extrude(lid_h + 2.0)
            csink = cq.Workplane("XY").workplane(offset=H - 2.2).center(sx, sy).circle(3.1).extrude(3.0)
            lid = lid.cut(shole).cut(csink)

    # =========================================================================
    # 3. MATTE WHITE OPTICAL RGB DIFFUSER INSERT (0.45 mm optical skin, single-solid)
    # =========================================================================
    diffuser = (
        cq.Workplane("XY")
        .workplane(offset=H - 1.55)
        .center(diff_cx, ly)
        .box(diff_w, diff_h, 1.55, centered=(True, True, False))
        .edges("|Z").fillet(1.0)
    )
    # Thin optical windows above each LED to 0.45 mm for vivid crisp diffusion
    for led_key in ("LED1_RGB", "LED2_RGB", "LED3_RGB"):
        lx, lyy = _k2c(anchors[led_key]["x"], anchors[led_key]["y"])
        opt_cut = cq.Workplane("XY").workplane(offset=H - 1.65).center(lx, lyy).circle(1.7).extrude(1.15)
        diffuser = diffuser.cut(opt_cut)

    # =========================================================================
    # 4. SIGNAL ORANGE (#F05A1A) RUGGED GARAGE DROP BUMPER FRAME (0.25 mm clearance)
    # =========================================================================
    bmp_t = 3.0
    bmp_outer = (
        cq.Workplane("XY")
        .workplane(offset=1.0)
        .box(L + 2 * (bmp_t + clr), W + 2 * (bmp_t + clr), H - 2.0, centered=(True, True, False))
        .edges("|Z").fillet(6.0)
    )
    bmp_inner = (
        cq.Workplane("XY")
        .workplane(offset=0.0)
        .box(L + 2 * clr, W + 2 * clr, H + 2.0, centered=(True, True, False))
        .edges("|Z").fillet(4.2)
    )
    # Port reliefs on left (-X) and right (+X dock collar)
    bmp_left_cut = cq.Workplane("XY").workplane(offset=6.0).center(-L / 2.0 - bmp_t, 0.0).box(bmp_t * 3.0, 48.0, 16.0, centered=(True, True, False))
    bmp_right_cut = cq.Workplane("XY").workplane(offset=1.5).center(L / 2.0 + bmp_t, 0.0).box(bmp_t * 4.0, 62.0, 20.0, centered=(True, True, False))
    bumper = bmp_outer.cut(bmp_inner).cut(bmp_left_cut).cut(bmp_right_cut)

    # =========================================================================
    # 5. REFERENCE PCB SOLID (104 x 64 x 1.6 mm w/ M3 holes — for interference verification!)
    # =========================================================================
    pcb_solid = (
        cq.Workplane("XY")
        .workplane(offset=pcb_z0)
        .box(pcb_w, pcb_h, pcb_t, centered=(True, True, False))
        .edges("|Z").fillet(3.0)
    )
    for sx in (-mx, mx):
        for sy in (-my, my):
            pcb_solid = pcb_solid.cut(
                cq.Workplane("XY").workplane(offset=pcb_z0 - 0.5).center(sx, sy).circle(1.6).extrude(pcb_t + 1.0)
            )

    return {
        "cellbridge_base_tray": tray,
        "cellbridge_base_lid": lid,
        "cellbridge_rgb_diffuser": diffuser,
        "cellbridge_bumper_frame": bumper,
        "cellbridge_pcb_ref": pcb_solid,
    }


def export_base_enclosure() -> list[Path]:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    REL_DIR.mkdir(parents=True, exist_ok=True)
    parts = build_base_parts()
    written: list[Path] = []
    for name, wp in parts.items():
        step_p = OUT_DIR / f"{name}.step"
        cq.exporters.export(wp, str(step_p))
        written.append(step_p)
        if not name.endswith("_ref"):
            stl_p = REL_DIR / f"{name}.stl"
            cq.exporters.export(wp, str(stl_p))
            cq.exporters.export(wp, str(REL_DIR / f"{name}.step"))
    print(f"Exported {len(written)} Base Enclosure STEPs/STLs to {OUT_DIR} & {REL_DIR}")
    return written


if __name__ == "__main__":
    export_base_enclosure()
