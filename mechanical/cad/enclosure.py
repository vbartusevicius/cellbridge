#!/usr/bin/env python3
"""CellBridge Rev B — Compact Parametric CadQuery Vertical-Stack Rugged Garage Enclosure.

Compact Palm-Sized Vertical Stack Architecture (100.0 x 66.0 x 27.0 mm — 30% smaller!):
  1. TOP: CellBridge Base Instrument (100 x 66 x 27 mm) — facing straight UP at technician:
       - Crisp 2.4-inch IPS TFT LCD (48.96 x 36.72 mm active viewport, centered X=-10.5, Y=0)
       - 3x Tightly Grouped Hidden-Through-Plastic Status LEDs (6.0 mm pitch, opaque baffle tubes
         ending 0.40 mm below solid unbroken roof skin — invisible when OFF, zero loose insert!)
       - 3x Tightly Grouped C-Shaped Living-Hinge Cantilever Buttons (9.5 mm pitch, 0.85 mm thinned
         flexure arm <= 2.0% strain, synced 1:1 with PCB 1-pin ADC1 resistor ladder!)
       - Sealed blind 0.90 mm acoustic buzzer diaphragm with Braun 3x3 shallow cosmetic dots
  2. UNDERSIDE DOCK (Z = 0 face of Base Tray):
       - Compact straight-down (-Z) drop-in dock bay (66 x 46 mm) w/ 4x deep tapered alignment
         guide-pin sockets, asymmetric polarization slots, Base-owned dual +/-X spring-click
         push-release seesaw latches (recessed inside TPU bumper!), and ONE 18P (2x9) vertical
         blind-mate I2C + 0-75V dock aperture (26.0 x 9.0 mm dead-center at (0, 0)!)
  3. MIDDLE: Keyed 2-Piece Bolted Smart-Edge Brand Adapter Cartridge (passive catch notches ONLY!)
  4. BOTTOM: Cordless Battery Pack sitting flat on the workshop bench.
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

# Compact Aligned Console UI Grid (mm, CadQuery Y-up = -KiCad Y, synced 1:1 with spec.yaml!)
LCD_CX = -10.5
LCD_CY = 0.0
LCD_ACTIVE_W = 48.96   # 2.4" 320x240 IPS TFT active width
LCD_ACTIVE_H = 36.72   # 2.4" 320x240 IPS TFT active height (Y: -18.36 .. +18.36)
LCD_MOD_W = 56.0
LCD_MOD_H = 43.0

CTRL_COL_X = 30.0      # Tight right control column (X = +30.0 mm right beside LCD right edge X=+14.0)
LED_Y = 16.5           # 3x tightly grouped hidden RGB LEDs (6.0 mm pitch!)
LED_XS = (24.0, 30.0, 36.0)
BTN_X = 30.0           # 3x tightly grouped C-buttons stacked vertically (9.5 mm pitch!)
BTN_YS = (6.0, -3.5, -13.0)
BZ_X = 16.0
BZ_Y = -20.0           # Synced 1:1 with PCB BZ1 (KiCad Y=+20.0 = CadQuery Y=-20.0!)


def load_spec() -> dict[str, Any]:
    return yaml.safe_load(SPEC_PATH.read_text())


def build_base_parts(spec: dict[str, Any] | None = None) -> dict[str, cq.Workplane]:
    spec = spec or load_spec()
    enc = spec["mechanical"]["enclosure_mm"]
    pcb = spec["mechanical"]["pcb_mm"]

    L = float(enc["length"])            # 100.0 mm
    W = float(enc["width"])             # 66.0 mm
    H = float(enc["height"])            # 27.0 mm
    wall = float(enc["wall_thickness"]) # 2.5 mm
    floor = 2.2                         # Heavy base deck framing the underside 18P drop-in dock bay
    lid_t = 2.2                         # Rigid console roof (0.40 mm hidden LED skin & 0.85 mm C-buttons)
    split_z = 16.0
    clr = 0.25

    pcb_w = float(pcb["width"])         # 86.0 mm
    pcb_h = float(pcb["height"])        # 54.0 mm
    pcb_t = float(pcb["thickness"])     # 1.6 mm
    boss_h = 6.2                        # Clears underside 18P dock receiver + B.Cu parts
    pcb_z0 = floor + boss_h             # Z = 8.4 mm (PCB bottom face)
    pcb_z1 = pcb_z0 + pcb_t             # Z = 10.0 mm (PCB top face)
    mx = float(enc["pcb_mounting_pitch_x"]) / 2.0  # 39.0 mm
    my = float(enc["pcb_mounting_pitch_y"]) / 2.0  # 23.0 mm

    inner_L = L - 2.0 * wall            # 95.0 mm
    inner_W = W - 2.0 * wall            # 61.0 mm

    # =========================================================================
    # 1. COMPACT BASE TRAY (Z = 0 .. 16.0 mm) — Night Graphite + 18P Drop-In Bay!
    # =========================================================================
    tray = (
        cq.Workplane("XY")
        .box(L, W, split_z, centered=(True, True, False))
        .edges("|Z").fillet(3.8)
    )
    cavity = (
        cq.Workplane("XY")
        .workplane(offset=floor + 3.4)  # Solid 5.6 mm central dock deck under PCB!
        .box(inner_L, inner_W, split_z - (floor + 3.4) + 1.0, centered=(True, True, False))
        .edges("|Z").fillet(2.0)
    )
    tray = tray.cut(cavity)

    # Compact Straight-Down (-Z) Vertical Drop-In Dock Bay (66.0 x 46.0 mm)
    dock_pocket = (
        cq.Workplane("XY")
        .workplane(offset=-0.2)
        .center(0.0, 0.0)
        .box(66.0, 46.0, 4.4, centered=(True, True, False))
    )
    # 4x Reinforced Internal Guide-Pin Socket Bosses (Z = 5.2 .. 8.2 mm, 0.20 mm below PCB bottom Z=8.4!)
    for gx in (-27.0, 27.0):
        for gy in (-17.0, 17.0):
            gp_boss = (
                cq.Workplane("XY")
                .workplane(offset=floor + 2.8)
                .center(gx, gy)
                .circle(4.1)
                .extrude(pcb_z0 - 0.20 - (floor + 2.8))
            )
            tray = tray.union(gp_boss)

    # 4x Deep Vertical Alignment Guide-Pin Sockets (Z = 3.5 .. 7.7 mm -> 4.2 mm deep blind sockets!)
    for gx in (-27.0, 27.0):
        for gy in (-17.0, 17.0):
            gp_sock = (
                cq.Workplane("XY")
                .workplane(offset=3.5)
                .center(gx, gy)
                .circle(2.55)
                .extrude(4.2)
            )
            dock_pocket = dock_pocket.union(gp_sock)

    # Asymmetric vertical anti-reversal polarization slots (+Y 4.0 mm vs -Y 5.8 mm)
    asym_top = (
        cq.Workplane("XY")
        .workplane(offset=3.8)
        .center(0.0, 17.0)
        .box(38.0, 4.0, 1.4, centered=(True, True, False))
    )
    asym_bot = (
        cq.Workplane("XY")
        .workplane(offset=3.8)
        .center(0.0, -16.2)
        .box(38.0, 5.8, 1.4, centered=(True, True, False))
    )
    # ONE Compact Unified 18P (2x9) Vertical Blind-Mate I2C + 0-75V Dock Aperture dead-center at (0, 0)!
    v_dock18_port = (
        cq.Workplane("XY")
        .workplane(offset=2.8)
        .center(0.0, 0.0)
        .box(26.0, 9.0, 6.0, centered=(True, True, False))
    )
    tray = tray.cut(dock_pocket).cut(asym_top).cut(asym_bot).cut(v_dock18_port)

    # Dual +/-X BASE-OWNED INTEGRATED SPRING-CLICK & PUSH-TO-RELEASE SEESAW LATCHES!
    # SEALED FLOOR: latch_pkt starts at Z=+0.80 mm (leaving a continuous 0.80 mm closed bottom floor blocking swarf!)
    for sign in (-1.0, 1.0):
        # 1. Sealed-bottom latch pocket inside lower Base Tray deck (Z = +0.80 .. 4.70 mm -> 0.80 mm floor + 0.90 mm ceiling!)
        latch_pkt = (
            cq.Workplane("XY")
            .workplane(offset=0.80)
            .center(sign * 41.6, 6.75)
            .box(17.6, 29.0, 3.90, centered=(True, True, False))
        )
        tray = tray.cut(latch_pkt)

        # 2. Rigid Fulcrum Anchor Post hanging down from solid Base Tray ceiling at (sign*46.8, +7.2)
        fulcrum_post = (
            cq.Workplane("XY")
            .workplane(offset=1.05)
            .center(sign * 46.8, 7.2)
            .box(3.0, 3.6, 4.15, centered=(True, True, False))
        )
        # 3. Compliant Fulcrum Flexure Strap (1.0 mm Y-thick x 7.5 mm X-long -> <=1.7% bending strain!)
        flex_strap = (
            cq.Workplane("XY")
            .workplane(offset=1.05)
            .center(sign * 43.0, 7.2)
            .box(7.5, 1.0, 3.30, centered=(True, True, False))
        )
        # 4. Main Seesaw Lever Spine (Y = -5.5 .. +19.0, |X| = 38.0 .. 41.8, Z = 1.05 .. 4.35)
        lever_spine = (
            cq.Workplane("XY")
            .workplane(offset=1.05)
            .center(sign * 39.9, 6.75)
            .box(3.8, 24.5, 3.30, centered=(True, True, False))
        )
        # 5. Inward 45-deg Cam-Bevelled Click-Hook (|X| = 30.6 .. 38.5, Y = -5.5 .. +4.5, Z = 1.10 .. 2.30)
        h_profile = (
            [(30.6, 1.75), (31.4, 1.10), (38.5, 1.10), (38.5, 2.30), (30.6, 2.30)]
            if sign > 0
            else [(-30.6, 1.75), (-31.4, 1.10), (-38.5, 1.10), (-38.5, 2.30), (-30.6, 2.30)]
        )
        click_hook = (
            cq.Workplane("XZ")
            .workplane(offset=-4.5)  # XZ normal is -Y -> extrude 10.0 covers Y = -5.5 .. +4.5!
            .polyline(h_profile)
            .close()
            .extrude(10.0)
        )
        # 6. External Textured Push-In Release Button (Y = +10.0 .. +19.0, |X| = 41.4 .. 51.4, recessed inside TPU bumper!)
        release_btn = (
            cq.Workplane("XY")
            .workplane(offset=1.05)
            .center(sign * 46.4, 14.5)
            .box(10.0, 9.0, 3.30, centered=(True, True, False))
        )
        # 7. Integral Return Spring Stop & Optional Ø3.8 mm Coil-Spring Seat
        spring_stop = (
            cq.Workplane("XY")
            .workplane(offset=1.05)
            .center(sign * 34.2, 14.5)
            .box(2.2, 6.2, 4.15, centered=(True, True, False))
        )
        spring_pocket = (
            cq.Workplane("YZ")
            .workplane(offset=sign * 34.5 if sign > 0 else sign * 38.9)
            .center(14.5, 2.65)
            .circle(1.75)
            .extrude(4.4)
        )
        tray = (
            tray.union(fulcrum_post)
            .union(flex_strap)
            .union(lever_spine)
            .union(click_hook)
            .union(release_btn)
            .union(spring_stop)
            .cut(spring_pocket)
        )

    # 4x Rigid M3 PCB Standoff Columns (78.0 x 46.0 mm pitch -> continuous load path from Z=8.4 down to deck Z=5.6!)
    for sx in (-mx, mx):
        for sy in (-my, my):
            boss = (
                cq.Workplane("XY")
                .workplane(offset=floor + 3.2)
                .center(sx, sy)
                .circle(3.3)
                .extrude(pcb_z0 - (floor + 3.2))
            )
            bore = (
                cq.Workplane("XY")
                .workplane(offset=floor + 4.1)
                .center(sx, sy)
                .circle(1.85)  # Blind M3 brass insert pilot bore
                .extrude(pcb_z0 - (floor + 3.9))
            )
            tray = tray.union(boss).cut(bore)

    # 4x Outer Corner Lid-Screw Bosses
    csx, csy = inner_L / 2.0 - 2.3, inner_W / 2.0 - 2.3
    for sx in (-csx, csx):
        for sy in (-csy, csy):
            cboss = (
                cq.Workplane("XY")
                .workplane(offset=floor + 3.2)
                .center(sx, sy)
                .circle(3.4)
                .extrude(split_z - (floor + 3.2))
            )
            cbore = (
                cq.Workplane("XY")
                .workplane(offset=split_z - 6.0)
                .center(sx, sy)
                .circle(1.6)
                .extrude(7.0)
            )
            tray = tray.union(cboss).cut(cbore)

    # IP54 Clamshell Tongue-and-Groove Dust Labyrinth Lips fused straight onto the 2.5 mm Tray perimeter wall!
    for sy in (-31.0, 31.0):
        tray = tray.union(cq.Workplane("XY").workplane(offset=split_z - 0.6).center(0.0, sy).box(74.0, 1.0, 1.4, centered=(True, True, False)))
    for sx in (-48.0, 48.0):
        tray = tray.union(cq.Workplane("XY").workplane(offset=split_z - 0.6).center(sx, 0.0).box(1.0, 42.0, 1.4, centered=(True, True, False)))

    # Left Wall (-X = -50.0 mm): Tightened Flush 5V USB-C (9.0x3.4) & 5.5x2.1mm DC Barrel Jack (Ø9.0) w/ Tethered Plugs
    usbc_cut = (
        cq.Workplane("XY")
        .workplane(offset=pcb_z1 + 0.1)
        .center(-L / 2.0, 10.0)
        .box(wall * 3.0, 9.0, 3.4, centered=(True, True, False))
    )
    dc_jack_cut = (
        cq.Workplane("YZ")
        .workplane(offset=-L / 2.0 - 2.0)
        .center(-10.0, pcb_z1 + 4.8)
        .circle(4.5)
        .extrude(wall * 3.0)
    )
    tray = tray.cut(usbc_cut).cut(dc_jack_cut)

    # =========================================================================
    # 2. COMPACT TOP CONSOLE LID (Z = 16.25 .. 27.0 mm) — 2.4" IPS LCD + Tight
    #    3x Hidden RGB LEDs (6mm pitch) + 3x C-Buttons (9.5mm pitch) + Blind Buzzer!
    # =========================================================================
    lid_z0 = split_z + clr  # 16.25 mm
    lid_h = H - lid_z0      # 10.75 mm
    lid = (
        cq.Workplane("XY")
        .workplane(offset=lid_z0)
        .box(L, W, lid_h, centered=(True, True, False))
        .edges("|Z").fillet(3.8)
    )
    lid_cav = (
        cq.Workplane("XY")
        .workplane(offset=lid_z0 - 0.5)
        .box(inner_L, inner_W, lid_h - lid_t + 0.5, centered=(True, True, False))
        .edges("|Z").fillet(2.0)
    )
    lid = lid.cut(lid_cav)
    # Matching IP54 tongue-and-groove mating channel cut into Lid bottom rim (0.30 mm radial & Z clearance to Tray lip!)
    for sy in (-31.0, 31.0):
        lid = lid.cut(cq.Workplane("XY").workplane(offset=lid_z0 - 0.2).center(0.0, sy).box(75.0, 1.6, 1.1, centered=(True, True, False)))
    for sx in (-48.0, 48.0):
        lid = lid.cut(cq.Workplane("XY").workplane(offset=lid_z0 - 0.2).center(sx, 0.0).box(1.6, 43.0, 1.1, centered=(True, True, False)))

    # A. Crisp 2.4-inch IPS TFT LCD Viewport (48.96 x 36.72 mm active, 1.20 mm flush recess for 0.75 mm PC lens + 0.45 mm VHB gasket!)
    lcd_win = (
        cq.Workplane("XY")
        .workplane(offset=H - lid_t - 1.0)
        .center(LCD_CX, LCD_CY)
        .box(LCD_ACTIVE_W + 1.0, LCD_ACTIVE_H + 1.0, lid_t + 2.0, centered=(True, True, False))
    )
    lcd_bezel = (
        cq.Workplane("XY")
        .workplane(offset=H - 1.20)
        .center(LCD_CX, LCD_CY)
        .box(LCD_ACTIVE_W + 3.6, LCD_ACTIVE_H + 3.6, 1.6, centered=(True, True, False))
    )
    lcd_cradle = (
        cq.Workplane("XY")
        .workplane(offset=H - lid_t - 3.8)
        .center(LCD_CX, LCD_CY)
        .box(LCD_MOD_W + 3.0, LCD_MOD_H + 3.0, 4.0, centered=(True, True, False))
    )
    lcd_pocket = (
        cq.Workplane("XY")
        .workplane(offset=H - lid_t - 4.0)
        .center(LCD_CX, LCD_CY)
        .box(LCD_MOD_W + 0.6, LCD_MOD_H + 0.6, 4.1, centered=(True, True, False))
    )
    lid = lid.union(lcd_cradle).cut(lcd_pocket).cut(lcd_win).cut(lcd_bezel)

    # B. 3x Tightly Grouped HIDDEN-UNDER-PLASTIC RGB LEDs (6.0 mm pitch at Y=+16.5 mm!)
    led_win_d = 2.8
    baffle_wall = 0.75
    led_skin = 0.40
    baffle_z0 = pcb_z1 + 1.4
    for lx in LED_XS:
        tube = (
            cq.Workplane("XY")
            .workplane(offset=baffle_z0)
            .center(lx, LED_Y)
            .circle(led_win_d / 2.0 + baffle_wall)
            .extrude((H - 0.15) - baffle_z0)
        )
        bore = (
            cq.Workplane("XY")
            .workplane(offset=baffle_z0 - 0.2)
            .center(lx, LED_Y)
            .circle(led_win_d / 2.0)
            .extrude((H - led_skin) - (baffle_z0 - 0.2))
        )
        lid = lid.union(tube).cut(bore)

    # C. 3x Tightly Grouped C-SHAPED LIVING-HINGE CANTILEVER BUTTONS (9.5 mm pitch at X=+30.0 mm!)
    btn_pad_d = 5.6
    btn_arm_w = 2.8
    btn_slot = 0.60
    btn_thick = 0.85
    btn_arm_len = 4.8      # Hinge root on +X side (X = 34.8 mm) -> peak strain <= 2.0%!
    tab_top_z = H - 0.45
    tab_bot_z = tab_top_z - btn_thick
    cut_bot_z = H - lid_t - 1.2
    sw_act_top = pcb_z1 + 3.8

    for by in BTN_YS:
        btn_root_x = BTN_X + btn_arm_len

        def _c_btn_outline(grow: float, z0: float, z1: float, _by: float = by, _rx: float = btn_root_x) -> cq.Workplane:
            pad = cq.Workplane("XY").workplane(offset=z0).center(BTN_X, _by).circle(btn_pad_d / 2.0 + grow).extrude(z1 - z0)
            arm = (
                cq.Workplane("XY")
                .workplane(offset=z0)
                .center((BTN_X + _rx) / 2.0, _by)
                .box(_rx - BTN_X, btn_arm_w + 2.0 * grow, z1 - z0, centered=(True, True, False))
            )
            return pad.union(arm)

        c_slot = _c_btn_outline(btn_slot, cut_bot_z, H + 1.0).cut(_c_btn_outline(0.0, cut_bot_z, H + 1.0))
        root_keep = (
            cq.Workplane("XY")
            .workplane(offset=cut_bot_z - 0.5)
            .center(btn_root_x + 0.5, by)
            .box(1.4, btn_arm_w + 3.5 * btn_slot, (H - cut_bot_z) + 2.5, centered=(True, True, False))
        )
        lid = lid.cut(c_slot.cut(root_keep))
        lid = lid.cut(_c_btn_outline(0.04, tab_top_z, H + 1.0))
        lid = lid.cut(_c_btn_outline(0.04, cut_bot_z, tab_bot_z))

        bump = (
            cq.Workplane("XY")
            .workplane(offset=tab_top_z - 0.05)
            .center(BTN_X, by)
            .circle(2.0)
            .extrude(H - (tab_top_z - 0.05))
            .edges(">Z").fillet(0.32)
        )
        plunger = (
            cq.Workplane("XY")
            .workplane(offset=sw_act_top + 0.15)
            .center(BTN_X, by)
            .circle(1.2)
            .extrude((tab_bot_z + 0.10) - (sw_act_top + 0.15))
        )
        lid = lid.union(bump).union(plunger)

    # D. Sealed Blind 0.90 mm Acoustic Buzzer Diaphragm + Braun 3x3 Shallow Cosmetic Dots
    bz_thin = (
        cq.Workplane("XY")
        .workplane(offset=H - lid_t - 0.2)
        .center(BZ_X, BZ_Y)
        .circle(4.8)
        .extrude(lid_t - 0.90 + 0.2)
    )
    lid = lid.cut(bz_thin)
    for dx in (-2.0, 0.0, 2.0):
        for dy in (-2.0, 0.0, 2.0):
            dot = cq.Workplane("XY").workplane(offset=H - 0.25).center(BZ_X + dx, BZ_Y + dy).circle(0.42).extrude(0.4)
            lid = lid.cut(dot)

    # 4x Countersunk M3 Corner Lid Screw Holes
    for sx in (-csx, csx):
        for sy in (-csy, csy):
            shole = cq.Workplane("XY").workplane(offset=lid_z0 - 1.0).center(sx, sy).circle(1.7).extrude(lid_h + 2.0)
            csink = cq.Workplane("XY").workplane(offset=H - 2.0).center(sx, sy).circle(3.0).extrude(2.8)
            lid = lid.cut(shole).cut(csink)

    # =========================================================================
    # 3. SIGNAL ORANGE (#F05A1A) COMPACT GARAGE DROP BUMPER FRAME
    # =========================================================================
    bmp_t = 3.0
    bmp_outer = (
        cq.Workplane("XY")
        .workplane(offset=1.0)
        .box(L + 2 * (bmp_t + clr), W + 2 * (bmp_t + clr), H - 2.0, centered=(True, True, False))
        .edges("|Z").fillet(5.8)
    )
    bmp_inner = (
        cq.Workplane("XY")
        .workplane(offset=0.0)
        .box(L + 2 * clr, W + 2 * clr, H + 2.0, centered=(True, True, False))
        .edges("|Z").fillet(4.0)
    )
    bmp_left_cut = cq.Workplane("XY").workplane(offset=8.0).center(-L / 2.0 - bmp_t, 0.0).box(bmp_t * 3.0, 38.0, 12.5, centered=(True, True, False))
    bmp_rel_l = cq.Workplane("XY").workplane(offset=0.5).center(-L / 2.0 - bmp_t, 14.5).box(bmp_t * 3.5, 11.5, 4.8, centered=(True, True, False))
    bmp_rel_r = cq.Workplane("XY").workplane(offset=0.5).center(L / 2.0 + bmp_t, 14.5).box(bmp_t * 3.5, 11.5, 4.8, centered=(True, True, False))
    bumper = bmp_outer.cut(bmp_inner).cut(bmp_left_cut).cut(bmp_rel_l).cut(bmp_rel_r)

    # =========================================================================
    # 4. REFERENCE PCB SOLID (86 x 54 x 1.6 mm w/ M3 holes — interference verification!)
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
        "cellbridge_bumper_frame": bumper,
        "cellbridge_pcb_ref": pcb_solid,
    }


def build_dock_blank_plug() -> cq.Workplane:
    """Captive Snap-Fit 18P Undocked Dust & Swarf Blanking Plug (seals 70V dock port when no adapter is mounted!)."""
    plate = (
        cq.Workplane("XY")
        .workplane(offset=-2.5)
        .center(0.0, 0.0)
        .box(65.4, 45.4, 6.4, centered=(True, True, False))
        .edges("|Z").fillet(2.5)
    )
    # Central plug boss sealing the 26x9 mm 18P dock aperture flush against conductive swarf
    port_seal = (
        cq.Workplane("XY")
        .workplane(offset=3.8)
        .center(0.0, 0.0)
        .box(25.2, 8.2, 2.2, centered=(True, True, False))
        .edges("|Z").fillet(1.0)
    )
    # 4x tapered guide posts + passive +/-X catch notches matching Base Tray spring-click latches
    plug = plate.union(port_seal)
    for gx in (-27.0, 27.0):
        for gy in (-17.0, 17.0):
            plug = plug.union(
                cq.Workplane("XY").workplane(offset=3.8).center(gx, gy).circle(2.2).extrude(3.0)
            )
    for sign in (-1.0, 1.0):
        plug = plug.cut(
            cq.Workplane("XY").workplane(offset=0.55).center(sign * 31.6, -0.5).box(3.2, 13.0, 2.10, centered=(True, True, False))
        )
    return plug


def export_base_enclosure() -> list[Path]:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    REL_DIR.mkdir(parents=True, exist_ok=True)
    (REL_DIR / "accessories").mkdir(parents=True, exist_ok=True)
    for obsolete in (OUT_DIR / "cellbridge_rgb_diffuser.step", REL_DIR / "cellbridge_rgb_diffuser.step", REL_DIR / "cellbridge_rgb_diffuser.stl"):
        obsolete.unlink(missing_ok=True)
    parts = build_base_parts()
    written: list[Path] = []
    for name, wp in parts.items():
        step_p = OUT_DIR / f"{name}.step"
        cq.exporters.export(wp, str(step_p))
        written.append(step_p)
        if not name.endswith("_ref"):
            cq.exporters.export(wp, str(REL_DIR / f"{name}.stl"))
            cq.exporters.export(wp, str(REL_DIR / f"{name}.step"))
    plug = build_dock_blank_plug()
    cq.exporters.export(plug, str(REL_DIR / "accessories" / "cellbridge_dock_blank_plug.step"))
    cq.exporters.export(plug, str(REL_DIR / "accessories" / "cellbridge_dock_blank_plug.stl"))
    print(f"Exported {len(written)} Compact RevB Base Enclosure STEPs/STLs + 18P Blanking Plug to {OUT_DIR} & {REL_DIR}")
    return written


if __name__ == "__main__":
    export_base_enclosure()
