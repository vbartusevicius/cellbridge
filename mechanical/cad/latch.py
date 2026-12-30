"""Two printed latches in the tray that hold the base on its adapter.

One latch per long side, the second turned by 180 degrees about Z. The hooks sit in the middle of the sides, so both carry
the same share of a heavy pack. Each is a rigid lever on a short leaf spring: pressing the button moves the hook out of the
notch in the adapter, and docking pushes the hook aside by its slope. Under load the arm rests on a shelf on both sides of
the hook, further in than the adapter pulls, so it can't tip. The pocket is open below and to the side and closed towards the electronics.
Z = 0 is the underside of the base.
"""

from __future__ import annotations

import math

import cadquery as cq
import dock

GAP = 0.7                           # around every moving part, more than the 0.6 mm print gap
PIVOT = (-21.0, 27.1)
SPRING_T, SPRING_Y = 1.8, (24.6, 29.6)
RELEASE_ANGLE = 0.10                # rad, hook clear of the notch
STOP_ANGLE = 0.13                   # rad, the button meets the solid stop behind it

LEVER_TOP, POCKET_TOP = 4.2, 4.8
SHELF_TOP, ARM_BOTTOM = 1.6, 2.2
FULL_HEIGHT_X = -15.5               # up to here the lever starts at Z = 0
ARM_Y, ARM_END_X = 26.0, 15.0

HOOK_X = (-5.0, 5.0)
HOOK_TIP_Y, HOOK_TOP, HOOK_FLAT = 25.8, 2.0, 0.5
BODY_Y = 28.0                       # the arm above the hook starts here and leaves room for the tongue

CATCH_X = (-5.6, 5.6)               # tongue on the neck of the adapter with the notch below it
CATCH_Y, CATCH_TOP = 27.2, 4.1
NOTCH_Y, NOTCH_TOP = 25.2, 2.3

BUTTON_X, BUTTON_Y = (-38.0, -28.0), 36.0
WINDOW_TOP = 9.0

LEVER = (
    (BUTTON_X[0], BUTTON_Y), (BUTTON_X[1], BUTTON_Y), (-27.0, 32.6), (-19.0, 32.6), (-9.0, 30.0), (6.5, 30.0), (ARM_END_X, 28.8),
    (ARM_END_X, ARM_Y), (-14.8, ARM_Y), (-17.0, SPRING_Y[1]), (BUTTON_X[1], SPRING_Y[1]), (BUTTON_X[0], SPRING_Y[1]),
)  # fmt: skip


def _box(x: tuple[float, float], y: tuple[float, float], z: tuple[float, float]) -> cq.Workplane:
    return cq.Workplane("XY").box(x[1] - x[0], y[1] - y[0], z[1] - z[0], centered=False).translate((x[0], y[0], z[0]))


def _both_sides(one: cq.Workplane) -> cq.Workplane:
    return one.union(one.rotate((0, 0, 0), (0, 0, 1), 180))


def swing(part: cq.Workplane, angle: float) -> cq.Workplane:
    """The lever of the +Y side turned about the middle of its spring; a positive angle releases."""
    return part.rotate((*PIVOT, 0), (*PIVOT, 1), math.degrees(angle))


def lever() -> cq.Workplane:
    """Moving part of the latch on the +Y side, without its spring."""
    outline = cq.Workplane("XY").polyline(LEVER).close().extrude(LEVER_TOP)
    arm_room = _box((FULL_HEIGHT_X, 40.0), (20.0, 40.0), (-1.0, ARM_BOTTOM))
    tongue_room = _box((CATCH_X[0] - GAP, CATCH_X[1] + GAP), (20.0, BODY_Y), (-1.0, LEVER_TOP + 1.0))
    column = _box(HOOK_X, (BODY_Y - 0.1, 30.0), (0.0, LEVER_TOP))
    slope = HOOK_TOP - HOOK_FLAT
    hook = (
        cq.Workplane("YZ").workplane(offset=HOOK_X[0])
        .polyline([(BODY_Y, HOOK_TOP), (HOOK_TIP_Y, HOOK_TOP), (HOOK_TIP_Y, slope), (HOOK_TIP_Y + slope, 0.0), (BODY_Y, 0.0)])
        .close().extrude(HOOK_X[1] - HOOK_X[0])
    )  # fmt: skip
    return outline.cut(arm_room).cut(tongue_room).union(column).union(hook)


def spring() -> cq.Workplane:
    half = SPRING_T / 2
    return _box((PIVOT[0] - half, PIVOT[0] + half), (SPRING_Y[0] - 0.5, SPRING_Y[1] + 0.5), (0.0, LEVER_TOP))


def _pocket() -> cq.Workplane:
    grown = cq.Workplane("XY").polyline(LEVER).close().offset2D(GAP, "intersection").extrude(POCKET_TOP + 1.0).translate((0, 0, -1.0))
    column = _box((HOOK_X[0] - GAP, HOOK_X[1] + GAP), (HOOK_TIP_Y - 1.5, 30.0 + GAP), (-1.0, POCKET_TOP))
    swept, hook_room = grown, column
    for angle in (STOP_ANGLE / 3, STOP_ANGLE * 2 / 3, STOP_ANGLE):
        swept = swept.union(swing(grown, angle))
        hook_room = hook_room.union(swing(column, angle))
    open_side = _box((BUTTON_X[0] - GAP, ARM_END_X + GAP), (31.5, 40.0), (-1.0, POCKET_TOP))
    swept = swept.union(open_side)
    shelf = _box((FULL_HEIGHT_X + GAP, 40.0), (20.0, 40.0), (-1.0, SHELF_TOP))
    spring_room = _box((PIVOT[0] - SPRING_T / 2 - 1.2, PIVOT[0] + SPRING_T / 2 + 1.2), (SPRING_Y[0], 31.0), (-1.0, POCKET_TOP))
    catch_room = _box((CATCH_X[0] - 0.6, CATCH_X[1] + 0.6), (dock.BAY_Y / 2 - 0.5, CATCH_Y + 0.5), (-1.0, POCKET_TOP))
    travel = STOP_ANGLE * (PIVOT[0] - BUTTON_X[0] - 1.5)
    stop = _box((BUTTON_X[0] - GAP, BUTTON_X[0] + 3.0), (20.0, SPRING_Y[1] - travel), (-2.0, 9.0))
    return swept.cut(shelf).cut(stop).union(hook_room).union(spring_room).union(catch_room)


def add_to_tray(tray: cq.Workplane) -> cq.Workplane:
    return tray.cut(_both_sides(_pocket())).union(_both_sides(lever().union(spring())))


def bumper_windows() -> cq.Workplane:
    """Open downwards: the bumper goes over the buttons from the lid side."""
    return _both_sides(_box((BUTTON_X[0] - 2.0, BUTTON_X[1] + 2.0), (30.0, 40.0), (0.0, WINDOW_TOP)))


def catches(z0: float) -> cq.Workplane:
    """Tongues on the neck of the adapter; the hooks reach into the notch below each."""
    tongue = _box(CATCH_X, (dock.NECK_Y / 2 - 0.5, CATCH_Y), (z0, CATCH_TOP)).edges(">Z and >Y").chamfer(0.5)
    notch = _box((CATCH_X[0] - 1.0, CATCH_X[1] + 1.0), (NOTCH_Y, CATCH_Y + 1.0), (z0 - 0.01, NOTCH_TOP))
    return _both_sides(tongue.cut(notch.cut(_box((-40.0, 40.0), (0.0, NOTCH_Y), (-5.0, 9.0)))))
