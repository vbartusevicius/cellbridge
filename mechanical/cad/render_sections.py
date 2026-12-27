#!/usr/bin/env python3
"""Render 3 diagnostic views with real part boxes: base with lid off, section through dock, DeWalt opened."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import cadquery as cq

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "mechanical" / "cad"))

from adapters import ADAPTER_SPECS, build_adapter_parts, build_flexvolt_push_rod, build_flexvolt_spring_cap  # noqa: E402
from enclosure import build_base_parts  # noqa: E402
from render_3d import RenderItem, render_shaded_3d  # noqa: E402

OUT = ROOT / "mechanical" / "drawings"


def _part_box(part: dict, pcb_z0: float, pcb_t: float = 1.6) -> cq.Solid:
    x0, x1 = part["x0"], part["x1"]
    y0, y1 = part["y0"], part["y1"]
    h = part["height"]
    if part["side"] == "top":
        z0 = pcb_z0 + pcb_t
        z1 = z0 + h
    else:
        z1 = pcb_z0
        z0 = z1 - h
    return (
        cq.Workplane("XY")
        .box(x1 - x0, y1 - y0, z1 - z0, centered=False)
        .translate((x0, y0, z0))
        .val()
    )


def render_base_lid_off() -> Path:
    """Base with lid off, showing real part boxes on the PCB."""
    parts = build_base_parts()
    tray = parts["cellbridge_base_tray"]
    env = json.loads((ROOT / "mechanical" / "cad" / "board_envelopes.json").read_text())
    board = env["boards"]["base"]
    items = [RenderItem(tray, (52, 66, 86), spec=0.9)]
    for part in board["parts"]:
        box = _part_box(part, 8.4)
        items.append(RenderItem(cq.Workplane("XY").newObject([box]), (200, 80, 80), spec=0.6))
    img = render_shaded_3d(items, 800, 600, azim_deg=-48.0, elev_deg=30.0, bg_rgb=(248, 250, 252))
    out = OUT / "render_base_lid_off.png"
    img.save(out)
    print(f"Rendered base with lid off to {out}")
    return out


def render_dock_section() -> Path:
    """Section through the mated dock at Y=0 plane."""
    parts = build_base_parts()
    tray = parts["cellbridge_base_tray"]
    dewalt = next(s for s in ADAPTER_SPECS if s.slug == "adapter_dewalt_20v_60v")
    up, lo = build_adapter_parts(dewalt)
    # Section: cut everything at Y<0, keep Y>=0 half
    section_box = cq.Workplane("XY").box(200, 200, 200, centered=(True, True, False)).translate((0, -100, -100))
    tray_cut = tray.cut(section_box)
    up_cut = up.cut(section_box)
    lo_cut = lo.cut(section_box)
    items = [
        RenderItem(tray_cut, (52, 66, 86), spec=0.9),
        RenderItem(up_cut, (60, 70, 90), spec=0.8),
        RenderItem(lo_cut, (70, 80, 60), spec=0.8),
    ]
    img = render_shaded_3d(items, 800, 600, azim_deg=0.0, elev_deg=10.0, bg_rgb=(248, 250, 252))
    out = OUT / "render_dock_section.png"
    img.save(out)
    print(f"Rendered dock section to {out}")
    return out


def render_dewalt_opened() -> Path:
    """DeWalt adapter opened showing the D2F interlock bracket and push rod."""
    dewalt = next(s for s in ADAPTER_SPECS if s.slug == "adapter_dewalt_20v_60v")
    up, lo = build_adapter_parts(dewalt)
    rod = build_flexvolt_push_rod()
    import cadquery as cq

    import adapters as ad
    switch = cq.Workplane("XY").workplane(offset=ad.FV_FACE_Z).center(ad.FV_X + ad.FV_BODY_DX, 0).box(*ad.FV_BODY, centered=(True, True, False))
    half = cq.Workplane("XY").box(120, 60, 80, centered=(True, False, True)).translate((0, 0, -15))   # cut away +Y: section at Y=0
    items = [
        RenderItem(lo.cut(half), (150, 160, 130), spec=0.4),
        RenderItem(switch, (40, 40, 44), spec=0.6),
        RenderItem(rod, (200, 50, 50), spec=0.9),
        RenderItem(build_flexvolt_spring_cap(), (40, 110, 210), spec=0.9),
    ]
    img = render_shaded_3d(items, 800, 600, azim_deg=90.0, elev_deg=12.0, bg_rgb=(248, 250, 252))
    out = OUT / "render_dewalt_opened.png"
    img.save(out)
    print(f"Rendered DeWalt opened to {out}")
    return out


if __name__ == "__main__":
    render_base_lid_off()
    render_dock_section()
    render_dewalt_opened()
