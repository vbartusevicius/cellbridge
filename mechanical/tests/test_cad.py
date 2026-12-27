"""Mechanical CAD Tests: Vertical-Stack Single-Solid, Zero-Interference, Hidden LED Skin,
True C-Shaped Buttons, Blind Buzzer, Underside Dovetail Dock & High-Contrast HLR SVG Audit."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import cadquery as cq
import pytest

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "mechanical" / "cad"))

from adapters import ADAPTER_SPECS, CLAMP_BOLTS, build_adapter_parts, export_all_adapters  # noqa: E402
from drawings import generate_drawings  # noqa: E402
from enclosure import (  # noqa: E402
    LED_XS,
    LED_Y,
    build_base_parts,
    build_dock_blank_plug,
    export_base_enclosure,
    load_spec,
)


@pytest.fixture(scope="module", autouse=True)
def _build_all_cad() -> None:
    export_base_enclosure()
    export_all_adapters()
    generate_drawings()


def test_base_enclosure_single_solid_and_zero_interference() -> None:
    parts = build_base_parts()
    for name, wp in parts.items():
        solids = wp.val().Solids()
        assert len(solids) == 1, f"{name} must be single-solid (Solids=1), got {len(solids)}"
        assert wp.val().Volume() > 100.0, f"{name} volume suspiciously tiny"

    # Pairwise interference check across ALL 4 Base parts (Tray, Lid, Drop Bumper, Reference PCB)
    names = list(parts.keys())
    for i in range(len(names)):
        for j in range(i + 1, len(names)):
            s1, s2 = parts[names[i]].val(), parts[names[j]].val()
            inter = s1.intersect(s2)
            vol = inter.Volume() if inter is not None else 0.0
            assert vol < 1e-3, f"3D interference between {names[i]} and {names[j]}: {vol:.3f} mm3"


def test_hidden_leds_blind_buzzer_and_vertical_dock_alignment() -> None:
    spec = load_spec()
    parts = build_base_parts(spec)
    lid = parts["cellbridge_base_lid"].val()
    tray = parts["cellbridge_base_tray"].val()
    H = float(spec["mechanical"]["enclosure_mm"]["height"])

    # 1. Verify ALL 3 Hidden LEDs have continuous solid 0.40 mm plastic roof skin (ZERO cut-through holes!)
    for lx in LED_XS:
        assert lid.isInside(cq.Vector(lx, LED_Y, H - 0.20)), f"Hidden LED at X={lx} roof skin pierced!"
        assert not lid.isInside(cq.Vector(lx, LED_Y, H - 1.50)), f"Hidden LED at X={lx} light-baffle bore missing!"

    # 2. Buzzer removed from board — no diaphragm test.

    # 3. Verify Base Tray underside UNIFIED 18P (2x9) vertical dock aperture at (X=0, Y=0) passes cleanly through deck!
    assert not tray.isInside(cq.Vector(0.0, 0.0, 5.0)), "Base underside vertical 18P dock bay blocked!"
    assert not tray.isInside(cq.Vector(-10.0, 0.0, 5.0)), "Base underside 18P PACK+ pins blocked!"
    assert not tray.isInside(cq.Vector(10.0, 0.0, 5.0)), "Base underside 18P I2C signal pins blocked!"
    # 3b. Verify deep guide-pin sockets: bore open at Z=6.5, sealed roof at Z=7.0 (boss edge).
    #     Bore ends at Z=6.7, boss top at 7.55, roof = 0.85 mm (>=0.8 required).
    #     No opening from dock bay into PCB cavity except the dock aperture.
    for gx in (-27.0, 27.0):
        for gy in (-17.0, 17.0):
            assert not tray.isInside(cq.Vector(gx, gy, 6.5)), f"Guide socket ({gx},{gy}) not deep enough at Z=6.5!"
            # Bore sealed: center should be solid at Z=7.0 (above bore top 6.7, below boss top 7.55).
            assert tray.isInside(cq.Vector(gx, gy, 7.0)), f"Guide socket ({gx},{gy}) bore not sealed at Z=7.0!"
            # Boss wall solid at Z=7.3.
            assert tray.isInside(cq.Vector(gx + 3.5, gy, 7.3)), f"Guide socket boss ({gx},{gy}) pierced!"

    # 4. Verify M3 standoff continuous load path
    mx = float(spec["mechanical"]["enclosure_mm"]["pcb_mounting_pitch_x"]) / 2.0
    my = float(spec["mechanical"]["enclosure_mm"]["pcb_mounting_pitch_y"]) / 2.0
    assert tray.isInside(cq.Vector(mx + 2.5, my, 7.2)), "M3 standoff wall missing!"

    # 5. Verify Base Tray owns BOTH integrated +/-X spring-click push-release latches + CLOSED 0.80 mm bottom floor!
    for sign in (-1.0, 1.0):
        assert tray.isInside(cq.Vector(sign * 41.6, 6.75, 0.40)), f"Latch pocket bottom floor ({sign}) pierced!"
        assert tray.isInside(cq.Vector(sign * 31.6, 0.0, 1.6)), f"Base Tray inward click-hook ({sign}) missing!"
        assert tray.isInside(cq.Vector(sign * 50.5, 14.5, 2.5)), f"Base Tray push-release button ({sign}) missing!"
        assert tray.isInside(cq.Vector(sign * 43.0, 7.2, 2.5)), f"Base Tray fulcrum flexure strap ({sign}) missing!"
        assert not tray.isInside(cq.Vector(sign * 36.5, 14.5, 2.6)), f"Base Tray coil-spring pocket ({sign}) missing!"

    # 6. Verify captive snap-fit 18P Dock Blanking Plug is Solids=1 and mates with 0.0 mm3 interference!
    plug = build_dock_blank_plug().val()
    assert len(plug.Solids()) == 1, f"18P blanking plug must be Solids=1, got {len(plug.Solids())}"
    inter_p = plug.intersect(tray)
    vol_p = inter_p.Volume() if inter_p is not None else 0.0
    assert vol_p < 1e-3, f"3D interference between 18P blanking plug and Base Tray: {vol_p:.3f} mm3"


def test_all_5_vertical_stack_adapters_single_solid_and_zero_clash_with_base() -> None:
    base_tray = build_base_parts()["cellbridge_base_tray"].val()
    for aspec in ADAPTER_SPECS:
        upper_wp, lower_wp = build_adapter_parts(aspec)
        upper, lower = upper_wp.val(), lower_wp.val()
        assert len(upper.Solids()) == 1, f"{aspec.slug}_upper must be Solids=1, got {len(upper.Solids())}"
        assert len(lower.Solids()) == 1, f"{aspec.slug}_lower must be Solids=1, got {len(lower.Solids())}"
        assert upper.Volume() > 10000.0 and lower.Volume() > 8000.0

        # 0.0 mm3 interference between Upper Dock Carrier and Lower Bolted Brand Shoe!
        inter_hl = upper.intersect(lower)
        vol_hl = inter_hl.Volume() if inter_hl is not None else 0.0
        assert vol_hl < 1e-3, f"3D interference between {aspec.slug} upper and lower halves: {vol_hl:.3f} mm3"

        # Verify unobstructed vertical 18P (2x9) blind-mate dock channel at (X=0, Y=0) straight into Base!
        assert not upper.isInside(cq.Vector(0.0, 0.0, 0.0)), f"{aspec.slug} vertical 18P dock channel blocked!"
        assert not upper.isInside(cq.Vector(-10.0, 0.0, 0.0)), f"{aspec.slug} vertical 18P PACK+ channel blocked!"
        assert not upper.isInside(cq.Vector(10.0, 0.0, 0.0)), f"{aspec.slug} vertical 18P I2C signal channel blocked!"

        # Verify adapter has ONLY passive recessed catch notches (ZERO protruding latch hooks/grips on adapters!)
        for sign in (-1.0, 1.0):
            assert not upper.isInside(cq.Vector(sign * 31.6, 0.0, 1.6)), f"{aspec.slug} passive catch notch ({sign}) missing!"
            assert upper.isInside(cq.Vector(sign * 31.6, 0.0, 3.2)), f"{aspec.slug} upper notch catch lip ({sign}) missing!"
            assert not upper.isInside(cq.Vector(sign * 34.0, 0.0, 1.6)), f"{aspec.slug} must NOT have protruding latch hooks!"

        # Verify 4x M3 clamping bolt bores & solid rear plastic backstop wall around OEM terminal pocket!
        for bx, by in CLAMP_BOLTS:
            assert not upper.isInside(cq.Vector(bx, by, -12.0)), f"{aspec.slug} M3 heat-set insert bore ({bx},{by}) missing!"
            assert not lower.isInside(cq.Vector(bx, by, -18.0)), f"{aspec.slug} M3 clamp thru-bolt hole ({bx},{by}) missing!"
        # Verify EVERY SINGLE vendor terminal blade (i = 0 .. n_blades-1) sits 100% unobstructed inside rail bay!
        pitch = aspec.blade_span_mm / max(aspec.n_blades - 1, 1)
        y0 = -aspec.blade_span_mm / 2.0
        for i in range(aspec.n_blades):
            by = y0 + i * pitch
            assert not lower.isInside(cq.Vector(aspec.pocket_x_mm, by, -25.0)), (
                f"{aspec.slug} blade #{i + 1}/{aspec.n_blades} at Y={by:.2f} mm is clipped/buried by rail!"
            )
        assert lower.isInside(cq.Vector(aspec.pocket_x_mm - aspec.pocket_l_mm / 2.0 - 3.5, 0.0, -18.0)), f"{aspec.slug} solid rear terminal backstop missing!"

        # Verify 0.0 mm3 interference when locked straight-down (-Z) into Base Tray's drop-in bay!
        for part_name, solid in (("upper", upper), ("lower", lower)):
            inter = solid.intersect(base_tray)
            vol = inter.Volume() if inter is not None else 0.0
            assert vol < 1e-3, f"3D interference between {aspec.slug}_{part_name} and Base Tray: {vol:.3f} mm3"


def test_cad_audit_script_on_steps_and_svgs() -> None:
    # 1. Full 4-part Base Unit assembly (Tray + Lid + Bumper + Ref PCB) -> 0 interference!
    res = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "cad_audit.py"), str(ROOT / "mechanical" / "build")],
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0, f"Base assembly cad_audit failed:\n{res.stdout}\n{res.stderr}"

    # 2. Each swappable vertical-stack brand adapter audited individually
    for step_p in sorted((ROOT / "mechanical" / "build" / "adapters").glob("*.step")):
        ares = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "cad_audit.py"), str(step_p)],
            capture_output=True,
            text=True,
            check=False,
        )
        assert ares.returncode == 0, f"Adapter cad_audit failed on {step_p.name}:\n{ares.stdout}\n{ares.stderr}"

    # 3. Verify ALL 3 high-contrast HLR SVG drawings have zero overlapping text labels!
    for svg_p in sorted((ROOT / "mechanical" / "drawings").glob("*.svg")):
        sres = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "cad_audit.py"), "--check-svg", str(svg_p)],
            capture_output=True,
            text=True,
            check=False,
        )
        assert sres.returncode == 0, f"SVG text overlap in {svg_p.name}:\n{sres.stdout}\n{sres.stderr}"
