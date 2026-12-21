#!/usr/bin/env python3
"""Generate color-coded HLR SVG engineering drawings for CellBridge Enclosure & Brand Adapters."""

from __future__ import annotations

import html
import xml.etree.ElementTree as ET
from pathlib import Path

import cadquery as cq

from adapters import ADAPTER_SPECS, build_adapter
from enclosure import build_base_parts

ROOT = Path(__file__).resolve().parent.parent.parent
DRAW_DIR = ROOT / "mechanical" / "drawings"
ASSETS_DIR = ROOT / "docs" / "assets"


def _shape_to_paths(wp: cq.Workplane, proj_dir: tuple[float, float, float]) -> str:
    tmp = DRAW_DIR / "_tmp_hlr.svg"
    cq.exporters.export(
        wp,
        str(tmp),
        exportType="SVG",
        opt={
            "width": 320,
            "height": 220,
            "marginLeft": 15,
            "marginTop": 15,
            "showAxes": False,
            "projectionDir": proj_dir,
            "strokeWidth": 0.45,
            "strokeColor": (26, 32, 44),
            "hiddenColor": (160, 174, 192),
            "showHidden": False,
        },
    )
    txt = tmp.read_text()
    tmp.unlink(missing_ok=True)
    root = ET.fromstring(txt)
    parts: list[str] = []
    for elem in root:
        parts.append(ET.tostring(elem, encoding="unicode"))
    return "\n".join(parts)


def generate_drawings() -> list[Path]:
    DRAW_DIR.mkdir(parents=True, exist_ok=True)
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)

    base = build_base_parts()
    # Combine Base Tray + Lid + Diffuser + Bumper into full visual assembly for Isometric + Top views
    asm = (
        base["cellbridge_base_tray"]
        .union(base["cellbridge_base_lid"])
        .union(base["cellbridge_rgb_diffuser"])
        .union(base["cellbridge_bumper_frame"])
    )

    iso_svg = _shape_to_paths(asm, (1.0, -1.2, 0.9))
    top_svg = _shape_to_paths(base["cellbridge_base_lid"], (0.0, 0.0, 1.0))
    tray_svg = _shape_to_paths(base["cellbridge_base_tray"], (1.0, -1.0, 0.9))

    sheet1 = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1100 520" width="1100" height="520">
  <rect width="1100" height="520" fill="#0F172A"/>
  <text x="30" y="38" font-family="monospace" font-size="20" font-weight="bold" fill="#F8FAFC">CellBridge Rev A — Rugged Garage Base Enclosure (122 x 78 x 30 mm, 0-75V)</text>
  <text x="30" y="62" font-family="monospace" font-size="12" fill="#94A3B8">3-Part Exo-Armor: Night Graphite PA12-FR/PETG-CF + Matte White RGB Diffuser + Signal Orange (#F05A1A) Drop Bumper | EVT Unbranded</text>

  <rect x="20" y="85" width="340" height="310" rx="8" fill="#1E293B" stroke="#334155"/>
  <text x="36" y="111" font-family="monospace" font-size="13" fill="#F05A1A">1. ASSEMBLED EXO-ARMOR (ISO)</text>
  <g transform="translate(30, 125)" stroke="#E2E8F0">{iso_svg}</g>
  <text x="36" y="379" font-family="monospace" font-size="11" fill="#CBD5E1">Left: USB-C + 24V XT60 | Right: Keyed Dock</text>

  <rect x="380" y="85" width="340" height="310" rx="8" fill="#1E293B" stroke="#334155"/>
  <text x="396" y="111" font-family="monospace" font-size="13" fill="#38BDF8">2. TOP LID UI FACE (PLAN)</text>
  <g transform="translate(390, 125)" stroke="#38BDF8">{top_svg}</g>
  <text x="396" y="379" font-family="monospace" font-size="11" fill="#CBD5E1">Recessed OLED | 3x Living-Hinge | 3x RGB</text>

  <rect x="740" y="85" width="340" height="310" rx="8" fill="#1E293B" stroke="#334155"/>
  <text x="756" y="111" font-family="monospace" font-size="13" fill="#4ADE80">3. BASE TRAY &amp; M3 BOSSES (ISO)</text>
  <g transform="translate(750, 125)" stroke="#4ADE80">{tray_svg}</g>
  <text x="756" y="379" font-family="monospace" font-size="11" fill="#CBD5E1">4x M3 Bosses (96x56mm) | Asym 4/6mm Key</text>

  <rect x="20" y="420" width="1060" height="80" rx="8" fill="#1E293B" stroke="#334155"/>
  <text x="40" y="446" font-family="monospace" font-size="12" fill="#F8FAFC">KEY MECHANICAL INVARIANTS (VERIFIED BY cad_audit.py):</text>
  <text x="40" y="468" font-family="monospace" font-size="11" fill="#94A3B8">Solids=1 per part | 0.0 mm3 pairwise interference | 0.25 mm assembly gap | 0.85 mm blind buzzer diaphragm</text>
  <text x="40" y="490" font-family="monospace" font-size="11" fill="#94A3B8">Living-hinge strain &lt;=2.0% | Opaque LED baffles + 0.45 mm diffuser | Asymmetric 4mm/6mm Universal Dock anti-reversal rails</text>
</svg>
"""
    p1 = DRAW_DIR / "cellbridge_enclosure_sheet.svg"
    p1.write_text(sheet1)
    (ASSETS_DIR / p1.name).write_text(sheet1)

    # Sheet 2: Swappable Brand Adapter Cartridges
    cards = []
    colors = ["#38BDF8", "#F87171", "#4ADE80", "#FACC15", "#C084FC"]
    for idx, (spec, col) in enumerate(zip(ADAPTER_SPECS, colors)):
        wp = build_adapter(spec)
        svg_p = _shape_to_paths(wp, (1.0, -1.1, 0.9))
        gx = 20 + (idx % 3) * 360
        gy = 85 + (idx // 3) * 260
        extra = "60V Slide-Switch Interlock" if spec.has_flexvolt_interlock else ("Pistol Cradle + 6S Tap" if spec.is_pistol_cradle else f"Rail Span {spec.rail_span_mm:.0f} mm")
        cards.append(f"""
  <rect x="{gx}" y="{gy}" width="340" height="240" rx="8" fill="#1E293B" stroke="#334155"/>
  <text x="{gx + 16}" y="{gy + 24}" font-family="monospace" font-size="13" fill="{col}">{idx+1}. {html.escape(spec.vendor)}</text>
  <g transform="translate({gx + 10}, {gy + 26}) scale(0.88)" stroke="{col}">{svg_p}</g>
  <text x="{gx + 16}" y="{gy + 226}" font-family="monospace" font-size="11" fill="#CBD5E1">{html.escape(extra)} | DS28E07 Auto-ID</text>""")

    sheet2 = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1100 620" width="1100" height="620">
  <rect width="1100" height="620" fill="#0F172A"/>
  <text x="30" y="38" font-family="monospace" font-size="20" font-weight="bold" fill="#F8FAFC">CellBridge Rev A — Keyed Swappable Brand Adapter Cartridges (0-75V)</text>
  <text x="30" y="60" font-family="monospace" font-size="12" fill="#94A3B8">Common Polarized 2+14-Pin Universal Dock Nose | Local >24V Step-Up &amp; Interlocks Inside Cartridge</text>
  {''.join(cards)}
</svg>
"""
    p2 = DRAW_DIR / "cellbridge_adapters_sheet.svg"
    p2.write_text(sheet2)
    (ASSETS_DIR / p2.name).write_text(sheet2)
    print(f"Generated HLR SVG drawings: {p1.name}, {p2.name}")
    return [p1, p2]


if __name__ == "__main__":
    generate_drawings()
