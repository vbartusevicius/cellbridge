#!/usr/bin/env python3
"""CellBridge Rev A.3 — HARDENED 2-Piece Bolted Brand Adapter Cartridges (CadQuery).

Mechanical Architecture (Zero PCB Stress — 100% of Battery Slam Load Into Bolted Walls!):
  [TOP]    CellBridge Base Instrument (2.8" LCD + spring-click push-release latches)
             ||  Straight-down (-Z) drop-in: 4x long tapered guide pins align FIRST,
             ||  then 2x12 (24P) gold dock mates, then Base Tray hooks CLICK into passive notches!
  [PART A] Upper Dock Carrier (Z = -14.0 .. +7.85 mm):
             - Passive recessed +/-X catch notches ONLY (zero springs/latches on adapters!)
             - 4x M2.5 Adapter PCB standoffs (fixes PCB at Z = -10.25 mm)
             - 4x M3 Ruthex brass heat-set insert bosses (X=+/-36, Y=+/-24)
             - Solid upper OEM terminal block clamping shoulder
  [PART B] Lower Brand Battery Rail Shoe (Z = -29.0 .. -14.25 mm, 0.25 mm FDM split seam):
             - 4x countersunk M3 thru-bolts clamping solidly up into Upper Dock Carrier
             - Heavy clamped OEM terminal block pocket (42-48 mm wide) with 4.0 mm solid rear
               backstop wall + flexible 14AWG/JST-XH pigtail routing tunnel up to PCB!
             - Brand-specific researched rail profiles (male T-rails on Makita/Milwaukee/HiKOKI,
               female inward C-channel on DeWalt 20V/60V + FlexVolt boss, V7/V8 bayonet on Dyson)
               and positive battery spring-latch catch pockets!
  [BOTTOM] Cordless Battery Pack sitting flat on the workshop bench.

NOTE: OEM power-tool brands do not publish official 3D CAD for spare terminal blocks.
Rail profiles use published community CAD measurements (0.3 mm FDM clearance); caliper-verify
each ~EUR 3-4 OEM block on your bench before printing final DVT production shells!
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import cadquery as cq

ROOT = Path(__file__).resolve().parent.parent.parent
OUT_DIR = ROOT / "mechanical" / "build" / "adapters"
REL_DIR = ROOT / "hardware" / "releases" / "evt-reva" / "enclosure" / "adapters"

CLAMP_BOLTS: tuple[tuple[float, float], ...] = (
    (-36.0, -24.0),
    (36.0, -24.0),
    (-36.0, 24.0),
    (36.0, 24.0),
)


# DeWalt FlexVolt interlock: Omron D2F-01F, plunger down, two M2 pins through its 2 mm holes (Omron D2F data sheet, pin
# plunger model D2F-01F: OP 5.5 +/-0.3, face 5.0 from the hole axis, PT <= 0.5, OT >= 0.25, OF <= 0.74 N, plunger 1.3 from one hole).
# Pack -> rod -> 0.4 x 4.0 x 5 mm steel spring -> cap -> plunger: the spring takes up the pack travel the switch can't.
FV_X = 4.0
FV_BODY = (12.8, 5.8, 6.5)
FV_BODY_DX = 1.95                  # body centre from the plunger axis
FV_HOLES_DX = (-1.3, 5.2)
FV_AXIS = 5.0                      # plunger face to hole axis
FV_FACE_Z = -18.25                 # switch face on the cradle floor
FV_BOSS_Z = -31.0                  # lower end of the boss on the shoe
FV_LIP_Z = -28.8                   # retaining lip in the boss
FV_HEAD, FV_SPRING_L, FV_CAP = 2.0, 5.0, 2.0
FV_REACH = 2.5                     # stem beyond the boss = rod travel when the pack is on

@dataclass(frozen=True)
class AdapterSpec:
    slug: str
    vendor: str
    oem_mpn: str
    deck_len_mm: float
    deck_width_mm: float
    rail_style: str  # "male_t" | "female_c" | "dyson_bayonet"
    rail_outer_mm: float   # Over tongues (male_t) or outer channel width (female_c)
    rail_inner_mm: float   # Neck under tongues (male_t) or slot opening between lips (female_c)
    rail_gap_mm: float     # Lip clearance height (male_t) or channel depth (female_c)
    rail_tongue_mm: float  # Tongue / lip thickness
    pocket_w_mm: float     # Clamped OEM terminal block pocket width (Y) — strictly inside clear bay between rails!
    pocket_l_mm: float     # Clamped OEM terminal block pocket length (X)
    blade_span_mm: float   # Outer B+ to B- blade span cleanly inside clear rail bay (ZERO rail clipping!)
    n_blades: int = 5      # Full vendor charger/tool blade count (all pins passed through to Base PCB!)
    pocket_x_mm: float = -18.0  # X center of clamped OEM terminal pocket (0.0 for centered Dyson bayonet)
    has_rear_stop: bool = True
    has_flexvolt_interlock: bool = False


ADAPTER_SPECS: tuple[AdapterSpec, ...] = (
    AdapterSpec(
        slug="adapter_makita_lxt",
        vendor="Makita 18V LXT (Full Charger-Side)",
        oem_mpn="643832-8 / DC18RC",
        deck_len_mm=94.0,
        deck_width_mm=70.0,
        rail_style="male_t",
        rail_outer_mm=50.4,
        rail_inner_mm=43.4,
        rail_gap_mm=3.7,
        rail_tongue_mm=2.3,
        pocket_w_mm=36.0,
        pocket_l_mm=14.0,
        blade_span_mm=31.0,
        n_blades=6,  # Full Makita charger-side: B+, Yellow/Star, 1-Wire DATA, TH, CHG_EN, B-
    ),
    AdapterSpec(
        slug="adapter_milwaukee_m18",
        vendor="Milwaukee M18",
        oem_mpn="4931465347",
        deck_len_mm=98.0,
        deck_width_mm=72.0,
        rail_style="male_t",
        rail_outer_mm=54.4,
        rail_inner_mm=46.9,
        rail_gap_mm=3.9,
        rail_tongue_mm=2.5,
        pocket_w_mm=39.0,
        pocket_l_mm=14.5,
        blade_span_mm=34.0,
        n_blades=5,  # Full M18: B+, J1, J2, TH/ID, B-
    ),
    AdapterSpec(
        slug="adapter_hikoki_multivolt",
        vendor="HiKOKI 18V/36V MultiVolt",
        oem_mpn="339383",
        deck_len_mm=96.0,
        deck_width_mm=70.0,
        rail_style="male_t",
        rail_outer_mm=52.0,
        rail_inner_mm=45.0,
        rail_gap_mm=3.8,
        rail_tongue_mm=2.5,
        pocket_w_mm=37.5,
        pocket_l_mm=14.5,
        blade_span_mm=32.5,
        n_blades=5,  # Full HiKOKI: B+, C+ (42V Wake), T, LD/DATA, B-
        has_rear_stop=False,  # Open-ended for tall BSL36B18 8.0Ah overhang
    ),
    AdapterSpec(
        slug="adapter_dewalt_20v_60v",
        vendor="DeWalt 20V XR & 60V FlexVolt",
        oem_mpn="N438683",
        deck_len_mm=100.0,
        deck_width_mm=74.0,
        rail_style="female_c",  # DeWalt tool foot uses INWARD-FACING C-channel lips!
        rail_outer_mm=46.6,
        rail_inner_mm=40.6,
        rail_gap_mm=2.9,
        rail_tongue_mm=3.1,
        pocket_w_mm=38.0,
        pocket_l_mm=15.0,
        blade_span_mm=33.6,
        n_blades=8,  # Full DeWalt XR/FlexVolt: B+, C1, C2, C3, C4, ID, TH, B-
        has_flexvolt_interlock=True,
    ),
    AdapterSpec(
        slug="adapter_dyson_v6_v15",
        vendor="Dyson V7/V8 Bayonet",
        oem_mpn="967834-02",
        deck_len_mm=90.0,
        deck_width_mm=68.0,
        rail_style="dyson_bayonet",
        rail_outer_mm=46.0,
        rail_inner_mm=33.0,
        rail_gap_mm=16.0,
        rail_tongue_mm=4.0,
        pocket_w_mm=26.0,
        pocket_l_mm=14.0,
        blade_span_mm=18.0,
        n_blades=4,  # Full Dyson V7/V8: B+, DATA/CHG, TH/TRIG, B-
        pocket_x_mm=0.0,  # Centered inside 33x36 mm Dyson V7/V8 bayonet bore!
    ),
)


def build_adapter_upper(spec: AdapterSpec) -> cq.Workplane:
    """Part A: Upper Dock Carrier & Adapter PCB Housing (Z = -14.0 .. +7.85 mm).

    Mates straight-down into Base Tray (passive +/-X catch notches ONLY), seats the
    68x42 mm Adapter PCB on 4x M2.5 standoffs, and carries 4x M3 Ruthex brass heat-set
    insert bosses + solid upper clamping ledge for the Lower Brand Rail Shoe.
    """
    z_top = -0.25   # 0.25 mm clearance beneath Base Tray bottom face (Z = 0.0)
    z_split = -14.0
    upper_h = z_top - z_split  # 13.75 mm

    body = (
        cq.Workplane("XY")
        .workplane(offset=z_split)
        .center(0.0, 0.0)
        .box(spec.deck_len_mm, spec.deck_width_mm, upper_h, centered=(True, True, False))
        .edges("|Z").fillet(3.5)
    )

    # Straight-down vertical drop-in collar (65.2 x 45.2 mm -> 0.40 mm clearance inside compact 66x46 Base bay!)
    # + 4x deep tapered alignment guide pins (±27, ±17) + asymmetric keys
    neck = (
        cq.Workplane("XY")
        .workplane(offset=z_top - 0.2)
        .center(0.0, 0.0)
        .box(65.2, 45.2, 4.1, centered=(True, True, False))
    )
    for gx in (-27.0, 27.0):
        for gy in (-17.0, 17.0):
            gpin = (
                cq.Workplane("XY")
                .workplane(offset=2.8)
                .center(gx, gy)
                .circle(2.25)
                .extrude(3.0)  # tip at Z=5.8, loft to 6.4, socket bore ends at 6.7 -> 0.3 mm gap
                .faces(">Z")
                .workplane()
                .circle(2.25)
                .workplane(offset=0.60)
                .circle(1.40)
                .loft(combine=True)
            )
            neck = neck.union(gpin)

    key_top = cq.Workplane("XY").workplane(offset=2.8).center(0.0, 17.0).box(36.0, 3.6, 2.0, centered=(True, True, False))
    key_bot = cq.Workplane("XY").workplane(offset=2.8).center(0.0, -16.2).box(36.0, 5.4, 2.0, centered=(True, True, False))
    body = body.union(neck).union(key_top).union(key_bot)

    # Dual +/-X PASSIVE RECESSED CATCH NOTCHES ONLY (zero springs or moving latches on adapters!)
    # Base Tray click-hooks project to |X|=30.6..38.5, Y=-5.5..+4.5, Z=0.90..2.30 -> 0.0 mm^3 clash!
    for sign in (-1.0, 1.0):
        catch_notch = (
            cq.Workplane("XY")
            .workplane(offset=0.55)
            .center(sign * 31.6, -0.5)
            .box(3.2, 13.0, 2.10, centered=(True, True, False))
        )
        body = body.cut(catch_notch)

    # Internal Smart-Edge Adapter PCB Cavity (fits 60-64 x 38-42 mm STM32G031 PCBs cleanly!)
    # PCB top face at Z=-2.9 (was -10.25). Cavity 67 x 44.5 from Z=-14.5 to -2.6.
    # Above that 62.6 x 42.6 up to Z=2.5 for top parts, but keep >=1.2 mm wall behind latch notches.
    pcb_bay = (
        cq.Workplane("XY")
        .workplane(offset=z_split - 0.5)
        .center(0.0, 0.0)
        .box(67.0, 44.5, 11.9, centered=(True, True, False))  # Z -14.5 .. -2.6
    )
    # Upper cavity for top parts: 62.6 x 42.6 from Z=-2.6 to Z=2.5.
    # Neck top stays 3.65, notch walls >=1.2, bosses extend to neck top.
    # Tall parts (L1 5.2 mm, JST-XH 5.9 mm) that exceed Z=2.5 get local pockets cut above.
    top_cav_low = (
        cq.Workplane("XY")
        .workplane(offset=-2.6)
        .center(0.0, 0.0)
        .box(62.6, 42.6, 5.1, centered=(True, True, False))  # Z -2.6 .. 2.5
    )
    # No wide tall extensions — local pockets for tall parts are cut below from envelopes.
    v_dock18_thru = (
        cq.Workplane("XY")
        .workplane(offset=z_split)
        .center(0.0, 0.0)
        .box(26.0, 9.0, 20.0, centered=(True, True, False))
    )
    body = body.cut(pcb_bay).cut(top_cav_low).cut(v_dock18_thru)

    # 4x Rigid M2.5 Adapter PCB Standoff Bosses (Z = -2.9 .. 3.65 mm, through the cavity to neck top)
    # Hole positions per board_envelopes.json: +/-26.2,+/-15.2 for 60x38; +/-28.2,+/-17.2 for 64x42.
    # Use the actual board outline from envelopes, not deck_len_mm (Milwaukee has
    # deck_len_mm=98 but a 60x38 board).
    env_path = ROOT / "mechanical" / "cad" / "board_envelopes.json"
    board_key = spec.slug.replace("adapter_", "")
    _bx_pitch, _by_pitch = 26.2, 15.2  # default for 60x38
    if env_path.exists():
        _env = json.loads(env_path.read_text())
        _board = _env["boards"].get(board_key)
        if _board is not None:
            _w = _board["outline"]["width"]
            if _w >= 63.0:  # 64x42 boards (HiKOKI/DeWalt)
                _bx_pitch, _by_pitch = 28.2, 17.2
    bx_pitch, by_pitch = _bx_pitch, _by_pitch
    for sx in (-bx_pitch, bx_pitch):
        for sy in (-by_pitch, by_pitch):
            boss = (
                cq.Workplane("XY")
                .workplane(offset=-2.9)
                .center(sx, sy)
                .circle(3.0)
                .extrude(6.55)  # boss from Z=-2.9 to Z=3.65 (neck top)
            )
            bore = (
                cq.Workplane("XY")
                .workplane(offset=-3.2)
                .center(sx, sy)
                .circle(1.025)  # pilot dia 2.05 for M2.5 thread-forming
                .extrude(6.0)  # 6 mm deep
            )
            body = body.union(boss).cut(bore)

    # 4x Heavy M3 Brass Heat-Set Insert Clamping Bosses (X=+/-36, Y=+/-24) -> bolts Upper <-> Lower Shoe!
    for bx, by in CLAMP_BOLTS:
        insert_bore = (
            cq.Workplane("XY")
            .workplane(offset=z_split - 0.2)
            .center(bx, by)
            .circle(2.05)  # Ruthex M3x5.7 heat-set insert bore (Ø4.1 mm)
            .extrude(7.5)
        )
        body = body.cut(insert_bore)

    # Local pockets for tall top-side parts (L1, JST-XH) that exceed the cavity top (Z=2.5).
    # Each part gets a local pocket from Z=2.5 to its top + 0.4 mm clearance, sized to the part bbox + 0.3 mm.
    # This keeps notch walls and boss connections intact.
    env_path = ROOT / "mechanical" / "cad" / "board_envelopes.json"
    if env_path.exists():
        env = json.loads(env_path.read_text())
        board_key = spec.slug.replace("adapter_", "")
        board = env["boards"].get(board_key)
        if board is not None:
            cav_top = 2.5
            pcb_top_z = -2.9
            pcb_t = 1.6
            for part in board["parts"]:
                if part["side"] != "top":
                    continue
                part_top_z = pcb_top_z + pcb_t + part["height"]
                if part_top_z <= cav_top + 0.1:
                    continue  # fits in the main cavity
                # Local pocket from Z=cav_top to Z=part_top + 0.4, sized to part bbox + 0.3 mm.
                px0 = part["x0"] - 0.3
                px1 = part["x1"] + 0.3
                py0 = part["y0"] - 0.3
                py1 = part["y1"] + 0.3
                pz0 = cav_top
                pz1 = part_top_z + 0.4
                pocket = (
                    cq.Workplane("XY")
                    .box(px1 - px0, py1 - py0, pz1 - pz0, centered=False)
                    .translate((px0, py0, pz0))
                )
                body = body.cut(pocket)

    return body


def build_adapter_lower(spec: AdapterSpec) -> cq.Workplane:
    """Part B: Hardened Lower Brand Battery Rail Shoe & OEM Terminal Block Clamp (Z = -29.0 .. -14.25 mm).

    Bolts up into Upper Dock Carrier via 4x countersunk M3 screws (0.25 mm FDM split clearance at Z=-14.25),
    traps the OEM terminal block between solid 4.0 mm plastic backstop walls (zero load on PCB!),
    and exposes a wire-routing tunnel for flexible 14AWG power + JST-XH signal pigtails.
    """
    z_top = -14.25   # 0.25 mm clearance below Upper Carrier split face (Z = -14.0)
    shoe_h = 8.25
    z_bot = z_top - shoe_h  # -22.50 mm

    shoe = (
        cq.Workplane("XY")
        .workplane(offset=z_top - shoe_h)
        .center(0.0, 0.0)
        .box(spec.deck_len_mm, spec.deck_width_mm, shoe_h, centered=(True, True, False))
        .edges("|Z").fillet(3.5)
    )

    # Heavy 4.0 mm solid plastic clamping perimeter around OEM Terminal Block Pocket!
    # Upper recess seats the OEM block shoulder; lower through-slot exposes the blades to the battery;
    # solid 4.0 mm rear & front backstop walls absorb 100% of battery slam / pull-out shear!
    block_seat = (
        cq.Workplane("XY")
        .workplane(offset=z_top - 4.0)
        .center(spec.pocket_x_mm, 0.0)
        .box(spec.pocket_l_mm + 3.0, spec.pocket_w_mm + 3.0, 4.5, centered=(True, True, False))
    )
    blade_thru = (
        cq.Workplane("XY")
        .workplane(offset=z_bot - 1.5)
        .center(spec.pocket_x_mm, 0.0)
        .box(spec.pocket_l_mm, spec.pocket_w_mm, shoe_h + 2.0, centered=(True, True, False))
    )
    # Dedicated flexible 14AWG + JST-XH pigtail harness tunnel w/ stepped labyrinth baffle against metal swarf
    wire_tunnel = (
        cq.Workplane("XY")
        .workplane(offset=z_top - 3.5)
        .center(-2.0, 0.0)
        .box(22.0, min(spec.pocket_w_mm - 4.0, 34.0), 4.0, centered=(True, True, False))
    )
    shoe = shoe.cut(block_seat).cut(blade_thru).cut(wire_tunnel)
    # Stepped 2-bend Z-labyrinth swarf baffles fused into BOTH +/-Y walls of the lower shoe!
    baffle_w = min(spec.pocket_w_mm + 4.0, spec.deck_width_mm - 6.0)
    baffle_floor = (
        cq.Workplane("XY")
        .workplane(offset=z_top - 3.6)
        .center(-9.0, 0.0)
        .box(2.0, baffle_w, 1.7, centered=(True, True, False))
    )
    baffle_roof = (
        cq.Workplane("XY")
        .workplane(offset=z_top - 1.4)
        .center(-2.5, 0.0)
        .box(2.0, baffle_w, 1.4, centered=(True, True, False))
    )
    shoe = shoe.union(baffle_floor).union(baffle_roof)

    # Brand-Specific Researched Slide-Rail / Bayonet Interface on Bottom Face (-Z)!
    rail_len = spec.deck_len_mm - 12.0
    if spec.rail_style == "dyson_bayonet":
        # Dedicated Dyson V7/V8 reinforced bayonet collar (33x36 mm bore inside 46x48 mm sleeve)
        collar = (
            cq.Workplane("XY")
            .workplane(offset=z_bot - 16.0)
            .center(0.0, 0.0)
            .box(46.0, 48.0, 16.5, centered=(True, True, False))
            .edges("|Z").fillet(4.0)
        )
        bore = (
            cq.Workplane("XY")
            .workplane(offset=z_bot - 16.5)
            .center(0.0, 0.0)
            .box(33.0, 36.0, 17.0, centered=(True, True, False))
            .edges("|Z").fillet(2.5)
        )
        # Positive Dyson V7/V8 rear bayonet latch window
        latch_win = (
            cq.Workplane("XY")
            .workplane(offset=z_bot - 11.0)
            .center(21.5, 0.0)
            .box(8.0, 12.0, 5.5, centered=(True, True, False))
        )
        shoe = shoe.union(collar).cut(bore).cut(latch_win)

    elif spec.rail_style == "female_c":
        # DeWalt 20V MAX XR / 60V FlexVolt INVERTED FEMALE C-CHANNEL RAILS (inward-facing lips!)
        # Slot opening between inward lips = 40.6 mm, outer channel = 46.6 mm, channel depth = 2.9 mm, lip = 3.1 mm
        wall_t = 5.0
        drop_h = spec.rail_gap_mm + spec.rail_tongue_mm  # 6.0 mm
        for sign in (-1.0, 1.0):
            outer_wall = (
                cq.Workplane("XY")
                .workplane(offset=z_bot - drop_h)
                .center(0.0, sign * (spec.rail_outer_mm / 2.0 + wall_t / 2.0))
                .box(rail_len, wall_t, drop_h + 0.5, centered=(True, True, False))
            )
            lip_w = (spec.rail_outer_mm - spec.rail_inner_mm) / 2.0 + wall_t  # 3.0 + 5.0 = 8.0 mm
            lip_y = sign * (spec.rail_inner_mm / 2.0 + lip_w / 2.0)
            inward_lip = (
                cq.Workplane("XY")
                .workplane(offset=z_bot - drop_h)
                .center(0.0, lip_y)
                .box(rail_len, lip_w, spec.rail_tongue_mm, centered=(True, True, False))
            )
            shoe = shoe.union(outer_wall).union(inward_lip)
        # Positive 3.5 mm rear battery spring-latch catch pocket + rear travel stop!
        latch_pkt = (
            cq.Workplane("XY")
            .workplane(offset=z_bot - 0.2)
            .center(24.0, 0.0)
            .box(10.0, 14.0, 3.8, centered=(True, True, False))
        )
        rear_stop = (
            cq.Workplane("XY")
            .workplane(offset=z_bot - drop_h)
            .center(rail_len / 2.0 - 2.0, 0.0)
            .box(4.0, spec.rail_outer_mm + 2.0 * wall_t, drop_h + 0.5, centered=(True, True, False))
        )
        # Center relief in rear stop so DeWalt terminals / FlexVolt switch never bind
        stop_relief = (
            cq.Workplane("XY")
            .workplane(offset=z_bot - drop_h - 0.5)
            .center(rail_len / 2.0 - 2.0, 0.0)
            .box(5.0, 22.0, drop_h + 1.0, centered=(True, True, False))
        )
        shoe = shoe.union(rear_stop).cut(stop_relief).cut(latch_pkt)

    else:
        # Makita LXT (50.4/43.4), Milwaukee M18 (54.4/46.9), HiKOKI MV (52.0/45.0) — MALE OUTWARD T-RAILS
        drop_h = spec.rail_gap_mm + spec.rail_tongue_mm
        stem_t = 3.2  # Rigid 3.2 mm stem keeps full 37-40 mm clear center bay for ALL blades!
        overhang = (spec.rail_outer_mm - spec.rail_inner_mm) / 2.0
        for sign in (-1.0, 1.0):
            stem_y = sign * (spec.rail_inner_mm / 2.0 - stem_t / 2.0)
            rail_stem = (
                cq.Workplane("XY")
                .workplane(offset=z_bot - drop_h)
                .center(0.0, stem_y)
                .box(rail_len, stem_t, drop_h + 0.5, centered=(True, True, False))
            )
            lip_w = stem_t + overhang
            lip_y = sign * (spec.rail_outer_mm / 2.0 - lip_w / 2.0)
            rail_lip = (
                cq.Workplane("XY")
                .workplane(offset=z_bot - drop_h)
                .center(0.0, lip_y)
                .box(rail_len, lip_w, spec.rail_tongue_mm, centered=(True, True, False))
            )
            shoe = shoe.union(rail_stem).union(rail_lip)
        # Positive battery spring-latch catch pocket on bottom deck
        latch_pkt = (
            cq.Workplane("XY")
            .workplane(offset=z_bot - 0.2)
            .center(22.0, 0.0)
            .box(10.0, 14.0, 3.6, centered=(True, True, False))
        )
        shoe = shoe.cut(latch_pkt)
        if spec.has_rear_stop:
            rear_stop = (
                cq.Workplane("XY")
                .workplane(offset=z_bot - drop_h)
                .center(rail_len / 2.0 - 2.0, 0.0)
                .box(4.0, spec.rail_inner_mm, drop_h + 0.5, centered=(True, True, False))
            )
            shoe = shoe.union(rear_stop)

    # DeWalt 60V FlexVolt Downward Mechanical Interlock Boss (depresses pack slide-switch BEFORE C1-C3 mate!)
    if spec.has_flexvolt_interlock:
        fv_boss = (
            cq.Workplane("XY")
            .workplane(offset=z_bot - 8.5)
            .center(4.0, 0.0)
            .box(8.0, 6.0, 9.0, centered=(True, True, False))
        )
        cradle = (
            cq.Workplane("XY")
            .workplane(offset=FV_FACE_Z - 0.5)
            .center(FV_X + FV_BODY_DX, 0.0)
            .box(FV_BODY[0] + 4.4, FV_BODY[1] + 4.4, FV_BODY[2] + 0.5, centered=(True, True, False))
        )
        seat = (
            cq.Workplane("XY")
            .workplane(offset=FV_FACE_Z)
            .center(FV_X + FV_BODY_DX, 0.0)
            .box(FV_BODY[0] + 0.4, FV_BODY[1] + 0.4, 12.0, centered=(True, True, False))
        )
        shoe = shoe.union(fv_boss).union(cradle).cut(seat)
        for z0, z1, r in ((FV_LIP_Z, FV_FACE_Z + 0.1, 2.2), (FV_BOSS_Z - 0.5, FV_LIP_Z + 0.1, 1.7)):
            shoe = shoe.cut(cq.Workplane("XY").workplane(offset=z0).center(FV_X, 0.0).circle(r).extrude(z1 - z0))
        for hole_dx in FV_HOLES_DX:
            shoe = shoe.cut(
                cq.Workplane("XZ").workplane(offset=-10.0).center(FV_X + hole_dx, FV_FACE_Z + FV_AXIS).circle(1.05).extrude(20.0)
            )

    # 4x Countersunk M3 Clamping Thru-Bolt Holes (X=+/-36, Y=+/-24) bolting up into Upper Carrier's M3 inserts!
    for bx, by in CLAMP_BOLTS:
        thru = (
            cq.Workplane("XY")
            .workplane(offset=z_bot - 1.0)
            .center(bx, by)
            .circle(1.70)  # Ø3.4 mm M3 clearance hole
            .extrude(shoe_h + 2.0)
        )
        cbore = (
            cq.Workplane("XY")
            .workplane(offset=z_bot - 1.0)
            .center(bx, by)
            .circle(3.15)  # Ø6.3 mm M3 SHCS counterbore
            .extrude(4.2)
        )
        shoe = shoe.cut(thru).cut(cbore)

    return shoe


def build_adapter_parts(spec: AdapterSpec) -> tuple[cq.Workplane, cq.Workplane]:
    """Return the hardened 2-piece bolted adapter cartridge: (upper_dock_carrier, lower_rail_shoe)."""
    return build_adapter_upper(spec), build_adapter_lower(spec)


def build_adapter(spec: AdapterSpec) -> cq.Workplane:
    """Return unified preview solid of Upper + Lower halves fused across the 0.25 mm clamp seam."""
    upper, lower = build_adapter_parts(spec)
    bridge = (
        cq.Workplane("XY")
        .workplane(offset=-14.5)
        .center(0.0, 0.0)
        .box(spec.deck_len_mm - 2.0, spec.deck_width_mm - 2.0, 0.8, centered=(True, True, False))
        .edges("|Z").fillet(3.0)
    )
    # Keep PCB bay & terminal pocket unobstructed in fused preview
    bay_clear = cq.Workplane("XY").workplane(offset=-14.6).center(0.0, 0.0).box(72.0, 46.0, 1.0, centered=(True, True, False))
    return upper.union(lower).union(bridge.cut(bay_clear))


def build_reference_battery_pack() -> cq.Workplane:
    """Reference cordless power-tool battery pack solid (118 x 78 x 64 mm) for vertical-stack assembly views."""
    pack = (
        cq.Workplane("XY")
        .workplane(offset=-92.0)
        .center(0.0, 0.0)
        .box(118.0, 78.0, 62.0, centered=(True, True, False))
        .edges("|Z").fillet(5.0)
    )
    deck = (
        cq.Workplane("XY")
        .workplane(offset=-30.5)
        .center(0.0, 0.0)
        .box(86.0, 56.0, 7.5, centered=(True, True, False))
        .edges("|Z").fillet(2.0)
    )
    return pack.union(deck)


def build_flexvolt_push_rod() -> cq.Workplane:
    """Push rod at rest: dia 4 head on the boss lip, dia 3 stem FV_REACH proud of the boss.

    FV_REACH is an estimate: check it on a real 60 V and a real 20 V pack and reprint the rod if needed.
    """
    stem = cq.Workplane("XY").workplane(offset=FV_BOSS_Z - FV_REACH).center(FV_X, 0.0).circle(1.5).extrude(FV_LIP_Z - FV_BOSS_Z + FV_REACH)
    head = cq.Workplane("XY").workplane(offset=FV_LIP_Z).center(FV_X, 0.0).circle(2.0).extrude(FV_HEAD)
    return stem.union(head)


def build_flexvolt_spring_cap() -> cq.Workplane:
    """Disc between the spring and the switch plunger, at rest."""
    return cq.Workplane("XY").workplane(offset=FV_LIP_Z + FV_HEAD + FV_SPRING_L).center(FV_X, 0.0).circle(2.0).extrude(FV_CAP)


def export_all_adapters() -> list[Path]:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    REL_DIR.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for spec in ADAPTER_SPECS:
        upper, lower = build_adapter_parts(spec)
        fused = build_adapter(spec)
        for suffix, wp in (("", fused), ("_upper", upper), ("_lower", lower)):
            step_p = OUT_DIR / f"{spec.slug}{suffix}.step"
            cq.exporters.export(wp, str(step_p))
            cq.exporters.export(wp, str(REL_DIR / f"{spec.slug}{suffix}.step"))
            cq.exporters.export(wp, str(REL_DIR / f"{spec.slug}{suffix}.stl"))
            written.append(step_p)
    for name, wp in (("dewalt_flexvolt_push_rod", build_flexvolt_push_rod()), ("dewalt_flexvolt_spring_cap", build_flexvolt_spring_cap())):
        for ext in (".step", ".stl"):
            cq.exporters.export(wp, str(OUT_DIR / f"{name}{ext}"))
            cq.exporters.export(wp, str(REL_DIR / f"{name}{ext}"))
        written.append(OUT_DIR / f"{name}.step")
    print(f"Exported {len(ADAPTER_SPECS)} Hardened 2-Piece Bolted Brand Cartridges ({len(written)} STEPs) to {OUT_DIR}")
    return written


if __name__ == "__main__":
    export_all_adapters()
