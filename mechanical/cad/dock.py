"""Guide posts and stops shared by the base's dock bay, the adapters and the blanking plug.

Turned by 180 degrees, every post meets a stop 1 mm before the first pins touch. The three stops surround the centre,
so a reversed adapter can't be tilted onto the pins either: pin n would meet pin 19-n, pack voltage a 3.3 V input.
Z = 0 is the underside of the base; the header pins reach down to Z = -0.1, the adapter's socket up to Z = 5.6.
"""

from __future__ import annotations

import cadquery as cq

BAY_X, BAY_Y, BAY_Z = 66.0, 46.0, 4.8
NECK_X, NECK_Y, NECK_TOP = 65.2, 45.2, 3.65

GUIDE_POSTS: tuple[tuple[float, float], ...] = ((30.3, -20.3), (30.3, 20.3), (-30.3, 0.0))
POST_R, POST_TOP, POST_CHAMFER = 2.4, 6.8, 0.6
SOCKET_R, SOCKET_TOP = 2.7, 7.1
SOCKET_BOSS_R, SOCKET_BOSS_TOP = 3.8, 7.9  # 0.5 mm below the board; the layout keeps parts away

STOP_DEPTH = 3.6
STOP_MID_HALF_Y = 3.0
STOP_GAP = 0.4


def _box(x0: float, x1: float, y0: float, y1: float, z0: float, z1: float) -> cq.Workplane:
    return cq.Workplane("XY").box(x1 - x0, y1 - y0, z1 - z0, centered=False).translate((x0, y0, z0))


def stops(z0: float, z1: float, grow: float = 0.0) -> cq.Workplane:
    """Solid places of the bay, grown for the notches of the adapter; they run 0.5 mm into the bay walls."""
    inner_x, inner_y = BAY_X / 2 - STOP_DEPTH - grow, BAY_Y / 2 - STOP_DEPTH - grow
    outer_x, outer_y = BAY_X / 2 + 0.5, BAY_Y / 2 + 0.5
    half = STOP_MID_HALF_Y + grow
    return (
        _box(inner_x, outer_x, -half, half, z0, z1)
        .union(_box(-outer_x, -inner_x, inner_y, outer_y, z0, z1))
        .union(_box(-outer_x, -inner_x, -outer_y, -inner_y, z0, z1))
    )


def posts(z0: float) -> cq.Workplane:
    """Guide posts from z0 up, with a tapered tip."""
    shaft = cq.Workplane("XY").workplane(offset=z0).pushPoints(GUIDE_POSTS).circle(POST_R).extrude(POST_TOP - z0)
    return shaft.faces(">Z").chamfer(POST_CHAMFER, POST_R - 1.4)


def socket_bosses(z0: float) -> cq.Workplane:
    return (
        cq.Workplane("XY")
        .workplane(offset=z0)
        .pushPoints(GUIDE_POSTS)
        .circle(SOCKET_BOSS_R)
        .extrude(SOCKET_BOSS_TOP - z0)
    )


def sockets(z0: float) -> cq.Workplane:
    return cq.Workplane("XY").workplane(offset=z0).pushPoints(GUIDE_POSTS).circle(SOCKET_R).extrude(SOCKET_TOP - z0)
