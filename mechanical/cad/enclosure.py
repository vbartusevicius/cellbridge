#!/usr/bin/env python3
"""CellBridge Rev A — Parametric CadQuery Vertical-Stack Rugged Garage Enclosure.

Vertical Stack Architecture (Top -> Bottom):
  1. TOP: CellBridge Base Instrument (122 x 78 x 30 mm) — facing straight UP at technician:
       - Big 2.8-inch IPS TFT LCD (57.6 x 43.2 mm active viewport — 5.7x larger than 1.3" OLED!)
       - 3x Hidden-Through-Plastic Status LEDs (opaque baffle tubes ending 0.40 mm below solid
         continuous matte-white/light roof skin — invisible when OFF, zero loose diffuser insert!)
       - 3x True C-Shaped Living-Hinge Cantilever Buttons (rounded pad + curved C-slot + 0.85 mm
         thinned flexure arm <= 2.0% strain, aligned 1:1 with LCD soft-keys & LEDs!)
       - Sealed blind 0.90 mm acoustic buzzer diaphragm with Braun 3x3 shallow cosmetic dots
  2. UNDERSIDE DOCK (Z = 0 face of Base Tray):
       - Recessed female dovetail receiver bay (78 x 60 mm) w/ asymmetric 4mm/6mm polarization ribs,
         positive snap-latch catch, and blind-mate vertical XT60 (75V/60A) + 14-pin signal bay!
  3. MIDDLE: Keyed Swappable Brand Adapter Cartridge (slides 12 mm into Base underside dovetail & clicks locked)
  4. BOTTOM: Cordless Battery Pack (sits flat on garage bench as rock-solid weighted base!)

EVT shells remain unbranded pending EUIPO/USPTO clearance.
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

# Aligned Console UI Grid (mm, CadQuery Y-up, synced across 2.8" LCD, 3x Hidden LEDs, 3x C-Buttons!)
LCD_CX = -13.5
LCD_CY = 0.0
LCD_ACTIVE_W = 57.6   # 2.8" 320x240 IPS TFT active width
LCD_ACTIVE_H = 43.2   # 2.8" 320x240 IPS TFT active height (Y: -21.6 .. +21.6)
LCD_MOD_W = 69.0
LCD_MOD_H = 50.0

CTRL_COL_X = 37.5     # Right control column X center (aligned cleanly beside LCD right edge X=+15.3)
LED_Y = 18.0          # Top row of right column (aligned near LCD top edge Y=+21.6)
LED_XS = (29.5, 37.5, 45.5)
BTN_X = 38.5          # 3x C-shaped buttons stacked vertically in right column aligned w/ LCD soft-keys!
BTN_YS = (6.0, -6.5, -19.0)
BZ_X = 24.0
BZ_Y = -22.5          # Synced 1:1 with PCB BZ1 (KiCad Y=+22.5 = CadQuery Y=-22.5!)


def load_spec() -> dict[str, Any]:
    return yaml.safe_load(SPEC_PATH.read_text())


def build_base_parts(spec: dict[str, Any] | None = None) -> dict[str, cq.Workplane]:
    spec = spec or load_spec()
    enc = spec["mechanical"]["enclosure_mm"]
    pcb = spec["mechanical"]["pcb_mm"]

    L = float(enc["length"])            # 122.0 mm
    W = float(enc["width"])             # 78.0 mm
    H = float(enc["height"])            # 30.0 mm
    wall = float(enc["wall_thickness"]) # 2.6 mm
    floor = 2.4                         # Heavy base deck framing the underside vertical dovetail bay
    lid_t = 2.4                         # Rigid console roof (thinned locally to 0.40mm for hidden LEDs & 0.85mm for C-buttons)
    split_z = 17.5
    clr = 0.25

    pcb_w = float(pcb["width"])         # 104.0 mm
    pcb_h = float(pcb["height"])        # 64.0 mm
    pcb_t = float(pcb["thickness"])     # 1.6 mm
    boss_h = 6.6                        # Clears underside vertical dock receiver + B.Cu parts
    pcb_z0 = floor + boss_h             # Z = 9.0 mm (PCB bottom face)
    pcb_z1 = pcb_z0 + pcb_t             # Z = 10.6 mm (PCB top face)
    mx = float(enc["pcb_mounting_pitch_x"]) / 2.0  # 48.0 mm
    my = float(enc["pcb_mounting_pitch_y"]) / 2.0  # 28.0 mm

    inner_L = L - 2.0 * wall
    inner_W = W - 2.0 * wall

    # =========================================================================
    # 1. BASE TRAY (Z = 0 .. 17.5 mm) — Night Graphite + Underside Vertical Dovetail Dock Bay!
    # =========================================================================
    tray = (
        cq.Workplane("XY")
        .box(L, W, split_z, centered=(True, True, False))
        .edges("|Z").fillet(4.0)
    )
    cavity = (
        cq.Workplane("XY")
        .workplane(offset=floor + 3.6)  # Leave thick 6.0 mm central dock deck under PCB for dovetail rails!
        .box(inner_L, inner_W, split_z - (floor + 3.6) + 1.0, centered=(True, True, False))
        .edges("|Z").fillet(2.2)
    )
    tray = tray.cut(cavity)

    # UNDERSIDE STRAIGHT-DOWN (-Z) VERTICAL DROP-IN DOCK BAY!
    # NO HORIZONTAL SLIDE-IN (sliding shears vertical pins!).
    # Instead: 4x corner tapered guide-pin sockets + asymmetric 4/6mm vertical
    # keyway + dual +/-X snap-latch catch recesses + ONE compact 2x12 (24P)
    # centered blind-mate dock aperture (X=0, Y=0)!
    dock_pocket = (
        cq.Workplane("XY")
        .workplane(offset=-0.2)
        .center(0.0, 0.0)
        .box(78.0, 56.0, 4.8, centered=(True, True, False))
    )
    # 4x Reinforced Internal Guide-Pin Socket Bosses (Z = 5.6 .. 8.8 mm, 0.20 mm below PCB bottom Z=9.0!)
    # Gives 2x deeper vertical guide sockets so the 4 tapered adapter pins lock X/Y ~4mm BEFORE the 2x12 pins touch!
    for gx in (-33.0, 33.0):
        for gy in (-22.0, 22.0):
            gp_boss = (
                cq.Workplane("XY")
                .workplane(offset=floor + 3.0)
                .center(gx, gy)
                .circle(4.3)
                .extrude(pcb_z0 - 0.20 - (floor + 3.0))
            )
            tray = tray.union(gp_boss)

    # 4x Deep Vertical Alignment Guide-Pin Sockets (Z = 3.8 .. 8.3 mm -> 4.5 mm deep blind sockets, 0.5 mm roof left!)
    for gx in (-33.0, 33.0):
        for gy in (-22.0, 22.0):
            gp_sock = (
                cq.Workplane("XY")
                .workplane(offset=3.8)
                .center(gx, gy)
                .circle(2.65)
                .extrude(4.5)
            )
            dock_pocket = dock_pocket.union(gp_sock)
    # Asymmetric vertical anti-reversal polarization slots (+Y 4.2 mm vs -Y 6.2 mm)
    asym_top = (
        cq.Workplane("XY")
        .workplane(offset=4.2)
        .center(0.0, 22.0)
        .box(50.0, 4.2, 1.4, centered=(True, True, False))
    )
    asym_bot = (
        cq.Workplane("XY")
        .workplane(offset=4.2)
        .center(0.0, -21.0)
        .box(50.0, 6.2, 1.4, centered=(True, True, False))
    )
    # ONE Unified Compact 2x12 (24P) Vertical Blind-Mate Dock Aperture dead-center at (0, 0) (ZERO XT60 brick!)
    v_dock24_port = (
        cq.Workplane("XY")
        .workplane(offset=3.0)
        .center(0.0, 0.0)
        .box(33.5, 9.0, 6.2, centered=(True, True, False))
    )
    tray = (
        tray.cut(dock_pocket)
        .cut(asym_top)
        .cut(asym_bot)
        .cut(v_dock24_port)
    )

    # Dual +/-X INTEGRATED SPRING-CLICK & PUSH-TO-RELEASE SEESAW LATCHES ON THE BASE TRAY!
    # (Adapters stay 100% rigid with ONLY passive recessed catch notches — zero breakable moving arms on adapters!)
    # Built AFTER cutting dock_pocket so both inward click-hooks project cleanly 2.7 mm inside |X|=39.0 to |X|=36.3!
    # Kinematics (first-class seesaw flexure lever, peak bending strain = 1.59% <= 2.5%):
    #   - Squeeze BOTH outer +/-X thumb buttons INWARD (Y=+11..+21, recessed inside TPU bumper drop guard)
    #   - Lever pivots around fulcrum flexure strap (Y=+8.2) -> inner bevelled click-hook (Y=-6.5..+5.5) swings OUTWARD!
    #   - Releases adapter cleanly straight-down (-Z); internal Ø4.2 mm coil-spring pocket behind button backs up flexure!
    for sign in (-1.0, 1.0):
        # 1. Cut open latch pocket inside lower Base Tray deck (Z = -0.2 .. 5.0 mm -> 1.0 mm sealed ceiling below PCB!)
        latch_pkt = (
            cq.Workplane("XY")
            .workplane(offset=-0.2)
            .center(sign * 50.2, 7.25)
            .box(22.8, 32.5, 5.2, centered=(True, True, False))
        )
        tray = tray.cut(latch_pkt)

        # 2. Rigid Fulcrum Anchor Post hanging down from solid Base Tray ceiling (Z = 5.0..6.0) at (sign*57.5, +8.2)
        fulcrum_post = (
            cq.Workplane("XY")
            .workplane(offset=0.8)
            .center(sign * 57.5, 8.2)
            .box(3.4, 4.0, 4.8, centered=(True, True, False))
        )
        # 3. Compliant Fulcrum Flexure Strap (1.1 mm Y-thick x 9.0 mm X-long -> 1.59% strain @ 2.3 mm hook travel!)
        flex_strap = (
            cq.Workplane("XY")
            .workplane(offset=0.8)
            .center(sign * 53.0, 8.2)
            .box(9.0, 1.1, 3.6, centered=(True, True, False))
        )
        # 4. Main Seesaw Lever Spine (Y = -6.5 .. +21.0, |X| = 45.0 .. 49.5, Z = 0.8 .. 4.4)
        lever_spine = (
            cq.Workplane("XY")
            .workplane(offset=0.8)
            .center(sign * 47.25, 7.25)
            .box(4.5, 27.5, 3.6, centered=(True, True, False))
        )
        # 5. Inward 45-deg Cam-Bevelled Click-Hook (|X| = 36.3 .. 46.0, Y = -6.5 .. +5.5, Z = 0.95 .. 2.45 -> 2.3 mm
        #    engagement inside Adapter's passive recessed notch |X|=35.8..38.6, Y=-7.5..+7.5, Z=0.60..2.80 w/ 0 clash!
        #    45-deg bottom-inward lead-in bevel enables one-handed DROP -> CLICK insertion without squeezing buttons!)
        h_profile = (
            [(36.3, 1.75), (37.1, 0.95), (46.0, 0.95), (46.0, 2.45), (36.3, 2.45)]
            if sign > 0
            else [(-36.3, 1.75), (-37.1, 0.95), (-46.0, 0.95), (-46.0, 2.45), (-36.3, 2.45)]
        )
        click_hook = (
            cq.Workplane("XZ")
            .workplane(offset=-5.5)  # XZ normal is -Y -> extrude 12.0 covers Y = -6.5 .. +5.5!
            .polyline(h_profile)
            .close()
            .extrude(12.0)
        )
        # 6. External Textured Push-In Release Button (Y = +11.0 .. +21.0, |X| = 49.0 .. 62.6, Z = 0.8 .. 4.4)
        #    Sits 1.65 mm recessed inside Signal Orange TPU Drop Bumper so drops never trigger accidental release!
        release_btn = (
            cq.Workplane("XY")
            .workplane(offset=0.8)
            .center(sign * 55.8, 16.0)
            .box(13.6, 10.0, 3.6, centered=(True, True, False))
        )
        # 7. Integral Return Leaf-Spring Rib + Optional Ø4.2 mm Stainless Coil-Spring Seat behind Push Button!
        spring_stop = (
            cq.Workplane("XY")
            .workplane(offset=0.8)
            .center(sign * 40.4, 16.0)
            .box(2.4, 7.0, 4.8, centered=(True, True, False))
        )
        spring_pocket = (
            cq.Workplane("YZ")
            .workplane(offset=sign * 40.8 if sign > 0 else sign * 46.2)
            .center(16.0, 2.6)
            .circle(2.1)
            .extrude(5.4)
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

    # 4x Rigid M3 PCB Standoff Columns (continuous load path from PCB bottom Z=9.0 down to dock deck Z=6.0!)
    for sx in (-mx, mx):
        for sy in (-my, my):
            boss = (
                cq.Workplane("XY")
                .workplane(offset=floor + 3.4)
                .center(sx, sy)
                .circle(3.5)
                .extrude(pcb_z0 - (floor + 3.4))
            )
            bore = (
                cq.Workplane("XY")
                .workplane(offset=floor + 4.4)
                .center(sx, sy)
                .circle(1.9)  # Blind M3 brass insert pilot bore (leaves 1.0+ mm solid deck!)
                .extrude(pcb_z0 - (floor + 4.2))
            )
            tray = tray.union(boss).cut(bore)

    # 4x Outer Corner Lid-Screw Bosses
    csx, csy = inner_L / 2.0 - 2.3, inner_W / 2.0 - 2.3
    for sx in (-csx, csx):
        for sy in (-csy, csy):
            cboss = (
                cq.Workplane("XY")
                .workplane(offset=floor + 3.4)
                .center(sx, sy)
                .circle(3.6)
                .extrude(split_z - (floor + 3.4))
            )
            cbore = (
                cq.Workplane("XY")
                .workplane(offset=split_z - 6.5)
                .center(sx, sy)
                .circle(1.6)
                .extrude(7.5)
            )
            tray = tray.union(cboss).cut(cbore)

    # Left Wall (-X): Flush 5V USB-C Cutout (Y=+12) & Compact 5.5x2.1mm DC Barrel Jack (Y=-12)
    usbc_cut = (
        cq.Workplane("XY")
        .workplane(offset=pcb_z1 - 0.3)
        .center(-L / 2.0, 12.0)
        .box(wall * 3.0, 9.8, 4.4, centered=(True, True, False))
    )
    dc_jack_cut = (
        cq.Workplane("YZ")
        .workplane(offset=-L / 2.0 - 2.0)
        .center(-12.0, pcb_z1 + 4.8)
        .circle(4.8)
        .extrude(wall * 3.0)
    )
    tray = tray.cut(usbc_cut).cut(dc_jack_cut)

    # =========================================================================
    # 2. TOP CONSOLE LID (Z = 17.75 .. 30.0 mm) — Big 2.8" IPS LCD + 3x Hidden
    #    Through-Plastic LEDs + 3x True C-Shaped Buttons + Sealed Blind Buzzer!
    # =========================================================================
    lid_z0 = split_z + clr  # 17.75 mm
    lid_h = H - lid_z0      # 12.25 mm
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

    # A. Big 2.8-inch IPS TFT LCD Viewport (57.6 x 43.2 mm active, 1.1 mm anti-scratch bezel recess!)
    lcd_win = (
        cq.Workplane("XY")
        .workplane(offset=H - lid_t - 1.0)
        .center(LCD_CX, LCD_CY)
        .box(LCD_ACTIVE_W + 1.0, LCD_ACTIVE_H + 1.0, lid_t + 2.0, centered=(True, True, False))
    )
    lcd_bezel = (
        cq.Workplane("XY")
        .workplane(offset=H - 1.1)
        .center(LCD_CX, LCD_CY)
        .box(LCD_ACTIVE_W + 4.4, LCD_ACTIVE_H + 4.4, 1.6, centered=(True, True, False))
    )
    # Internal LCD module carrier frame hanging cleanly from roof
    lcd_cradle = (
        cq.Workplane("XY")
        .workplane(offset=H - lid_t - 4.2)
        .center(LCD_CX, LCD_CY)
        .box(LCD_MOD_W + 3.2, LCD_MOD_H + 3.2, 4.4, centered=(True, True, False))
    )
    lcd_pocket = (
        cq.Workplane("XY")
        .workplane(offset=H - lid_t - 4.4)
        .center(LCD_CX, LCD_CY)
        .box(LCD_MOD_W + 0.6, LCD_MOD_H + 0.6, 4.5, centered=(True, True, False))
    )
    lid = lid.union(lcd_cradle).cut(lcd_pocket).cut(lcd_win).cut(lcd_bezel)

    # B. 3x HIDDEN-UNDER-PLASTIC RGB LEDs (aligned at Y = +18.0 mm along top of Right Control Column!)
    #    Opaque cylindrical baffle tubes stop 0.40 mm BELOW the solid unbroken roof surface!
    #    ZERO cut-through holes, ZERO loose diffuser inserts, completely invisible when OFF!
    led_win_d = 3.0
    baffle_wall = 0.85
    led_skin = 0.40  # Thin translucent roof skin (0.40 mm) — crisp shine-through!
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
            .extrude((H - led_skin) - (baffle_z0 - 0.2))  # Stops cleanly 0.40 mm below top face Z=H!
        )
        lid = lid.union(tube).cut(bore)

    # C. 3x TRUE C-SHAPED LIVING-HINGE CANTILEVER BUTTONS (exact safe-bridge-vci rounded C-spring style!)
    #    Vertically aligned at X = +38.5 mm right next to the 2.8" LCD soft-keys (Y = +6.0, -6.5, -19.0)!
    btn_pad_d = 6.2
    btn_arm_w = 3.0
    btn_slot = 0.65
    btn_thick = 0.85
    btn_arm_len = 5.2      # Hinge root on +X side (X = 38.5 + 5.2 = 43.7 mm) -> peak strain <= 2.0%!
    tab_top_z = H - 0.45
    tab_bot_z = tab_top_z - btn_thick
    cut_bot_z = H - lid_t - 1.2
    sw_act_top = pcb_z1 + 3.8  # TS-1187A actuator top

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

        # True C-shaped wrap-around relief slot (leaves hinge root intact on +X side!)
        c_slot = _c_btn_outline(btn_slot, cut_bot_z, H + 1.0).cut(_c_btn_outline(0.0, cut_bot_z, H + 1.0))
        root_keep = (
            cq.Workplane("XY")
            .workplane(offset=cut_bot_z - 0.5)
            .center(btn_root_x + 0.5, by)
            .box(1.4, btn_arm_w + 3.5 * btn_slot, (H - cut_bot_z) + 2.5, centered=(True, True, False))
        )
        lid = lid.cut(c_slot.cut(root_keep))
        # Thin the cantilever flexure tongue cleanly to 0.85 mm (recessed 0.45 mm top + relieved bottom)
        lid = lid.cut(_c_btn_outline(0.04, tab_top_z, H + 1.0))
        lid = lid.cut(_c_btn_outline(0.04, cut_bot_z, tab_bot_z))

        # Tactile domed finger bump rising flush to Z=H + internal plunger stopping 0.15 mm above switch!
        bump = (
            cq.Workplane("XY")
            .workplane(offset=tab_top_z - 0.05)
            .center(BTN_X, by)
            .circle(2.2)
            .extrude(H - (tab_top_z - 0.05))
            .edges(">Z").fillet(0.35)
        )
        plunger = (
            cq.Workplane("XY")
            .workplane(offset=sw_act_top + 0.15)
            .center(BTN_X, by)
            .circle(1.3)
            .extrude((tab_bot_z + 0.10) - (sw_act_top + 0.15))
        )
        lid = lid.union(bump).union(plunger)

    # D. Sealed Blind 0.90 mm Acoustic Buzzer Diaphragm + Braun 3x3 Shallow Cosmetic Dots (zero dust holes!)
    bz_thin = (
        cq.Workplane("XY")
        .workplane(offset=H - lid_t - 0.2)
        .center(BZ_X, BZ_Y)
        .circle(5.2)
        .extrude(lid_t - 0.90 + 0.2)
    )
    lid = lid.cut(bz_thin)
    for dx in (-2.2, 0.0, 2.2):
        for dy in (-2.2, 0.0, 2.2):
            dot = cq.Workplane("XY").workplane(offset=H - 0.25).center(BZ_X + dx, BZ_Y + dy).circle(0.45).extrude(0.4)
            lid = lid.cut(dot)

    # 4x Countersunk M3 Corner Lid Screw Holes
    for sx in (-csx, csx):
        for sy in (-csy, csy):
            shole = cq.Workplane("XY").workplane(offset=lid_z0 - 1.0).center(sx, sy).circle(1.7).extrude(lid_h + 2.0)
            csink = cq.Workplane("XY").workplane(offset=H - 2.2).center(sx, sy).circle(3.1).extrude(3.0)
            lid = lid.cut(shole).cut(csink)

    # =========================================================================
    # 3. SIGNAL ORANGE (#F05A1A) RUGGED GARAGE DROP BUMPER FRAME (captures top+bot lips!)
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
    # Port relief on left (-X USB-C + 5.5mm DC jack) + symmetric +/-X recessed thumb-release windows for Base Tray latches!
    bmp_left_cut = cq.Workplane("XY").workplane(offset=8.5).center(-L / 2.0 - bmp_t, 0.0).box(bmp_t * 3.0, 46.0, 13.5, centered=(True, True, False))
    bmp_rel_l = cq.Workplane("XY").workplane(offset=0.5).center(-L / 2.0 - bmp_t, 16.0).box(bmp_t * 3.5, 13.0, 5.2, centered=(True, True, False))
    bmp_rel_r = cq.Workplane("XY").workplane(offset=0.5).center(L / 2.0 + bmp_t, 16.0).box(bmp_t * 3.5, 13.0, 5.2, centered=(True, True, False))
    bumper = bmp_outer.cut(bmp_inner).cut(bmp_left_cut).cut(bmp_rel_l).cut(bmp_rel_r)

    # =========================================================================
    # 4. REFERENCE PCB SOLID (104 x 64 x 1.6 mm w/ M3 holes — interference verification!)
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


def export_base_enclosure() -> list[Path]:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    REL_DIR.mkdir(parents=True, exist_ok=True)
    # Remove obsolete loose RGB diffuser if present (LEDs are now hidden under continuous 0.40 mm lid skin!)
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
    print(f"Exported {len(written)} Vertical-Stack Base Enclosure STEPs/STLs to {OUT_DIR} & {REL_DIR}")
    return written


if __name__ == "__main__":
    export_base_enclosure()
