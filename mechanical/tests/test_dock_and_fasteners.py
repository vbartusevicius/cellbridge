"""Docking, screws and buttons, measured on the finished solids."""

from __future__ import annotations

import math
import sys
from pathlib import Path

import cadquery as cq
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "mechanical" / "cad"))

import adapters
import dock
import enclosure

ORIGIN, UP = cq.Vector(0, 0, 0), cq.Vector(0, 0, 1)
PINS_TOUCH = 5.7  # pin tips at Z -0.1, socket top at 5.6
SPECS = {spec.slug: spec for spec in adapters.ADAPTER_SPECS}


def overlap(first: cq.Shape, second: cq.Shape) -> float:
    return first.intersect(second).Volume()


def cylinder(x: float, y: float, z0: float, z1: float, radius: float) -> cq.Shape:
    return cq.Workplane("XY").workplane(offset=z0).center(x, y).circle(radius).extrude(z1 - z0).val()


@pytest.fixture(scope="module")
def base() -> dict[str, cq.Shape]:
    return {name: part.val() for name, part in enclosure.build_base_parts().items()}


@pytest.fixture(scope="module")
def tray(base) -> cq.Shape:
    return base["cellbridge_base_tray"]


@pytest.fixture(scope="module")
def lid(base) -> cq.Shape:
    return base["cellbridge_base_lid"]


@pytest.fixture(scope="module", params=sorted(SPECS))
def adapter(request) -> tuple[adapters.AdapterSpec, cq.Shape, cq.Shape, cq.Shape]:
    spec = SPECS[request.param]
    carrier, shoe = adapters.build_adapter_parts(spec)
    return spec, carrier.val(), shoe.val(), adapters.build_terminal_clamp(spec).val()


def test_a_reversed_adapter_stops_before_the_pins_even_when_tilted(tray) -> None:
    carrier = adapters.build_adapter_parts(SPECS["adapter_makita_lxt"])[0].val()
    lowered = carrier.rotate(ORIGIN, UP, 180).translate(cq.Vector(0, 0, -PINS_TOUCH - 0.5))
    assert overlap(lowered, tray) > 1.0
    for heading in range(0, 360, 45):
        axis = cq.Vector(math.cos(math.radians(heading)), math.sin(math.radians(heading)), 0)
        for tilt in (2, 4, 7):
            assert overlap(lowered.rotate(ORIGIN, axis, tilt), tray) > 1.0, (heading, tilt)


def test_posts_guide_before_the_pins_touch(tray, adapter) -> None:
    _, carrier, _, _ = adapter
    before = carrier.translate(cq.Vector(0, 0, -PINS_TOUCH - 0.2))
    assert overlap(before, tray) < 1e-3
    for dx, dy in ((0.6, 0), (-0.6, 0), (0, 0.6), (0, -0.6)):
        assert overlap(before.translate(cq.Vector(dx, dy, 0)), tray) > 1e-3, (dx, dy)


def test_guide_sockets_stay_closed_towards_the_board(tray) -> None:
    for x, y in dock.GUIDE_POSTS:
        assert not tray.isInside(cq.Vector(x, y, dock.SOCKET_TOP - 0.1))
        assert tray.isInside(cq.Vector(x, y, dock.SOCKET_TOP + 0.1)) and tray.isInside(
            cq.Vector(x, y, dock.SOCKET_BOSS_TOP - 0.1)
        )


def test_blanking_plug_closes_the_dock(tray) -> None:
    plug = enclosure.build_dock_blank_plug().val()
    header = cq.Workplane("XY").box(23.1, 5.3, 6.0).translate((0, 0, 2.9)).val()
    assert overlap(plug, tray) < 1e-3 and overlap(plug, header) < 1e-3


def test_neck_has_no_opening_except_the_socket(adapter) -> None:
    _, carrier, _, _ = adapter
    notches = dock.stops(-1.0, 9.0, grow=dock.STOP_GAP + 0.1).val()
    for x in range(-31, 32, 2):
        for y in range(-21, 22, 2):
            point = cq.Vector(x, y, 3.1)
            if (abs(x) <= 13.5 and abs(y) <= 5) or notches.isInside(point):
                continue
            assert carrier.isInside(point), (x, y)


def test_clamp_screws_go_in_from_the_dock_side(adapter) -> None:
    _, carrier, shoe, _ = adapter
    tip = adapters.CLAMP_HEAD_SEAT_Z - adapters.CLAMP_SCREW_LEN
    for x, y in adapters.CLAMP_BOLTS:
        head = cylinder(x, y, adapters.CLAMP_HEAD_SEAT_Z + 0.01, 20.0, 2.9)
        shank = cylinder(x, y, tip, adapters.CLAMP_HEAD_SEAT_Z, 1.5)
        assert overlap(head, carrier) < 1e-3 and overlap(shank, carrier) < 1e-3 and overlap(shank, shoe) < 1e-3
        seat = cylinder(x, y, adapters.CLAMP_HEAD_SEAT_Z - 2.0, adapters.CLAMP_HEAD_SEAT_Z, 2.75)
        assert overlap(seat, carrier) > 0.5 * seat.Volume()
        assert -14.25 - tip >= 0.8 * adapters.INSERT_LEN
        insert_wall = cylinder(x, y, -14.25 - adapters.INSERT_LEN, -14.25, adapters.INSERT_R + 1.9)
        bore = math.pi * adapters.INSERT_R**2 * adapters.INSERT_LEN
        assert overlap(insert_wall, shoe) == pytest.approx(insert_wall.Volume() - bore, rel=0.01)
        assert shoe.isInside(cq.Vector(x, y, -22.0))


def test_terminal_block_is_held_by_the_bolted_carrier(adapter) -> None:
    spec, carrier, shoe, clamp = adapter
    assert overlap(clamp, carrier) < 1e-3 and overlap(clamp, shoe) < 1e-3
    assert overlap(clamp.translate(cq.Vector(0, 0, 0.6)), carrier) > 20.0
    for sign in (-1, 1):
        shoulder = cylinder(spec.pocket_x_mm, sign * (spec.pocket_w_mm / 2 - 1.0), -14.25, -13.25, 1.5)
        assert overlap(shoulder, clamp) == pytest.approx(shoulder.Volume(), rel=0.01)


def test_the_terminal_block_goes_down_to_its_seat(adapter) -> None:
    spec, _, shoe, _ = adapter
    top = adapters.SHOE_TOP_Z
    length, width = spec.pocket_l_mm + adapters.SEAT_GAP, spec.pocket_w_mm + adapters.SEAT_GAP
    path = (
        cq.Workplane("XY").workplane(offset=top - adapters.TERMINAL_SHOULDER + 0.01).center(spec.pocket_x_mm, 0.0)
        .box(length - 0.02, width - 0.02, adapters.TERMINAL_SHOULDER + 5.0, centered=(True, True, False)).val()
    )  # fmt: skip
    assert overlap(path, shoe) < 1e-3


@pytest.mark.parametrize("shoulder", [3.2, 4.0, 5.0])
def test_shoe_and_clamp_follow_the_measured_shoulder(monkeypatch, shoulder) -> None:
    monkeypatch.setattr(adapters, "TERMINAL_SHOULDER", shoulder)
    spec = SPECS["adapter_makita_lxt"]
    shoe, clamp = adapters.build_adapter_parts(spec)[1].val(), adapters.build_terminal_clamp(spec).val()
    seat = adapters.SHOE_TOP_Z - adapters.terminal_seat_depth()
    block = (
        cq.Workplane("XY").workplane(offset=seat + 0.01).center(spec.pocket_x_mm, 0.0)
        .box(spec.pocket_l_mm + 2.9, spec.pocket_w_mm + 2.9, shoulder - 0.02, centered=(True, True, False)).val()
    )  # fmt: skip
    assert overlap(block, shoe) < 1e-3 and overlap(block, clamp) < 1e-3
    assert overlap(block.translate(cq.Vector(0, 0, 0.3)), clamp) > 1.0


def test_a_reversed_adapter_board_does_not_fit() -> None:
    carrier = adapters.build_adapter_parts(SPECS["adapter_makita_lxt"])[0].val()
    cut = adapters.BOARD_CUT
    outline = [(-30, -19), (30, -19), (30, 19 - cut), (30 - cut, 19), (-30, 19)]
    board = (
        cq.Workplane("XY").workplane(offset=adapters.BOARD_TOP_Z - adapters.BOARD_T).polyline(outline).close()
        .extrude(adapters.BOARD_T - 0.01).val()
    )  # fmt: skip
    assert overlap(board, carrier) < 1e-3
    assert overlap(board.rotate(ORIGIN, UP, 180), carrier) > 1.0


def test_display_screws_pull_tight_before_they_reach_the_lid(lid) -> None:
    board_front = 30.0 - 2.2 - (enclosure.LCD_GLASS_FRONT_TO_REAR - enclosure.LCD_PCB_THICK)
    tip = board_front - enclosure.LCD_PCB_THICK + enclosure.LCD_SCREW_LEN
    assert tip - board_front >= 2.5
    for x in enclosure.LCD_SCREW_XS:
        for y in enclosure.LCD_SCREW_YS:
            assert overlap(cylinder(x, y, board_front, tip + 0.3, 0.75), lid) < 1e-3
            thread = cylinder(x, y, board_front, tip, 1.0)
            assert overlap(thread, lid) > 0.25 * thread.Volume()


def test_lid_and_board_screws_are_held(tray, lid) -> None:
    seat = 30.0 - enclosure.LID_SCREW_SEAT
    tip = seat - enclosure.LID_SCREW_LEN
    for x in (-47.7, 47.7):
        for y in (-28.2, 28.2):
            assert overlap(cylinder(x, y, seat + 0.01, 31.0, 3.0), lid) < 1e-3
            assert overlap(cylinder(x, y, 16.25, seat, 1.6), lid) < 1e-3
            under_head = cylinder(x, y, 16.25, seat, 3.0)
            assert overlap(under_head, lid) > 0.6 * under_head.Volume()
            assert 16.0 - tip >= 5.0
            assert overlap(cylinder(x, y, tip, 16.0, 1.2), tray) < 1e-3
            thread = cylinder(x, y, tip, 16.0, 1.5)
            assert overlap(thread, tray) > 0.25 * thread.Volume()
    for x in (-39.0, 39.0):
        for y in (-23.0, 23.0):  # M3x6 through the 1.6 mm board
            assert overlap(cylinder(x, y, 4.0, 8.4, 1.2), tray) < 1e-3
            thread = cylinder(x, y, 4.0, 8.4, 1.5)
            assert overlap(thread, tray) > 0.25 * thread.Volume()


@pytest.mark.parametrize("y", enclosure.BTN_YS)
def test_a_button_lever_presses_its_switch(lid, y) -> None:
    travel = enclosure.BTN_GAP + 0.05 + 0.35  # switch at its lowest, with its longest pretravel
    arm = enclosure.BTN_ROOT_X - enclosure.BTN_X - enclosure.BTN_PAD_R  # the round pad does not bend
    assert 1.5 * enclosure.BTN_THICK * travel / arm**2 <= 0.025

    assert overlap(cylinder(30.0, y, 10.0, 11.55, 1.0), lid) < 1e-6
    foot = lid.intersect(cq.Workplane("XY").box(8.0, 3.0, 15.0).translate((30.0, y, 19.0)).val())
    assert foot.Volume() > 10.0
    pivot = cq.Vector(30.0, y, 28.95)
    angle = math.degrees(1.5 * travel / arm)
    pressed = min(
        (foot.rotate(pivot, pivot + cq.Vector(0, 1, 0), sign * angle) for sign in (-1, 1)),
        key=lambda shape: -shape.BoundingBox().xmax,  # the foot swings towards the root
    ).translate(cq.Vector(0, 0, -travel))
    plunger = cylinder(30.0, y, 10.0, 11.45 - 0.35, 1.0)
    face = cylinder(30.0, y, 11.0, 11.1, 0.5)
    assert overlap(pressed, plunger) > 0.0 and overlap(pressed, face) > 0.0


def test_bumper_is_held_by_its_bead(base, tray) -> None:
    assert overlap(base["cellbridge_bumper_frame"].translate(cq.Vector(0, 0, 1.5)), tray) > 10.0
