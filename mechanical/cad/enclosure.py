"""CellBridge base: tray, lid, drop bumper and blanking plug (105 x 66 x 30 mm).

The display, three hidden LEDs and three printed spring levers face up. An adapter docks from below, straight up into the
bay of the tray; dock.py holds the guide posts and the stops against reversed docking, latch.py the two latches.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import cadquery as cq
import dock
import latch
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
LCD_WINDOW_W = 51.3   # Opening width
LCD_WINDOW_H = 39.0   # Opening height
LCD_LENS_W = 52.56    # Lens recess width
LCD_LENS_H = 40.32    # Lens recess height
LCD_LENS_D = 1.20     # Lens recess depth
LCD_SCREW_PX = 65.30  # 4x M2 mounting hole pitch X
LCD_SCREW_PY = 37.72  # 4x M2 mounting hole pitch Y
LCD_SCREW_XS = (-46.8, 18.5)
LCD_SCREW_YS = (-18.86, 18.86)
LCD_SCREW_LEN = 4.0   # M2, head on the rear of the display board
LCD_PILOT_DEPTH = 3.4

LED_Y = 16.5           # 3x hidden RGB LEDs (6.0 mm pitch)
LED_XS = (24.0, 30.0, 36.0)
BTN_X = 30.0
BTN_YS = (6.0, -3.5, -13.0)

# Printed spring levers over the TS-1187A switches (height 1.50 +/-0.05, pretravel 0.25 +/-0.1)
SWITCH_H = 1.5
BTN_GAP = 0.30            # plunger above a nominal switch at rest
BTN_ROOT_X = 46.0
BTN_THICK = 1.2
BTN_ARM_W = 2.8
BTN_PAD_R = 2.8
BTN_SLOT = 0.60
BTN_RECESS = 0.45
BTN_FOOT_R = 1.2
BTN_FOOT_REACH = 1.5      # the foot swings towards the root when pressed

LID_SCREW_SEAT = 3.2      # M3x16, any head up to 3.0 mm high
LID_SCREW_LEN = 16.0
BUMPER_BEAD_Z = 11.0      # above the latches and their windows
THREAD_FORMING_R = 1.25   # M3 screw cutting its own thread in the plastic


def load_spec() -> dict[str, Any]:
    return yaml.safe_load(SPEC_PATH.read_text())


TUNNEL_SPLIT_Z = 16.0
TUNNEL_WALL = 1.2


def _half_space(z: float, above: bool) -> cq.Workplane:
    return cq.Workplane("XY").workplane(offset=z if above else z - 60.0).box(200.0, 200.0, 60.0, centered=(True, True, False))


def _plug_tunnel(kind: str, length: float) -> tuple[cq.Workplane, cq.Workplane]:
    """(tunnel body inside the wall, bore through wall and body).

    Without the body the wall holes open into the 8 mm gap in front of the connectors, and a finger or a wire can reach
    a board that carries up to 63 V. USB-C: 13.6 x 7.8 bore, 0.4 mm end plate with a 9.8 x 3.8 slot 0.05 mm before the
    receptacle (face X=-43.7). DC jack: dia 12.5 bore, open end 0.5 mm before the jack (face X=-42.8), which fills it.
    """
    x_out, x_in = -length / 2.0 - 1.0, -length / 2.0 + 1.0
    if kind == "usb":
        cy, cz, end, plate = 10.0, 11.63, -43.75, 0.4
        body = cq.Workplane("XY").box(end - x_in, 13.6 + 2 * TUNNEL_WALL, 7.8 + 2 * TUNNEL_WALL).translate(((x_in + end) / 2, cy, cz))
        bore = cq.Workplane("XY").box(end - plate - x_out, 13.6, 7.8).edges("|X").fillet(2.0).translate(((x_out + end - plate) / 2, cy, cz))
        slot = cq.Workplane("XY").box(2.0, 9.8, 3.8).edges("|X").fillet(1.2).translate((end - plate, cy, cz))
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

    # Dock bay with the guide sockets, the stops and the opening for the 2x9 header
    deck_top = floor + 3.4
    header_port = cq.Workplane("XY").box(26.0, 9.0, 8.0, centered=(True, True, False))
    bay = cq.Workplane("XY").workplane(offset=-0.2).box(dock.BAY_X, dock.BAY_Y, dock.BAY_Z + 0.2, centered=(True, True, False))
    tray = (
        tray.union(dock.socket_bosses(deck_top - 0.2))
        .cut(bay.cut(dock.stops(-1.0, dock.BAY_Z + 1.0)))
        .cut(dock.sockets(dock.BAY_Z - 0.1))
        .cut(header_port)
    )

    tray = latch.add_to_tray(tray)

    # 4x Rigid M3 PCB Standoff Columns (78.0 x 46.0 mm pitch)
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
                .workplane(offset=pcb_z0 - 5.2)
                .center(sx, sy)
                .circle(THREAD_FORMING_R)  # M3x6
                .extrude(5.4)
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
                .workplane(offset=H - LID_SCREW_SEAT - LID_SCREW_LEN - 1.0)
                .center(sx, sy)
                .circle(THREAD_FORMING_R)
                .extrude(split_z + 1.0 - (H - LID_SCREW_SEAT - LID_SCREW_LEN - 1.0))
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
    #    Window centre X = -49.3 + 38.18 = -11.12, Y=0; opening 51.3 x 39.0.
    #    Lens recess 52.56 x 40.32 x 1.20 for the existing lens, centred on the window.
    #    4x posts dia 4.2 from roof to module PCB front (Z 25.15..27.8), pilot dia 1.6, 3.4 deep.
    #    M2 screws at X=-46.8/+18.5, Y=+/-18.86.
    lcd_win = (
        cq.Workplane("XY")
        .workplane(offset=H - lid_t - 1.0)
        .center(LCD_CX, LCD_CY)
        .box(LCD_WINDOW_W, LCD_WINDOW_H, lid_t + 2.0, centered=(True, True, False))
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
    # glass front (Z=25.15); the pilots leave 1.45 mm of lid above them.
    post_z0 = H - lid_t - (LCD_GLASS_FRONT_TO_REAR - LCD_PCB_THICK)
    for sx in LCD_SCREW_XS:
        for sy in LCD_SCREW_YS:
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
                .extrude(LCD_PILOT_DEPTH + 0.1)
            )
            lid = lid.union(post).cut(pilot)

    # B. 3x Tightly Grouped HIDDEN-UNDER-PLASTIC RGB LEDs (6.0 mm pitch at Y=+16.5 mm!)
    #    The layout keeps every other part away from the tubes; they start 0.3 mm above the LEDs.
    led_win_d = 2.8
    baffle_wall = 0.75
    led_skin = 0.40
    baffle_z0 = pcb_z1 + 0.85 + 0.30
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

    # C. Printed spring levers
    tab_top_z = H - BTN_RECESS
    tab_bot_z = tab_top_z - BTN_THICK
    foot_z = pcb_z1 + SWITCH_H + BTN_GAP
    roof_z = H - lid_t

    def lever(by: float, grow: float, z0: float, z1: float) -> cq.Workplane:
        plane = cq.Workplane("XY").workplane(offset=z0)
        arm = plane.center((BTN_X + BTN_ROOT_X) / 2, by).box(BTN_ROOT_X - BTN_X, BTN_ARM_W + 2 * grow, z1 - z0, centered=(True, True, False))
        return plane.center(BTN_X, by).circle(BTN_PAD_R + grow).extrude(z1 - z0).union(arm)

    for by in BTN_YS:
        slot = lever(by, BTN_SLOT, roof_z - 0.5, H + 0.5).cut(lever(by, 0.0, roof_z - 0.5, H + 0.5))
        lid = lid.cut(slot).cut(lever(by, 0.04, tab_top_z, H + 0.5)).cut(lever(by, 0.04, roof_z - 0.5, tab_bot_z))
        bump = (
            cq.Workplane("XY").workplane(offset=tab_top_z - 0.05).center(BTN_X, by).circle(2.0).extrude(BTN_RECESS + 0.05)
            .edges(">Z").fillet(0.32)
        )  # fmt: skip
        plunger = cq.Workplane("XY").workplane(offset=foot_z).center(BTN_X, by)
        foot = plunger.circle(BTN_FOOT_R).extrude(tab_bot_z + 0.1 - foot_z).union(
            plunger.center(-BTN_FOOT_REACH / 2, 0.0).box(BTN_FOOT_REACH, 2 * BTN_FOOT_R, tab_bot_z + 0.1 - foot_z, centered=(True, True, False))
        )
        lid = lid.union(bump).union(foot)

    # D. Lid screws through columns that stand on the tray
    column_h = lid_t - 0.1 + (roof_z - lid_z0)
    for sx in (-csx, csx):
        for sy in (-csy, csy):
            at = cq.Workplane("XY").workplane(offset=lid_z0).center(sx, sy)
            shell = cq.Workplane("XY").workplane(offset=lid_z0).box(L, W, lid_h, centered=(True, True, False)).edges("|Z").fillet(3.8)
            lid = lid.union(at.circle(4.3).extrude(column_h).intersect(shell))
            lid = lid.cut(at.circle(1.7).extrude(lid_h + 1.0))
            lid = lid.cut(cq.Workplane("XY").workplane(offset=H - LID_SCREW_SEAT).center(sx, sy).circle(3.1).extrude(LID_SCREW_SEAT + 1.0))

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
    bumper = bmp_outer.cut(bmp_inner).cut(bmp_left_cut).cut(latch.bumper_windows())

    # A bead on both long sides snaps into a groove of the tray
    for sy in (-1.0, 1.0):
        groove = cq.Workplane("XY").box(74.0, 1.4, 1.6).translate((0.0, sy * W / 2.0, BUMPER_BEAD_Z))
        bead = cq.Workplane("XY").box(73.0, 1.5, 1.2).translate((0.0, sy * (W / 2.0 + clr), BUMPER_BEAD_Z))
        tray = tray.cut(groove)
        bumper = bumper.union(bead)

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
    """Dust cover for the empty dock, printed in TPU; its rim touches the walls of the bay."""
    plate = (
        cq.Workplane("XY").workplane(offset=-2.5).box(dock.BAY_X, dock.BAY_Y, 2.5 + 3.9, centered=(True, True, False))
        .edges("|Z").fillet(0.5)
        .cut(cq.Workplane("XY").workplane(offset=0.8).box(dock.BAY_X + 1, dock.BAY_Y + 1, 4.0, centered=(True, True, False))
             .cut(cq.Workplane("XY").workplane(offset=0.8).box(dock.NECK_X, dock.NECK_Y, 4.0, centered=(True, True, False))))
    )  # fmt: skip
    seal = cq.Workplane("XY").workplane(offset=3.8).box(25.2, 8.2, 2.0, centered=(True, True, False))
    pin_room = cq.Workplane("XY").workplane(offset=-0.6).box(24.0, 6.2, 8.0, centered=(True, True, False))
    return plate.union(dock.posts(3.0)).union(seal).cut(pin_room).cut(dock.stops(-0.25, 9.0, grow=dock.STOP_GAP))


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
    print(f"Exported {len(written)} Compact RevB Base Enclosure STEPs/STLs + the blanking plug to {OUT_DIR} & {REL_DIR}")
    return written


if __name__ == "__main__":
    export_base_enclosure()
