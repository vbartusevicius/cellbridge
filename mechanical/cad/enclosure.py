#!/usr/bin/env python3
"""CellBridge Rev B — Compact Parametric CadQuery Vertical-Stack Rugged Garage Enclosure.

Compact Palm-Sized Vertical Stack Architecture (105.0 x 66.0 x 30.0 mm):
  1. TOP: CellBridge Base Instrument (105 x 66 x 30 mm) — facing straight UP at technician:
       - Crisp 2.4-inch IPS TFT LCD (GMT024-08-SPI8P, 49.66 x 37.42 mm visible area)
       - 3x Tightly Grouped Hidden-Through-Plastic Status LEDs (6.0 mm pitch, opaque baffle tubes
         ending 0.40 mm below solid unbroken roof skin — invisible when OFF, zero loose insert!)
       - 3x Tightly Grouped C-Shaped Living-Hinge Cantilever Buttons (9.5 mm pitch, 0.85 mm thinned
         flexure arm <= 2.0% strain, synced 1:1 with PCB 1-pin ADC1 resistor ladder!)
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
# Display: GMT024-08-SPI8P, landscape, header edge to the RIGHT (+X).
# PCB from X=-49.3 to +21.0, Y centred on 0, glass front against the roof underside.
LCD_CX = -11.12       # Window centre X = -49.3 + 38.18 = -11.12
LCD_CY = 0.0
LCD_ACTIVE_W = 49.66  # GMT024-08-SPI8P visible area width
LCD_ACTIVE_H = 37.42  # GMT024-08-SPI8P visible area height
LCD_MOD_W = 70.30     # GMT024-08-SPI8P PCB width
LCD_MOD_H = 42.72     # GMT024-08-SPI8P PCB height
LCD_MOD_CX = -49.3 + LCD_MOD_W / 2.0  # -14.15 (display PCB centre X)
LCD_GLASS_W = 60.26   # Glass width
LCD_GLASS_H = 42.72   # Glass height (= PCB height)
LCD_GLASS_FRONT_TO_REAR = 3.85  # Glass front to PCB rear
LCD_PCB_THICK = 1.20  # GMT024-08-SPI8P PCB thickness
LCD_WINDOW_W = 50.3   # Opening width
LCD_WINDOW_H = 38.0   # Opening height
LCD_LENS_W = 52.56    # Lens recess width
LCD_LENS_H = 40.32    # Lens recess height
LCD_LENS_D = 1.20     # Lens recess depth
LCD_SCREW_PX = 65.30  # 4x M2 mounting hole pitch X
LCD_SCREW_PY = 37.72  # 4x M2 mounting hole pitch Y

CTRL_COL_X = 30.0      # Tight right control column
LED_Y = 16.5           # 3x tightly grouped hidden RGB LEDs (6.0 mm pitch!)
LED_XS = (24.0, 30.0, 36.0)
BTN_X = 30.0           # 3x tightly grouped C-buttons stacked vertically (9.5 mm pitch!)
BTN_YS = (6.0, -3.5, -13.0)


def load_spec() -> dict[str, Any]:
    return yaml.safe_load(SPEC_PATH.read_text())


TUNNEL_SPLIT_Z = 16.0
TUNNEL_WALL = 1.2


def _half_space(z: float, above: bool) -> cq.Workplane:
    return cq.Workplane("XY").workplane(offset=z if above else z - 60.0).box(200.0, 200.0, 60.0, centered=(True, True, False))


def _plug_tunnel(kind: str, length: float) -> tuple[cq.Workplane, cq.Workplane]:
    """(tunnel body inside the wall, bore through wall and body).

    Without the body the wall holes open into the 8 mm gap in front of the connectors, and a finger or a wire can reach
    a board that carries up to 63 V. USB-C: 13.6 x 7.8 bore, 0.5 mm end plate with a 9.8 x 3.8 slot 0.15 mm before the
    receptacle (face X=-43.7). DC jack: dia 12.5 bore, open end 0.5 mm before the jack (face X=-42.8), which fills it.
    """
    x_out, x_in = -length / 2.0 - 1.0, -length / 2.0 + 1.0
    if kind == "usb":
        cy, cz, end = 10.0, 11.63, -43.85
        body = cq.Workplane("XY").box(end - x_in, 13.6 + 2 * TUNNEL_WALL, 7.8 + 2 * TUNNEL_WALL).translate(((x_in + end) / 2, cy, cz))
        bore = cq.Workplane("XY").box(end - 0.5 - x_out, 13.6, 7.8).edges("|X").fillet(2.0).translate(((x_out + end - 0.5) / 2, cy, cz))
        slot = cq.Workplane("XY").box(2.0, 9.8, 3.8).edges("|X").fillet(1.2).translate((end - 0.5, cy, cz))
        return body, bore.union(slot)
    cy, cz, end = -9.9, 16.5, -43.3
    body = cq.Workplane("YZ").workplane(offset=x_in).center(cy, cz).circle(6.25 + TUNNEL_WALL).extrude(end - x_in)
    # 0.8 mm wall over the bore: the display board starts at Z=23.95
    body = body.cut(_half_space(cz + 6.25 + 0.8, above=True))
    bore = cq.Workplane("YZ").workplane(offset=x_out).center(cy, cz).circle(6.25).extrude(end + 0.1 - x_out)
    return body, bore


def build_base_parts(spec: dict[str, Any] | None = None) -> dict[str, cq.Workplane]:
    spec = spec or load_spec()
    enc = spec["mechanical"]["enclosure_mm"]
    pcb = spec["mechanical"]["pcb_mm"]

    L = float(enc["length"])            # 105.0 mm
    W = float(enc["width"])             # 66.0 mm
    H = float(enc["height"])            # 30.0 mm
    wall = float(enc["wall_thickness"]) # 2.5 mm
    floor = 2.2                         # Heavy base deck framing the underside 18P drop-in dock bay
    lid_t = 2.2                         # Rigid console roof (0.40 mm hidden LED skin & 0.85 mm C-buttons)
    split_z = float(enc.get("lid_split_z", 16.0))  # 16.0 mm
    clr = 0.25

    pcb_w = float(pcb["width"])         # 86.0 mm
    pcb_h = float(pcb["height"])        # 54.0 mm
    pcb_t = float(pcb["thickness"])     # 1.6 mm
    boss_h = 6.2                        # Clears underside 18P dock receiver + B.Cu parts
    pcb_z0 = floor + boss_h             # Z = 8.4 mm (PCB bottom face)
    pcb_z1 = pcb_z0 + pcb_t             # Z = 10.0 mm (PCB top face)
    mx = float(enc["pcb_mounting_pitch_x"]) / 2.0  # 39.0 mm
    my = float(enc["pcb_mounting_pitch_y"]) / 2.0  # 23.0 mm

    inner_L = L - 2.0 * wall            # 100.0 mm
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
    # Depth 5.0 mm (was 4.4) to clear adapter JST-XH connectors (top at Z=4.6).
    dock_pocket = (
        cq.Workplane("XY")
        .workplane(offset=-0.2)
        .center(0.0, 0.0)
        .box(66.0, 46.0, 5.0, centered=(True, True, False))
    )
    # 4x Reinforced Internal Guide-Pin Socket Bosses (Z = 5.2 .. 7.55 mm)
    # Height reduced from 8.2 to 7.55 to clear bottom-side 0805 parts (R5/R8/R9/R61) at Z=7.8..8.4.
    # Bore ends at Z=6.7, leaving 0.85 mm roof (>=0.8 required). No opening into PCB cavity.
    for gx in (-27.0, 27.0):
        for gy in (-17.0, 17.0):
            gp_boss = (
                cq.Workplane("XY")
                .workplane(offset=floor + 2.8)
                .center(gx, gy)
                .circle(4.1)
                .extrude(7.55 - (floor + 2.8))
            )
            tray = tray.union(gp_boss)

    # 4x Deep Vertical Alignment Guide-Pin Sockets (Z = 3.5 .. 6.7 mm -> 3.2 mm deep blind sockets!)
    # Bore shortened from 7.7 to 6.7 to keep >=0.8 mm roof above the bore (boss top 7.55).
    for gx in (-27.0, 27.0):
        for gy in (-17.0, 17.0):
            gp_sock = (
                cq.Workplane("XY")
                .workplane(offset=3.5)
                .center(gx, gy)
                .circle(2.55)
                .extrude(3.2)  # Z 3.5 .. 6.7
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
    # Latch hooks stay at the same |X| (they mate with adapter notches); release buttons move with L.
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
        # 6. External Textured Push-In Release Button (moved with L: |X| = 41.4 .. 51.4 -> 46.4 .. 56.4)
        release_btn = (
            cq.Workplane("XY")
            .workplane(offset=1.05)
            .center(sign * 51.4, 14.5)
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

    # 4x Outer Corner Lid-Screw Bosses (moved with inner_L)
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

    # IP54 Clamshell Tongue-and-Groove Dust Labyrinth Lips (lengthened for L=105)
    for sy in (-31.0, 31.0):
        tray = tray.union(cq.Workplane("XY").workplane(offset=split_z - 0.6).center(0.0, sy).box(79.0, 1.0, 1.4, centered=(True, True, False)))
    for sx in (-50.5, 50.5):
        tray = tray.union(cq.Workplane("XY").workplane(offset=split_z - 0.6).center(sx, 0.0).box(1.0, 42.0, 1.4, centered=(True, True, False)))

    # Left wall: closed plug tunnels for USB-C and the DC jack, see _plug_tunnel()
    for kind in ("usb", "dc"):
        outer, bore = _plug_tunnel(kind, L)
        upper = outer.intersect(_half_space(TUNNEL_SPLIT_Z, above=True)).cut(
            cq.Workplane("XY").box(20.0, 200.0, 60.0).translate((-inner_L / 2.0 - 10.0 + 0.15, 0.0, 30.0)))
        tray = tray.union(outer.cut(_half_space(TUNNEL_SPLIT_Z, above=True))).union(upper).cut(bore)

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
    # Matching IP54 tongue-and-groove mating channel cut into Lid bottom rim (lengthened for L=105)
    for sy in (-31.0, 31.0):
        lid = lid.cut(cq.Workplane("XY").workplane(offset=lid_z0 - 0.2).center(0.0, sy).box(80.0, 1.6, 1.1, centered=(True, True, False)))
    for sx in (-50.5, 50.5):
        lid = lid.cut(cq.Workplane("XY").workplane(offset=lid_z0 - 0.2).center(sx, 0.0).box(1.6, 43.0, 1.1, centered=(True, True, False)))

    # A. GMT024-08-SPI8P LCD: landscape, header edge to RIGHT (+X).
    #    PCB from X=-49.3 to +21.0, Y centred on 0, glass front against roof underside (Z=27.8).
    #    Window centre X = -49.3 + 38.18 = -11.12, Y=0; opening 50.3 x 38.0.
    #    Lens recess 52.56 x 40.32 x 1.20 for the existing lens, centred on the window.
    #    4x posts dia 4.2 from roof to module PCB front (Z 25.15..27.8), pilot dia 1.6, 3.4 deep.
    #    M2x5 screws at X=-46.8/+18.5, Y=+/-18.86.
    lcd_win = (
        cq.Workplane("XY")
        .workplane(offset=H - lid_t - 1.0)
        .center(LCD_CX, LCD_CY)
        .box(LCD_WINDOW_W + 1.0, LCD_WINDOW_H + 1.0, lid_t + 2.0, centered=(True, True, False))
    )
    lcd_bezel = (
        cq.Workplane("XY")
        .workplane(offset=H - LCD_LENS_D)
        .center(LCD_CX, LCD_CY)
        .box(LCD_LENS_W, LCD_LENS_H, LCD_LENS_D + 0.4, centered=(True, True, False))
    )
    # Display module PCB pocket: 70.30 x 42.72, glass front against roof underside.
    # PCB rear face at Z = H - lid_t - LCD_GLASS_FRONT_TO_REAR = 30 - 2.2 - 3.85 = 23.95
    lcd_pcb_z0 = H - lid_t - LCD_GLASS_FRONT_TO_REAR  # 23.95
    # Pocket centered on the display PCB centre: X = -49.3 + 70.30/2 = -14.15
    lcd_mod_cx = LCD_MOD_CX  # -14.15
    lcd_pocket = (
        cq.Workplane("XY")
        .workplane(offset=lcd_pcb_z0 - LCD_PCB_THICK - 0.5)
        .center(lcd_mod_cx, 0.0)
        .box(LCD_MOD_W + 0.6, LCD_MOD_H + 0.6, (H - lid_t) - (lcd_pcb_z0 - LCD_PCB_THICK - 0.5), centered=(True, True, False))
    )
    lid = lid.cut(lcd_pocket).cut(lcd_win).cut(lcd_bezel)

    # 4x M2 display posts (dia 4.2, pilot dia 1.6) from the roof down to the module PCB FRONT face, 2.65 mm behind the
    # glass front (Z=25.15); 3.4 mm deep pilots leave 1.45 mm of lid above them.
    post_z0 = H - lid_t - (LCD_GLASS_FRONT_TO_REAR - LCD_PCB_THICK)
    lcd_screw_xs = (-46.8, 18.5)
    lcd_screw_ys = (-18.86, 18.86)
    for sx in lcd_screw_xs:
        for sy in lcd_screw_ys:
            post = (
                cq.Workplane("XY")
                .workplane(offset=post_z0)
                .center(sx, sy)
                .circle(2.1)
                .extrude(H - lid_t - post_z0)
            )
            pilot = (
                cq.Workplane("XY")
                .workplane(offset=post_z0 - 0.1)
                .center(sx, sy)
                .circle(0.8)
                .extrude(3.5)
            )
            lid = lid.union(post).cut(pilot)

    # B. 3x Tightly Grouped HIDDEN-UNDER-PLASTIC RGB LEDs (6.0 mm pitch at Y=+16.5 mm!)
    #    Bottom end as low as neighboring real parts allow with >=0.3 mm clearance.
    #    U2 (TI_SO-PowerPAD-8) top at Z=11.75 -> baffle starts at Z=12.05.
    led_win_d = 2.8
    baffle_wall = 0.75
    led_skin = 0.40
    baffle_z0 = 12.05  # was pcb_z1 + 1.4 = 11.4; raised to clear U2 (top 11.75 + 0.3 mm)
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
    #    Switch TS-1187A-B-A-B is 1.5 mm tall (not 3.8 mm). Plunger bottom at Z 11.65.
    btn_pad_d = 5.6
    btn_arm_w = 2.8
    btn_slot = 0.60
    btn_thick = 0.85
    btn_arm_len = 4.8      # Hinge root on +X side (X = 34.8 mm) -> peak strain <= 2.0%!
    tab_top_z = H - 0.45
    tab_bot_z = tab_top_z - btn_thick
    cut_bot_z = H - lid_t - 1.2
    sw_act_top = pcb_z1 + 1.5  # TS-1187A is 1.5 mm tall (was 3.8 mm)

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

    # D. Buzzer removed from board — no diaphragm or cosmetic dots.

    # 4x Countersunk M3 Corner Lid Screw Holes
    for sx in (-csx, csx):
        for sy in (-csy, csy):
            shole = cq.Workplane("XY").workplane(offset=lid_z0 - 1.0).center(sx, sy).circle(1.7).extrude(lid_h + 2.0)
            csink = cq.Workplane("XY").workplane(offset=H - 2.0).center(sx, sy).circle(3.0).extrude(2.8)
            lid = lid.cut(shole).cut(csink)

    # The tunnels stand in the tray, also above the split: the display is fitted from below and must pass the lid edge
    lid = lid.cut(_plug_tunnel("usb", L)[1]).cut(_plug_tunnel("dc", L)[1])

    # =========================================================================
    # 3. SIGNAL ORANGE (#F05A1A) COMPACT GARAGE DROP BUMPER FRAME
    #    Bumper cut-outs extended to clear USB-C and DC jack pockets by 1 mm.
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
    # Left wall cut-out for USB-C + DC jack pockets (clear by 1 mm).
    bmp_left_cut = cq.Workplane("XY").workplane(offset=8.0).center(-L / 2.0 - bmp_t, 0.0).box(bmp_t * 3.0, 44.0, 18.0, centered=(True, True, False))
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
    """Captive Snap-Fit 18P Undocked Dust & Swarf Blanking Plug (seals 70V dock port when no adapter is mounted!).

    Base header pins end at Z=-0.10, so the plug needs a pocket 24.0 x 6.2 from Z=-0.6 upward
    to clear the pin tails when inserted.
    """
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
    # Pin-tail pocket: 24.0 x 6.2 from Z=-0.6 upward (clears base header pins ending at Z=-0.10).
    # Cut into the TOP of the plate (the plate top is at Z=-2.5+6.4=3.9, but the plug sits below
    # the tray at Z<0; the pin tips at Z=-0.10 need clearance, so the pocket goes from Z=-0.6 up).
    pin_pocket = (
        cq.Workplane("XY")
        .workplane(offset=-0.6)
        .center(0.0, 0.0)
        .box(24.0, 6.2, 4.5, centered=(True, True, False))  # Z=-0.6 .. 3.9 (through the plate top)
    )
    # 4x tapered guide posts (shortened to match new socket bore depth 3.5..6.7).
    # Posts start at Z=3.8, end at Z=6.4 (6.7 - 0.3 gap), length = 2.6 mm.
    plug = plate.union(port_seal).cut(pin_pocket)
    for gx in (-27.0, 27.0):
        for gy in (-17.0, 17.0):
            plug = plug.union(
                cq.Workplane("XY").workplane(offset=3.8).center(gx, gy).circle(2.2).extrude(2.6)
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
