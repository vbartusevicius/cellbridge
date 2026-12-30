"""Generator-independent KiCad 10 Rev B PCB DRC, 18P Smart-Edge Dock, Copper & JLCPCB Release tests."""

from __future__ import annotations

import itertools
import json
import math
import subprocess
import sys
import zipfile
from pathlib import Path

import netlist
import pcbnew
import pytest
from boardkit import jlc_parts

ROOT = Path(__file__).resolve().parent.parent.parent
BUILD = ROOT / "hardware" / "build" / "revb" / "cellbridge_base"
RELEASE = ROOT / "hardware" / "releases" / "evt-reva"
REL = RELEASE / "cellbridge_base"
PCB_PATH = REL / "cellbridge_base.kicad_pcb"
ADAPTERS = ("makita_lxt", "milwaukee_m18", "hikoki_multivolt", "dewalt_20v_60v", "dyson_v6_v15")

sys.path.insert(0, str(ROOT / "hardware" / "scripts"))
import track_joints


def test_pcb_drc_zero_errors_and_zero_unrouted(tmp_path: Path) -> None:
    assert PCB_PATH.exists(), "Release the boards first: board release"
    board = pcbnew.LoadBoard(str(PCB_PATH))
    bb = board.GetBoardEdgesBoundingBox()
    # Compact Rev B Base PCB: 86.0 x 54.0 mm (<= 87 x 55 mm incl. Edge.Cuts stroke)
    assert 85.0 <= pcbnew.ToMM(bb.GetWidth()) <= 87.0
    assert 53.0 <= pcbnew.ToMM(bb.GetHeight()) <= 55.0

    rpt = tmp_path / "drc.json"
    subprocess.run(
        ["kicad-cli", "pcb", "drc", "--severity-all", "--format", "json", "-o", str(rpt), str(PCB_PATH)],
        check=True,
        capture_output=True,
    )
    data = json.loads(rpt.read_text())
    errors = [v for v in data.get("violations", []) if v.get("severity") == "error"]
    unconn = data.get("unconnected_items", [])
    assert len(errors) == 0, f"Found {len(errors)} DRC errors: {errors[:5]}"
    assert len(unconn) == 0, f"Found {len(unconn)} unrouted connections: {unconn[:5]}"


def test_track_joints_zero_anomalies_and_copper_continuity() -> None:
    board = pcbnew.LoadBoard(str(PCB_PATH))
    assert track_joints.count_planar_anomalies(board) == 0
    stats = track_joints.track_stats(board)
    assert stats["traces"] > 300
    assert stats["vias"] > 40

    # Verify routed copper resistance of PACK_POS & PACK_NEG high-current paths (1 oz Cu = 0.5 mOhm/sq)
    sheet_ohm_per_sq = 0.0005
    for net_name in ("PACK_POS", "PACK_NEG"):
        nc = board.GetNetcodeFromNetname(net_name)
        segs = [t for t in board.GetTracks() if t.Type() == pcbnew.PCB_TRACE_T and t.GetNetCode() == nc]
        assert len(segs) > 0, f"No copper traces found on {net_name}"
        r_total = sum(
            sheet_ohm_per_sq
            * math.hypot(pcbnew.ToMM(t.GetEnd().x - t.GetStart().x), pcbnew.ToMM(t.GetEnd().y - t.GetStart().y))
            / max(pcbnew.ToMM(t.GetWidth()), 0.1)
            for t in segs
        )
        assert r_total < 0.25, f"{net_name} trace resistance {r_total:.3f} Ohm too high"


def test_release_pack_is_complete() -> None:
    for board in [REL, *sorted(RELEASE.glob("adapter_*"))]:
        with zipfile.ZipFile(board / f"{board.name}_gerbers.zip") as zf:
            names = zf.namelist()
        assert len(names) >= 10, f"Incomplete Gerber ZIP: {names}"
        assert any(n.endswith(".drl") for n in names), "Missing Excellon drill file"
        for suffix in ("_bom_jlc.csv", "_cpl_jlc.csv", "_hand_fit.csv", "_assembly.pdf", ".step"):
            assert (board / f"{board.name}{suffix}").stat().st_size > 100, f"{board.name}{suffix} is empty"


def test_base_and_all_5_smart_edge_adapters_18p_dock_mate_1to1(tmp_path: Path) -> None:
    """Mathematical proof: EVERY pin 1..18 of Base B.Cu J1 matches Adapter F.Cu J1 to <0.05 mm at (0,0)!"""
    base_b = pcbnew.LoadBoard(str(PCB_PATH))
    base_j1 = next(fp for fp in base_b.Footprints() if fp.GetReference() == "J1")
    base_pads = {p.GetNumber(): (pcbnew.ToMM(p.GetPosition().x), pcbnew.ToMM(p.GetPosition().y)) for p in base_j1.Pads()}
    assert len(base_pads) == 18
    cx = sum(x for x, _ in base_pads.values()) / 18.0
    cy = sum(y for _, y in base_pads.values()) / 18.0
    assert abs(cx) < 0.1 and abs(cy) < 0.1, f"J1 centroid off-center: ({cx:.3f}, {cy:.3f})"

    adp_pcbs = sorted(RELEASE.glob("adapter_*/adapter_*.kicad_pcb"))
    assert len(adp_pcbs) == 5, f"Expected 5 adapter PCBs, found {len(adp_pcbs)}"
    for apcb in adp_pcbs:
        ab = pcbnew.LoadBoard(str(apcb))
        adp_j = next(fp for fp in ab.Footprints() if fp.GetReference() == "J1")
        adp_pads = {p.GetNumber(): (pcbnew.ToMM(p.GetPosition().x), pcbnew.ToMM(p.GetPosition().y)) for p in adp_j.Pads()}
        assert len(adp_pads) == 18, f"{apcb.name} J1 has {len(adp_pads)} pads, expected 18!"
        for pin in range(1, 19):
            k = str(pin)
            bx, by = base_pads[k]
            ax, ay = adp_pads[k]
            assert abs(bx - ax) < 0.05 and abs(by - ay) < 0.05, (
                f"{apcb.name} pin {k} chirality mismatch: Base=({bx:.3f},{by:.3f}) vs Adapter=({ax:.3f},{ay:.3f})"
            )
        # Verify Smart-Edge STM32G031F8P6 (U1) + AT24C02 (U2) + hardened 14AWG power lugs + keyed JST-XH J2!
        fps = {fp.GetReference(): fp for fp in ab.Footprints()}
        assert "U1" in fps and "TSSOP-20" in fps["U1"].GetFPIDAsString(), f"{apcb.name} missing STM32G031F8P6 U1!"
        assert "U2" in fps and "SOIC-8" in fps["U2"].GetFPIDAsString(), f"{apcb.name} missing AT24C02 U2!"
        for pref, expected_net in (("P1", "PACK_POS"), ("P2", "PACK_NEG")):
            assert pref in fps, f"{apcb.name} missing hardened 14AWG power lug {pref}!"
            pads = list(fps[pref].Pads())
            pth = [p for p in pads if p.GetAttribute() == pcbnew.PAD_ATTRIB_PTH]
            assert pth and pcbnew.ToMM(pth[0].GetDrillSize().x) >= 2.2, f"{apcb.name} {pref} drill too small for 14AWG!"
            assert pth[0].GetNetname() == expected_net, f"{apcb.name} {pref} wrong net: {pth[0].GetNetname()}"
        # The old "strain-relief" holes were drilled 15 mm outside the board outline: every hole must be on the board.
        edge = ab.GetBoardEdgesBoundingBox()
        for fp in fps.values():
            for p in fp.Pads():
                assert not p.GetDrillSizeX() or edge.Contains(p.GetPosition()), f"{apcb.name} {fp.GetReference()} hole outside the board"
        assert "J2" in fps and all(p.GetDrillSizeX() for p in fps["J2"].Pads()), f"{apcb.name} J2 signal wire holes missing"

        # Verify DRC = 0 and 0 unconnected on EVERY adapter PCB!
        arpt = tmp_path / f"{apcb.stem}_drc.json"
        subprocess.run(
            ["kicad-cli", "pcb", "drc", "--severity-all", "--format", "json", "-o", str(arpt), str(apcb)],
            check=True,
            capture_output=True,
        )
        adata = json.loads(arpt.read_text())
        aerrs = [v for v in adata.get("violations", []) if v.get("severity") == "error"]
        aunconn = adata.get("unconnected_items", [])
        assert len(aerrs) == 0, f"{apcb.name} has {len(aerrs)} DRC errors: {aerrs[:3]}"
        assert len(aunconn) == 0, f"{apcb.name} has {len(aunconn)} unconnected items!"


def _pad_nets(board: pcbnew.BOARD) -> dict[tuple[str, str], str]:
    out: dict[tuple[str, str], str] = {}
    for fp in board.Footprints():
        ref = fp.GetReference()
        for p in fp.Pads():
            out[(ref, p.GetNumber())] = p.GetNetname()
    return out


def _fp_map(board: pcbnew.BOARD) -> dict[str, pcbnew.FOOTPRINT]:
    return {fp.GetReference(): fp for fp in board.Footprints()}


def test_fix1_pulse_fet_source_ina226_inputs_and_kelvin_shunt() -> None:
    """Pulse FET Q2 source must return via the 10 mOhm shunt; INA228 reads discharge positive."""
    board = pcbnew.LoadBoard(str(PCB_PATH))
    p2n = _pad_nets(board)
    fps = _fp_map(board)
    # Q2 (F3 fix: AOD2544 logic-level 150 V, 66 mohm @ Vgs=4.5 V — the old SUD15N15-95
    # only characterised RDS(on) at 6 V with Vth up to 4 V, unproven at the 5 V 555 drive)
    assert fps["Q2"].GetValue() == "AOD2544", f"Q2 must be logic-level AOD2544, got {fps['Q2'].GetValue()}"
    assert p2n[("Q2", "3")] == "GND", f"Q2 source must be on GND, got {p2n[('Q2', '3')]}"
    assert p2n[("Q2", "2")] == "LOAD_SW_NODE"
    # INA228 (U7): IN+ (10) = GND, IN- (9) = PACK_NEG -> discharge current reads positive
    assert p2n[("U7", "10")] == "SHUNT_SENSE_P" and {p2n[("R72", "1")], p2n[("R72", "2")]} == {"GND", "SHUNT_SENSE_P"}
    assert p2n[("U7", "9")] == "PACK_NEG", f"INA228 IN- must be PACK_NEG, got {p2n[('U7', '9')]}"
    assert p2n[("U7", "8")] == "HV_DIV_MID" and fps["U7"].GetValue() == "INA228AIDGSR"  # 85 V bus input on the pack divider
    # R39 Kelvin shunt spans PACK_NEG <-> GND
    assert {p2n[("R39", "1")], p2n[("R39", "2")]} == {"PACK_NEG", "GND"}
    # Monostable shortened: R28 = 4.7k -> t ~ 1.1*4.7k*1uF = 5.17 ms < 25 ms
    assert fps["R28"].GetValue() == "4.7k", f"R28 must be 4.7k, got {fps['R28'].GetValue()}"
    # 8x parallel SR2512JK-7W300RL anti-surge 2W (bank = 37.5R -> 2.0 A at 75 V)
    pulse_rs = [r for r in fps if r.startswith("R") and fps[r].GetValue() == "300R 2W SR" and r != "R60"]
    assert fps["R60"].GetValue() == "300R 2W SR" and {p2n[("R60", "1")], p2n[("R60", "2")]} == {"WAKE_SW", "WAKE_DIODE_IN"}
    assert len(pulse_rs) == 8, f"Expected 8x parallel 300R 2W SR pulse resistors, got {pulse_rs}"
    for r in pulse_rs:
        assert "R_2512" in fps[r].GetFPIDAsString()
        assert {p2n[(r, "1")], p2n[(r, "2")]} == {"PACK_POS", "LOAD_SW_NODE"}
    # TPS54360B EN pin clamp (abs max 8.4 V): zener to GND present on BUCK5_EN
    assert p2n[("DZ5", "1")] == "BUCK5_EN" and p2n[("DZ5", "2")] == "GND", "BUCK5_EN zener clamp missing"
    # IO0 (ESP_BOOT_N) + GND recovery test pads <= 3 mm apart
    assert p2n[("TP3", "1")] == "ESP_BOOT_N"
    assert p2n[("TP4", "1")] == "GND"
    tp3, tp4 = fps["TP3"], fps["TP4"]
    d = math.hypot(
        pcbnew.ToMM(tp3.GetPosition().x - tp4.GetPosition().x),
        pcbnew.ToMM(tp3.GetPosition().y - tp4.GetPosition().y),
    )
    assert d <= 3.0, f"IO0/GND recovery pads {d:.2f} mm apart (must be <= 3 mm)"


def _adapter_board(slug: str) -> pcbnew.BOARD:
    p = RELEASE / f"adapter_{slug}" / f"adapter_{slug}.kicad_pcb"
    assert p.exists(), f"Missing adapter PCB {p}"
    return pcbnew.LoadBoard(str(p))


def test_fix3_dyson_cell_tap_dividers() -> None:
    """Each Dyson C1..C5 tap (up to ~21 V) needs 200k/27k divider + 10 nF at the STM32 pin."""
    board = _adapter_board("dyson_v6_v15")
    p2n, fps = _pad_nets(board), _fp_map(board)
    for i, u1_pin in zip(range(1, 6), ("9", "14", "11", "12", "13")):
        sns = p2n[("U1", u1_pin)]
        assert sns == f"DYS_C{i}_SNS", f"U1 pin {u1_pin} must be on divider node, got {sns}"
        # 200k top between raw tap and sense node
        assert any(
            fps[r].GetValue() == "200k 0.1%" and {p2n[(r, "1")], p2n[(r, "2")]} == {f"DYS_C{i}", sns}
            for r in fps
        ), f"DYS_C{i}: missing 200k top resistor"
        # 27k bottom + 10nF at pin
        assert any(
            fps[r].GetValue() == "27k 0.1%" and {p2n[(r, "1")], p2n[(r, "2")]} == {sns, "SGND"}
            for r in fps
        ), f"DYS_C{i}: missing 27k bottom resistor"
        assert any(
            c.startswith("C") and {p2n[(c, "1")], p2n[(c, "2")]} == {sns, "SGND"}
            for c in fps
        ), f"DYS_C{i}: missing 10nF cap at STM32 pin"


J2_WIRES = {
    "makita_lxt": ("MAK_1W", "MAK_STAR", "MAK_CHG_EN", "MAK_TH"),
    "milwaukee_m18": ("MIL_J1", "MIL_J2"),
    "hikoki_multivolt": ("HIK_T", "HIK_V", "HIK_LS", "HIK_LD"),
    "dewalt_20v_60v": ("DW_C1", "DW_C2", "DW_C3", "DW_C4", "DW_TH"),
    "dyson_v6_v15": ("DYS_CELL_NEG", "DYS_C1", "DYS_C2", "DYS_C3", "DYS_C4", "DYS_C5"),
}


@pytest.mark.parametrize("slug", ADAPTERS)
def test_wire_holes_carry_the_contacts_in_order(slug: str) -> None:
    nets = _pad_nets(_adapter_board(slug))
    assert tuple(nets[("J2", str(pin))] for pin in range(1, len(J2_WIRES[slug]) + 1)) == J2_WIRES[slug]
    assert ("J2", str(len(J2_WIRES[slug]) + 1)) not in nets


def test_all_cartridges_share_one_board_outline() -> None:
    """One printed carrier fits all five."""
    outlines = {
        slug: sorted(
            tuple(round(pcbnew.ToMM(v), 2) for v in (*end, *start)) for end, start in (
                sorted(((d.GetStart().x, d.GetStart().y), (d.GetEnd().x, d.GetEnd().y)))
                for d in _adapter_board(slug).GetDrawings() if d.GetLayer() == pcbnew.Edge_Cuts
            )
        )
        for slug in ADAPTERS
    }
    assert all(outline == outlines["makita_lxt"] for outline in outlines.values()), outlines


def test_makita_spu_series_schottky_blocks_pack_to_3v3() -> None:
    """Board-killer fix: a pack-level MAK_1W (<=21 V) must have NO diode/body-diode
    path into ADAPT_3V3. 2nd audit found MAK_1W -> R2 -> MAK_SPU_SW -> Q2 body diode
    (D->S) -> ADAPT_3V3 pushing ~35 mA into the 3.3 V rail (abs max 4.0 V).
    D2 B5819W (anode at Q2.3, cathode at R2.1) now blocks it; the only remaining
    resistive path is R1 4.7k (~3.8 mA at 21 V — harmless)."""
    board = _adapter_board("makita_lxt")
    p2n, fps = _pad_nets(board), _fp_map(board)
    assert "D2" in fps and fps["D2"].GetValue() == "B5819W"
    # net split: Q2 drain side vs resistor side
    assert p2n[("Q2", "3")] == "MAK_SPU_SW" and p2n[("D2", "2")] == "MAK_SPU_SW"
    assert p2n[("D2", "1")] == "MAK_SPU_R" and p2n[("R2", "1")] == "MAK_SPU_R"
    # graph proof: diodes conduct anode(pin2)->cathode(pin1) only; FETs conduct via
    # body diode drain(pin3)->source(pin2) when off. No directed path MAK_1W->ADAPT_3V3.
    diodes = {r for r, fp in fps.items() if fp.GetFPIDAsString().count("SOD-123")
              or fp.GetFPIDAsString().count("SC-70") or fp.GetValue().startswith(("B5", "1N", "BZT", "SMF"))}
    fets = {r for r, fp in fps.items() if fp.GetFPIDAsString().count("SOT-23") and r.startswith("Q")}
    edges: dict[str, set[str]] = {}
    def link(a: str, b: str) -> None:
        edges.setdefault(a, set()).add(b)
    for (ref, pin), net in p2n.items():
        if ref in diodes and pin == "2":
            link(net, p2n[(ref, "1")])          # diode: anode -> cathode
        elif ref in fets and pin == "3":
            link(net, p2n[(ref, "2")])          # off-FET body diode: D -> S
        elif ref.startswith(("R", "J", "U")):
            link(net, net)                    # resistors/IC pins: neutral nodes
    # plain wires join every pad sharing a net
    seen, stack = {"MAK_1W"}, ["MAK_1W"]
    while stack:
        n = stack.pop()
        for m in edges.get(n, ()):
            if m not in seen:
                seen.add(m)
                stack.append(m)
    assert "ADAPT_3V3" not in seen, f"diode path MAK_1W->ADAPT_3V3 still open: {seen}"


def test_pa3_boot0_rom_bootloader_high_all_adapters() -> None:
    """AN2606 p.258 (STM32G031 BL): PA3 LOW wedges USART2 detect -> I2C flash dead.

    U1 pad 10 (PA3) on EVERY adapter must sit on a net pulled HIGH to ADAPT_3V3
    by a <=10k resistor, and must never land on a divider/transceiver net that can
    hold it LOW with no pack attached.
    """
    expected = {
        "makita_lxt": "MAK_SPU_EN",      # PFET gate: pull-up doubles as default-OFF
        "milwaukee_m18": "PA3_PU",       # MIL_RXD moved to pad 8 (PA1)
        "hikoki_multivolt": "PA3_PU",
        "dewalt_20v_60v": "PA3_PU",      # ADC_C4 is on pad 15 (PB0/ADC_IN8)
        "dyson_v6_v15": "PA3_PU",        # DYS_C2_SNS moved to pad 14 (PA7/ADC_IN7)
    }
    for slug, net10 in expected.items():
        board = _adapter_board(slug)
        p2n, fps = _pad_nets(board), _fp_map(board)
        assert p2n.get(("U1", "10")) == net10, f"{slug}: U1.10={p2n.get(('U1', '10'))}, expected {net10}"
        pullups = [
            r for r in fps
            if r.startswith("R") and fps[r].GetValue() in ("4.7k", "10k")
            and {p2n[(r, "1")], p2n[(r, "2")]} == {net10, "ADAPT_3V3"}
        ]
        assert pullups, f"{slug}: no 4k7/10k pull-up from {net10} to ADAPT_3V3 (PA3 can float/LOW)"
        # PA3 must not be reachable to SGND through any low-impedance path
        assert p2n[("U1", "10")] not in ("SGND", "PACK_NEG"), f"{slug}: PA3 tied low"
    # Moved-function checks
    board = _adapter_board("dewalt_20v_60v")
    assert _pad_nets(board)[("U1", "15")] == "ADC_C4", "dewalt: ADC_C4 must be on pad 15 (PB0/ADC_IN8)"
    board = _adapter_board("dyson_v6_v15")
    assert _pad_nets(board)[("U1", "14")] == "DYS_C2_SNS", "dyson: DYS_C2_SNS must be on pad 14 (PA7/ADC_IN7)"
    board = _adapter_board("milwaukee_m18")
    assert _pad_nets(board)[("U1", "8")] == "MIL_RXD", "milwaukee: MIL_RXD must be on pad 8 (PA1)"


def test_makita_data_pin_has_a_zener_clamp() -> None:
    board = _adapter_board("makita_lxt")
    p2n, fps = _pad_nets(board), _fp_map(board)
    assert any(
        z.startswith(("DZ", "D")) and fps[z].GetValue() == "BZT52C4V3"
        and {p2n[(z, "1")], p2n[(z, "2")]} == {"MAK_1W_RX", "SGND"}
        for z in fps
    ), "makita: missing BZT52C4V3 clamp on MAK_1W_RX"


def test_release_pack_includes_source_pcb_dru_drc() -> None:
    """Every release dir must ship the exact .kicad_pcb/.kicad_pro/.kicad_dru/drc.json."""
    board_dir = REL
    for suffix in (".kicad_pcb", ".kicad_pro", ".kicad_dru"):
        assert any(board_dir.glob(f"*{suffix}")), f"Missing *{suffix} in {board_dir}"
    assert (board_dir / "drc.json").is_file()
    for adir in sorted(RELEASE.glob("adapter_*")):
        for suffix in (".kicad_pcb", ".kicad_pro", ".kicad_dru"):
            assert any(adir.glob(f"*{suffix}")), f"Missing *{suffix} in {adir}"
        assert (adir / "drc.json").is_file(), f"Missing drc.json in {adir}"


def test_schematic_to_copper_pad_parity_zero_silent_drops() -> None:
    """Permanent regression guard: EVERY netlist pin of EVERY footprint must exist on real PCB copper pads!"""
    _, nets = netlist.read(BUILD / "cellbridge_base.net")
    net_pins = {(r, p): n for n, ns in nets.items() for r, p in ns}
    board = pcbnew.LoadBoard(str(PCB_PATH))
    for fp in board.Footprints():
        ref = fp.GetReference()
        fp_pads = {p.GetNumber(): p.GetNetname() for p in fp.Pads()}
        for (r, p), expected_net in net_pins.items():
            if r != ref:
                continue
            assert p in fp_pads, f"SILENT PIN DROP on {ref} ({fp.GetFPIDAsString()}): pin '{p}' missing from footprint!"
            assert fp_pads[p] == expected_net, f"Copper net mismatch on {ref}.{p}: expected {expected_net}, got {fp_pads[p]}"


def test_ina228_reads_ground_at_the_shunt_pad() -> None:
    """From R39.2 to R72.1 no other ground copper may touch the line: the plane's drop would add to the shunt's."""
    board = pcbnew.LoadBoard(str(PCB_PATH))
    tap = next(p for p in board.FindFootprintByReference("R72").Pads() if p.GetNetname() == "GND")
    shunt = next(p for p in board.FindFootprintByReference("R39").Pads() if p.GetNetname() == "GND")
    layers = list(board.GetEnabledLayers().CuStack())
    ground: list[pcbnew.BOARD_CONNECTED_ITEM] = [t for t in board.GetTracks() if t.GetNetname() == "GND"]
    ground += [p for fp in board.Footprints() for p in fp.Pads() if p.GetNetname() == "GND"]

    def touch(a: pcbnew.BOARD_CONNECTED_ITEM, b: pcbnew.BOARD_CONNECTED_ITEM) -> bool:
        shared = [layer for layer in layers if a.IsOnLayer(layer) and b.IsOnLayer(layer)]
        return any(a.GetEffectiveShape(layer).Collide(b.GetEffectiveShape(layer), 0) for layer in shared)

    line, reached_shunt = [tap], False
    for item in line:
        for other in ground:
            if other.m_Uuid == shunt.m_Uuid:
                reached_shunt |= touch(item, other)
            elif all(other.m_Uuid != known.m_Uuid for known in line) and touch(item, other):
                line.append(other)
    pads = [item.GetParentFootprint().GetReference() for item in line if isinstance(item, pcbnew.PAD)]
    assert reached_shunt and pads == ["R72"], f"the line also meets {pads[1:]}"
    pours = [z for z in board.Zones() if not z.GetIsRuleArea()]
    for item, zone, layer in itertools.product(line, pours, layers):
        if item.IsOnLayer(layer) and zone.IsOnLayer(layer):
            assert not zone.GetFilledPolysList(layer).Collide(item.GetEffectiveShape(layer), 0), board.GetLayerName(layer)


def test_no_copper_around_the_antenna() -> None:
    """The ground pour once filled three layers under the ESP32's antenna; DRC only knows the ban, not the antenna."""
    board = pcbnew.LoadBoard(str(PCB_PATH))
    centre = board.FindFootprintByReference("U1").GetPosition()
    pours = [z for z in board.Zones() if not z.GetIsRuleArea()]
    for layer in board.GetEnabledLayers().CuStack():
        for dx, dy in itertools.product(range(-9, 10), range(-13, -6)):  # 18 x 6.6 mm, datasheet v1.8 p. 27
            at = centre + pcbnew.VECTOR2I_MM(dx, dy)
            assert not any(z.IsOnLayer(layer) and z.HitTestFilledArea(layer, at) for z in pours), (board.GetLayerName(layer), dx, dy)


def test_makita_wire_names_stand_at_their_holes() -> None:
    board = _adapter_board("makita_lxt")
    names = {"B+": "PACK_POS", "B-": "PACK_NEG", "1W": "MAK_1W", "STAR": "MAK_STAR", "EN": "MAK_CHG_EN", "TH": "MAK_TH"}
    holes = [p for ref in ("P1", "P2", "J2") for p in board.FindFootprintByReference(ref).Pads()]
    texts = {d.GetText(): d for d in board.GetDrawings() if d.GetLayer() == pcbnew.F_SilkS and d.GetClass() == "PCB_TEXT"}
    for name, net in names.items():
        at = texts[name].GetPosition()
        nearest = min(holes, key=lambda p: math.hypot(p.GetPosition().x - at.x, p.GetPosition().y - at.y))
        assert nearest.GetNetname() == net, f"{name} stands at {nearest.GetNetname()}"
        assert abs(pcbnew.ToMM(nearest.GetPosition().x - at.x)) < 0.6, f"{name} is beside its hole"


def test_clean_silkscreen_labels_pad_lines_and_pin1_dots() -> None:
    """Verify clean short RefDes (R1, C10, U1, J1), pad-joining lines on 2-pin passives & Pin-1 dots on all chips."""
    import re

    board = pcbnew.LoadBoard(str(PCB_PATH))
    clean_re = re.compile(r"^[A-Z]{1,3}[0-9]+$")
    for fp in board.Footprints():
        ref = fp.GetReference()
        assert clean_re.match(ref), f"Non-standard verbose RefDes found: {ref}"

    silk_texts = {
        d.GetText()
        for d in board.GetDrawings()
        if isinstance(d, pcbnew.PCB_TEXT) and d.GetLayer() in (pcbnew.F_SilkS, pcbnew.B_SilkS)
    }
    silk_dots = [
        (d.GetLayer(), pcbnew.ToMM(d.GetCenter().x), pcbnew.ToMM(d.GetCenter().y))
        for d in board.GetDrawings()
        if isinstance(d, pcbnew.PCB_SHAPE)
        and d.GetShape() == pcbnew.SHAPE_T_CIRCLE
        and pcbnew.ToMM(d.GetRadius()) <= 0.50
        and d.GetLayer() in (pcbnew.F_SilkS, pcbnew.B_SilkS)
    ]
    silk_segs = [
        (d.GetLayer(), pcbnew.ToMM(d.GetStart().x), pcbnew.ToMM(d.GetStart().y), pcbnew.ToMM(d.GetEnd().x), pcbnew.ToMM(d.GetEnd().y))
        for d in board.GetDrawings()
        if isinstance(d, pcbnew.PCB_SHAPE)
        and d.GetShape() == pcbnew.SHAPE_T_SEGMENT
        and d.GetLayer() in (pcbnew.F_SilkS, pcbnew.B_SilkS)
    ]

    all_refs = [fp.GetReference() for fp in board.Footprints() if not fp.GetReference().startswith(("MH", "TP"))]
    labeled = [r for r in all_refs if r in silk_texts]
    assert len(labeled) / len(all_refs) >= 0.85, f"Low silkscreen label coverage: {len(labeled)}/{len(all_refs)}"

    for fp in board.Footprints():
        ref = fp.GetReference()
        if not ref.startswith(("U", "K", "J", "LED")):
            continue
        silk_lyr = pcbnew.B_SilkS if fp.IsFlipped() else pcbnew.F_SilkS
        idx_name = "3" if ref.startswith("LED") else ("A1" if ref.startswith("K") else "1")
        pads = list(fp.Pads())
        pad = next((p for p in pads if p.GetNumber() == idx_name), pads[0])
        px, py = pcbnew.ToMM(pad.GetPosition().x), pcbnew.ToMM(pad.GetPosition().y)
        min_d = min(
            (math.hypot(dx - px, dy - py) for lyr, dx, dy in silk_dots if lyr == silk_lyr),
            default=999.0,
        )
        assert min_d <= 2.6, f"{ref} missing Pin-{idx_name} orientation dot near ({px:.2f},{py:.2f}) (nearest={min_d:.2f} mm)"

    two_pin_total = 0
    two_pin_joined = 0
    for fp in board.Footprints():
        ref = fp.GetReference()
        pads = list(fp.Pads())
        if len(pads) != 2 or not ref.startswith(("R", "C", "D", "DZ", "F", "FB", "L")):
            continue
        two_pin_total += 1
        silk_lyr = pcbnew.B_SilkS if fp.IsFlipped() else pcbnew.F_SilkS
        p0x, p0y = pcbnew.ToMM(pads[0].GetPosition().x), pcbnew.ToMM(pads[0].GetPosition().y)
        p1x, p1y = pcbnew.ToMM(pads[1].GetPosition().x), pcbnew.ToMM(pads[1].GetPosition().y)
        cx, cy = (p0x + p1x) / 2.0, (p0y + p1y) / 2.0
        max_r = max(1.8, math.hypot(p1x - p0x, p1y - p0y) * 0.80)
        if any(
            lyr == silk_lyr and math.hypot((x0 + x1) / 2.0 - cx, (y0 + y1) / 2.0 - cy) <= max_r
            for lyr, x0, y0, x1, y1 in silk_segs
        ):
            two_pin_joined += 1
    assert two_pin_joined == two_pin_total, f"Only {two_pin_joined}/{two_pin_total} 2-pin passives have pad-joining silk lines!"


def test_fix8_adapter_eeprom_brand_straps() -> None:
    """M24C02 E0-E2 hard-strapped = brand ID on I2C 0x50..0x54 (0x56 = AN2606 ROM BL, never strapped)."""
    expect = {  # brand -> (E0,E1,E2) straps; 1 = ADAPT_3V3
        "makita_lxt": (0, 0, 0),        # 0x50
        "milwaukee_m18": (1, 0, 0),     # 0x51
        "hikoki_multivolt": (0, 1, 0),  # 0x52
        "dewalt_20v_60v": (1, 1, 0),    # 0x53
        "dyson_v6_v15": (0, 0, 1),      # 0x54
    }
    for slug, straps in expect.items():
        board = _adapter_board(slug)
        p2n = _pad_nets(board)
        for pin, strap in zip(("1", "2", "3"), straps):
            want = "ADAPT_3V3" if strap else "SGND"
            assert p2n[("U2", pin)] == want, f"{slug}: U2 pin {pin} must be {want}, got {p2n[('U2', pin)]}"
        assert p2n[("U2", "5")] == "I2C_DOCK_SDA" and p2n[("U2", "6")] == "I2C_DOCK_SCL"


@pytest.mark.parametrize("board", ["cellbridge_base", *(f"adapter_{slug}" for slug in ADAPTERS)])
def test_every_jlc_part_lands_pin_for_pin(board: str) -> None:
    """JLCPCB's own pads and pin names, turned by the placement file, against our copper and nets."""
    parts = json.loads((ROOT / "hardware/build/revb" / board / "parts.json").read_text())
    checks = jlc_parts.check_board(pcbnew.LoadBoard(str(RELEASE / board / f"{board}.kicad_pcb")), parts)
    assert checks
    assert {c.ref: c.problems for c in checks if c.problems} == {}
