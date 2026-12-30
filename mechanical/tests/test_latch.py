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
        needed = next(a / 100 for a in range(0, 14) if overlap(lowered, latch.swing(lever, a / 100).val()) < 1e-3)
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
