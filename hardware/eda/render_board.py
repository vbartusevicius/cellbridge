#!/usr/bin/env python3
"""Render crisp 200% realistic green-soldermask PCB SVGs for ALL 4 layers + silkscreen & DRC status.

Outputs (written to hardware/build/render/, hardware/releases/evt-reva/board/renders/, and docs/assets/):
  - pcb_top.svg              : Top F.Cu + ENIG Gold Pads + F.Fab faint + crisp white F.SilkS (200% zoom)
  - pcb_bottom.svg           : Bottom B.Cu mirrored + Gold Pads + B.Fab faint + crisp white B.SilkS (200% zoom)
  - pcb_in1_gnd.svg          : Inner Layer 1 (In1.Cu GND Plane + thermal reliefs + vias, 200% zoom)
  - pcb_in2_pwr.svg          : Inner Layer 2 (In2.Cu Power/Signal routing + vias, 200% zoom)
  - pcb_all_layers_sheet.svg : Unified 2x2 high-contrast 4-layer engineering inspection sheet
"""

from __future__ import annotations

import html
import json
import subprocess
from pathlib import Path

import pcbnew

ROOT = Path(__file__).resolve().parents[2]
PCB_PATH = ROOT / "hardware" / "build" / "cellbridge_base.kicad_pcb"
OUT_DIR = ROOT / "hardware" / "build" / "render"
REL_RENDERS = ROOT / "hardware" / "releases" / "evt-reva" / "board" / "renders"
ASSETS_DIR = ROOT / "docs" / "assets"

SVG_ZOOM = 2.0  # 200% true physical scale (104x64 mm -> 220x148 mm crisp SVG!)
MARGIN = 3.5
HEADER = 5.0

CANVAS_BG = "#101412"
MASK = "#1a5630"
MASK_COPPER = "#34a45a"
INNER_BG = "#0d1410"
IN1_COPPER = "#d48a3b"
IN2_COPPER = "#4895ef"
PAD = "#e8c04f"
VIA_RING = "#d1ab47"
HOLE = "#080a09"
SILK = "#f6f8f6"
OK_TEXT = "#3ddc84"
ERR_TEXT = "#ff4d4d"


def _mm(v: int) -> float:
    return pcbnew.ToMM(v)


def _outlines(polyset: pcbnew.SHAPE_POLY_SET) -> list[list[list[tuple[float, float]]]]:
    shapes = []
    for i in range(polyset.OutlineCount()):
        rings = [polyset.Outline(i)] + [polyset.Hole(i, h) for h in range(polyset.HoleCount(i))]
        shapes.append([[(_mm(r.CPoint(k).x), _mm(r.CPoint(k).y)) for k in range(r.PointCount())] for r in rings])
    return shapes


def _item_shapes(item, layer: int) -> list[list[list[tuple[float, float]]]]:
    ps = pcbnew.SHAPE_POLY_SET()
    item.TransformShapeToPolygon(ps, layer, 0, pcbnew.FromMM(0.012), pcbnew.ERROR_INSIDE)
    return _outlines(ps)


class BoardCanvas:
    def __init__(self, bounds: tuple[float, float, float, float], mirror: bool, background: str = CANVAS_BG):
        self.x0, self.y0, self.x1, self.y1 = bounds
        self.mirror = mirror
        self.background = background
        self.w = (self.x1 - self.x0) + 2 * MARGIN
        self.h = (self.y1 - self.y0) + 2 * MARGIN + HEADER
        self.svg: list[str] = []

    def pt(self, x: float, y: float) -> tuple[float, float]:
        sx = (self.x1 - x) if self.mirror else (x - self.x0)
        return sx + MARGIN, (y - self.y0) + MARGIN + HEADER

    def shape(self, rings: list[list[tuple[float, float]]], fill: str, opacity: float = 1.0) -> None:
        valid = [r for r in rings if len(r) > 2]
        if not valid:
            return
        d = " ".join("M " + " L ".join(f"{self.pt(*p)[0]:.2f} {self.pt(*p)[1]:.2f}" for p in r) + " Z" for r in valid)
        self.svg.append(f'<path d="{d}" fill="{fill}" fill-opacity="{opacity:.2f}" fill-rule="evenodd"/>')

    def circle(self, x: float, y: float, r: float, fill: str | None = None, stroke: str | None = None, width: float = 0.14) -> None:
        cx, cy = self.pt(x, y)
        self.svg.append(
            f'<circle cx="{cx:.2f}" cy="{cy:.2f}" r="{r:.2f}" '
            f'fill="{fill or "none"}" stroke="{stroke or "none"}" stroke-width="{width:.2f}"/>'
        )

    def text(self, x: float, y: float, label: str, fill: str, size: float, *, absolute: bool = False, anchor: str = "middle") -> None:
        tx, ty = (x, y) if absolute else self.pt(x, y)
        self.svg.append(
            f'<text x="{tx:.2f}" y="{ty:.2f}" text-anchor="{anchor}" dominant-baseline="central" '
            f'font-family="DejaVu Sans, Helvetica, Arial, sans-serif" font-weight="700" '
            f'font-size="{size:.2f}" fill="{fill}">{html.escape(label)}</text>'
        )

    def inner_markup(self) -> str:
        return f'<rect width="{self.w:.2f}" height="{self.h:.2f}" fill="{self.background}"/>' + "".join(self.svg)

    def save(self, stem: Path) -> Path:
        svg = (
            f'<svg xmlns="http://www.w3.org/2000/svg" '
            f'width="{self.w * SVG_ZOOM:.2f}mm" height="{self.h * SVG_ZOOM:.2f}mm" '
            f'viewBox="0 0 {self.w:.2f} {self.h:.2f}">'
            f'{self.inner_markup()}</svg>'
        )
        out = stem.with_suffix(".svg")
        out.write_text(svg, encoding="utf-8")
        return out


def _draw_board_outline(c: BoardCanvas, board: pcbnew.BOARD, fill: str) -> None:
    ps = pcbnew.SHAPE_POLY_SET()
    board.GetBoardPolygonOutlines(ps, False)
    for rings in _outlines(ps):
        c.shape(rings, fill)


def _draw_copper(c: BoardCanvas, board: pcbnew.BOARD, layer: int, color: str, opacity: float = 1.0) -> None:
    for z in board.Zones():
        if z.GetIsRuleArea() or not z.IsOnLayer(layer):
            continue
        for rings in _outlines(z.GetFilledPolysList(layer)):
            c.shape(rings, color, opacity)
    for tr in board.GetTracks():
        if tr.Type() == pcbnew.PCB_TRACE_T and tr.IsOnLayer(layer):
            for rings in _item_shapes(tr, layer):
                c.shape(rings, color, opacity)


def _draw_vias(c: BoardCanvas, board: pcbnew.BOARD, layer: int, ring_color: str) -> None:
    for v in board.GetTracks():
        if v.Type() == pcbnew.PCB_VIA_T and v.IsOnLayer(layer):
            p = v.GetPosition()
            c.circle(_mm(p.x), _mm(p.y), _mm(v.GetWidth(layer)) / 2.0, fill=ring_color)
            c.circle(_mm(p.x), _mm(p.y), _mm(v.GetDrillValue()) / 2.0, fill=HOLE)


def _draw_pads_and_holes(c: BoardCanvas, board: pcbnew.BOARD, layer: int) -> None:
    for fp in board.Footprints():
        for pad in fp.Pads():
            is_npth = pad.GetAttribute() == pcbnew.PAD_ATTRIB_NPTH
            if not is_npth and pad.IsOnLayer(layer):
                for rings in _item_shapes(pad, layer):
                    c.shape(rings, PAD)
            if pad.GetDrillSize().x > 0:
                p = pad.GetPosition()
                c.circle(_mm(p.x), _mm(p.y), _mm(pad.GetDrillSize().x) / 2.0, fill=HOLE)


def _draw_fab_bodies(c: BoardCanvas, board: pcbnew.BOARD, fab_layer: int) -> None:
    for fp in board.Footprints():
        if fp.GetReference().startswith("MH"):
            continue
        for gi in fp.GraphicalItems():
            if gi.GetLayer() == fab_layer:
                for rings in _item_shapes(gi, fab_layer):
                    c.shape(rings, "#b7d8c2", opacity=0.20)


def _draw_silk(c: BoardCanvas, board: pcbnew.BOARD, silk_layer: int) -> None:
    for item in board.GetDrawings():
        if item.GetLayer() != silk_layer:
            continue
        if isinstance(item, pcbnew.PCB_TEXT):
            ps = pcbnew.SHAPE_POLY_SET()
            item.TransformTextToPolySet(ps, 0, pcbnew.FromMM(0.012), pcbnew.ERROR_INSIDE)
            for rings in _outlines(ps):
                c.shape(rings, SILK)
        else:
            for rings in _item_shapes(item, silk_layer):
                c.shape(rings, SILK)
    for fp in board.Footprints():
        for gi in fp.GraphicalItems():
            if gi.GetLayer() == silk_layer:
                for rings in _item_shapes(gi, silk_layer):
                    c.shape(rings, SILK)
        ref_txt = fp.Reference()
        if ref_txt.GetLayer() == silk_layer and ref_txt.IsVisible():
            ps = pcbnew.SHAPE_POLY_SET()
            ref_txt.TransformTextToPolySet(ps, 0, pcbnew.FromMM(0.012), pcbnew.ERROR_INSIDE)
            for rings in _outlines(ps):
                c.shape(rings, SILK)


def _drc_summary() -> tuple[int, int]:
    drc_json = OUT_DIR / "drc_render.json"
    subprocess.run(
        ["kicad-cli", "pcb", "drc", "--severity-error", "--format", "json", "--output", str(drc_json), str(PCB_PATH)],
        capture_output=True,
        check=False,
    )
    report = json.loads(drc_json.read_text(encoding="utf-8"))
    drc_json.unlink(missing_ok=True)
    errs = len([v for v in report.get("violations", []) if v.get("severity") == "error"])
    unconn = len(report.get("unconnected_items", []))
    return errs, unconn


def render_all() -> list[Path]:
    assert PCB_PATH.is_file(), f"Missing {PCB_PATH}; run hardware/eda/build_pcb.py inside Docker eda first"
    for d in (OUT_DIR, REL_RENDERS, ASSETS_DIR):
        d.mkdir(parents=True, exist_ok=True)

    board = pcbnew.LoadBoard(str(PCB_PATH))
    bb = board.GetBoardEdgesBoundingBox()
    bounds = (_mm(bb.GetLeft()), _mm(bb.GetTop()), _mm(bb.GetRight()), _mm(bb.GetBottom()))
    bw_mm, bh_mm = bounds[2] - bounds[0], bounds[3] - bounds[1]
    drc_errs, unconn = _drc_summary()
    badge_col = OK_TEXT if (drc_errs == 0 and unconn == 0) else ERR_TEXT
    status = f"DRC: {drc_errs} err / {unconn} open  (200%)"

    # 1. Top (F.Cu + F.SilkS + F.Fab + ENIG Gold Pads)
    c_top = BoardCanvas(bounds, mirror=False)
    _draw_board_outline(c_top, board, MASK)
    _draw_copper(c_top, board, pcbnew.F_Cu, MASK_COPPER, opacity=0.94)
    _draw_vias(c_top, board, pcbnew.F_Cu, VIA_RING)
    _draw_pads_and_holes(c_top, board, pcbnew.F_Cu)
    _draw_fab_bodies(c_top, board, pcbnew.F_Fab)
    _draw_silk(c_top, board, pcbnew.F_SilkS)
    c_top.text(MARGIN, HEADER * 0.55, f"L1 TOP (F.Cu + F.SilkS) | {bw_mm:.0f} x {bh_mm:.0f} mm 4L", SILK, 1.85, absolute=True, anchor="start")
    c_top.text(c_top.w - MARGIN, HEADER * 0.55, status, badge_col, 1.75, absolute=True, anchor="end")

    # 2. Bottom Mirrored (B.Cu + B.SilkS + B.Fab + Gold Pads)
    c_bot = BoardCanvas(bounds, mirror=True)
    _draw_board_outline(c_bot, board, MASK)
    _draw_copper(c_bot, board, pcbnew.B_Cu, MASK_COPPER, opacity=0.94)
    _draw_vias(c_bot, board, pcbnew.B_Cu, VIA_RING)
    _draw_pads_and_holes(c_bot, board, pcbnew.B_Cu)
    _draw_fab_bodies(c_bot, board, pcbnew.B_Fab)
    _draw_silk(c_bot, board, pcbnew.B_SilkS)
    c_bot.text(MARGIN, HEADER * 0.55, "L4 BOTTOM MIRRORED (B.Cu + B.SilkS)", SILK, 1.85, absolute=True, anchor="start")
    c_bot.text(c_bot.w - MARGIN, HEADER * 0.55, status, badge_col, 1.75, absolute=True, anchor="end")

    # 3. Inner Layer 1 (In1.Cu GND Plane)
    c_in1 = BoardCanvas(bounds, mirror=False, background=INNER_BG)
    _draw_board_outline(c_in1, board, "#142019")
    _draw_copper(c_in1, board, pcbnew.In1_Cu, IN1_COPPER, opacity=0.90)
    _draw_vias(c_in1, board, pcbnew.In1_Cu, PAD)
    _draw_pads_and_holes(c_in1, board, pcbnew.In1_Cu)
    c_in1.text(MARGIN, HEADER * 0.55, "L2 INNER 1 (In1.Cu Solid GND Plane)", "#ffd166", 1.85, absolute=True, anchor="start")
    c_in1.text(c_in1.w - MARGIN, HEADER * 0.55, status, badge_col, 1.75, absolute=True, anchor="end")

    # 4. Inner Layer 2 (In2.Cu Power & Signal Routing)
    c_in2 = BoardCanvas(bounds, mirror=False, background=INNER_BG)
    _draw_board_outline(c_in2, board, "#121926")
    _draw_copper(c_in2, board, pcbnew.In2_Cu, IN2_COPPER, opacity=0.94)
    _draw_vias(c_in2, board, pcbnew.In2_Cu, PAD)
    _draw_pads_and_holes(c_in2, board, pcbnew.In2_Cu)
    c_in2.text(MARGIN, HEADER * 0.55, "L3 INNER 2 (In2.Cu Power & Signal)", "#90e0ef", 1.85, absolute=True, anchor="start")
    c_in2.text(c_in2.w - MARGIN, HEADER * 0.55, status, badge_col, 1.75, absolute=True, anchor="end")

    canvases = [
        ("pcb_top", c_top),
        ("pcb_bottom", c_bot),
        ("pcb_in1_gnd", c_in1),
        ("pcb_in2_pwr", c_in2),
    ]
    written: list[Path] = []
    rel_board_dir = REL_RENDERS.parent
    for stem_name, cv in canvases:
        p = cv.save(OUT_DIR / stem_name)
        written.append(p)
        raw = p.read_bytes()
        (REL_RENDERS / p.name).write_bytes(raw)
        (rel_board_dir / p.name).write_bytes(raw)
        (ASSETS_DIR / p.name).write_bytes(raw)

    # 5. Unified 2x2 4-Layer Composite Sheet (200% crisp SVG!)
    gap = 4.0
    sw = c_top.w * 2 + gap
    sh = c_top.h * 2 + gap
    sheet_svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" '
        f'width="{sw * 1.5:.2f}mm" height="{sh * 1.5:.2f}mm" '
        f'viewBox="0 0 {sw:.2f} {sh:.2f}">'
        f'<rect width="100%" height="100%" fill="#0b0e0d"/>'
        f'<g transform="translate(0,0)">{c_top.inner_markup()}</g>'
        f'<g transform="translate({c_top.w + gap:.2f},0)">{c_bot.inner_markup()}</g>'
        f'<g transform="translate(0,{c_top.h + gap:.2f})">{c_in1.inner_markup()}</g>'
        f'<g transform="translate({c_top.w + gap:.2f},{c_top.h + gap:.2f})">{c_in2.inner_markup()}</g>'
        f'</svg>'
    )
    sheet_p = OUT_DIR / "pcb_all_layers_sheet.svg"
    sheet_p.write_text(sheet_svg, encoding="utf-8")
    (REL_RENDERS / sheet_p.name).write_text(sheet_svg, encoding="utf-8")
    (rel_board_dir / sheet_p.name).write_text(sheet_svg, encoding="utf-8")
    (ASSETS_DIR / sheet_p.name).write_text(sheet_svg, encoding="utf-8")
    # Also update legacy top/bottom filenames directly in hardware/releases/evt-reva/board/ & docs/assets/!
    (rel_board_dir / "cellbridge_base_top.svg").write_bytes((OUT_DIR / "pcb_top.svg").read_bytes())
    (rel_board_dir / "cellbridge_base_bottom.svg").write_bytes((OUT_DIR / "pcb_bottom.svg").read_bytes())
    (ASSETS_DIR / "cellbridge_base_top.svg").write_bytes((OUT_DIR / "pcb_top.svg").read_bytes())
    (ASSETS_DIR / "cellbridge_base_bottom.svg").write_bytes((OUT_DIR / "pcb_bottom.svg").read_bytes())
    written.append(sheet_p)
    print(f"Rendered {len(written)} crisp 200% PCB SVGs (ALL 4 layers + silk) to {REL_RENDERS} & {ASSETS_DIR}")
    return written


if __name__ == "__main__":
    render_all()
