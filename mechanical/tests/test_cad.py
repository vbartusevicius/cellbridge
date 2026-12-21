"""Mechanical CAD Single-Solid, Zero-Interference, Load-Path, Blind-Hole & Drawing Audit Tests."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import cadquery as cq
import pytest

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "mechanical" / "cad"))

from adapters import ADAPTER_SPECS, build_adapter, export_all_adapters  # noqa: E402
from drawings import generate_drawings  # noqa: E402
from enclosure import build_base_parts, export_base_enclosure, load_spec  # noqa: E402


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

    # Pairwise interference check across ALL 5 parts (Tray, Lid, Diffuser, Bumper, Reference PCB)
    names = list(parts.keys())
    for i in range(len(names)):
        for j in range(i + 1, len(names)):
            s1, s2 = parts[names[i]].val(), parts[names[j]].val()
            inter = s1.intersect(s2)
            vol = inter.Volume() if inter is not None else 0.0
            assert vol < 1e-3, f"3D interference between {names[i]} and {names[j]}: {vol:.3f} mm3"


def test_blind_buzzer_diaphragm_and_m3_standoff_load_path() -> None:
    spec = load_spec()
    parts = build_base_parts(spec)
    lid = parts["cellbridge_base_lid"].val()
    tray = parts["cellbridge_base_tray"].val()
    H = float(spec["mechanical"]["enclosure_mm"]["height"])

    # Verify blind buzzer diaphragm over BZ1 is SEALED (solid at roof skin Z = H - 0.4 mm, hollow at Z = H - 1.5 mm)
    bzx = float(spec["ui_anchors_mm"]["BZ1_BUZZER"]["x"])
    bzy = -float(spec["ui_anchors_mm"]["BZ1_BUZZER"]["y"])
    assert lid.isInside(cq.Vector(bzx, bzy, H - 0.40)), "Buzzer roof skin must remain sealed (no dust hole!)"
    assert not lid.isInside(cq.Vector(bzx, bzy, H - 1.50)), "Buzzer internal thinning pocket missing"

    # Verify M3 boss continuous load path down to tray floor (solid at Z = 0.4 mm under pilot bore, solid wall at r=2.6 mm)
    mx = float(spec["mechanical"]["enclosure_mm"]["pcb_mounting_pitch_x"]) / 2.0
    my = float(spec["mechanical"]["enclosure_mm"]["pcb_mounting_pitch_y"]) / 2.0
    assert tray.isInside(cq.Vector(mx, my, 0.40)), "M3 boss floor must remain blind (no thru-hole)"
    assert tray.isInside(cq.Vector(mx + 2.6, my, 5.0)), "M3 boss standoff wall missing"


def test_all_5_swappable_adapters_single_solid() -> None:
    for aspec in ADAPTER_SPECS:
        wp = build_adapter(aspec)
        solid = wp.val()
        solids = solid.Solids()
        assert len(solids) == 1, f"{aspec.slug} must be Solids=1, got {len(solids)}"
        assert solid.Volume() > 10000.0
        # Verify unobstructed XT60 (y=+10.5) & 14P Dock (y=-3.0) bulkhead passage from nose_recess into pcb_bay!
        assert not solid.isInside(cq.Vector(9.0, 10.5, 12.0)), f"{aspec.slug} XT60 dock channel blocked!"
        assert not solid.isInside(cq.Vector(9.0, -3.0, 12.0)), f"{aspec.slug} 14P signal dock channel blocked!"


def test_cad_audit_script_on_steps_and_svgs() -> None:
    # 1. Full 5-part Base Unit assembly (Tray + Lid + Diffuser + Bumper + Ref PCB) -> 0 interference!
    res = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "cad_audit.py"), str(ROOT / "mechanical" / "build")],
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0, f"Base assembly cad_audit failed:\n{res.stdout}\n{res.stderr}"

    # 2. Each swappable brand adapter audited individually (mutually exclusive cartridges)
    for step_p in sorted((ROOT / "mechanical" / "build" / "adapters").glob("*.step")):
        ares = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "cad_audit.py"), str(step_p)],
            capture_output=True,
            text=True,
            check=False,
        )
        assert ares.returncode == 0, f"Adapter cad_audit failed on {step_p.name}:\n{ares.stdout}\n{ares.stderr}"

    # 3. Verify HLR SVG drawings have zero overlapping text labels
    for svg_p in sorted((ROOT / "mechanical" / "drawings").glob("*.svg")):
        sres = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "cad_audit.py"), "--check-svg", str(svg_p)],
            capture_output=True,
            text=True,
            check=False,
        )
        assert sres.returncode == 0, f"SVG text overlap in {svg_p.name}:\n{sres.stdout}\n{sres.stderr}"
