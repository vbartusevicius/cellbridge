"""CellBridge brand adapters: dock carrier, rail shoe and tab clamp, bolted together.

From the top (Z = 0 is the underside of the base):
  carrier  Z -14.0 .. 6.8     neck and guide posts for the dock (dock.py), adapter board with its top at Z = -2.9
  clamp    Z -16.6 .. -11.25  frame with a rib across the tabs, held down by the carrier; the wires are tied to it
  shoe     Z -14.25 .. -37    deck with the tabs, below it a channel whose two lips reach under the rails of the pack
Four M3x12 screws go in from the dock side: heads in the carrier, heat-set inserts in the shoe.

A pack enters from +X and stops at `stop_x_mm`. Its sizes are given as d = distance from that stop towards +X, and
half widths. They come from published adapters and photos, not from the makers: docs/pack-measurements.md lists the
sources and what to measure. Print the fit piece first.
"""

from __future__ import annotations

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

SHOE_TOP_Z = -14.25                  # 0.25 mm below the carrier's split face
CEILING_Z = -22.5                    # the top of the pack slides along it

BOARD_TOP_Z = -2.9
BOARD_T = 1.6
BOARD_BAY = (67.0, 44.5)
BOARD_HOLES = (26.2, 15.2)          # half the pitch of the screw holes
BOARD_CUT = 2.5                      # cut corner of the board, KiCad top right

# TE 62409-1, customer drawing C-62409 rev S
TAB_T = 0.8
TAB_BLADE = (6.35, 7.92)             # width, length up to the shoulder
TAB_BODY = (7.50, 4.70)
TAB_LEG = (1.27, 3.18)
TAB_LEG_PITCH = 5.08

TAB_LEDGE = 0.8                      # plastic under the shoulder: the blade reaches 7.1 mm into the pack
TAB_SLOT_T = 1.1
TAB_BLADE_SLOT, TAB_BODY_SLOT = 6.5, 8.0
TAB_BODY_TOP_Z = CEILING_Z + TAB_LEDGE + TAB_BODY[1]
TAB_WELL_X, TAB_WELL_Y = 6.6, 3.3    # room for the soldered wires around the legs, half sizes

CLAMP_T = 3.0
CLAMP_Y = 52.0
CLAMP_RIB_W = 2.0                    # passes between the legs of a tab
CLAMP_RIB_GAP = 0.4                  # the body's height tolerance
TIE_GROOVE = 1.5                     # depth of the groove for the strap of a cable tie
FIT_PIECE_SKIN = 2.0

# TE 160923-2, customer drawing C-160923 rev B2 and its 3D model: a crimped tab that lies along X with its blade on edge
FRONT_TAB_LEN = 22.97                # with the stubs of its carrier strip
FRONT_TAB_BLADE = (12.7, 2.8, 0.84)  # tip to shoulder, height, thickness
FRONT_TAB_SHOULDER = (0.6, 3.82, 0.4)
FRONT_TAB_NECK = 2.3                 # height
FRONT_TAB_BARREL = (2.8, 3.06, 2.74)  # starts this far behind the shoulder's front; height, thickness before crimping
FRONT_TAB_LANCE = (4.4, 1.3, 0.97)   # length in front of the shoulder, height, how far it stands out

FRONT_TAB_WALL = 6.4                 # stop wall around the blade; the rest of the blade reaches into the pack
FRONT_TAB_DEPTH = 8.0                # from the top of the pack to the middle of the blade
FRONT_BLOCK_DEPTH = 10.6             # the base of the pack starts at 10.8 and reaches out below this block
FRONT_BLOCK_SKIN = 1.5
FRONT_POCKET_LEN = 24.5
FRONT_FOOT_LEN = 7.6

Outline = tuple[tuple[float, float], ...]


@dataclass(frozen=True)
class Tab:
    name: str
    d_mm: float
    y_mm: float
    ledge_mm: float = TAB_LEDGE      # a higher seat lets less of the blade into the pack

    @property
    def body_top_z(self) -> float:
        return CEILING_Z + self.ledge_mm + TAB_BODY[1]


@dataclass(frozen=True)
class FrontTab:
    """Reaches a contact through the stop wall, from the front of the pack."""

    name: str
    y_mm: float
    side: float                      # +1.0 or -1.0: its crimp barrel and lance face this way in Y

    def y_range(self, plain_mm: float, barrel_mm: float) -> tuple[float, float]:
        """Y range that reaches this far from the middle of the blade, on its plain side and on the barrel's side."""
        low, high = sorted((self.y_mm - self.side * plain_mm, self.y_mm + self.side * barrel_mm))
        return low, high


@dataclass(frozen=True)
class SignalPlug:
    """Yellow plug with six wires: a bar across the pack with two arms that rest on a step in the deck."""

    d_mm: float = 17.1               # side of the bar that faces the stop
    y_mm: float = -3.45
    bar_mm: tuple[float, float] = (4.3, 19.8)
    arm_mm: tuple[float, float] = (6.5, 2.1)
    span_mm: float = 21.0
    step_w_mm: float = 1.0
    step_z_mm: float = 2.05
    shroud_mm: float = 9.1

    @property
    def end_mm(self) -> float:
        return self.d_mm + self.bar_mm[0] + self.arm_mm[0]


@dataclass(frozen=True)
class AdapterSpec:
    slug: str
    vendor: str
    deck_len_mm: float
    deck_width_mm: float
    stop_x_mm: float
    end_mm: float                    # the shoe ends here, in front of the raised back of the pack
    groove: Outline                  # half width of the room for the rails
    groove_depth_mm: float
    opening: Outline                 # half width between the lips
    lip_mm: float
    wall_end_mm: float
    stop_y_mm: tuple[float, float]
    stop_depth_mm: float
    tabs: tuple[Tab, ...]
    stop_len_mm: float = 8.0
    horn_mm: float = 0.0             # the pack's rails reach this far past the stop
    latch_pocket: Outline = ()       # d and depth of the pocket for the pack's latch
    latch_half_mm: float = 0.0
    hump: tuple[float, float] | None = None  # the pack rises from this d, at this slope
    plug: SignalPlug | None = None
    front_tabs: tuple[FrontTab, ...] = ()
    clamp_t_mm: float = CLAMP_T

    @property
    def drop_mm(self) -> float:
        return self.groove_depth_mm + self.lip_mm

    def x(self, d_mm: float) -> float:
        return self.stop_x_mm + d_mm


ADAPTER_SPECS: tuple[AdapterSpec, ...] = (
    AdapterSpec(
        slug="adapter_makita_lxt",
        vendor="Makita 18V LXT",
        deck_len_mm=94.0,
        deck_width_mm=70.0,
        stop_x_mm=-22.0,
        end_mm=69.0,
        groove=((0.0, 30.95), (69.0, 30.95)),
        groove_depth_mm=9.0,
        opening=((0.0, 27.3), (48.5, 27.3), (48.5, 30.95), (69.0, 30.95)),
        lip_mm=6.0,
        wall_end_mm=52.0,
        stop_y_mm=(0.0, 30.95),
        stop_depth_mm=12.0,
        tabs=(Tab("B-", 28.25, -19.3), Tab("B+", 28.25, 19.7)),
        latch_pocket=((52.0, 0.0), (60.0, 9.0), (65.0, 9.0), (65.0, 0.0)),
        latch_half_mm=18.5,
        hump=(60.0, 0.28),
        plug=SignalPlug(),
    ),
    AdapterSpec(
        slug="adapter_milwaukee_m18",
        vendor="Milwaukee M18",
        deck_len_mm=98.0,
        deck_width_mm=72.0,
        stop_x_mm=-12.0,
        end_mm=61.0,
        groove=((0.0, 23.75), (44.5, 23.75), (50.5, 28.1), (56.5, 28.1), (56.5, 23.6), (59.5, 23.6), (61.0, 25.0)),
        groove_depth_mm=8.25,
        opening=((0.0, 19.0), (42.0, 19.0), (42.0, 22.0), (50.5, 28.1), (56.5, 28.1), (56.5, 23.6), (59.5, 23.6), (61.0, 25.0)),
        lip_mm=6.25,
        wall_end_mm=61.0,
        stop_y_mm=(0.0, 23.75),
        stop_depth_mm=12.0,
        tabs=(Tab("B-", 16.4, -11.25), Tab("J2", 16.4, -5.63), Tab("J1", 16.4, 5.63), Tab("B+", 16.4, 11.25)),
    ),
    AdapterSpec(
        slug="adapter_hikoki_multivolt",
        vendor="HiKOKI 18V/36V MultiVolt",
        deck_len_mm=96.0,
        deck_width_mm=76.0,
        stop_x_mm=3.0,
        end_mm=41.0,
        groove=((0.0, 34.2), (41.0, 34.2)),
        groove_depth_mm=6.8,
        opening=((0.0, 29.0), (22.8, 29.0), (22.8, 32.7), (27.8, 32.7), (27.8, 29.0), (30.0, 29.0), (33.0, 32.0), (41.0, 32.0)),
        lip_mm=5.5,
        wall_end_mm=33.0,
        stop_y_mm=(0.0, 24.3),
        stop_depth_mm=8.0,
        horn_mm=26.0,
        tabs=(
            Tab("B-", 7.0, -15.4),
            Tab("LS", 7.0, -9.4),
            Tab("V", 7.0, -3.4),
            Tab("T", 7.0, 2.5),
            Tab("B+", 7.0, 16.4),
        ),
        hump=(35.0, 0.7),
    ),
    # Each inner slot of this pack holds two contacts, one above the other: TH/ID, C1/C2 and C3/C4. A long tab would join
    # C1 to C2 and short a cell. So the tabs for TH, C1 and C3 end above the plastic bar between the two contacts, and
    # C2 and C4 are reached from the front, below that bar. ID is not wired
    AdapterSpec(
        slug="adapter_dewalt_20v_60v",
        vendor="DeWalt 20V XR & 60V FlexVolt",
        deck_len_mm=100.0,
        deck_width_mm=74.0,
        stop_x_mm=-17.5,
        end_mm=67.5,
        groove=((0.0, 25.3), (67.5, 25.3)),
        groove_depth_mm=5.05,
        opening=((0.0, 18.9), (39.4, 18.9), (39.4, 31.0), (67.5, 31.0)),
        lip_mm=4.2,
        wall_end_mm=67.5,
        stop_y_mm=(0.0, 25.3),
        stop_depth_mm=9.5,
        tabs=(
            Tab("B-", 5.4, -11.15),
            Tab("C3", 5.4, -5.1, ledge_mm=4.92),
            Tab("C1", 5.4, 0.0, ledge_mm=4.92),
            Tab("TH", 5.4, 5.1, ledge_mm=4.92),
            Tab("B+", 5.4, 11.15),
        ),
        front_tabs=(FrontTab("C4", -5.1, -1.0), FrontTab("C2", 0.0, 1.0)),
        clamp_t_mm=5.0,
        latch_pocket=((51.0, 0.0), (56.0, 5.6), (60.3, 5.6), (60.3, 0.0)),
        latch_half_mm=12.5,
    ),
    AdapterSpec(
        slug="adapter_makita_xgt",
        vendor="Makita XGT 40V max",
        deck_len_mm=98.0,
        deck_width_mm=74.0,
        stop_x_mm=-27.0,
        end_mm=76.0,
        groove=((0.0, 32.6), (76.0, 32.6)),
        groove_depth_mm=8.9,
        opening=((0.0, 29.3), (53.0, 29.3), (53.0, 32.6), (76.0, 32.6)),
        lip_mm=6.0,
        wall_end_mm=60.0,
        stop_y_mm=(20.3, 32.6),
        stop_depth_mm=12.0,
        tabs=(Tab("B-", 22.0, -16.15), Tab("DS", 22.0, -5.3), Tab("TR", 37.2, -5.3), Tab("B+", 22.0, 16.15)),
        latch_pocket=((60.0, 0.0), (60.3, 7.5), (72.6, 7.5), (72.6, 0.0)),
        latch_half_mm=18.0,
        hump=(66.0, 0.4),
    ),
)


def _slab(x0: float, x1: float, width_y: float, z0: float, z1: float) -> cq.Workplane:
    return cq.Workplane("XY").box(x1 - x0, width_y, z1 - z0, centered=(False, True, False)).translate((x0, 0.0, z0))


def _block(x: tuple[float, float], y: tuple[float, float], z: tuple[float, float]) -> cq.Workplane:
    return _slab(*x, y[1] - y[0], *z).translate((0.0, (y[0] + y[1]) / 2, 0.0))


def _tab_rows(spec: AdapterSpec) -> list[float]:
    return sorted({spec.x(tab.d_mm) for tab in spec.tabs})


def _clamp_window(spec: AdapterSpec) -> tuple[float, float, float]:
    """X range and half width of the opening for the wires."""
    rows = _tab_rows(spec)
    x0, x1 = rows[0] - TAB_WELL_X, rows[-1] + TAB_WELL_X
    if spec.plug:
        x0 = min(x0, spec.x(spec.plug.d_mm) - 1.0)
    return x0, x1, max(abs(tab.y_mm) for tab in spec.tabs) + TAB_WELL_Y


def _clamp_x(spec: AdapterSpec) -> tuple[float, float]:
    x0, x1, _ = _clamp_window(spec)
    return x0 - 2.5, x1 + 5.5


def _cut_at_raised_tabs(body: cq.Workplane, spec: AdapterSpec, half_y: float, gap: float) -> cq.Workplane:
    """Leave room for tabs that stand higher in the deck than TAB_BODY_TOP_Z."""
    for tab in spec.tabs:
        if tab.ledge_mm > TAB_LEDGE:
            x = spec.x(tab.d_mm)
            body = body.cut(_block((x - 5.0, x + 5.0), (tab.y_mm - half_y, tab.y_mm + half_y), (-30.0, tab.body_top_z + gap)))
    return body


def _front_axis_z() -> float:
    return CEILING_Z - FRONT_TAB_DEPTH


def _front_block_y(spec: AdapterSpec) -> tuple[float, float]:
    edges = [y for tab in spec.front_tabs for y in tab.y_range(0.95, 2.4)]
    return min(edges) - FRONT_BLOCK_SKIN, max(edges) + FRONT_BLOCK_SKIN


def _front_wall_x(spec: AdapterSpec) -> float:
    return spec.stop_x_mm - FRONT_TAB_WALL


def _front_tab_room(spec: AdapterSpec) -> cq.Workplane:
    """Pockets, open at the top, with a slot through the stop wall for each blade."""
    room = cq.Workplane("XY")
    wall, z = _front_wall_x(spec), _front_axis_z()
    pocket_x = (wall - FRONT_POCKET_LEN, wall)
    blade_z = (z - 1.5, z + 1.5)
    for tab in spec.front_tabs:
        half = TAB_SLOT_T / 2
        room = room.union(_block(pocket_x, tab.y_range(0.95, 2.4), (z - 1.75, 0.0)))
        shoulder_x = (wall - FRONT_TAB_BLADE[0] - 1.5, wall)  # its way from where the tab is laid in
        room = room.union(_block(shoulder_x, tab.y_range(0.7, 0.7), (z - 2.0, 0.0)))
        room = room.union(_block((wall - 1.0, spec.stop_x_mm + 1.0), tab.y_range(half, half), blade_z))
        room = room.union(_block((wall - 1.0, wall + FRONT_TAB_LANCE[0] + 0.3), tab.y_range(half, 1.7), (z - 0.9, z + 0.9)))
    return room


def _front_feet(spec: AdapterSpec) -> cq.Workplane:
    """Part of the clamp: behind each tab's shoulder and the free end of its lance, so a pack can't push the tab back."""
    x1, z = _front_wall_x(spec) - FRONT_TAB_SHOULDER[0] - 0.3, _front_axis_z()
    x0 = x1 - FRONT_FOOT_LEN
    feet = _block((x0, _clamp_x(spec)[0] + 1.0), _front_block_y(spec), (SHOE_TOP_Z, SHOE_TOP_Z + spec.clamp_t_mm))
    for tab in spec.front_tabs:
        y = tab.y_range(0.65, 2.1)
        feet = feet.union(_block((x0, x1), y, (z + 2.1, SHOE_TOP_Z + 1.0)))
        feet = feet.union(_block((x1 - 1.4, x1), y, (z + 1.5, z + 2.2)))
        lance_stop_x = _front_wall_x(spec) - 0.15
        feet = feet.union(_block((lance_stop_x - 2.1, lance_stop_x), tab.y_range(-0.3, 2.1), (z - 0.9, z + 2.2)))
    return feet


def _latch_pocket(spec: AdapterSpec) -> cq.Workplane | None:
    if not spec.latch_pocket:
        return None
    outline = [(spec.x(d), CEILING_Z + depth) for d, depth in spec.latch_pocket]
    outline = [(outline[0][0], CEILING_Z - 1.0), *outline, (outline[-1][0], CEILING_Z - 1.0)]
    return cq.Workplane("XZ").polyline(outline).close().extrude(spec.latch_half_mm, both=True)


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
    bx_pitch, by_pitch = BOARD_HOLES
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
    body = body.cut(_slab(x0 - 0.3, x1 + 0.3, CLAMP_Y + 0.6, z_split - 1.0, SHOE_TOP_Z + spec.clamp_t_mm))
    if spec.front_tabs:  # for their wires, on the way to the bay of the board
        rear = _front_wall_x(spec) - FRONT_POCKET_LEN
        body = body.cut(_block((rear, -BOARD_BAY[0] / 2 + 1.0), _front_block_y(spec), (z_split - 1.0, -5.5)))
    pocket = _latch_pocket(spec)
    return body.cut(pocket) if pocket else body


def build_terminal_clamp(spec: AdapterSpec) -> cq.Workplane:
    """Frame whose ribs keep the tabs down when a pack pushes them; the wires pass beside the ribs."""
    x0, x1 = _clamp_x(spec)
    wx0, wx1, half_y = _clamp_window(spec)
    z0, z1 = SHOE_TOP_Z, SHOE_TOP_Z + spec.clamp_t_mm
    plate = _slab(x0, x1, CLAMP_Y, z0, z1).cut(_slab(wx0, wx1, 2 * half_y, z0 - 1.0, z1 + 1.0))
    ribs = cq.Workplane("XY")
    for x in _tab_rows(spec):
        half = CLAMP_RIB_W / 2
        ribs = ribs.union(_slab(x - half, x + half, 2 * half_y - 0.6, TAB_BODY_TOP_Z + CLAMP_RIB_GAP, z1))
        ribs = ribs.union(_slab(x - half, x + half, 2 * half_y + 1.0, z0, z1))
    if spec.plug:
        ribs = ribs.cut(_plug_room(spec, spec.plug))
    if spec.front_tabs:
        plate = plate.union(_front_feet(spec))
    plate = plate.union(_cut_at_raised_tabs(ribs, spec, 2.9, CLAMP_RIB_GAP))
    for y in (-12.0, -8.0, 8.0, 12.0):
        plate = plate.cut(cq.Workplane("XY").box(3.0, 1.6, 20.0).translate((x1 - 2.75, y, z0)))
    for y in (-10.0, 10.0):
        plate = plate.cut(cq.Workplane("XY").box(3.0, 4.0, 2 * TIE_GROOVE).translate((x1 - 2.75, y, z0)))
    return plate


def _plug_room(spec: AdapterSpec, plug: SignalPlug) -> cq.Workplane:
    """Free height above the plug, for its wires and to press it in."""
    x0, x1 = spec.x(plug.d_mm) - 0.5, spec.x(plug.end_mm) + 3.0
    return _slab(x0, x1, plug.span_mm + 2.0, CEILING_Z, 0.0).translate((0.0, plug.y_mm, 0.0))


def _half_outline(spec: AdapterSpec, points: Outline, front_mm: float) -> cq.Workplane:
    """Closed outline, seen from above, of a channel that starts `front_mm` in front of the stop."""
    right = [(spec.x(-front_mm), points[0][1]), *((spec.x(d), y) for d, y in points), (spec.x(points[-1][0]) + 5.0, points[-1][1])]
    if front_mm == 0.0:
        right = right[1:]
    return cq.Workplane("XY").polyline(right + [(x, -y) for x, y in reversed(right)]).close()


def _channel(spec: AdapterSpec) -> cq.Workplane:
    """Everything the pack needs below the deck, cut out of a solid block."""
    bottom = CEILING_Z - spec.drop_mm
    front = spec.stop_x_mm + spec.deck_len_mm / 2 + 5.0
    groove = _half_outline(spec, spec.groove, spec.horn_mm).extrude(spec.groove_depth_mm)
    room = groove.translate((0.0, 0.0, CEILING_Z - spec.groove_depth_mm))
    room = room.union(_half_outline(spec, spec.opening, spec.horn_mm).extrude(spec.lip_mm).translate((0.0, 0.0, bottom)))
    if spec.drop_mm > spec.stop_depth_mm:
        ahead = _slab(spec.x(-front), spec.x(0.1), 2 * spec.opening[0][1], bottom, CEILING_Z - spec.stop_depth_mm)
        room = room.union(ahead)
    y_in, y_out = spec.stop_y_mm
    if y_in > 0.0:
        room = room.union(_slab(spec.x(-front), spec.x(0.1), 2 * y_in, bottom, CEILING_Z))
    if spec.horn_mm > 0.0:
        room = room.cut(_slab(spec.x(-spec.horn_mm), spec.x(0.0), 2 * y_out, CEILING_Z - spec.stop_depth_mm, CEILING_Z))
    room = room.union(_slab(spec.x(-front), spec.x(-max(spec.stop_len_mm, spec.horn_mm)), 200.0, bottom, CEILING_Z))
    return room.union(_slab(spec.x(spec.wall_end_mm), spec.x(spec.end_mm) + 5.0, 200.0, bottom, CEILING_Z))


def _tab_slots(spec: AdapterSpec) -> cq.Workplane:
    slots = cq.Workplane("XY")
    for tab in spec.tabs:
        at = (spec.x(tab.d_mm), tab.y_mm, 0.0)
        for length, width, z0 in (
            (TAB_BLADE_SLOT, TAB_SLOT_T, CEILING_Z - 1.0),
            (TAB_BODY_SLOT, TAB_SLOT_T, CEILING_Z + tab.ledge_mm),
            (2 * TAB_WELL_X, 2 * TAB_WELL_Y, min(tab.body_top_z, SHOE_TOP_Z)),
        ):
            slots = slots.union(_slab(-length / 2, length / 2, width, z0, SHOE_TOP_Z + 1.0).translate(at))
    for x in _tab_rows(spec):
        _, _, half_y = _clamp_window(spec)
        half = CLAMP_RIB_W / 2 + 0.3
        trench = _slab(x - half, x + half, 2 * half_y, TAB_BODY_TOP_Z, SHOE_TOP_Z + 1.0)
        slots = slots.union(_cut_at_raised_tabs(trench, spec, 2.6, 0.0))
    return slots


def _plug_shroud(spec: AdapterSpec, plug: SignalPlug) -> cq.Workplane:
    """Guides the plug into the pack: two thin sides and a sloped front."""
    x_bar, z0 = spec.x(plug.d_mm), CEILING_Z - plug.shroud_mm
    front = [(x_bar - 3.5, CEILING_Z + 0.5), (x_bar + 3.5, CEILING_Z + 0.5), (x_bar + 3.5, z0), (x_bar - 1.7, z0)]
    return cq.Workplane("XZ").polyline(front).close().extrude(plug.bar_mm[1] / 2 + 1.55, both=True).translate((0, plug.y_mm, 0))


def _plug_opening(spec: AdapterSpec, plug: SignalPlug) -> cq.Workplane:
    x_bar, x_arm, x_end = spec.x(plug.d_mm), spec.x(plug.d_mm + plug.bar_mm[0]), spec.x(plug.end_mm)
    top = SHOE_TOP_Z + 1.0
    opening = _slab(x_bar, x_arm, plug.bar_mm[1], CEILING_Z - plug.shroud_mm - 1.0, top)
    for sign in (-1.0, 1.0):
        arm_y = sign * (plug.span_mm - plug.arm_mm[1]) / 2
        step_y = sign * (plug.span_mm / 2 - plug.arm_mm[1] - plug.step_w_mm / 2)
        opening = opening.union(_slab(x_arm - 0.9, x_end, plug.arm_mm[1], CEILING_Z - 1.0, top).translate((0, arm_y, 0)))
        opening = opening.union(_slab(x_arm, x_end, plug.step_w_mm + 0.1, CEILING_Z + plug.step_z_mm, top).translate((0, step_y, 0)))
    return opening.translate((0.0, plug.y_mm, 0.0))


def build_adapter_lower(spec: AdapterSpec) -> cq.Workplane:
    """Rail shoe: deck with the tabs, channel for the rails of the pack and the inserts for the clamping screws."""
    bottom = CEILING_Z - spec.drop_mm
    x0, x1 = -spec.deck_len_mm / 2, spec.x(spec.end_mm)
    shoe = _slab(x0, x1, spec.deck_width_mm, bottom, SHOE_TOP_Z).edges("|Z").fillet(3.0).cut(_channel(spec))
    if spec.plug:
        shoe = shoe.union(_plug_shroud(spec, spec.plug)).cut(_plug_opening(spec, spec.plug))
    if spec.hump:
        start, slope = spec.hump
        end = spec.x(spec.end_mm) + 5.0
        rise = CEILING_Z + (end - spec.x(start)) * slope
        wedge = cq.Workplane("XZ").polyline([(spec.x(start), CEILING_Z), (end, rise), (end, CEILING_Z)]).close()
        shoe = shoe.cut(wedge.extrude(100.0, both=True))
    pocket = _latch_pocket(spec)
    if pocket:
        shoe = shoe.cut(pocket)
    if spec.front_tabs:
        block = _block((x0, spec.stop_x_mm), _front_block_y(spec), (CEILING_Z - FRONT_BLOCK_DEPTH, CEILING_Z + 1.0))
        shoe = shoe.union(block).cut(_front_tab_room(spec))
    shoe = shoe.cut(_tab_slots(spec))
    for bx, by in CLAMP_BOLTS:
        shoe = shoe.cut(cq.Workplane("XY").workplane(offset=SHOE_TOP_Z - INSERT_LEN - 1.0).center(bx, by).circle(INSERT_R).extrude(20.0))
    return shoe


def build_fit_piece(spec: AdapterSpec) -> cq.Workplane:
    """The shoe's channel under a thin deck: a cheap print that shows whether a pack slides in, latches and meets the slots.

    From the latch pocket on, the deck keeps its full height: the pack's latch pulls there.
    """
    keep = _slab(spec.stop_x_mm - 6.0, 200.0, 200.0, -100.0, CEILING_Z + FIT_PIECE_SKIN)
    if spec.latch_pocket:
        keep = keep.union(_slab(spec.x(spec.latch_pocket[0][0] - 1.5), 200.0, 200.0, -100.0, 0.0))
    if spec.front_tabs:  # the base of the pack slides along the underside of this block
        keep = keep.union(_block((-100.0, spec.stop_x_mm), _front_block_y(spec), (-100.0, CEILING_Z + FIT_PIECE_SKIN)))
    return build_adapter_lower(spec).intersect(keep)


def build_tabs(spec: AdapterSpec) -> cq.Workplane:
    """The flat tabs, seated in the deck."""
    tabs = cq.Workplane("XY")
    for tab in spec.tabs:
        seat = CEILING_Z + tab.ledge_mm
        blade = _slab(-TAB_BLADE[0] / 2, TAB_BLADE[0] / 2, TAB_T, seat - TAB_BLADE[1], seat)
        body = _slab(-TAB_BODY[0] / 2, TAB_BODY[0] / 2, TAB_T, seat, tab.body_top_z)
        legs = _slab(-TAB_LEG[0] / 2, TAB_LEG[0] / 2, TAB_T, tab.body_top_z, tab.body_top_z + TAB_LEG[1])
        solid = blade.union(body)
        for sign in (-1.0, 1.0):
            solid = solid.union(legs.translate((sign * TAB_LEG_PITCH / 2, 0.0, 0.0)))
        tabs = tabs.add(solid.translate((spec.x(tab.d_mm), tab.y_mm, 0.0)))
    return cq.Workplane("XY").newObject([cq.Compound.makeCompound(tabs.vals())])


def build_front_tabs(spec: AdapterSpec) -> cq.Workplane:
    """The tabs in the stop wall, pushed forward until their shoulders touch it."""
    wall, z = _front_wall_x(spec), _front_axis_z()
    tail = wall + FRONT_TAB_BLADE[0] - FRONT_TAB_LEN
    tabs = []
    for tab in spec.front_tabs:
        half_t = FRONT_TAB_BLADE[2] / 2

        def bar(x: tuple[float, float], height: float, y: tuple[float, float]) -> cq.Workplane:
            return _block(x, y, (z - height / 2, z + height / 2))

        flat = tab.y_range(half_t, FRONT_TAB_SHOULDER[2] - half_t)
        solid = bar((wall, wall + FRONT_TAB_BLADE[0]), FRONT_TAB_BLADE[1], tab.y_range(half_t, half_t))
        solid = solid.union(bar((wall - FRONT_TAB_SHOULDER[0], wall), FRONT_TAB_SHOULDER[1], flat))
        solid = solid.union(bar((tail, wall), FRONT_TAB_NECK, flat))
        solid = solid.union(bar((tail, wall - FRONT_TAB_BARREL[0]), FRONT_TAB_BARREL[1], tab.y_range(half_t + 0.2, FRONT_TAB_BARREL[2] - half_t - 0.2)))
        length, height, rise = FRONT_TAB_LANCE
        lance = cq.Workplane("XY").polyline([(wall, 0.0), (wall, half_t + rise), (wall + length, half_t), (wall + length, 0.0)]).close()
        lance = lance.extrude(height / 2, both=True)
        if tab.side < 0.0:
            lance = lance.mirror("XZ")
        solid = solid.union(lance.translate((0.0, tab.y_mm, z)))
        tabs.append(solid.val())
    return cq.Workplane("XY").newObject([cq.Compound.makeCompound(tabs)])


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
    # Fused in this order: the Makita LXT model is invalid after a STEP round trip when the bridge comes last
    return upper.union(bridge.cut(bay_clear)).union(lower)


def export_all_adapters() -> list[Path]:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    REL_DIR.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for spec in ADAPTER_SPECS:
        upper, lower = build_adapter_parts(spec)
        fused = build_adapter(spec)
        for suffix, wp in (("", fused), ("_upper", upper), ("_lower", lower), ("_clamp", build_terminal_clamp(spec)), ("_fit", build_fit_piece(spec))):
            step_p = OUT_DIR / f"{spec.slug}{suffix}.step"
            cq.exporters.export(wp, str(step_p))
            cq.exporters.export(wp, str(REL_DIR / f"{spec.slug}{suffix}.step"))
            cq.exporters.export(wp, str(REL_DIR / f"{spec.slug}{suffix}.stl"))
            written.append(step_p)
    print(f"Exported {len(ADAPTER_SPECS)} brand adapters ({len(written)} STEPs) to {OUT_DIR}")
    return written


if __name__ == "__main__":
    export_all_adapters()
