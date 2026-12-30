"""The latches, moved the way a hand and an adapter move them, on the finished solids."""

from __future__ import annotations

import sys
from pathlib import Path

import cadquery as cq
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "mechanical" / "cad"))

import adapters
import enclosure
import latch

MAX_STRAIN = 0.025

# Heaviest pack: DeWalt DCB615 (15 Ah), 4.55 lb on dewalt.ca; the 12 Ah packs of Milwaukee and DeWalt weigh 1.55 kg
PACK_KG, ADAPTER_KG = 2.06, 0.15
SHAKE_G = 3.0
PACK_CENTRE_DOWN, PACK_CENTRE_ALONG = 72.0, 75.0  # mm from the base's underside and centre, estimated from pack sizes
EDGE_X, EDGE_Y = 47.0, 33.0                       # where the base presses on the shortest adapter when a pack tilts it
MAX_STRESS = 25.0                                 # MPa, about half of the strength of printed PA12 and PETG
SPECS = {spec.slug: spec for spec in adapters.ADAPTER_SPECS}


def overlap(first: cq.Shape, second: cq.Shape) -> float:
    return first.intersect(second).Volume()


def down(shape: cq.Shape, distance: float) -> cq.Shape:
    return shape.translate(cq.Vector(0, 0, -distance))


def turned(part: cq.Workplane) -> cq.Workplane:
    return part.rotate((0, 0, 0), (0, 0, 1), 180)


@pytest.fixture(scope="module")
def base() -> dict[str, cq.Shape]:
    return {name: part.val() for name, part in enclosure.build_base_parts().items()}


@pytest.fixture(scope="module")
def fixed(base) -> cq.Shape:
    """The tray without its two levers and springs."""
    moving = latch.lever().union(latch.spring())
    grown = moving.union(turned(moving))
    return base["cellbridge_base_tray"].cut(grown.val())


@pytest.fixture(scope="module", params=sorted(SPECS))
def carrier(request) -> cq.Shape:
    return adapters.build_adapter_upper(SPECS[request.param]).val()


def levers(angle: float) -> cq.Shape:
    one = latch.swing(latch.lever(), angle)
    return cq.Compound.makeCompound([one.val(), turned(one).val()])


def test_the_tray_with_its_latches_is_one_piece(base) -> None:
    assert len(base["cellbridge_base_tray"].Solids()) == 1


def test_a_docked_adapter_is_held(base, carrier) -> None:
    tray = base["cellbridge_base_tray"]
    assert overlap(carrier, tray) < 1e-3
    held = down(carrier, 0.6)
    assert overlap(held, levers(0.0)) > 1.0
    for x, y in ((0.4, 0), (-0.4, 0), (0, 0.4), (0, -0.4)):
        shifted = held.translate(cq.Vector(x, y, 0))
        for side in levers(0.0).Solids():
            assert overlap(shifted, side) > 0.5, "one hook lets go when the adapter sits off centre"


def test_pressed_buttons_let_the_adapter_out(fixed, carrier) -> None:
    pressed = levers(latch.RELEASE_ANGLE)
    for distance in (0.0, 0.6, 1.2, 1.8, 2.4, 3.0, 3.6, 4.2):
        lowered = down(carrier, distance)
        assert overlap(lowered, pressed) < 1e-3 and overlap(lowered, fixed) < 1e-3, distance


def test_docking_pushes_the_hooks_aside(carrier) -> None:
    lever = latch.lever()
    for distance in (3.4, 3.0, 2.6, 2.2):  # the tongue slides along the slope of the hook
        lowered = down(carrier, distance)
        needed = next(a / 100 for a in range(14) if overlap(lowered, latch.swing(lever, a / 100).val()) < 1e-3)
        assert needed <= latch.RELEASE_ANGLE
    faces = [f.normalAt() for f in lever.val().Faces()]
    assert any(n.y < -0.5 and n.z < -0.5 for n in faces), "the hook needs its slope towards the adapter"


def test_levers_move_freely_up_to_their_stop(base, fixed) -> None:
    for angle in (0.0, 0.04, 0.08, latch.RELEASE_ANGLE):
        moved = levers(angle)
        assert overlap(moved, fixed) < 1e-3, angle
        for name in ("cellbridge_bumper_frame", "cellbridge_base_lid", "cellbridge_pcb_ref"):
            assert overlap(moved, base[name]) < 1e-3, (angle, name)


def test_print_gap_around_the_levers(fixed) -> None:
    for shift in ((0.59, 0, 0), (-0.59, 0, 0), (0, 0.59, 0), (0, -0.59, 0), (0, 0, 0.59), (0, 0, -0.59)):
        assert overlap(levers(0.0).translate(cq.Vector(*shift)), fixed) < 1e-3, shift


def test_the_spring_stays_within_its_strain_at_the_stop(fixed) -> None:
    length = latch.SPRING_Y[1] - latch.SPRING_Y[0]
    stop = next(a / 1000 for a in range(100, 200, 4) if overlap(levers(a / 1000), fixed) > 1e-3)
    assert latch.SPRING_T * stop / (2 * length) <= MAX_STRAIN


def test_a_hanging_pack_rests_on_the_shelf_not_on_the_spring(fixed) -> None:
    for side, sign in zip(levers(0.0).Solids(), (1, -1)):
        contact = side.translate(cq.Vector(0, 0, -0.7)).intersect(fixed)
        xs = [sign * solid.Center().x for solid in contact.Solids()]
        assert min(xs) < latch.HOOK_X[0] and max(xs) > latch.HOOK_X[1], "the hook needs a support on both sides"


def test_latch_pockets_are_closed_towards_the_electronics(base) -> None:
    tray = base["cellbridge_base_tray"]
    for x in range(-15, 32, 2):
        for y in range(24, 31, 2):
            for sign in (1, -1):
                assert tray.isInside(cq.Vector(sign * x, sign * y, 5.0)), (x, y)


def test_the_bumper_goes_on_over_the_buttons(base) -> None:
    for height in (0.0, 2.0, 4.0, 8.0):
        assert overlap(base["cellbridge_bumper_frame"].translate(cq.Vector(0, 0, height)), levers(0.0)) < 1e-3


def hook_force() -> float:
    """Largest pull on one hook in N, base held level or on its side and shaken: rigid parts that tilt about an edge."""
    weight = (PACK_KG + ADAPTER_KG) * 9.81 * SHAKE_G
    hook_x, hook_y = sum(latch.HOOK_X) / 2, (latch.HOOK_TIP_Y + latch.CATCH_Y) / 2

    def worst(moment: float, edge: float, offset: float) -> float:
        near, far = edge - offset, edge + offset
        return moment * far / (near**2 + far**2)

    return max(
        worst(weight * (EDGE_X + PACK_CENTRE_ALONG), EDGE_X, abs(hook_x)),
        worst(weight * PACK_CENTRE_DOWN, EDGE_X, abs(hook_x)),
        worst(weight * PACK_CENTRE_DOWN, EDGE_Y, hook_y),
    )


def section_modulus(part: cq.Shape, normal: str, at: float, x: tuple[float, float], z: tuple[float, float]) -> float:
    """Of the cut through `part` at `normal` = `at`, for bending up and down."""
    thin = 0.01
    size = {"x": (thin, 80.0), "y": (x[1] - x[0], thin)}[normal]
    centre = {"x": (at, 40.0), "y": ((x[0] + x[1]) / 2, at)}[normal]
    cutter = cq.Workplane().box(*size, z[1] - z[0]).translate((*centre, (z[0] + z[1]) / 2)).val()
    cut = part.intersect(cutter)
    along = 1 if normal == "x" else 0
    inertia = cq.Shape.matrixOfInertia(cut)[along][along] / thin
    box = cut.BoundingBox()
    middle = cut.Center().z
    return inertia / max(box.zmax - middle, middle - box.zmin)


def shelf_contacts(tray: cq.Shape) -> tuple[cq.Shape, cq.Shape]:
    """Where the loaded arm touches the shelf, left and right of the hook."""
    sunk = latch.lever().val().translate(cq.Vector(0, 0, latch.SHELF_TOP - latch.ARM_BOTTOM - 0.05))
    left, right = sorted((s for s in sunk.intersect(tray).Solids() if s.BoundingBox().zlen < 0.2), key=lambda s: s.Center().x)
    assert left.BoundingBox().xmax < latch.HOOK_X[0] and right.BoundingBox().xmin > latch.HOOK_X[1]
    return left, right


def test_the_hooks_sit_in_the_middle_of_the_long_sides() -> None:
    assert abs(sum(latch.HOOK_X)) / 2 < 0.5


def test_the_latches_carry_the_heaviest_pack(base, carrier) -> None:
    force = hook_force()
    contact = (latch.HOOK_TIP_Y + latch.CATCH_Y) / 2
    one = latch.lever().val()

    root = latch.NOTCH_Y + 0.05
    tongue = section_modulus(carrier, "y", root, latch.CATCH_X, (latch.NOTCH_TOP - 0.1, 6.0))
    assert force * (contact - root) / tongue < MAX_STRESS

    hook = section_modulus(one, "y", latch.BODY_Y - 0.1, latch.HOOK_X, (-1.0, latch.HOOK_TOP + 0.05))
    assert force * (latch.BODY_Y - 0.1 - contact) / hook < MAX_STRESS

    # The arm sags between the edges of the shelf on both sides of the hook
    on_shelf = shelf_contacts(base["cellbridge_base_tray"])
    span = on_shelf[1].BoundingBox().xmin - on_shelf[0].BoundingBox().xmax
    width = latch.HOOK_X[1] - latch.HOOK_X[0]
    arm = section_modulus(one, "x", sum(latch.HOOK_X) / 2, latch.HOOK_X, (-1.0, 6.0))
    assert force * (span / 4 - width / 8) / arm < MAX_STRESS
    assert max(s.BoundingBox().ymin for s in on_shelf) < contact, "the arm tips over the edge of the shelf"


def test_the_shelf_under_the_arm_is_strong_enough(base) -> None:
    """A plate that hangs on the wall beside the dock bay; the other edges count as free.

    The pull on the hook and the shelf's push balance only in one line, so the shelf carries it at the hook's contact.
    """
    contact = (latch.HOOK_TIP_Y + latch.CATCH_Y) / 2
    tray = base["cellbridge_base_tray"]
    for rest in shelf_contacts(tray):
        box = rest.BoundingBox()
        assert box.ymin < contact < box.ymax
        wall = box.ymin - 0.65
        plate = section_modulus(tray, "y", wall, (box.xmin, box.xmax), (-0.1, latch.SHELF_TOP + 0.05))
        assert hook_force() / 2 * (contact - wall) / plate < MAX_STRESS
