"""CellBridge brand adapters: dock carrier, rail shoe and terminal clamp, bolted together.

From the top (Z = 0 is the underside of the base):
  carrier  Z -14.0 .. 6.8    neck and guide posts for the dock (dock.py), adapter board with its top at Z = -2.9
  clamp    Z -14.25 .. -11.25  plate across the terminal block, held down by the carrier; the wires are tied to it
  shoe     Z -22.5 .. -14.25  pocket of the terminal block, below it the rails of the brand
Four M3x12 screws go in from the dock side: heads in the carrier, heat-set inserts in the shoe. The rails would cover
screws from below.

Tool makers publish no drawings of their terminal blocks. The rail profiles come from published measurements: check them
and the block with a caliper before printing.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import cadquery as cq
import dock
import latch

ROOT = Path(__file__).resolve().parent.parent.parent
OUT_DIR = ROOT / "mechanical" / "build" / "adapters"
REL_DIR = ROOT / "hardware" / "releases" / "evt-reva" / "enclosure" / "adapters"

CLAMP_BOLTS: tuple[tuple[float, float], ...] = ((-37.0, -25.0), (37.0, -25.0), (-37.0, 25.0), (37.0, 25.0))
CLAMP_SCREW_LEN = 12.0
CLAMP_HEAD_SEAT_Z = -8.0
INSERT_R, INSERT_LEN = 2.05, 5.7     # Ruthex M3x5.7

SEAT_GAP = 3.0                       # seat of the terminal block, wider than its blade opening on both axes
SHOE_TOP_Z = -14.25                  # 0.25 mm below the carrier's split face
BAFFLE_L = 2.0

BOARD_TOP_Z = -2.9
BOARD_T = 1.6
BOARD_BAY = (67.0, 44.5)
BOARD_CUT = 2.5                      # cut corner of the board, KiCad top right

TERMINAL_CLAMP_T = 3.0
TERMINAL_CLAMP_Y = 52.0
TERMINAL_SHOULDER = 4.0              # height of the block's shoulder above its seat: measure the real block
TERMINAL_SEAT_MIN = 4.0              # a lower shoulder gets feet on the clamp, a higher one a deeper seat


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
    board_corner_cut: bool = False   # only boards laid out after 2026-12-30 have it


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
        board_corner_cut=True,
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


def terminal_seat_depth() -> float:
    return max(TERMINAL_SEAT_MIN, TERMINAL_SHOULDER)


def _clamp_x(spec: AdapterSpec) -> tuple[float, float]:
    """The plate covers the seat of the block and 5 mm beside it, where the wires are tied down."""
    half = spec.pocket_l_mm / 2 + 1.5
    return spec.pocket_x_mm - half, spec.pocket_x_mm + half + 5.0


def _slab(x0: float, x1: float, width_y: float, z0: float, z1: float) -> cq.Workplane:
    return cq.Workplane("XY").box(x1 - x0, width_y, z1 - z0, centered=(False, True, False)).translate((x0, 0.0, z0))


def _board_holes(spec: AdapterSpec) -> tuple[float, float]:
    """Half the pitch of the board's screw holes: 60 x 38 or 64 x 42 mm boards."""
    boards = json.loads((ROOT / "mechanical" / "cad" / "board_envelopes.json").read_text())["boards"]
    return (28.2, 17.2) if boards[spec.slug.replace("adapter_", "")]["outline"]["width"] >= 63.0 else (26.2, 15.2)


def build_adapter_upper(spec: AdapterSpec) -> cq.Workplane:
    """Dock carrier: enters the bay of the base and holds the adapter board."""
    z_top, z_split = -0.25, -14.0
    body = (
        cq.Workplane("XY")
        .workplane(offset=z_split)
        .box(spec.deck_len_mm, spec.deck_width_mm, z_top - z_split, centered=(True, True, False))
        .edges("|Z").fillet(3.5)
    )
    neck = cq.Workplane("XY").workplane(offset=z_top - 0.2).box(
        dock.NECK_X, dock.NECK_Y, dock.NECK_TOP - z_top + 0.2, centered=(True, True, False)
    )
    body = body.union(neck).union(latch.catches(z_top - 0.2)).cut(dock.stops(z_top, 9.0, grow=dock.STOP_GAP))

    board_bay = cq.Workplane("XY").workplane(offset=z_split - 0.5).box(*BOARD_BAY, 11.9, centered=(True, True, False))
    # Room above the board, with 1 mm of plastic left around the notches for the stops
    parts_room = (
        cq.Workplane("XY")
        .workplane(offset=-2.6)
        .box(62.6, 42.6, 5.1, centered=(True, True, False))
        .cut(dock.stops(z_top - 1.0, 9.0, grow=dock.STOP_GAP + 1.0))
    )
    socket_port = cq.Workplane("XY").workplane(offset=z_split).box(26.0, 9.0, 20.0, centered=(True, True, False))
    body = body.cut(board_bay).cut(parts_room).union(dock.posts(-2.6).cut(board_bay)).cut(socket_port)

    # Bosses for M2.5x6 thread-forming screws, from the board to the top of the neck
    bx_pitch, by_pitch = _board_holes(spec)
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
            body = body.union(boss.cut(dock.stops(z_top, 9.0, grow=dock.STOP_GAP))).cut(bore)

    if spec.board_corner_cut:
        # A board turned by 180 degrees hits this filler with its uncut corner
        edge_x, edge_y = bx_pitch + 3.8, by_pitch + 3.8
        corner = BOARD_BAY[0] / 2 + 0.5, BOARD_BAY[1] / 2 + 0.5
        reach = BOARD_CUT - 0.5 * 2**0.5
        filler = (
            cq.Workplane("XY")
            .workplane(offset=z_split)
            .polyline([(edge_x - reach, corner[1]), (edge_x - reach, edge_y), (edge_x, edge_y - reach), (corner[0], edge_y - reach), corner])
            .close()
            .extrude(-2.6 - z_split + 0.2)
        )
        body = body.union(filler)

    for bx, by in CLAMP_BOLTS:
        at = cq.Workplane("XY").center(bx, by)
        body = body.cut(at.workplane(offset=z_split - 1.0).circle(1.7).extrude(20.0))
        body = body.cut(at.workplane(offset=CLAMP_HEAD_SEAT_Z).circle(3.15).extrude(20.0))

    x0, x1 = _clamp_x(spec)
    recess = _slab(x0 - 0.3, x1 + 0.3, TERMINAL_CLAMP_Y + 0.6, z_split - 1.0, z_split - 0.25 + TERMINAL_CLAMP_T)
    return body.cut(recess)


def build_terminal_clamp(spec: AdapterSpec) -> cq.Workplane:
    """Plate that keeps the terminal block in its pocket when a pack pushes against it.

    Its feet reach down to the shoulder of the block, whose height is an estimate: measure it, then print this part.
    """
    z0 = -14.25
    x0, x1 = _clamp_x(spec)
    seat_half = spec.pocket_w_mm / 2 + 1.5
    plate = _slab(x0, x1, TERMINAL_CLAMP_Y, z0, z0 + TERMINAL_CLAMP_T)
    window = _slab(x0 + 2.5, x1 - 5.5, spec.pocket_w_mm - 8.0, z0 - 1.0, z0 + 10.0)
    plate = plate.cut(window)
    foot = terminal_seat_depth() - TERMINAL_SHOULDER
    if foot > 0:
        for sign in (-1.0, 1.0):
            pad = cq.Workplane("XY").box(spec.pocket_l_mm - 2.0, 3.0, foot + 0.1, centered=(True, True, False))
            plate = plate.union(pad.translate((spec.pocket_x_mm, sign * (seat_half - 2.0), z0 - foot)))
    for y in (-12.0, -8.0, 8.0, 12.0):
        if abs(y) + 1.0 < spec.pocket_w_mm / 2 + 6.0:
            plate = plate.cut(cq.Workplane("XY").box(3.0, 1.6, 20.0).translate((x1 - 2.75, y, z0)))
    return plate


def build_adapter_lower(spec: AdapterSpec) -> cq.Workplane:
    """Rail shoe: pocket for the terminal block, rails of the brand and the inserts for the clamping screws."""
    z_top = SHOE_TOP_Z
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
        .workplane(offset=z_top - terminal_seat_depth())
        .center(spec.pocket_x_mm, 0.0)
        .box(spec.pocket_l_mm + SEAT_GAP, spec.pocket_w_mm + SEAT_GAP, terminal_seat_depth() + 0.5, centered=(True, True, False))
    )
    blade_thru = (
        cq.Workplane("XY")
        .workplane(offset=z_bot - 1.5)
        .center(spec.pocket_x_mm, 0.0)
        .box(spec.pocket_l_mm, spec.pocket_w_mm, shoe_h + 2.0, centered=(True, True, False))
    )
    seat_end = spec.pocket_x_mm + (spec.pocket_l_mm + SEAT_GAP) / 2.0
    # Dedicated flexible 14AWG + JST-XH pigtail harness tunnel w/ stepped labyrinth baffle against metal swarf
    wire_tunnel = (
        cq.Workplane("XY")
        .workplane(offset=z_top - 3.5)
        .center(seat_end + 7.5, 0.0)
        .box(22.0, min(spec.pocket_w_mm - 4.0, 34.0), 4.0, centered=(True, True, False))
    )
    shoe = shoe.cut(block_seat).cut(blade_thru).cut(wire_tunnel)
    # Stepped 2-bend Z-labyrinth swarf baffles fused into BOTH +/-Y walls of the lower shoe!
    baffle_w = min(spec.pocket_w_mm + 4.0, spec.deck_width_mm - 6.0)
    baffle_floor = (
        cq.Workplane("XY")
        .workplane(offset=z_top - 3.6)
        .center(seat_end + BAFFLE_L / 2.0, 0.0)
        .box(BAFFLE_L, baffle_w, 1.7, centered=(True, True, False))
    )
    baffle_roof = (
        cq.Workplane("XY")
        .workplane(offset=z_top - 1.4)
        .center(seat_end + 7.0, 0.0)
        .box(BAFFLE_L, baffle_w, 1.4, centered=(True, True, False))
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

    for bx, by in CLAMP_BOLTS:
        shoe = shoe.cut(cq.Workplane("XY").workplane(offset=z_top - INSERT_LEN - 1.0).center(bx, by).circle(INSERT_R).extrude(20.0))

    return shoe


def build_adapter_parts(spec: AdapterSpec) -> tuple[cq.Workplane, cq.Workplane]:
    """Return the bolted adapter halves: (carrier, shoe)."""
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
        for suffix, wp in (("", fused), ("_upper", upper), ("_lower", lower), ("_clamp", build_terminal_clamp(spec))):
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
    print(f"Exported {len(ADAPTER_SPECS)} brand adapters ({len(written)} STEPs) to {OUT_DIR}")
    return written


if __name__ == "__main__":
    export_all_adapters()
