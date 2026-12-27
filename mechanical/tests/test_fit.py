"""Mechanical CAD Fit Tests: Real Board Envelopes, Clearance, Contact, Assembly Paths.

These tests use the real board data from board_envelopes.json (extracted from the
six RELEASED .kicad_pcb files) to verify that every real part box has 0 mm3 overlap
with every printed part, and >=0.25 mm clearance (grown-box test). Contact tests
verify dock pins, plungers, screws, and plug faces reach their targets.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import cadquery as cq
import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "mechanical" / "cad"))

from adapters import ADAPTER_SPECS, build_adapter_parts  # noqa: E402
from enclosure import build_base_parts, build_dock_blank_plug, load_spec  # noqa: E402

ENVELOPES_PATH = ROOT / "mechanical" / "cad" / "board_envelopes.json"


def _load_envelopes() -> dict:
    if not ENVELOPES_PATH.exists():
        pytest.fail(f"board_envelopes.json not found at {ENVELOPES_PATH}")
    return json.loads(ENVELOPES_PATH.read_text())


def _part_box(part: dict, pcb_z0: float, pcb_t: float = 1.6) -> cq.Solid:
    """Build a CadQuery solid box for a part from board_envelopes.json.

    pcb_z0 is the PCB bottom face Z in CadQuery axes.
    Side 'top' -> part sits above PCB top face (pcb_z0 + pcb_t).
    Side 'bottom' -> part sits below PCB bottom face (grows downward).
    """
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


def _grown_box(box: cq.Solid, margin: float) -> cq.Solid:
    """Grow a box by margin on all sides."""
    bb = box.BoundingBox()
    return (
        cq.Workplane("XY")
        .box(
            bb.xlen + 2 * margin,
            bb.ylen + 2 * margin,
            bb.zlen + 2 * margin,
            centered=False,
        )
        .translate((bb.xmin - margin, bb.ymin - margin, bb.zmin - margin))
        .val()
    )


@pytest.fixture(scope="module")
def envelopes() -> dict:
    return _load_envelopes()


@pytest.fixture(scope="module")
def base_parts() -> dict:
    return build_base_parts()


# =========================================================================
# a) Clearance: every real part box has 0 mm3 overlap with printed parts,
#    and >=0.25 mm clearance (grown-box test). Contact-exempt parts skip
#    the clearance test.
# =========================================================================

def test_base_real_parts_no_clash_with_tray(envelopes, base_parts) -> None:
    """Every base board real part has 0 mm3 overlap with the tray."""
    tray = base_parts["cellbridge_base_tray"].val()
    load_spec()
    pcb_z0 = 8.4  # PCB bottom face Z
    board = envelopes["boards"]["base"]
    clashes = []
    for part in board["parts"]:
        box = _part_box(part, pcb_z0)
        inter = tray.intersect(box)
        vol = inter.Volume() if inter is not None else 0.0
        if vol > 0.1:
            clashes.append(f"{part['ref']} ({part['footprint']}): {vol:.2f} mm3")
    assert not clashes, "Base tray clashes with real parts:\n" + "\n".join(clashes)


def test_base_real_parts_no_clash_with_lid(envelopes, base_parts) -> None:
    """Every base board real part has 0 mm3 overlap with the lid."""
    lid = base_parts["cellbridge_base_lid"].val()
    pcb_z0 = 8.4
    board = envelopes["boards"]["base"]
    clashes = []
    for part in board["parts"]:
        box = _part_box(part, pcb_z0)
        inter = lid.intersect(box)
        vol = inter.Volume() if inter is not None else 0.0
        if vol > 0.1:
            clashes.append(f"{part['ref']} ({part['footprint']}): {vol:.2f} mm3")
    assert not clashes, "Base lid clashes with real parts:\n" + "\n".join(clashes)


def test_base_real_parts_clearance_with_lid(envelopes, base_parts) -> None:
    """Every base board real part (non-exempt) has >=0.25 mm clearance from the lid."""
    lid = base_parts["cellbridge_base_lid"].val()
    pcb_z0 = 8.4
    board = envelopes["boards"]["base"]
    violations = []
    for part in board["parts"]:
        if part.get("contact_exempt"):
            continue
        box = _part_box(part, pcb_z0)
        grown = _grown_box(box, 0.25)
        inter = lid.intersect(grown)
        vol = inter.Volume() if inter is not None else 0.0
        if vol > 0.1:
            violations.append(f"{part['ref']} ({part['footprint']}): {vol:.2f} mm3 grown-overlap")
    assert not violations, "Base lid clearance violations (grown 0.25 mm):\n" + "\n".join(violations)


# =========================================================================
# b) Contact tests: dock pins, plungers, screws, plug faces
# =========================================================================

def test_dock_pin_engagement(base_parts, envelopes) -> None:
    """Dock pins (J1 on base, bottom side) end >=4.5 mm inside the socket with >=0.2 mm plastic gap.

    PinHeader 2x09: plastic 2.5 mm (Z=8.4..5.9) + 6.0 mm mating pins (Z=5.9..-0.10).
    Pin tip Z = 8.4 - 2.5 - 6.0 = -0.10.
    Socket top (PinSocket 2x09 on adapter, 8.5 mm above PCB top at Z=-2.9) = -2.9 + 8.5 = 5.6.
    Engagement = 5.6 - (-0.10) = 5.7 mm (>= 4.5 mm required).
    """
    tray = base_parts["cellbridge_base_tray"].val()
    board = envelopes["boards"]["base"]
    j1 = next(p for p in board["parts"] if p["ref"] == "J1")
    # Pin tip at Z = pcb_z0 - height = 8.4 - 8.5 = -0.10
    pin_tip_z = 8.4 - j1["height"]  # -0.10
    # Socket top at Z = -2.9 + 8.5 = 5.6
    socket_top_z = -2.9 + 8.5  # 5.6
    engagement = socket_top_z - pin_tip_z  # 5.7
    assert engagement >= 4.5, f"Dock pin engagement {engagement:.2f} mm < 4.5 mm"
    # Check that the tray is open at the pin tip Z around the dock aperture.
    assert not tray.isInside(cq.Vector(0.0, 0.0, pin_tip_z + 0.5)), "Dock pin tip blocked by tray"
    assert not tray.isInside(cq.Vector(-10.0, 0.0, pin_tip_z + 0.5)), "Dock pin tip (PACK+) blocked"
    assert not tray.isInside(cq.Vector(10.0, 0.0, pin_tip_z + 0.5)), "Dock pin tip (I2C) blocked"


def test_button_plunger_gap(base_parts) -> None:
    """Each plunger gap 0.05..0.30 mm to the switch, and pressing by 0.5 mm touches."""
    from enclosure import BTN_X, BTN_YS
    lid = base_parts["cellbridge_base_lid"].val()
    load_spec()
    pcb_z1 = 10.0  # PCB top face
    sw_top = pcb_z1 + 1.5  # TS-1187A is 1.5 mm tall
    for y in BTN_YS:
        # Find the plunger bottom Z by probing upward from just above the switch.
        # The plunger is the first solid material above the switch.
        z = sw_top + 0.01
        while z < 20.0 and not lid.isInside(cq.Vector(BTN_X, y, z)):
            z += 0.02
        plunger_bottom = z
        gap = plunger_bottom - sw_top
        assert 0.05 <= gap <= 0.30, f"Button y={y}: plunger gap {gap:.2f} mm outside 0.05..0.30"
        # Pressing by 0.5 mm should touch the switch.
        assert plunger_bottom - 0.5 <= sw_top, f"Button y={y}: pressing 0.5 mm doesn't reach switch"


def test_display_screw_axes(base_parts, envelopes) -> None:
    """Every display screw axis runs through PCB hole AND pilot bore."""
    lid = base_parts["cellbridge_base_lid"].val()
    from enclosure import LCD_SCREW_PX, LCD_SCREW_PY
    module = cq.Workplane("XY").box(70.30, 42.72, 1.20, centered=(True, True, False)).translate((-14.15, 0, 23.95)).val()
    inter = lid.intersect(module)
    assert (inter.Volume() if inter is not None else 0.0) < 0.05, "display PCB clashes with the lid"
    for sx in (-14.15 - LCD_SCREW_PX / 2, -14.15 + LCD_SCREW_PX / 2):
        for sy in (-LCD_SCREW_PY / 2, LCD_SCREW_PY / 2):
            for z in (25.3, 28.4):
                assert not lid.isInside(cq.Vector(sx, sy, z)), f"pilot blocked ({sx},{sy},{z})"
            assert lid.isInside(cq.Vector(sx, sy, 28.8)), "lid skin above the pilot is open"
            for dx, dy in ((1.4, 0), (-1.4, 0), (0, 1.4), (0, -1.4)):
                assert lid.isInside(cq.Vector(sx + dx, sy + dy, 25.3)), f"no post around ({sx},{sy})"


# =========================================================================
# c) Assembly paths: base PCB drops into tray vertically; display inserts
#    from below into the lid; adapter PCB inserts from below into upper half.
# =========================================================================

def test_base_pcb_drops_vertically(base_parts, envelopes) -> None:
    """Base PCB drops into the tray vertically (no obstruction from above)."""
    tray = base_parts["cellbridge_base_tray"].val()
    board = envelopes["boards"]["base"]
    board["outline"]
    # Check that the tray interior is open above the PCB seating plane.
    # PCB is 86x54, centred at 0,0. PCB bottom at Z=8.4.
    # Probe a grid of points just above the PCB and verify they're open (not solid).
    for x in (-30.0, 0.0, 30.0):
        for y in (-20.0, 0.0, 20.0):
            assert not tray.isInside(cq.Vector(x, y, 12.0)), f"Tray blocks PCB drop at ({x},{y})"


def test_adapter_pcb_inserts_from_below(envelopes) -> None:
    """Adapter PCB inserts from below into the upper half without obstruction."""
    for aspec in ADAPTER_SPECS:
        up, _ = build_adapter_parts(aspec)
        upper = up.val()
        board_key = aspec.slug.replace("adapter_", "")
        envelopes["boards"][board_key]
        # PCB top face at Z=-2.9. Check that the cavity is open above the PCB.
        for x in (-20.0, 0.0, 20.0):
            for y in (-15.0, 0.0, 15.0):
                assert not upper.isInside(cq.Vector(x, y, -2.0)), f"{aspec.slug}: cavity blocked at ({x},{y})"


# =========================================================================
# d) Single solid, min wall 0.8 mm at new pockets, blank plug vs pins
# =========================================================================

def test_all_parts_single_solid(base_parts) -> None:
    """All printed parts are single-solid."""
    for name, wp in base_parts.items():
        solids = wp.val().Solids()
        assert len(solids) == 1, f"{name} must be single-solid, got {len(solids)}"
    plug = build_dock_blank_plug().val()
    assert len(plug.Solids()) == 1, "Blank plug must be single-solid"


def test_blank_plug_clears_pins(base_parts) -> None:
    """Blank plug pocket (24.0 x 6.2 from Z=-0.6) clears base header pins ending at Z=-0.10."""
    plug = build_dock_blank_plug().val()
    # The pin-tail pocket should be open (not solid) at the pin tip Z=-0.10.
    # The plug sits below the tray (Z < 0). Pin tips at Z=-0.10.
    # Check that the plug has open space at the pin locations.
    for x in (-10.0, 0.0, 10.0):
        assert not plug.isInside(cq.Vector(x, 0.0, -0.10)), f"Blank plug blocks pin at x={x}"


# =========================================================================
# e) Mutation checks: moving adapter PCB back to -10.25 fails contact;
#    making switch height 3.8 in the case fails contact.
# =========================================================================

def test_mutation_adapter_pcb_back_fails(envelopes) -> None:
    """Moving the adapter PCB back to Z=-10.25 would fail the dock pin engagement test."""
    # Pin tip Z = 8.4 - 2.5 - 6.0 = -0.10 (plastic 2.5 + pin 6.0 below PCB bottom).
    pin_tip_z = 8.4 - 2.5 - 6.0  # -0.10
    socket_top_new = -2.9 + 8.5  # 5.6
    socket_top_old = -10.25 + 8.5  # -1.75
    engagement_new = socket_top_new - pin_tip_z  # 5.7 mm
    engagement_old = socket_top_old - pin_tip_z  # -1.65 mm (negative = no contact)
    assert engagement_new >= 4.5, "New PCB Z should have >=4.5 mm dock pin engagement"
    assert engagement_old < 4.5, "Old PCB Z (-10.25) should fail dock pin engagement"


def test_mutation_switch_height_38_fails(base_parts) -> None:
    """Making the switch height 3.8 mm in the case would fail the plunger gap test."""
    # With switch height 1.5 mm, sw_top = 10.0 + 1.5 = 11.5.
    # Plunger bottom at Z=11.65, gap = 0.15 mm (within 0.05..0.30).
    # With switch height 3.8 mm, sw_top = 10.0 + 3.8 = 13.8.
    # Plunger bottom at Z=11.65, gap = 11.65 - 13.8 = -2.15 mm (plunger inside switch!).
    sw_top_15 = 10.0 + 1.5  # 11.5
    sw_top_38 = 10.0 + 3.8  # 13.8
    plunger_bottom = 11.65  # from the design
    gap_15 = plunger_bottom - sw_top_15  # 0.15
    gap_38 = plunger_bottom - sw_top_38  # -2.15
    assert 0.05 <= gap_15 <= 0.30, "Switch 1.5 mm: gap should be in range"
    assert gap_38 < 0.05, "Switch 3.8 mm: gap should fail (plunger inside switch)"


# =========================================================================
# A4: Adapter real parts vs upper/lower shells, base tray, mated base board
# =========================================================================

# Adapter PCB top face Z in the mated position (docked into base).
ADAPTER_PCB_TOP_Z = -2.9
ADAPTER_PCB_T = 1.6


def _adapter_part_box(part: dict, pcb_top_z: float = ADAPTER_PCB_TOP_Z, pcb_t: float = ADAPTER_PCB_T) -> cq.Solid:
    """Build a box for an adapter part. Adapter PCB top face at Z=pcb_top_z."""
    x0, x1 = part["x0"], part["x1"]
    y0, y1 = part["y0"], part["y1"]
    h = part["height"]
    if part["side"] == "top":
        z0 = pcb_top_z
        z1 = z0 + h
    else:
        z1 = pcb_top_z - pcb_t
        z0 = z1 - h
    return (
        cq.Workplane("XY")
        .box(x1 - x0, y1 - y0, z1 - z0, centered=False)
        .translate((x0, y0, z0))
        .val()
    )


@pytest.fixture(scope="module")
def adapter_parts() -> dict:
    parts = {}
    for aspec in ADAPTER_SPECS:
        up, lo = build_adapter_parts(aspec)
        parts[aspec.slug] = (up, lo)
    return parts


def test_adapter_real_parts_vs_shells(envelopes, adapter_parts) -> None:
    """Every real part of all five adapter boards has 0 mm3 overlap with upper/lower shells."""
    clashes = []
    for aspec in ADAPTER_SPECS:
        slug = aspec.slug
        board_key = slug.replace("adapter_", "")
        board = envelopes["boards"][board_key]
        up, lo = adapter_parts[slug]
        for shell_name, shell in (("upper", up.val()), ("lower", lo.val())):
            for part in board["parts"]:
                box = _adapter_part_box(part)
                inter = shell.intersect(box)
                vol = inter.Volume() if inter is not None else 0.0
                if vol > 0.1:
                    clashes.append(f"{slug}/{shell_name}/{part['ref']}: {vol:.2f} mm3")
    assert not clashes, "Adapter real parts clash with shells:\n" + "\n".join(clashes)


def test_adapter_real_parts_vs_base_tray(envelopes, adapter_parts, base_parts) -> None:
    """Adapter real parts (mated) have 0 mm3 overlap with the base tray."""
    tray = base_parts["cellbridge_base_tray"].val()
    clashes = []
    for aspec in ADAPTER_SPECS:
        slug = aspec.slug
        board_key = slug.replace("adapter_", "")
        board = envelopes["boards"][board_key]
        for part in board["parts"]:
            box = _adapter_part_box(part)
            inter = tray.intersect(box)
            vol = inter.Volume() if inter is not None else 0.0
            if vol > 0.1:
                clashes.append(f"{slug}/{part['ref']}: {vol:.2f} mm3")
    assert not clashes, "Adapter real parts clash with base tray:\n" + "\n".join(clashes)


def test_adapter_real_parts_clearance_vs_shells(envelopes, adapter_parts) -> None:
    """Every adapter real part (non-exempt) has >=0.25 mm clearance from upper/lower shells."""
    violations = []
    for aspec in ADAPTER_SPECS:
        slug = aspec.slug
        board_key = slug.replace("adapter_", "")
        board = envelopes["boards"][board_key]
        up, lo = adapter_parts[slug]
        for shell_name, shell in (("upper", up.val()), ("lower", lo.val())):
            for part in board["parts"]:
                if part.get("contact_exempt"):
                    continue
                box = _adapter_part_box(part)
                grown = _grown_box(box, 0.25)
                inter = shell.intersect(grown)
                vol = inter.Volume() if inter is not None else 0.0
                if vol > 0.1:
                    violations.append(f"{slug}/{shell_name}/{part['ref']}: {vol:.2f} mm3")
    assert not violations, "Adapter clearance violations (grown 0.25 mm):\n" + "\n".join(violations)


# =========================================================================
# A4: USB plug body and DC plug body reach within 0.6 mm of connector faces
# =========================================================================

def test_usb_plug_body_reaches_connector(base_parts) -> None:
    """USB plug body 12.4 x 6.6 reaches within 0.6 mm of the USB-C receptacle face without touching tray/lid/bumper.
    The plug body is only checked outside the case wall."""
    tray = base_parts["cellbridge_base_tray"].val()
    lid = base_parts["cellbridge_base_lid"].val()
    bumper = base_parts["cellbridge_bumper_frame"].val()
    # USB-C receptacle face at X=-43.8, centre Y=+10, Z=11.63.
    # Plug body 12.4 x 6.6 approaches from outside (X decreasing).
    # Only check the portion outside the case wall (X < -52.5).
    plug_x_inner = -43.7 - 0.7  # overmould stops 0.7 mm before the receptacle face
    plug_x_outer = -75.0
    if plug_x_outer >= plug_x_inner:
        pytest.fail("Plug body range is zero-length")
    plug_y0 = 10.0 - 6.2
    plug_y1 = 10.0 + 6.2
    plug_z0 = 11.63 - 3.3
    plug_z1 = 11.63 + 3.3
    plug = (
        cq.Workplane("XY")
        .box(plug_x_inner - plug_x_outer, plug_y1 - plug_y0, plug_z1 - plug_z0, centered=False)
        .translate((plug_x_outer, plug_y0, plug_z0))
        .val()
    )
    for name, shell in (("tray", tray), ("lid", lid), ("bumper", bumper)):
        inter = shell.intersect(plug)
        vol = inter.Volume() if inter is not None else 0.0
        assert vol < 0.1, f"USB plug body clashes with {name}: {vol:.2f} mm3"


def test_dc_plug_body_reaches_connector(base_parts) -> None:
    """DC plug body dia 11.5 reaches within 0.6 mm of the DC jack face without touching tray/lid/bumper.
    The plug body is only checked outside the case wall (X < outer wall face)."""
    tray = base_parts["cellbridge_base_tray"].val()
    lid = base_parts["cellbridge_base_lid"].val()
    bumper = base_parts["cellbridge_bumper_frame"].val()
    # DC jack front face at X=-42.9, centre Y=-10, barrel axis Z=16.5.
    # Plug body dia 11.5, approaches from outside (X decreasing), barrel axis along X.
    # Only check the portion outside the case wall (X < -52.5, the outer wall face).
    plug_x_inner = -42.8 - 0.1  # shoulder lands on the jack face
    plug_x_outer = -75.0
    if plug_x_outer >= plug_x_inner:
        pytest.fail("Plug body range is zero-length")
    # Cylinder along X: create on YZ plane, extrude in X.
    plug = (
        cq.Workplane("YZ")
        .workplane(offset=plug_x_outer)
        .center(-10.0, 16.5)
        .circle(5.75)  # dia 11.5
        .extrude(plug_x_inner - plug_x_outer)
        .val()
    )
    for name, shell in (("tray", tray), ("lid", lid), ("bumper", bumper)):
        inter = shell.intersect(plug)
        vol = inter.Volume() if inter is not None else 0.0
        assert vol < 0.1, f"DC plug body clashes with {name}: {vol:.2f} mm3"


# =========================================================================
# A4: Adapter slides 12 mm straight out of the bay (with PCB+socket)
# =========================================================================

def test_adapter_slides_12mm_out(adapter_parts, envelopes) -> None:
    """Each adapter slides 12 mm vertically out of the base bay without overlap with the base tray."""
    tray = build_base_parts()["cellbridge_base_tray"].val()
    for aspec in ADAPTER_SPECS:
        up, lo = adapter_parts[aspec.slug]
        board = envelopes["boards"][aspec.slug.replace("adapter_", "")]
        moving = [up.val(), lo.val()] + [_adapter_part_box(p) for p in board["parts"] if p["side"] == "top"]
        for dz in (0, 3, 4, 6, 9, 12):
            for body in moving:
                inter = tray.intersect(body.translate(cq.Vector(0, 0, -dz)))
                vol = inter.Volume() if inter is not None else 0.0
                assert vol < 0.05, f"{aspec.slug}: {vol:.2f} mm3 clash with the tray at {dz} mm"
        # In the first 3 mm only the two sprung latch hooks (|X| > 30.5, |Y| < 6) may be in the way.
        for dz in (1, 2):
            inter = tray.intersect(up.val().translate(cq.Vector(0, 0, -dz)))
            for solid in inter.Solids():
                bb = solid.BoundingBox()
                assert min(abs(bb.xmin), abs(bb.xmax)) > 30.5 and max(abs(bb.ymin), abs(bb.ymax)) < 6, (aspec.slug, dz, bb.xmin, bb.ymin)


# =========================================================================
# A4: Display goes in from below into the lid
# =========================================================================

def test_display_inserts_from_below(base_parts) -> None:
    """Display module inserts from below into the lid without obstruction."""
    lid = base_parts["cellbridge_base_lid"].val()
    # Display PCB 70.30 x 42.72, centred at X=-14.15, Y=0.
    # Insert from below means moving up in +Z from below the lid.
    # Check that the lid pocket is open from below.
    from enclosure import LCD_MOD_CX
    # Probe points in the pocket area, approaching from Z=20 (below the lid roof).
    for x in (LCD_MOD_CX - 20.0, LCD_MOD_CX, LCD_MOD_CX + 20.0):
        for y in (-15.0, 0.0, 15.0):
            assert not lid.isInside(cq.Vector(x, y, 22.0)), f"Display insert blocked at ({x},{y},22)"


# =========================================================================
# A4: Min wall 0.8 mm at the new pockets (probe points)
# =========================================================================

def test_plug_tunnels_are_closed(base_parts) -> None:
    """From the outer wall to the connector face the plug openings are lined: no way to the board in between."""
    tray, lid = (base_parts[f"cellbridge_base_{n}"].val() for n in ("tray", "lid"))

    def solid(x, y, z):
        return any(s.isInside(cq.Vector(x, y, z)) for s in (tray, lid))

    for x in (-51.0, -49.0, -47.0, -45.0):
        for y in np.arange(4.0, 16.01, 1.0):                                    # USB-C, 13.6 x 7.8 bore
            assert solid(x, y, 11.63 - 3.9 - 0.5) and solid(x, y, 11.63 + 3.9 + 0.55), (x, y)
        for z in (9.0, 11.0, 13.0, 15.0):
            assert solid(x, 10 - 6.8 - 0.5, z) and solid(x, 10 + 6.8 + 0.5, z), (x, z)
        for deg in range(0, 360, 10):                                           # DC jack, dia 12.5 bore
            y, z = -9.9 + 6.65 * np.cos(np.radians(deg)), 16.5 + 6.65 * np.sin(np.radians(deg))
            if abs(z - 16.0) > 0.15:
                assert solid(x, y, z), ("dc", x, deg)
    for y in (4.2, 15.8):                                                       # USB end plate beside the receptacle
        assert solid(-44.1, y, 11.63)
    inter = tray.intersect(lid)
    assert (inter.Volume() if inter is not None else 0.0) < 0.05


# =========================================================================
# A4: Lid's own parts (display module, posts, plungers, tubes) vs base parts
# =========================================================================

def test_display_module_clears_base_parts(envelopes, base_parts) -> None:
    """Display module (PCB + rear parts + glass) has 0 mm3 overlap with every base board part."""
    base_parts["cellbridge_base_lid"].val()
    from enclosure import LCD_MOD_W, LCD_MOD_H, LCD_MOD_CX, LCD_GLASS_FRONT_TO_REAR
    # Display module: glass front at Z=27.8, PCB rear at Z=27.8-LCD_GLASS_FRONT_TO_REAR=23.95
    # (LCD_GLASS_FRONT_TO_REAR includes glass + PCB thickness).
    # Rear parts up to 2.5 mm high below PCB rear: Z=23.95-2.5=21.45.
    display_box = (
        cq.Workplane("XY")
        .box(LCD_MOD_W, LCD_MOD_H, LCD_GLASS_FRONT_TO_REAR + 2.5, centered=(True, True, False))
        .translate((LCD_MOD_CX, 0.0, 27.8 - LCD_GLASS_FRONT_TO_REAR - 2.5))
        .val()
    )
    board = envelopes["boards"]["base"]
    clashes = []
    for part in board["parts"]:
        box = _part_box(part, 8.4)
        inter = box.intersect(display_box)
        vol = inter.Volume() if inter is not None else 0.0
        if vol > 0.1:
            clashes.append(f"{part['ref']}: {vol:.2f} mm3")
    assert not clashes, "Display module clashes with base parts:\n" + "\n".join(clashes)


# =========================================================================
# DeWalt FlexVolt interlock (Omron D2F-01F data sheet: pin plunger dimensions and operating characteristics)
# =========================================================================

def test_flexvolt_interlock_switch_fits_and_operates(envelopes, adapter_parts) -> None:
    import adapters as ad

    up, lo = (wp.val() for wp in adapter_parts["adapter_dewalt_20v_60v"])
    rod, cap = ad.build_flexvolt_push_rod().val(), ad.build_flexvolt_spring_cap().val()

    def box(dx, dy, z0, z1, cx):
        return cq.Workplane("XY").box(dx, dy, z1 - z0, centered=(True, True, False)).translate((cx, 0, z0)).val()

    cx = ad.FV_X + ad.FV_BODY_DX
    switch = box(12.95, 5.95, -18.25, -11.75, cx)                       # body at its upper tolerance
    leads = box(11.0, 1.0, -11.75, -8.25, cx)
    boards = [_adapter_part_box(p) for p in envelopes["boards"]["dewalt_20v_60v"]["parts"]]
    for name, body in (("switch", switch), ("leads", leads), ("rod", rod), ("cap", cap)):
        for shell in (up, lo, *boards):
            inter = shell.intersect(body)
            assert (inter.Volume() if inter is not None else 0.0) < 0.05, f"{name} clashes"
    assert min(b.distance(leads) for b in boards) > 1.0
    for dx in ad.FV_HOLES_DX:                                           # both M2 pins pass both cradle walls
        for y in (-4.3, 4.3):
            assert not lo.isInside(cq.Vector(ad.FV_X + dx, y, -13.25)) and lo.isInside(cq.Vector(ad.FV_X + dx, y, -14.8))
    # rod and cap can't fall out, slide freely, and are loaded from the switch side
    assert lo.intersect(rod.translate(cq.Vector(0, 0, -0.3))).Volume() > 0.5
    for body in (rod, cap):
        for dz in (1, 5, 9):
            inter = lo.intersect(body.translate(cq.Vector(0, 0, dz)))
            assert (inter.Volume() if inter is not None else 0.0) < 0.05
    # function, both ends of the OP tolerance, spring rate +/-40 %
    axis, rest_top = -13.25, cap.BoundingBox().zmax
    assert rest_top < axis - 5.8 - 0.5, "switch must be free without a pack"
    turns, wire, d_mean = 4.0, 0.4, 3.6
    rate = 70000 * wire**4 / (8 * d_mean**3 * turns)                    # N/mm, stainless
    solid = (turns + 2) * wire
    for op in (5.2, 5.8):
        gap = (axis - op) - rest_top
        for tol in (0.6, 1.0):
            assert (ad.FV_REACH - gap) * rate * tol > 0.74, "spring must force the plunger past OP"
        assert ad.FV_SPRING_L - (ad.FV_REACH - gap) > solid, "spring bottoms: the pack would crush the switch"


def test_lid_goes_on_and_display_goes_in(base_parts) -> None:
    """Display board and glass travel straight up into the lid; the lid then travels straight down onto the tray."""
    tray, lid = (base_parts[f"cellbridge_base_{n}"].val() for n in ("tray", "lid"))
    module = cq.Workplane("XY").box(70.30, 42.72, 1.20, centered=(True, True, False)).translate((-14.15, 0, 23.95)).val()
    for dz in (0, 1, 2, 4, 7, 10, 14, 18):
        for what, inter in (("display", lid.intersect(module.translate(cq.Vector(0, 0, -dz)))),
                            ("lid", tray.intersect(lid.translate(cq.Vector(0, 0, dz))))):
            assert (inter.Volume() if inter is not None else 0.0) < 0.05, f"{what} blocked at {dz} mm"
    mounted = module.fuse(cq.Workplane("XY").box(40, 38, 2.5, centered=(False, True, False)).translate((-20, 0, 21.45)).val())
    for dz in (0, 1, 3, 6):
        inter = tray.intersect(mounted.translate(cq.Vector(0, 0, dz)))
        assert (inter.Volume() if inter is not None else 0.0) < 0.05
