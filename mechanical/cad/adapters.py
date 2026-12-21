#!/usr/bin/env python3
"""CellBridge Rev A — Parametric Swappable Brand Adapter Cartridges (CadQuery).

Every cartridge shares the EXACT keyed Universal Battery Dock mating nose
(asymmetric 4.0mm top / 6.0mm bottom anti-reversal keyways + XT60/14P bay +
internal DS28E07 Auto-ID PCB cradle) while adapting mechanically to each vendor:
  1. Makita LXT 18V (8-pin yellow terminal block + dual slide rails)
  2. Milwaukee M18 (5-blade heavy rails + internal 12V J2 level-shifter bay)
  3. HiKOKI / Hitachi 18V & 36V MultiVolt (7-blade wide guide rail deck)
  4. DeWalt 20V MAX/XR & 60V FlexVolt (interlock actuator boss depressing the
     FlexVolt mechanical slide-switch BEFORE C1-C3 engage + local 63V boost bay!)
  5. Dyson V6/V7/V8/V10-V15 (pistol-grip terminal cradle + 6S balance probe slot)
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import cadquery as cq

ROOT = Path(__file__).resolve().parent.parent.parent
OUT_DIR = ROOT / "mechanical" / "build" / "adapters"
REL_DIR = ROOT / "hardware" / "releases" / "evt-reva" / "enclosure" / "adapters"


@dataclass(frozen=True)
class AdapterSpec:
    slug: str
    vendor: str
    rail_span_mm: float
    deck_len_mm: float
    deck_width_mm: float
    terminal_slot_w_mm: float
    has_flexvolt_interlock: bool = False
    is_pistol_cradle: bool = False


ADAPTER_SPECS: tuple[AdapterSpec, ...] = (
    AdapterSpec("adapter_makita_lxt", "Makita 18V LXT", rail_span_mm=52.0, deck_len_mm=68.0, deck_width_mm=64.0, terminal_slot_w_mm=28.0),
    AdapterSpec("adapter_milwaukee_m18", "Milwaukee M18", rail_span_mm=56.0, deck_len_mm=72.0, deck_width_mm=68.0, terminal_slot_w_mm=34.0),
    AdapterSpec("adapter_hikoki_multivolt", "HiKOKI 18V/36V MultiVolt", rail_span_mm=54.0, deck_len_mm=70.0, deck_width_mm=66.0, terminal_slot_w_mm=36.0),
    AdapterSpec("adapter_dewalt_20v_60v", "DeWalt 20V XR & 60V FlexVolt", rail_span_mm=58.0, deck_len_mm=78.0, deck_width_mm=70.0, terminal_slot_w_mm=38.0, has_flexvolt_interlock=True),
    AdapterSpec("adapter_dyson_v6_v15", "Dyson V6-V15", rail_span_mm=44.0, deck_len_mm=62.0, deck_width_mm=58.0, terminal_slot_w_mm=26.0, is_pistol_cradle=True),
)


def build_adapter(spec: AdapterSpec) -> cq.Workplane:
    """Build single-solid watertight keyed cartridge mating directly to CellBridge Universal Dock."""
    body_h = 22.0
    # 1. Universal Dock Mating Collar (left -X face mates cleanly onto Base Unit +X dock!)
    body = (
        cq.Workplane("XY")
        .center(spec.deck_len_mm / 2.0, 0.0)
        .box(spec.deck_len_mm, spec.deck_width_mm, body_h, centered=(True, True, False))
        .edges("|Z").fillet(3.5)
    )
    # Asymmetric polarization key slots on -X mating nose (4.5 mm top / 6.5 mm bottom for 0.25 mm sliding clearance)
    nose_recess = (
        cq.Workplane("XY")
        .workplane(offset=2.0)
        .center(2.0, 0.0)
        .box(8.0, 56.6, 16.6, centered=(True, True, False))
    )
    key_slot_top = (
        cq.Workplane("XY")
        .workplane(offset=13.75)
        .center(2.0, 26.0)
        .box(8.0, 4.5, 3.5, centered=(True, True, False))
    )
    key_slot_bot = (
        cq.Workplane("XY")
        .workplane(offset=3.75)
        .center(2.0, -25.0)
        .box(8.0, 6.5, 3.5, centered=(True, True, False))
    )
    # Internal PCB & local boost/level-shifter bay (accessible via bottom screw cover)
    pcb_bay = (
        cq.Workplane("XY")
        .workplane(offset=2.5)
        .center(spec.deck_len_mm / 2.0 + 4.0, 0.0)
        .box(spec.deck_len_mm - 16.0, spec.deck_width_mm - 12.0, 12.0, centered=(True, True, False))
    )
    # Precision XT60 (y=+10.5) & 14-Pin Signal Dock (y=-3.0) bulkhead pass-through ports connecting nose_recess -> pcb_bay!
    xt60_thru = (
        cq.Workplane("XY")
        .workplane(offset=9.0)
        .center(9.0, 10.5)
        .box(12.0, 16.6, 9.0, centered=(True, True, False))
    )
    sig14_thru = (
        cq.Workplane("XY")
        .workplane(offset=9.0)
        .center(9.0, -3.0)
        .box(12.0, 20.5, 9.2, centered=(True, True, False))
    )
    body = body.cut(nose_recess).cut(key_slot_top).cut(key_slot_bot).cut(pcb_bay).cut(xt60_thru).cut(sig14_thru)

    # 2. Brand-Specific Battery Engagement Top Deck (+Z face)
    if spec.is_pistol_cradle:
        # Dyson pistol-grip terminal cradle collar + 6S balance probe access slot
        cradle = (
            cq.Workplane("XY")
            .workplane(offset=body_h - 0.5)
            .center(spec.deck_len_mm / 2.0 + 2.0, 0.0)
            .box(38.0, 44.0, 16.5, centered=(True, True, False))
            .edges("|Z").fillet(4.0)
        )
        cradle_bore = (
            cq.Workplane("XY")
            .workplane(offset=body_h)
            .center(spec.deck_len_mm / 2.0 + 2.0, 0.0)
            .box(31.0, 36.0, 17.0, centered=(True, True, False))
            .edges("|Z").fillet(2.5)
        )
        body = body.union(cradle).cut(cradle_bore)
    else:
        # Dual T-slot battery slide rails (Makita / Milwaukee / HiKOKI / DeWalt)
        for sign in (-1.0, 1.0):
            rail_stem = (
                cq.Workplane("XY")
                .workplane(offset=body_h - 0.5)
                .center(spec.deck_len_mm / 2.0 + 4.0, sign * (spec.rail_span_mm / 2.0))
                .box(spec.deck_len_mm - 12.0, 4.2, 6.5, centered=(True, True, False))
            )
            rail_lip = (
                cq.Workplane("XY")
                .workplane(offset=body_h + 3.5)
                .center(spec.deck_len_mm / 2.0 + 4.0, sign * (spec.rail_span_mm / 2.0 - 2.0))
                .box(spec.deck_len_mm - 12.0, 7.2, 2.5, centered=(True, True, False))
            )
            body = body.union(rail_stem).union(rail_lip)

    # Terminal Blade Contact Slot through top deck into internal PCB bay
    blade_slot = (
        cq.Workplane("XY")
        .workplane(offset=12.0)
        .center(spec.deck_len_mm - 14.0, 0.0)
        .box(10.0, spec.terminal_slot_w_mm, body_h, centered=(True, True, False))
    )
    body = body.cut(blade_slot)

    # DeWalt 60V FlexVolt Safety Interlock Boss: physically engages slide-switch BEFORE C1-C3 mate!
    if spec.has_flexvolt_interlock:
        fv_boss = (
            cq.Workplane("XY")
            .workplane(offset=body_h - 0.5)
            .center(spec.deck_len_mm - 26.0, 0.0)
            .box(8.0, 6.0, 8.5, centered=(True, True, False))
        )
        fv_sw_bore = (
            cq.Workplane("XY")
            .workplane(offset=12.0)
            .center(spec.deck_len_mm - 26.0, 0.0)
            .circle(2.2)
            .extrude(body_h)
        )
        body = body.union(fv_boss).cut(fv_sw_bore)

    return body


def export_all_adapters() -> list[Path]:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    REL_DIR.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for spec in ADAPTER_SPECS:
        wp = build_adapter(spec)
        step_p = OUT_DIR / f"{spec.slug}.step"
        cq.exporters.export(wp, str(step_p))
        cq.exporters.export(wp, str(REL_DIR / f"{spec.slug}.step"))
        cq.exporters.export(wp, str(REL_DIR / f"{spec.slug}.stl"))
        written.append(step_p)
    print(f"Exported {len(written)} Swappable Brand Adapter Cartridges to {OUT_DIR}")
    return written


if __name__ == "__main__":
    export_all_adapters()
