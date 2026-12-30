"""3D models of the parts that KiCad has no model for (`cad` container): python3 hardware/circuits/lib/cellbridge_3d/generate.py

`hardware/scripts/layout.py <board> sync` attaches them to the boards. Sizes in mm; y points up, against KiCad's.
"""

from __future__ import annotations

from pathlib import Path

import cadquery as cq

FOLDER = Path(__file__).resolve().parent
BOARD_THICKNESS = 1.6
WIRE_PITCH = 2.5
WIRE_COUNTS = (2, 3, 4, 6, 7)

Part = tuple[cq.Workplane, cq.Color]

SILICONE_RED = cq.Color(0.55, 0.03, 0.03)
CHARCOAL = cq.Color(0.11, 0.11, 0.13)
BLACK = cq.Color(0.06, 0.06, 0.08)
SILVER = cq.Color(0.46, 0.48, 0.52)
ALUMINIUM = cq.Color(0.56, 0.58, 0.62)
IVORY = cq.Color(0.76, 0.74, 0.68)
WHITE = cq.Color(0.82, 0.82, 0.84)
LED_LENS = cq.Color(0.68, 0.72, 0.65)
GREEN_FUSE = cq.Color(0.08, 0.30, 0.15)


def save(path: Path, parts: list[Part]) -> None:
    assembly = cq.Assembly()
    for index, (solid, colour) in enumerate(parts):
        assembly.add(solid, name=f"p{index}", color=colour)
    assembly.export(str(path), exportType="STEP")


def block(w: float, d: float, h: float, at: tuple[float, float, float] = (0, 0, 0)) -> cq.Workplane:
    """A box centred on `at`, standing on its z."""
    return cq.Workplane("XY").box(w, d, h, centered=(True, True, False)).translate(at)


def merged(solids: list[cq.Workplane]) -> cq.Workplane:
    """Solids of one colour as one part."""
    return cq.Workplane("XY").newObject([cq.Compound.makeCompound([s.val() for s in solids])])


def cylinder(diameter: float, height: float, x: float, z: float) -> cq.Workplane:
    return cq.Workplane("XY").circle(diameter / 2).extrude(height).translate((x, 0, z))


def wires(count: int, core: float, sleeve: float, sleeve_colour: cq.Color) -> list[Part]:
    """Wires that come up from the battery side and are soldered into the holes; the first hole is the origin."""
    tip, length = 1.0, 6.0
    at = [WIRE_PITCH * index for index in range(count)]
    cores = [cylinder(core, BOARD_THICKNESS + tip, x, -BOARD_THICKNESS) for x in at]
    sleeves = [cylinder(sleeve, length, x, -BOARD_THICKNESS - length) for x in at]
    return [(merged(cores), SILVER), (merged(sleeves), sleeve_colour)]


def fuse_1812() -> list[Part]:
    w, d, h = 4.5, 3.2, 1.2
    caps = [block(0.8, d + 0.04, h + 0.04, (sign * (w / 2 - 0.4), 0, 0)) for sign in (-1, 1)]
    return [(block(w, d, h), GREEN_FUSE), (merged(caps), SILVER)]


def fuse_2410() -> list[Part]:
    """JDT JFC2410: 6.1 x 2.7 x 2.7."""
    length, side, cap = 6.1, 2.7, 1.2
    caps = [block(cap, side, side, (sign * (length - cap) / 2, 0, 0)) for sign in (-1, 1)]
    return [(block(length - 2 * cap, side - 0.1, side - 0.1), IVORY), (merged(caps), SILVER)]


def inductor_ynr1050() -> list[Part]:
    """YNR1050 datasheet p. 1: 10 x 10 x 5.0 max."""
    body = block(10.0, 10.0, 4.6, (0, 0, 0.4)).edges("|Z").chamfer(1.5)
    contacts = [block(1.6, 5.0, 0.4, (sign * 4.1, 0, 0)) for sign in (-1, 1)]
    return [(body, CHARCOAL), (merged(contacts), SILVER)]


def led_sk6805_ec20() -> list[Part]:
    """2.0 x 2.0 x 0.75; the dot is on pad 1 (KiCad -0.65, +0.6)."""
    dot = cq.Workplane("XY").circle(0.15).extrude(0.02).translate((-0.75, -0.75, 0.75))
    lens = cq.Workplane("XY").circle(0.7).extrude(0.01).translate((0, 0, 0.75))
    return [(block(2.0, 2.0, 0.75), WHITE), (lens, LED_LENS), (dot, CHARCOAL)]


def button_ts1187a() -> list[Part]:
    """XKB TS-1187A-B-A-B: 5.1 x 5.1, 1.5 over the button."""
    legs = [block(1.0, 0.7, 0.2, (x, y, 0)) for x in (-2.75, 2.75) for y in (-1.85, 1.85)]
    frame = block(5.1, 5.1, 1.2).edges("|Z").chamfer(0.6)
    knob = cylinder(2.0, 0.3, 0, 1.2)
    return [(merged([frame, *legs]), ALUMINIUM), (knob, BLACK)]


def usb_c_type_c_31_m_12() -> list[Part]:
    """HRO TYPE-C-31-M-12: shell 8.94 x 7.3 x 3.16; the opening is at the front (-y)."""
    width, depth, height = 8.94, 7.3, 3.16
    shell = block(width, depth, height).edges("|Y").fillet(1.0)
    opening = block(width - 0.6, 6.2, height - 0.6, (0, -(depth - 6.2) / 2, 0.3)).edges("|Y").fillet(0.9)
    tongue = block(6.7, 4.5, 0.7, (0, -0.4, height / 2 - 0.35))
    contacts = block(7.0, 1.0, 0.15, (0, depth / 2 + 0.4, 0))
    return [(shell.cut(opening), ALUMINIUM), (tongue, BLACK), (contacts, SILVER)]


def main() -> None:
    models = {
        "Fuse_1812": fuse_1812(),
        "Fuse_JFC2410": fuse_2410(),
        "Inductor_YNR1050": inductor_ynr1050(),
        "LED_SK6805-EC20": led_sk6805_ec20(),
        "Button_TS-1187A": button_ts1187a(),
        "USB_C_TYPE-C-31-M-12": usb_c_type_c_31_m_12(),
        "Wire_14AWG_red": wires(1, 2.0, 3.5, SILICONE_RED),
        "Wire_14AWG_black": wires(1, 2.0, 3.5, BLACK),
        **{f"Wires_24AWG_x{count}": wires(count, 0.6, 1.6, WHITE) for count in WIRE_COUNTS},
    }
    for name, parts in models.items():
        save(FOLDER / f"{name}.step", parts)
        print(name)


if __name__ == "__main__":
    main()
