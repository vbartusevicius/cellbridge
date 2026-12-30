"""A pack slides into the finished shoe, latches, and its contact slots meet the tabs.

DeWalt's numbers are those of a published model of a DCB183 pack. The other packs are 0.3 mm smaller than published
adapters that hold them. No pack has been measured for this project: docs/pack-measurements.md.
d = distance from the stop towards the open end, y as seen from the base with the open end on the right.
"""

from __future__ import annotations

import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path

import cadquery as cq
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "mechanical" / "cad"))

import adapters

TOP = adapters.CEILING_Z - 0.1
SLOT_W = 1.7
SPECS = {spec.slug.removeprefix("adapter_"): spec for spec in adapters.ADAPTER_SPECS}


@dataclass(frozen=True)
class Slot:
    y: float
    d0: float  # where its metal starts and ends
    d1: float


@dataclass(frozen=True)
class Pack:
    rails: tuple[tuple[float, float, float], ...]  # d0, d1, half width
    rail_t: float
    neck: float
    height: float
    latch: tuple[float, float, float, float, float]  # d0, d1, half width, from and to this depth (negative: above the pack)
    slots: dict[str, Slot]


PACKS = {
    "milwaukee_m18": Pack(
        ((0.0, 56.0, 23.45),), 7.9, 18.7, 14.0, (50.8, 56.3, 27.8, 0.5, 14.0),
        {"B-": Slot(-11.25, 11.5, 22.0), "J2": Slot(-5.63, 11.5, 22.0), "J1": Slot(5.63, 11.5, 22.0), "B+": Slot(11.25, 11.5, 22.0)},
    ),
    "makita_lxt": Pack(
        ((0.0, 48.0, 30.65),), 8.7, 27.0, 14.5, (60.5, 64.7, 18.2, -8.6, 0.0),
        {"B-": Slot(-19.3, 24.0, 33.0), "B+": Slot(19.7, 24.0, 33.0)},
    ),
    "makita_xgt": Pack(
        ((0.0, 59.5, 32.3),), 8.6, 29.0, 14.5, (62.0, 72.3, 17.7, -7.0, 0.0),
        {"B-": Slot(-16.15, 18.0, 41.0), "DS": Slot(-5.3, 17.0, 27.0), "TR": Slot(-5.3, 33.0, 41.0), "B+": Slot(16.15, 18.0, 41.0)},
    ),
    "hikoki_multivolt": Pack(
        ((0.0, 32.5, 33.0),), 6.4, 28.7, 12.0, (23.1, 27.5, 32.4, 7.1, 12.0),
        {"B-": Slot(-15.4, 2.0, 12.0), "LS": Slot(-9.4, 2.0, 12.0), "V": Slot(-3.4, 2.0, 12.0), "T": Slot(2.5, 2.0, 12.0), "B+": Slot(16.4, 2.0, 12.0)},
    ),
    "dewalt_20v_60v": Pack(
        ((0.0, 10.5, 17.45), (10.5, 22.0, 22.0), (22.0, 67.3, 25.0)), 4.5, 17.45, 8.8, (57.5, 59.6, 11.8, -4.9, 0.0),
        {"B-": Slot(-11.15, 0.5, 10.1), "B+": Slot(11.15, 0.5, 10.1)},
    ),
}  # fmt: skip


def box(d0: float, d1: float, half_y: float, depth0: float, depth1: float) -> cq.Shape:
    return cq.Workplane().box(d1 - d0, 2 * half_y, depth1 - depth0, centered=(False, True, False)).translate((d0, 0, TOP - depth1)).val()


def overlap(first: cq.Shape, second: cq.Shape) -> float:
    return first.intersect(second).Volume()


def moved(shape: cq.Shape, x: float = 0.0, y: float = 0.0, z: float = 0.0) -> cq.Shape:
    return shape.translate(cq.Vector(x, y, z))


def pack_body(name: str) -> cq.Shape:
    pack, stop = PACKS[name], SPECS[name].stop_x_mm + 0.1
    body = box(0.0, pack.rails[-1][1], pack.neck, 0.0, pack.height)
    for d0, d1, half in pack.rails:
        body = body.fuse(box(d0, d1, half, 0.0, pack.rail_t))
    if name == "hikoki_multivolt":  # the rails reach 10 mm further than the contacts, on both sides of the nose
        body = body.fuse(box(-10.0, 0.0, 33.0, 0.0, pack.rail_t).cut(box(-11.0, 1.0, 26.0, -1.0, 20.0)))
    if name == "makita_xgt":  # the stop holds the rails beside a middle part that goes on
        body = body.fuse(box(-12.0, 0.0, 15.0, 0.0, pack.height))
    if name == "makita_lxt":  # recess of the yellow connector
        body = body.cut(moved(box(-1.0, 30.0, 12.6, -1.0, 20.0), y=-3.45))
    if name == "dewalt_20v_60v":  # the pack gets wider below the rails
        body = body.fuse(box(39.9, 67.3, 30.5, 5.0, pack.height))
    for slot in pack.slots.values():
        body = body.cut(moved(box(-20.0, slot.d1, SLOT_W / 2, -1.0, 11.0), y=slot.y))
    return moved(body, x=stop)


def pack_latch(name: str) -> cq.Shape:
    return moved(box(*PACKS[name].latch), x=SPECS[name].stop_x_mm + 0.1)


@pytest.fixture(scope="module", params=sorted(PACKS))
def fit(request) -> tuple[str, dict[str, cq.Shape]]:
    spec = SPECS[request.param]
    carrier, shoe = adapters.build_adapter_parts(spec)
    return request.param, {
        "carrier": carrier.val(),
        "shoe": shoe.val(),
        "clamp": adapters.build_terminal_clamp(spec).val(),
        "tabs": adapters.build_tabs(spec).val(),
        "fit piece": adapters.build_fit_piece(spec).val(),
    }


def test_every_adapter_has_a_pack_to_try() -> None:
    assert set(PACKS) == set(SPECS)


def test_a_pack_slides_in_up_to_the_stop(fit) -> None:
    name, parts = fit
    body = pack_body(name)
    for out in (0.0, 1.0, 4.0, 9.0, 16.0, 25.0, 40.0, 60.0):
        for part in ("shoe", "tabs", "carrier"):
            assert overlap(moved(body, x=out), parts[part]) < 1e-3, (part, out)
    assert overlap(moved(body, x=-0.6), parts["shoe"]) > 1.0


def test_the_lips_carry_the_pack(fit) -> None:
    name, parts = fit
    hanging = moved(pack_body(name), z=-1.2)
    contact = hanging.intersect(parts["shoe"])
    assert contact.BoundingBox().ymin < 0 < contact.BoundingBox().ymax
    assert contact.BoundingBox().xlen > 25.0 and contact.Volume() > 100.0


def test_the_latch_of_the_pack_holds(fit) -> None:
    name, parts = fit
    latch = pack_latch(name)
    solid = parts["shoe"].fuse(parts["carrier"])
    assert overlap(latch, solid) < 1e-3
    assert overlap(moved(latch, x=1.2), solid) > 1.0
    assert overlap(latch, parts["fit piece"]) < 1e-3
    assert max(overlap(moved(latch, x=out), parts["fit piece"]) for out in (1.2, 2.5, 4.0)) > 50.0


def test_every_tab_ends_in_its_contact(fit) -> None:
    name, parts = fit
    spec, slots = SPECS[name], PACKS[name].slots
    blades = [solid.BoundingBox() for solid in parts["tabs"].Solids()]
    assert {tab.name for tab in spec.tabs} == set(slots) and len(blades) == len(slots)
    for tab in spec.tabs:
        assert slots[tab.name].d0 < tab.d_mm < slots[tab.name].d1 and abs(tab.y_mm - slots[tab.name].y) < 0.35, tab.name
    for contact, slot in slots.items():
        x0, x1 = (spec.stop_x_mm + d for d in (slot.d0, slot.d1))
        there = [b for b in blades if abs((b.ymin + b.ymax) / 2 - slot.y) < 0.35 and x0 - 0.7 <= b.xmin and b.xmax <= x1 + 0.7]
        assert len(there) == 1, contact
        assert TOP - there[0].zmin >= 6.8, contact


def test_a_tab_goes_in_from_above_and_stays(fit) -> None:
    _, parts = fit
    tabs = parts["tabs"]
    for up in (0.0, 0.5, 2.0, 5.0, 9.0, 14.0):
        assert overlap(moved(tabs, z=up), parts["shoe"]) < 1e-3, up
    for tab in tabs.Solids():
        assert overlap(moved(tab, z=-0.3), parts["shoe"]) > 0.05
        assert overlap(moved(tab, z=0.8), parts["clamp"]) > 0.05
        for dx, dy in ((0.7, 0.0), (-0.7, 0.0), (0.0, 0.4), (0.0, -0.4)):
            assert overlap(moved(tab, dx, dy), parts["shoe"]) > 0.05


def test_a_wire_in_heat_shrink_has_room_beside_the_rib(fit) -> None:
    _, parts = fit
    for tab in parts["tabs"].Solids():
        box_ = tab.BoundingBox()
        x, y = (box_.xmin + box_.xmax) / 2 + 3.8, (box_.ymin + box_.ymax) / 2
        tube = cq.Workplane().workplane(offset=adapters.TAB_BODY_TOP_Z + 0.1).center(x, y).circle(2.5).extrude(11.0).val()
        for part in ("shoe", "clamp", "carrier"):
            assert overlap(tube, parts[part]) < 1e-3, part


def test_the_battery_wires_are_long_enough(fit) -> None:
    """Along the edges of the board, plus the height, 10 mm of slack and 10 mm for the two joints."""
    name, _ = fit
    boards = json.loads((ROOT / "mechanical" / "cad" / "board_envelopes.json").read_text())["boards"]
    holes = {part["ref"]: part for part in boards[name]["parts"] if part["ref"] in ("P1", "P2")}
    parts_list = (ROOT / "hardware" / "product" / "pinouts.yaml").read_text()
    height = adapters.BOARD_TOP_Z - adapters.TAB_BODY_TOP_Z
    for ref, tab_name, colour in (("P1", "B+", "RED"), ("P2", "B-", "BLK")):
        tab = next(tab for tab in SPECS[name].tabs if tab.name == tab_name)
        x, y = ((holes[ref][f"{axis}0"] + holes[ref][f"{axis}1"]) / 2 for axis in "xy")
        needed = abs(SPECS[name].x(tab.d_mm) - x) + abs(tab.y_mm - y) + height + 20.0
        length = float(re.search(rf"14AWG-SILICONE-{colour}-(\d+)MM", parts_list)[1])
        assert length >= needed, (ref, needed)


def test_the_cable_ties_fit_under_the_clamp(fit) -> None:
    _, parts = fit
    x = parts["clamp"].BoundingBox().xmax - 2.75
    for side in (-1.0, 1.0):
        strap = cq.Workplane().box(2.5, 5.2, 1.1).translate((x, side * 10.0, adapters.SHOE_TOP_Z + 0.65)).val()
        for part in ("shoe", "clamp", "carrier"):
            assert overlap(strap, parts[part]) < 1e-3, part


def test_the_clamp_is_held_by_the_bolted_carrier(fit) -> None:
    _, parts = fit
    assert overlap(parts["clamp"], parts["carrier"]) < 1e-3 and overlap(parts["clamp"], parts["shoe"]) < 1e-3
    assert overlap(moved(parts["clamp"], z=0.6), parts["carrier"]) > 20.0


def test_the_fit_piece_is_a_slice_of_the_shoe(fit) -> None:
    _, parts = fit
    assert len(parts["fit piece"].Solids()) == 1
    assert parts["fit piece"].cut(parts["shoe"]).Volume() < 1e-3
    assert parts["fit piece"].Volume() < 0.5 * parts["shoe"].Volume()


def test_the_double_contacts_of_dewalt_stay_covered() -> None:
    """TH/ID, C1/C2 and C3/C4 share a slot each: metal there joins two of them, C1 and C2 short a cell."""
    spec = SPECS["dewalt_20v_60v"]
    shoe = adapters.build_adapter_lower(spec).val()
    for y in (-5.57, 0.0, 5.57):
        cover = moved(box(0.0, 10.5, 1.5, -5.0, -0.1), x=spec.stop_x_mm, y=y)
        assert overlap(cover, shoe) == pytest.approx(cover.Volume(), rel=1e-3)
        assert overlap(cover, adapters.build_tabs(spec).val()) == 0.0


def test_the_yellow_plug_of_lxt_goes_through() -> None:
    spec = SPECS["makita_lxt"]
    shoe = adapters.build_adapter_lower(spec).val()
    bar = cq.Workplane().box(4.1, 19.6, 26.0).translate((spec.x(19.25), -3.45, -25.0)).val()
    assert overlap(bar, shoe) < 1e-3
    for y in (-12.95, 6.05):
        arm = cq.Workplane().box(6.3, 1.9, 26.0).translate((spec.x(24.6), y, -25.0)).val()
        assert overlap(arm, shoe) < 1e-3 and overlap(arm, adapters.build_terminal_clamp(spec).val()) < 1e-3


def test_tr_of_xgt_is_next_to_the_release_button() -> None:
    """The letters TR are printed next to the contact at the button: battery.connector.jpg in Malvineous/makita-xgt-serial."""
    d = {tab.name: tab.d_mm for tab in SPECS["makita_xgt"].tabs}
    assert d["TR"] > d["DS"] + 10.0
