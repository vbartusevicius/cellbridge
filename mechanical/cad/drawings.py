#!/usr/bin/env python3
"""Generate TRUE 3D SHADED Studio Renders + Exploded STEP + Standalone SVGs for CellBridge:

  1. cellbridge_stack_assembly.png/.svg  — TRUE 3D Shaded TOP-DOWN Exploded & Locked
     Straight-Down (-Z) Vertical Drop-In Stack:
       [TOP]    2.8" IPS LCD Console Lid + Hidden LEDs + C-Buttons
       [MID-1]  Signal Orange Drop Bumper + 4L Base PCB (w/ downward 2x12 gold pins!)
       [MID-2]  Base Tray (4 corner guide sockets + dual +/-X snap latches)
       [MID-3]  Brand Adapter Cartridge (4 guide pins + upward 2x12 socket + Adapter PCB)
       [BOTTOM] Cordless Battery Pack sitting flat on the bench
  2. cellbridge_adapters_sheet.png/.svg  — TRUE 3D Shaded Studio Gallery of ALL 5
     Brand Adapters FLIPPED VENDOR-SIDE UP (vendor-specific slide rails, brass blades,
     DeWalt FlexVolt orange interlock boss & Dyson pistol cradle clearly ON TOP!), plus
     a 6th tile showing the Universal Straight-Down (+Z) 2x12 Blind-Mate Dock Side!
  3. cellbridge_enclosure_sheet.png/.svg — TRUE 3D Shaded 2x2 Sheet of Base Enclosure
     parts (Top Console Lid, Base Tray underside drop-in bay, Orange Bumper, Assembled Base).
  4. cellbridge_exploded_with_adapter.step — Full 3D Exploded STEP assembly with Makita Adapter.

Publishes all renders into mechanical/drawings/, docs/assets/, AND hardware/releases/evt-reva/enclosure/!
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

import cadquery as cq
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "mechanical" / "cad"))

from adapters import ADAPTER_SPECS, AdapterSpec, build_adapter_parts  # noqa: E402
from enclosure import (  # noqa: E402
    LCD_ACTIVE_H,
    LCD_ACTIVE_W,
    LCD_CX,
    LCD_CY,
    build_base_parts,
    load_spec,
)
from render_3d import RenderItem, _load_font, render_shaded_3d, wrap_png_as_svg  # noqa: E402

DRAWINGS_DIR = ROOT / "mechanical" / "drawings"
DOCS_ASSETS = ROOT / "docs" / "assets"
REL_ENC_DIR = ROOT / "hardware" / "releases" / "evt-reva" / "enclosure"

# Industrial CMF Color Palette (RGB)
COL_GRAPHITE = (56, 65, 78)       # Matte Night Graphite Base Lid/Tray
COL_TRAY = (72, 82, 98)           # Slightly lighter graphite tray for contrast
COL_ORANGE = (240, 92, 26)        # Signal Orange TPU Drop Bumper & FlexVolt Boss
COL_PCB_GREEN = (26, 118, 62)     # ENIG Green Soldermask PCB
COL_GOLD = (232, 186, 56)         # Gold / Brass Pins & Vendor Terminal Blades
COL_LCD_SCREEN = (16, 165, 224)   # Glowing 2.8" IPS TFT LCD Screen
COL_ADAPTER = (32, 108, 178)      # Precision Cobalt Blue Upper Dock Carrier
COL_SHOE = (52, 66, 86)           # Reinforced PA-CF Slate Lower Brand Battery Shoe
COL_BATTERY = (38, 44, 52)        # Heavy Charcoal Cordless Battery Pack
COL_BATT_TEAL = (18, 148, 152)    # Makita Teal Pack Accent


def _mock_battery_pack(z_top: float = -29.0) -> tuple[cq.Workplane, cq.Workplane]:
    """Reference 18V/5.0Ah cordless tool battery pack + accent band for scale & stack clarity."""
    main = (
        cq.Workplane("XY")
        .workplane(offset=z_top - 42.0)
        .center(0.0, 0.0)
        .box(112.0, 74.0, 42.0, centered=(True, True, False))
        .edges("|Z").fillet(5.0)
    )
    accent = (
        cq.Workplane("XY")
        .workplane(offset=z_top - 12.0)
        .center(0.0, 0.0)
        .box(113.0, 75.0, 6.0, centered=(True, True, False))
        .edges("|Z").fillet(5.0)
    )
    return main, accent


def _lcd_screen_solid(H: float) -> cq.Workplane:
    return (
        cq.Workplane("XY")
        .workplane(offset=H - 1.35)
        .center(LCD_CX, LCD_CY)
        .box(LCD_ACTIVE_W, LCD_ACTIVE_H, 0.8, centered=(True, True, False))
    )


def _dock24_header_solid(z_base: float, downward: bool = True) -> tuple[cq.Workplane, cq.Workplane]:
    """Visual 2x12 (24P) blind-mate shroud + gold pin array for unambiguous 3D mating clarity."""
    if downward:
        shroud = cq.Workplane("XY").workplane(offset=z_base - 4.2).center(0.0, 0.0).box(31.5, 6.6, 4.2, centered=(True, True, False))
        pins = cq.Workplane("XY").workplane(offset=z_base - 6.8).center(0.0, 0.0).box(29.0, 3.6, 3.2, centered=(True, True, False))
    else:
        shroud = cq.Workplane("XY").workplane(offset=z_base).center(0.0, 0.0).box(31.5, 7.2, 5.2, centered=(True, True, False))
        pins = cq.Workplane("XY").workplane(offset=z_base + 4.4).center(0.0, 0.0).box(29.0, 3.8, 1.4, centered=(True, True, False))
    return shroud, pins


def _vendor_blades_solid(spec: AdapterSpec, z_bot: float) -> cq.Workplane:
    """Visual Order-Elsewhere brass vendor terminal blades — 100% of full pin set unobstructed inside rail bay."""
    n_blades = spec.n_blades
    pitch = spec.blade_span_mm / max(n_blades - 1, 1)
    y0 = -spec.blade_span_mm / 2.0
    blades = None
    for i in range(n_blades):
        # Outer B+/B- power blades are slightly thicker (1.5mm) than inner signal blades (1.0mm)
        bw = 1.5 if (i == 0 or i == n_blades - 1) else 1.0
        b = (
            cq.Workplane("XY")
            .workplane(offset=z_bot - 5.8)
            .center(spec.pocket_x_mm, y0 + i * pitch)
            .box(7.5, bw, 8.0, centered=(True, True, False))
        )
        blades = b if blades is None else blades.union(b)
    return blades


def _adapter_pcb_solid(z_mid: float) -> cq.Workplane:
    return (
        cq.Workplane("XY")
        .workplane(offset=z_mid)
        .center(0.0, 0.0)
        .box(68.0, 42.0, 1.6, centered=(True, True, False))
    )


def _publish(img: Image.Image, stem: str, title: str) -> None:
    """Write crisp PNG + standalone SVG wrapper into drawings/, docs/assets/, and evt-reva/enclosure/."""
    for d in (DRAWINGS_DIR, DOCS_ASSETS, REL_ENC_DIR):
        d.mkdir(parents=True, exist_ok=True)
    png_main = DRAWINGS_DIR / f"{stem}.png"
    img.save(png_main, format="PNG", optimize=True)
    for d in (DOCS_ASSETS, REL_ENC_DIR):
        shutil.copy2(png_main, d / f"{stem}.png")
    for d in (DRAWINGS_DIR, DOCS_ASSETS, REL_ENC_DIR):
        wrap_png_as_svg(png_main, d / f"{stem}.svg", title)


def _draw_header(canvas: Image.Image, title: str, subtitle: str) -> None:
    draw = ImageDraw.Draw(canvas)
    w, _ = canvas.size
    draw.rectangle([0, 0, w, 72], fill=(15, 23, 42))
    draw.text((28, 12), title, fill=(248, 250, 252), font=_load_font(22, bold=True))
    draw.text((28, 43), subtitle, fill=(148, 163, 184), font=_load_font(14, bold=False))


def generate_stack_assembly_sheet() -> None:
    spec = load_spec()
    H = float(spec["mechanical"]["enclosure_mm"]["height"])
    parts = build_base_parts(spec)
    mak_upper, mak_lower = build_adapter_parts(ADAPTER_SPECS[0])
    batt_body, batt_teal = _mock_battery_pack(z_top=-29.0)
    lcd_scr = _lcd_screen_solid(H)
    base_shroud, base_pins = _dock24_header_solid(9.0, downward=True)
    adp_pcb = _adapter_pcb_solid(-11.85)
    adp_shroud, adp_pins = _dock24_header_solid(-10.25, downward=False)
    mak_blades = _vendor_blades_solid(ADAPTER_SPECS[0], -22.50)

    # Export real 3D Exploded STEP assembly with Hardened 2-Piece Makita Adapter into hardware/releases/evt-reva/enclosure/!
    REL_ENC_DIR.mkdir(parents=True, exist_ok=True)
    exploded_assy = cq.Assembly(name="CellBridge_Vertical_DropIn_Exploded_With_Makita_Adapter")
    exploded_assy.add(parts["cellbridge_base_lid"].translate((0, 0, 56)), name="01_Base_Top_Console_Lid_2_8in_LCD")
    exploded_assy.add(parts["cellbridge_bumper_frame"].translate((0, 0, 38)), name="02_Drop_Bumper_ExoArmor")
    exploded_assy.add(parts["cellbridge_pcb_ref"].translate((0, 0, 28)), name="03_Base_4L_PCB_w_2x12_Vertical_Dock")
    exploded_assy.add(parts["cellbridge_base_tray"].translate((0, 0, 12)), name="04_Base_Tray_StraightDown_DropIn_Bay")
    exploded_assy.add(mak_upper.translate((0, 0, -14)), name="05a_Makita_Adapter_Upper_Dock_Carrier")
    exploded_assy.add(adp_pcb.translate((0, 0, -18)), name="05b_Makita_Adapter_2L_PCB_14AWG_JSTXH")
    exploded_assy.add(mak_lower.translate((0, 0, -26)), name="06_Makita_Adapter_Lower_Bolted_Rail_Shoe")
    exploded_assy.add(batt_body.translate((0, 0, -48)), name="07_Cordless_Battery_Pack_Ref")
    exploded_assy.save(str(REL_ENC_DIR / "cellbridge_exploded_with_adapter.step"))

    # LEFT PANEL: True 3D Shaded Exploded Straight-Down (-Z) Vertical Stack!
    exploded_items = [
        RenderItem(parts["cellbridge_base_lid"].translate((0, 0, 62)), COL_GRAPHITE, spec=0.28),
        RenderItem(lcd_scr.translate((0, 0, 62)), COL_LCD_SCREEN, spec=0.45, ambient=0.42),
        RenderItem(parts["cellbridge_bumper_frame"].translate((0, 0, 44)), COL_ORANGE, spec=0.20),
        RenderItem(parts["cellbridge_pcb_ref"].translate((0, 0, 33)), COL_PCB_GREEN, spec=0.25),
        RenderItem(base_shroud.translate((0, 0, 33)), (30, 34, 40), spec=0.20),
        RenderItem(base_pins.translate((0, 0, 33)), COL_GOLD, spec=0.55),
        RenderItem(parts["cellbridge_base_tray"].translate((0, 0, 14)), COL_TRAY, spec=0.25),
        RenderItem(mak_upper.translate((0, 0, -16)), COL_ADAPTER, spec=0.28),
        RenderItem(adp_pcb.translate((0, 0, -19)), COL_PCB_GREEN, spec=0.22),
        RenderItem(adp_shroud.translate((0, 0, -19)), (30, 34, 40), spec=0.20),
        RenderItem(adp_pins.translate((0, 0, -19)), COL_GOLD, spec=0.55),
        RenderItem(mak_lower.translate((0, 0, -28)), COL_SHOE, spec=0.25),
        RenderItem(mak_blades.translate((0, 0, -28)), COL_GOLD, spec=0.55),
        RenderItem(batt_body.translate((0, 0, -52)), COL_BATTERY, spec=0.18),
        RenderItem(batt_teal.translate((0, 0, -52)), COL_BATT_TEAL, spec=0.25),
    ]
    img_exp = render_shaded_3d(exploded_items, 540, 790, azim_deg=-52.0, elev_deg=26.0, bg_rgb=(248, 250, 252))

    # RIGHT PANEL: True 3D Shaded Assembled & Locked Working Stack!
    locked_items = [
        RenderItem(parts["cellbridge_base_lid"], COL_GRAPHITE, spec=0.28),
        RenderItem(lcd_scr, COL_LCD_SCREEN, spec=0.45, ambient=0.42),
        RenderItem(parts["cellbridge_bumper_frame"], COL_ORANGE, spec=0.20),
        RenderItem(parts["cellbridge_base_tray"], COL_TRAY, spec=0.25),
        RenderItem(mak_upper, COL_ADAPTER, spec=0.28),
        RenderItem(mak_lower, COL_SHOE, spec=0.25),
        RenderItem(mak_blades, COL_GOLD, spec=0.55),
        RenderItem(batt_body, COL_BATTERY, spec=0.18),
        RenderItem(batt_teal, COL_BATT_TEAL, spec=0.25),
    ]
    img_lck = render_shaded_3d(locked_items, 580, 620, azim_deg=-48.0, elev_deg=30.0, bg_rgb=(248, 250, 252))

    canvas = Image.new("RGB", (1520, 960), (241, 245, 249))
    _draw_header(
        canvas,
        "CellBridge Rev A.2 — True 3D Shaded Straight-Down (-Z) Vertical Drop-In Stack",
        "ZERO horizontal sliding across pins! 4 tapered corner guide posts align +/-0.15mm before 2x12 (24P) gold pins engage -> dual +/-X snap latches CLICK locked.",
    )
    draw = ImageDraw.Draw(canvas)

    # Left card: clean 2-column layout (Callout legend left, Exploded 3D right -> ZERO overlap!)
    draw.rounded_rectangle([24, 92, 876, 936], radius=14, fill=(248, 250, 252), outline=(203, 213, 225), width=2)
    draw.text((44, 106), "A. EXPLODED STRAIGHT-DOWN (-Z) STACK (WITH SAMPLE MAKITA LXT ADAPTER)", fill=(15, 23, 42), font=_load_font(15, bold=True))
    canvas.paste(img_exp, (330, 134))
    callouts = [
        (210, "1. Top Console Lid", "2.8\" IPS LCD + Hidden LEDs + C-Buttons", COL_GRAPHITE, 255),
        (335, "2. Orange Bumper + 4L PCB", "Downward (-Z) 2x12 Gold Dock Pins", COL_PCB_GREEN, 370),
        (465, "3. Base Tray (Spring Latches)", "Dual +/-X Push-Release Latches + USB-C", COL_TRAY, 485),
        (600, "4. Brand Adapter Cartridge", "4 Guide Pins + Passive Notches + 2L PCB", COL_ADAPTER, 615),
        (755, "5. Cordless Battery Pack", "Heavy Weighted Base Flat on Bench", COL_BATTERY, 770),
    ]
    for cy, heading, sub, rgb, target_y in callouts:
        draw.rounded_rectangle([40, cy, 326, cy + 52], radius=8, fill=(255, 255, 255), outline=rgb, width=2)
        draw.ellipse([50, cy + 10, 62, cy + 22], fill=rgb)
        draw.text((68, cy + 8), heading, fill=(15, 23, 42), font=_load_font(13, bold=True))
        draw.text((68, cy + 28), sub, fill=(71, 85, 105), font=_load_font(11, bold=False))
        draw.line([(326, cy + 26), (395, target_y)], fill=rgb, width=2)
        draw.ellipse([391, target_y - 4, 399, target_y + 4], fill=rgb)

    # Right card
    draw.rounded_rectangle([896, 92, 1496, 936], radius=14, fill=(248, 250, 252), outline=(203, 213, 225), width=2)
    draw.text((916, 106), "B. LOCKED WORKING STACK (TOP-DOWN VIEW)", fill=(15, 23, 42), font=_load_font(15, bold=True))
    canvas.paste(img_lck, (906, 140))
    # Mating mechanism summary box
    draw.rounded_rectangle([916, 772, 1476, 916], radius=10, fill=(241, 245, 249), outline=(148, 163, 184), width=1)
    lines = [
        "HOW THE PINNED CONNECTOR MATES SAFELY:",
        "  • Motion is 100% straight-down (-Z) — ZERO lateral pin shear!",
        "  • 4 corner guide posts engage ~4.3 mm BEFORE the 24 pins touch.",
        "  • Dual spring-click push-release latches live on the BASE TRAY;",
        "    all adapters stay 100% rigid with passive recessed catch notches.",
        "  • Squeeze the Base Tray's +/-X buttons to swap adapters in 1 sec.",
    ]
    for idx, ln in enumerate(lines):
        draw.text((930, 782 + idx * 21), ln, fill=(15, 23, 42), font=_load_font(13, bold=(idx == 0)))

    _publish(canvas, "cellbridge_stack_assembly", "CellBridge True 3D Shaded Vertical Drop-In Stack")


def generate_adapters_sheet() -> None:
    """Render ALL 5 Brand Adapters FLIPPED VENDOR-SIDE UP (vendor blades & rails AT THE TOP!) + 6th Dock-Side Tile."""
    canvas = Image.new("RGB", (1560, 1060), (241, 245, 249))
    _draw_header(
        canvas,
        "CellBridge Swappable Brand Adapters — True 3D Renders (Vendor-Specific Connection AT THE TOP)",
        "Tiles 1-5 flipped VENDOR-SIDE UP to clearly inspect brand rails, Order-Elsewhere brass blades & DeWalt 60V FlexVolt boss | Tile 6 shows Universal +Z Dock Side.",
    )
    draw = ImageDraw.Draw(canvas)

    order_mpns = {
        "adapter_makita_lxt": "Makita Charger 643832-8 (ALL 6 pins: B+, Star, 1W, TH, EN, B-)",
        "adapter_milwaukee_m18": "Milwaukee 4931465347 (ALL 5 pins: B+, J1, J2, TH/ID, B-)",
        "adapter_hikoki_multivolt": "HiKOKI 339383 (ALL 5 pins: B+, C+ 42V, T, LD, B-)",
        "adapter_dewalt_20v_60v": "DeWalt N438683 (ALL 8 pins: B+, C1-C4, ID, TH, B- + 60V Boss)",
        "adapter_dyson_v6_v15": "Dyson V7/V8 967834-02 (ALL 4 pins: B+, DATA, TH, B-)",
    }

    tile_w, tile_h = 488, 456
    for idx, aspec in enumerate(ADAPTER_SPECS):
        row, col = divmod(idx, 3)
        x0 = 28 + col * (tile_w + 20)
        y0 = 96 + row * (tile_h + 22)

        # Flip 180 deg around X so the VENDOR-SPECIFIC BATTERY CONNECTION & 4x M3 CLAMP SHOE ARE AT THE TOP (+Z)!!
        up_wp, lo_wp = build_adapter_parts(aspec)
        up_flip = up_wp.rotate((0, 0, 0), (1, 0, 0), 180.0)
        lo_flip = lo_wp.rotate((0, 0, 0), (1, 0, 0), 180.0)
        blades_wp = _vendor_blades_solid(aspec, -22.50).rotate((0, 0, 0), (1, 0, 0), 180.0)
        items = [
            RenderItem(up_flip, COL_ADAPTER, spec=0.28),
            RenderItem(lo_flip, COL_SHOE, spec=0.25),
            RenderItem(blades_wp, COL_GOLD, spec=0.58),
        ]
        if aspec.has_flexvolt_interlock:
            # Highlight the DeWalt 60V FlexVolt mechanical slide-switch interlock boss in Signal Orange!
            fv_boss = (
                cq.Workplane("XY")
                .workplane(offset=-22.50 - 8.5)
                .center(4.0, 0.0)
                .box(8.0, 6.0, 9.0, centered=(True, True, False))
                .rotate((0, 0, 0), (1, 0, 0), 180.0)
            )
            items.append(RenderItem(fv_boss, COL_ORANGE, spec=0.25))

        img = render_shaded_3d(items, tile_w - 24, tile_h - 90, azim_deg=-42.0, elev_deg=34.0, bg_rgb=(248, 250, 252))
        draw.rounded_rectangle([x0, y0, x0 + tile_w, y0 + tile_h], radius=12, fill=(248, 250, 252), outline=(203, 213, 225), width=2)
        draw.text((x0 + 16, y0 + 12), f"{idx + 1}. {aspec.vendor} (VENDOR SIDE UP)", fill=(15, 23, 42), font=_load_font(15, bold=True))
        draw.text((x0 + 16, y0 + 34), order_mpns[aspec.slug], fill=(180, 83, 9), font=_load_font(11, bold=True))
        canvas.paste(img, (x0 + 12, y0 + 58))
        draw.text((x0 + 16, y0 + tile_h - 24), f"Hardened 2L PCB: hardware/releases/evt-reva/adapters/{aspec.slug.replace('adapter_', '')}/", fill=(71, 85, 105), font=_load_font(11))

    # 6th Tile: Universal Base-Mating Side (+Z UP) showing 4 Guide Pins + Passive Notches + 2x12 Gold Socket!
    x0 = 28 + 2 * (tile_w + 20)
    y0 = 96 + 1 * (tile_h + 22)
    mak_up, mak_lo = build_adapter_parts(ADAPTER_SPECS[0])
    adp_pcb = _adapter_pcb_solid(-11.85)
    adp_shroud, adp_pins = _dock24_header_solid(-10.25, downward=False)
    items6 = [
        RenderItem(mak_up, COL_ADAPTER, spec=0.28),
        RenderItem(mak_lo, COL_SHOE, spec=0.25),
        RenderItem(adp_pcb, COL_PCB_GREEN, spec=0.24),
        RenderItem(adp_shroud, (30, 34, 40), spec=0.20),
        RenderItem(adp_pins, COL_GOLD, spec=0.58),
    ]
    img6 = render_shaded_3d(items6, tile_w - 24, tile_h - 90, azim_deg=-42.0, elev_deg=36.0, bg_rgb=(248, 250, 252))
    draw.rounded_rectangle([x0, y0, x0 + tile_w, y0 + tile_h], radius=12, fill=(248, 250, 252), outline=(2, 132, 199), width=2)
    draw.text((x0 + 16, y0 + 12), "6. UNIVERSAL BASE-MATING SIDE (+Z UP)", fill=(2, 132, 199), font=_load_font(15, bold=True))
    draw.text((x0 + 16, y0 + 34), "4 Guide Pins + 4/6mm Keys + Passive Notches + 2x12 Socket", fill=(15, 23, 42), font=_load_font(12, bold=True))
    canvas.paste(img6, (x0 + 12, y0 + 58))
    draw.text((x0 + 16, y0 + tile_h - 24), "Identical straight-down (-Z) interface on ALL 5 brand adapters!", fill=(2, 132, 199), font=_load_font(11, bold=True))

    _publish(canvas, "cellbridge_adapters_sheet", "CellBridge True 3D Brand Adapters Sheet (Vendor Side Up)")


def generate_enclosure_sheet() -> None:
    """True 3D Shaded 2x2 Sheet of the CellBridge Base Instrument Enclosure."""
    spec = load_spec()
    H = float(spec["mechanical"]["enclosure_mm"]["height"])
    parts = build_base_parts(spec)
    lcd_scr = _lcd_screen_solid(H)

    canvas = Image.new("RGB", (1440, 1020), (241, 245, 249))
    _draw_header(
        canvas,
        "CellBridge Base Console Enclosure — True 3D Shaded Studio Renders",
        "2.8\" IPS LCD + 3x Hidden 0.40mm Through-Plastic LEDs + 3x C-Buttons | Underside Straight-Down (-Z) Drop-In Bay w/ Compact 2x12 Dock.",
    )
    draw = ImageDraw.Draw(canvas)

    panels = [
        (
            "1. TOP CONSOLE LID (2.8\" LCD + Hidden LEDs + C-Buttons)",
            [RenderItem(parts["cellbridge_base_lid"], COL_GRAPHITE, spec=0.28), RenderItem(lcd_scr, COL_LCD_SCREEN, spec=0.45, ambient=0.42)],
            -46.0, 38.0,
        ),
        (
            "2. BASE TRAY UNDERSIDE (Dual Spring-Click Push-Release Latches + 2x12 Port)",
            [RenderItem(parts["cellbridge_base_tray"].rotate((0, 0, 0), (1, 0, 0), 180.0), COL_TRAY, spec=0.28)],
            -46.0, 36.0,
        ),
        (
            "3. SIGNAL ORANGE TPU DROP BUMPER (Garage Exo-Armor)",
            [RenderItem(parts["cellbridge_bumper_frame"], COL_ORANGE, spec=0.22)],
            -46.0, 34.0,
        ),
        (
            "4. ASSEMBLED BASE CONSOLE (Left Edge: USB-C + 5.5mm DC Jack)",
            [
                RenderItem(parts["cellbridge_base_lid"], COL_GRAPHITE, spec=0.28),
                RenderItem(lcd_scr, COL_LCD_SCREEN, spec=0.45, ambient=0.42),
                RenderItem(parts["cellbridge_bumper_frame"], COL_ORANGE, spec=0.20),
                RenderItem(parts["cellbridge_base_tray"], COL_TRAY, spec=0.25),
            ],
            -132.0, 30.0,
        ),
    ]
    tw, th = 682, 436
    for idx, (ptitle, pitems, az, el) in enumerate(panels):
        row, col = divmod(idx, 2)
        x0 = 28 + col * (tw + 20)
        y0 = 96 + row * (th + 22)
        img = render_shaded_3d(pitems, tw - 24, th - 64, azim_deg=az, elev_deg=el, bg_rgb=(248, 250, 252))
        draw.rounded_rectangle([x0, y0, x0 + tw, y0 + th], radius=12, fill=(248, 250, 252), outline=(203, 213, 225), width=2)
        draw.text((x0 + 16, y0 + 12), ptitle, fill=(15, 23, 42), font=_load_font(14, bold=True))
        canvas.paste(img, (x0 + 12, y0 + 42))

    _publish(canvas, "cellbridge_enclosure_sheet", "CellBridge True 3D Shaded Base Enclosure Sheet")


def generate_drawings() -> list[Path]:
    generate_stack_assembly_sheet()
    generate_adapters_sheet()
    generate_enclosure_sheet()
    # Keep 2.8" LCD UI mockup synced in release folder too
    ui_src = DOCS_ASSETS / "cellbridge_lcd_2_8in_ui.svg"
    if ui_src.is_file():
        shutil.copy2(ui_src, REL_ENC_DIR / "cellbridge_lcd_2_8in_ui.svg")
    return [
        DRAWINGS_DIR / "cellbridge_stack_assembly.svg",
        DRAWINGS_DIR / "cellbridge_adapters_sheet.svg",
        DRAWINGS_DIR / "cellbridge_enclosure_sheet.svg",
    ]


if __name__ == "__main__":
    out = generate_drawings()
    print(f"Generated {len(out)} True 3D Shaded studio render sheets + exploded STEP.")
