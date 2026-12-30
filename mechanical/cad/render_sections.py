"""Render 3 diagnostic views with real part boxes: base with lid off, section through dock, DeWalt opened."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import cadquery as cq

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "mechanical" / "cad"))

from adapters import ADAPTER_SPECS, build_adapter_parts
from enclosure import build_base_parts
from render_3d import RenderItem, render_shaded_3d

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


if __name__ == "__main__":
    render_base_lid_off()
    render_dock_section()
