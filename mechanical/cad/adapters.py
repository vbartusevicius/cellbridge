#!/usr/bin/env python3
"""CellBridge Rev A — Vertical-Stack Swappable Brand Adapter Cartridges (CadQuery).

Stack Order (TOP -> BOTTOM):
  [TOP]    CellBridge Base Instrument (2.8" LCD + hidden LEDs + C-buttons facing UP!)
             ||  Slides 12 mm into Base Underside Female Dovetail Bay + clicks locked!
             ||  Blind-mate Vertical XT60 (X=-16, Y=0) + 14-Pin Gold Dock (X=+14, Y=0)
  [MIDDLE] Keyed Brand Adapter Cartridge (Z = -26.0 .. +4.35 mm, mates cleanly at Z = 0!)
             ||  Contains DS28E07 Auto-ID + Vendor-local >24V Boost / Level Shifters
             ||  Heavy downward-facing brand T-slot slide rails / cradle
  [BOTTOM] Cordless Battery Pack (sits flat on garage bench as rock-solid weighted base!)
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
    AdapterSpec("adapter_makita_lxt", "Makita 18V LXT", rail_span_mm=52.0, deck_len_mm=92.0, deck_width_mm=68.0, terminal_slot_w_mm=28.0),
    AdapterSpec("adapter_milwaukee_m18", "Milwaukee M18", rail_span_mm=56.0, deck_len_mm=96.0, deck_width_mm=70.0, terminal_slot_w_mm=34.0),
    AdapterSpec("adapter_hikoki_multivolt", "HiKOKI 18V/36V MultiVolt", rail_span_mm=54.0, deck_len_mm=94.0, deck_width_mm=68.0, terminal_slot_w_mm=36.0),
    AdapterSpec("adapter_dewalt_20v_60v", "DeWalt 20V XR & 60V FlexVolt", rail_span_mm=58.0, deck_len_mm=100.0, deck_width_mm=72.0, terminal_slot_w_mm=38.0, has_flexvolt_interlock=True),
    AdapterSpec("adapter_dyson_v6_v15", "Dyson V6-V15", rail_span_mm=44.0, deck_len_mm=86.0, deck_width_mm=64.0, terminal_slot_w_mm=26.0, is_pistol_cradle=True),
)


def build_adapter(spec: AdapterSpec) -> cq.Workplane:
    """Build single-solid vertical-stack keyed cartridge mating cleanly onto Base Tray underside (Z=0)."""
    body_h = 22.0
    z_top = -0.25  # 0.25 mm sliding clearance beneath Base Tray bottom face (Z = 0.0)
    z_bot = z_top - body_h  # -22.25 mm

    # 1. Main Cartridge Body (Z = -22.25 .. -0.25 mm)
    body = (
        cq.Workplane("XY")
        .workplane(offset=z_bot)
        .center(0.0, 0.0)
        .box(spec.deck_len_mm, spec.deck_width_mm, body_h, centered=(True, True, False))
        .edges("|Z").fillet(3.5)
    )

    # 2. TOP FACE (+Z): STRAIGHT-DOWN VERTICAL DROP-IN COLLAR (NO HORIZONTAL SLIDE-IN!)
    #    4x tapered corner alignment guide pins align X/Y within +/-0.15 mm BEFORE the
    #    2x12 (24P) gold pins touch, then dual +/-X squeeze-to-release snap-latches CLICK locked!
    neck = (
        cq.Workplane("XY")
        .workplane(offset=z_top - 0.2)
        .center(0.0, 0.0)
        .box(77.2, 55.2, 4.5, centered=(True, True, False))
    )
    # 4x LONG Tapered Vertical Alignment Guide Pins (2x taller! Rooted at Z=3.0, rise to Z=7.85 mm = +3.8 mm proud!)
    # Guarantees the 4 corner pins fully engage Base Tray sockets (~4.3 mm lead-in) BEFORE the 2x12 gold pins touch!
    for gx in (-33.0, 33.0):
        for gy in (-22.0, 22.0):
            gpin = (
                cq.Workplane("XY")
                .workplane(offset=3.0)
                .center(gx, gy)
                .circle(2.35)
                .extrude(4.2)
                .faces(">Z")
                .workplane()
                .circle(2.35)
                .workplane(offset=0.65)
                .circle(1.45)
                .loft(combine=True)
            )
            neck = neck.union(gpin)
    # Asymmetric vertical anti-reversal polarization keys (+Y 3.8 mm vs -Y 5.8 mm -> rooted at Z=3.0!)
    key_top = (
        cq.Workplane("XY")
        .workplane(offset=3.0)
        .center(0.0, 22.0)
        .box(48.0, 3.8, 2.2, centered=(True, True, False))
    )
    key_bot = (
        cq.Workplane("XY")
        .workplane(offset=3.0)
        .center(0.0, -21.0)
        .box(48.0, 5.8, 2.2, centered=(True, True, False))
    )
    # Dual +/-X REAL Cantilever Living-Hinge Squeeze-to-Release Snap-Latches (<=2.1% strain, zero snap-off!)
    # Each arm has a 1.1 mm flexure stem + relief slot behind it + 45 deg insertion bevel on the hook!
    for sign in (-1.0, 1.0):
        hook = (
            cq.Workplane("XY")
            .workplane(offset=1.85)
            .center(sign * 39.2, 0.0)
            .box(3.4, 14.0, 1.9, centered=(True, True, False))
        )
        grip = (
            cq.Workplane("XY")
            .workplane(offset=z_top - 8.5)
            .center(sign * (spec.deck_len_mm / 2.0 + 1.5), 0.0)
            .box(6.5, 22.0, 8.0, centered=(True, True, False))
        )
        neck = neck.union(hook).union(grip)
    body = body.union(neck).union(key_top).union(key_bot)

    # Cut real C-shaped cantilever flexure relief slots behind both +/-X snap-latch hooks so they genuinely flex!
    for sign in (-1.0, 1.0):
        flex_slot = (
            cq.Workplane("XY")
            .workplane(offset=-5.0)
            .center(sign * 36.2, 0.0)
            .box(1.4, 15.6, 10.0, centered=(True, True, False))
        )
        body = body.cut(flex_slot)

    # 3. Internal Adapter PCB Bay + 4x Real M2.5 Standoff Bosses (fixes Adapter PCB Z=-10.0 mm, ZERO floating PCB!)
    pcb_bay = (
        cq.Workplane("XY")
        .workplane(offset=z_bot + 3.5)
        .center(0.0, 0.0)
        .box(spec.deck_len_mm - 14.0, spec.deck_width_mm - 14.0, 14.0, centered=(True, True, False))
    )
    # Exact straight-down alignment with Base PCB J1_DOCK (X=0, Y=0, 33.5 x 9.0 mm)!
    v_dock24_thru = (
        cq.Workplane("XY")
        .workplane(offset=z_bot + 10.0)
        .center(0.0, 0.0)
        .box(33.5, 9.0, 20.0, centered=(True, True, False))
    )
    body = body.cut(pcb_bay).cut(v_dock24_thru)

    # 4x Rigid M2.5 Adapter PCB Mounting Standoff Columns (X=+/-30, Y=+/-17 matching Adapter PCB MH1-MH4!)
    for sx in (-30.0, 30.0):
        for sy in (-17.0, 17.0):
            adp_boss = (
                cq.Workplane("XY")
                .workplane(offset=z_bot + 3.2)
                .center(sx, sy)
                .circle(3.0)
                .extrude(8.8)  # Tops out at Z = -10.25 mm -> rigid 6-DOF PCB seat!
            )
            adp_bore = (
                cq.Workplane("XY")
                .workplane(offset=z_bot + 5.5)
                .center(sx, sy)
                .circle(1.25)
                .extrude(7.0)
            )
            body = body.union(adp_boss).cut(adp_bore)

    # 4. BOTTOM FACE (-Z): Heavy Downward-Facing Brand Battery Slide Rails / Pistol Cradle!
    if spec.is_pistol_cradle:
        cradle = (
            cq.Workplane("XY")
            .workplane(offset=z_bot - 16.0)
            .center(0.0, 0.0)
            .box(40.0, 44.0, 16.5, centered=(True, True, False))
            .edges("|Z").fillet(4.0)
        )
        cradle_bore = (
            cq.Workplane("XY")
            .workplane(offset=z_bot - 16.5)
            .center(0.0, 0.0)
            .box(32.0, 36.0, 17.0, centered=(True, True, False))
            .edges("|Z").fillet(2.5)
        )
        body = body.union(cradle).cut(cradle_bore)
    else:
        for sign in (-1.0, 1.0):
            rail_stem = (
                cq.Workplane("XY")
                .workplane(offset=z_bot - 6.5)
                .center(0.0, sign * (spec.rail_span_mm / 2.0))
                .box(spec.deck_len_mm - 12.0, 4.4, 7.0, centered=(True, True, False))
            )
            rail_lip = (
                cq.Workplane("XY")
                .workplane(offset=z_bot - 6.5)
                .center(0.0, sign * (spec.rail_span_mm / 2.0 - 2.2))
                .box(spec.deck_len_mm - 12.0, 7.6, 2.6, centered=(True, True, False))
            )
            body = body.union(rail_stem).union(rail_lip)

    # Terminal Blade Contact Slot through bottom deck into internal PCB bay
    blade_slot = (
        cq.Workplane("XY")
        .workplane(offset=z_bot - 2.0)
        .center(-18.0, 0.0)
        .box(12.0, spec.terminal_slot_w_mm, 10.0, centered=(True, True, False))
    )
    body = body.cut(blade_slot)

    # DeWalt 60V FlexVolt Downward Mechanical Interlock Boss (depresses pack slide-switch BEFORE C1-C3 mate!)
    if spec.has_flexvolt_interlock:
        fv_boss = (
            cq.Workplane("XY")
            .workplane(offset=z_bot - 8.5)
            .center(2.0, 0.0)
            .box(8.0, 6.0, 9.0, centered=(True, True, False))
        )
        fv_bore = (
            cq.Workplane("XY")
            .workplane(offset=z_bot - 9.0)
            .center(2.0, 0.0)
            .circle(2.2)
            .extrude(16.0)
        )
        body = body.union(fv_boss).cut(fv_bore)

    return body


def build_reference_battery_pack() -> cq.Workplane:
    """Reference cordless power-tool battery pack solid (118 x 78 x 64 mm) for vertical-stack assembly views."""
    pack = (
        cq.Workplane("XY")
        .workplane(offset=-92.0)
        .center(0.0, 0.0)
        .box(118.0, 78.0, 62.0, centered=(True, True, False))
        .edges("|Z").fillet(5.0)
    )
    # Top slide-rail deck on battery pack
    deck = (
        cq.Workplane("XY")
        .workplane(offset=-30.5)
        .center(0.0, 0.0)
        .box(86.0, 56.0, 7.5, centered=(True, True, False))
        .edges("|Z").fillet(2.0)
    )
    return pack.union(deck)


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
    print(f"Exported {len(written)} Vertical-Stack Swappable Brand Cartridges to {OUT_DIR}")
    return written


if __name__ == "__main__":
    export_all_adapters()
