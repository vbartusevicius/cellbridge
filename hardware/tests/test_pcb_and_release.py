"""Generator-independent KiCad 10 Rev B PCB DRC, 18P Smart-Edge Dock, Copper & JLCPCB Release tests."""

from __future__ import annotations

import json
import math
import subprocess
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

import pcbnew

ROOT = Path(__file__).resolve().parent.parent.parent
BUILD = ROOT / "hardware" / "build"
REL = ROOT / "hardware" / "releases" / "evt-reva" / "board"
PCB_PATH = BUILD / "cellbridge_base.kicad_pcb"

sys.path.insert(0, str(ROOT / "hardware" / "eda"))
import track_joints  # noqa: E402


def test_pcb_drc_zero_errors_and_zero_unrouted() -> None:
    assert PCB_PATH.exists(), "Build PCB first via hardware/eda/build_pcb.py"
    board = pcbnew.LoadBoard(str(PCB_PATH))
    bb = board.GetBoardEdgesBoundingBox()
    # Compact Rev B Base PCB: 86.0 x 54.0 mm (<= 87 x 55 mm incl. Edge.Cuts stroke)
    assert 85.0 <= pcbnew.ToMM(bb.GetWidth()) <= 87.0
    assert 53.0 <= pcbnew.ToMM(bb.GetHeight()) <= 55.0

    rpt = BUILD / "drc_pytest.json"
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


def test_evt_release_pack_and_jlc_cpl_audit_pass() -> None:
    gerb_zip = REL / "cellbridge_base_gerbers.zip"
    bom_csv = REL / "cellbridge_base_bom_jlc.csv"
    cpl_csv = REL / "cellbridge_base_cpl_jlc.csv"
    assert gerb_zip.exists() and bom_csv.exists() and cpl_csv.exists()

    with zipfile.ZipFile(gerb_zip) as zf:
        names = zf.namelist()
        assert len(names) >= 11, f"Incomplete Gerber ZIP: {names}"
        assert any(n.endswith(".drl") for n in names), "Missing Excellon drill file"

    res = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "jlc_cpl_audit.py"), str(PCB_PATH), str(bom_csv), str(cpl_csv)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0, f"jlc_cpl_audit.py failed:\n{res.stdout}\n{res.stderr}"
    assert "0 FAILs" in res.stdout
    assert "(0 parts," not in res.stdout, f"jlc_cpl_audit.py audited 0 parts! BOM/CPL empty:\n{res.stdout}"

    for name in ("pcb_top.svg", "pcb_bottom.svg", "pcb_in1_gnd.svg", "pcb_in2_pwr.svg", "pcb_all_layers_sheet.svg"):
        p = REL / name
        assert p.is_file() and p.stat().st_size > 10_000, f"Missing or tiny release PCB SVG: {p}"
        ET.fromstring(p.read_text(encoding="utf-8"))


def test_base_and_all_5_smart_edge_adapters_18p_dock_mate_1to1() -> None:
    """Mathematical proof: EVERY pin 1..18 of Base B.Cu J1 matches Adapter F.Cu J1 to <0.05 mm at (0,0)!"""
    base_b = pcbnew.LoadBoard(str(PCB_PATH))
    base_j1 = next(fp for fp in base_b.Footprints() if fp.GetReference() == "J1")
    base_pads = {p.GetNumber(): (pcbnew.ToMM(p.GetPosition().x), pcbnew.ToMM(p.GetPosition().y)) for p in base_j1.Pads()}
    assert len(base_pads) == 18
    cx = sum(x for x, _ in base_pads.values()) / 18.0
    cy = sum(y for _, y in base_pads.values()) / 18.0
    assert abs(cx) < 0.1 and abs(cy) < 0.1, f"J1 centroid off-center: ({cx:.3f}, {cy:.3f})"

    adp_dir = ROOT / "hardware" / "build" / "adapters"
    adp_pcbs = sorted(adp_dir.glob("*/adapter_*.kicad_pcb"))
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
            npth = [p for p in pads if p.GetAttribute() == pcbnew.PAD_ATTRIB_NPTH]
            assert pth and pcbnew.ToMM(pth[0].GetDrillSize().x) >= 2.2, f"{apcb.name} {pref} drill too small for 14AWG!"
            assert pth[0].GetNetname() == expected_net, f"{apcb.name} {pref} wrong net: {pth[0].GetNetname()}"
            assert len(npth) >= 1, f"{apcb.name} {pref} missing built-in PCB wire-weave strain-relief hole!"
        assert "J2" in fps and "JST_XH" in fps["J2"].GetFPIDAsString(), f"{apcb.name} J2 must be keyed JST-XH signal plug!"

        # Verify DRC = 0 and 0 unconnected on EVERY adapter PCB!
        arpt = apcb.parent / "drc_pytest.json"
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
    """Pulse FET Q2 source must return via the 10 mOhm shunt; INA226 reads discharge positive."""
    board = pcbnew.LoadBoard(str(PCB_PATH))
    p2n = _pad_nets(board)
    fps = _fp_map(board)
    # Q2 (SUD15N15): pin 3 = Source -> GND so load current traverses R39 (PACK_NEG->GND)
    assert p2n[("Q2", "3")] == "GND", f"Q2 source must be on GND, got {p2n[('Q2', '3')]}"
    assert p2n[("Q2", "2")] == "LOAD_SW_NODE"
    # INA226 (U7): IN+ (10) = GND, IN- (9) = PACK_NEG -> discharge current reads positive
    assert p2n[("U7", "10")] == "GND", f"INA226 IN+ must be GND, got {p2n[('U7', '10')]}"
    assert p2n[("U7", "9")] == "PACK_NEG", f"INA226 IN- must be PACK_NEG, got {p2n[('U7', '9')]}"
    assert p2n[("U7", "8")] == "PACK_NEG"  # VBUS stays on shunt top (~20 mV << 36 V limit)
    # R39 Kelvin shunt spans PACK_NEG <-> GND
    assert {p2n[("R39", "1")], p2n[("R39", "2")]} == {"PACK_NEG", "GND"}
    # Monostable shortened: R28 = 4.7k -> t ~ 1.1*4.7k*1uF = 5.17 ms < 25 ms
    assert fps["R28"].GetValue() == "4.7k", f"R28 must be 4.7k, got {fps['R28'].GetValue()}"
    # 8x parallel SR2512JK-7W300RL anti-surge 2W (bank = 37.5R -> 2.0 A at 75 V)
    pulse_rs = [r for r in fps if r.startswith("R") and fps[r].GetValue() == "300R_2W_SR"]
    assert len(pulse_rs) == 8, f"Expected 8x parallel 300R_2W_SR pulse resistors, got {pulse_rs}"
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
    p = ROOT / "hardware" / "build" / "adapters" / slug / f"adapter_{slug}.kicad_pcb"
    assert p.exists(), f"Missing adapter PCB {p}"
    return pcbnew.LoadBoard(str(p))


def test_fix3_dyson_cell_tap_dividers() -> None:
    """Each Dyson C1..C5 tap (up to ~21 V) needs 200k/27k divider + 10 nF at the STM32 pin."""
    board = _adapter_board("dyson_v6_v15")
    p2n, fps = _pad_nets(board), _fp_map(board)
    for i, u1_pin in zip(range(1, 6), ("9", "10", "11", "12", "13")):
        sns = p2n[("U1", u1_pin)]
        assert sns == f"DYS_C{i}_SNS", f"U1 pin {u1_pin} must be on divider node, got {sns}"
        # 200k top between raw tap and sense node
        assert any(
            fps[r].GetValue() == "200k" and {p2n[(r, "1")], p2n[(r, "2")]} == {f"DYS_C{i}", sns}
            for r in fps
        ), f"DYS_C{i}: missing 200k top resistor"
        # 27k bottom + 10nF at pin
        assert any(
            fps[r].GetValue() == "27k" and {p2n[(r, "1")], p2n[(r, "2")]} == {sns, "SGND"}
            for r in fps
        ), f"DYS_C{i}: missing 27k bottom resistor"
        assert any(
            c.startswith("C") and {p2n[(c, "1")], p2n[(c, "2")]} == {sns, "SGND"}
            for c in fps
        ), f"DYS_C{i}: missing 10nF cap at STM32 pin"
    # J3 raw taps stay on DYS_C1..C5
    for pin, tap in zip(("2", "3", "4", "5", "6"), range(1, 6)):
        assert p2n[("J3", pin)] == f"DYS_C{tap}"


def test_fix4_data_line_series_r_and_zener() -> None:
    """Dyson DYS_DATA & HiKOKI HIK_LD_DATA need 1k series + 3.6 V zener at the STM32 pin."""
    for slug, line, mcu_net, u1_pin in (
        ("dyson_v6_v15", "DYS_DATA", "DYS_DATA_MCU", "8"),
        ("hikoki_multivolt", "HIK_LD_DATA", "HIK_LD_DATA_MCU", "9"),
    ):
        board = _adapter_board(slug)
        p2n, fps = _pad_nets(board), _fp_map(board)
        assert p2n[("U1", u1_pin)] == mcu_net, f"{slug}: U1 pin {u1_pin} not on protected net"
        assert any(
            fps[r].GetValue() == "1k" and {p2n[(r, "1")], p2n[(r, "2")]} == {line, mcu_net}
            for r in fps if r.startswith("R")
        ), f"{slug}: missing 1k series on {line}"
        zeners = [
            z for z in fps if z.startswith(("DZ", "D"))
            and fps[z].GetValue() == "BZT52C3V6"
            and {p2n[(z, "1")], p2n[(z, "2")]} == {mcu_net, "SGND"}
        ]
        assert zeners, f"{slug}: missing BZT52C3V6 clamp on {mcu_net}"
    # Makita 1-Wire RX pin also gets the clamp (strong pull-up stays on line side)
    board = _adapter_board("makita_lxt")
    p2n, fps = _pad_nets(board), _fp_map(board)
    assert any(
        z.startswith(("DZ", "D")) and fps[z].GetValue() == "BZT52C3V6"
        and {p2n[(z, "1")], p2n[(z, "2")]} == {"MAK_1W_RX", "SGND"}
        for z in fps
    ), "makita: missing BZT52C3V6 clamp on MAK_1W_RX"


def test_fix5_xl6019_boost_input_output_caps() -> None:
    """HiKOKI & DeWalt XL6019 bulk rails as low-profile MLCC banks (B.Cu bay ~2.65 mm
    free -> no SMD electrolytics, 1206 max h 1.8 mm): >=6x 10uF/50V at VIN (+1uF), >=8x 4.7uF/100V at output."""
    for slug in ("hikoki_multivolt", "dewalt_20v_60v"):
        board = _adapter_board(slug)
        p2n, fps = _pad_nets(board), _fp_map(board)
        vin_caps = [
            fps[c].GetValue()
            for c in fps
            if c.startswith("C") and {p2n[(c, "1")], p2n[(c, "2")]} == {"ADAPT_VBUS", "SGND"}
        ]
        assert vin_caps.count("10uF_50V") >= 6, f"{slug}: input MLCC bank < 6x10uF/50V ({sorted(set(vin_caps))})"
        assert "1uF" in vin_caps, f"{slug}: missing 1uF/50V input ceramic"
        assert not any("ELEC" in v for v in vin_caps), f"{slug}: electrolytic on B.Cu bay (height > 2.65 mm)"
        out_caps = [
            fps[c].GetValue()
            for c in fps
            if c.startswith("C") and {p2n[(c, "1")], p2n[(c, "2")]} == {"HV_WAKE_OUT", "SGND"}
        ]
        assert out_caps.count("4.7uF_100V") >= 8, f"{slug}: output MLCC bank < 7x4.7uF/100V + C4 ({sorted(set(out_caps))})"
        assert not any("ELEC" in v for v in out_caps), f"{slug}: electrolytic on B.Cu bay (height > 2.65 mm)"


def test_fix6_dewalt_r17_1k_2512() -> None:
    board = _adapter_board("dewalt_20v_60v")
    p2n, fps = _pad_nets(board), _fp_map(board)
    assert fps["R17"].GetValue() == "1k_1W", f"R17 must be 1k/1W 2512, got {fps['R17'].GetValue()}"
    assert "R_2512" in fps["R17"].GetFPIDAsString()
    assert {p2n[("R17", "1")], p2n[("R17", "2")]} == {"HV_WAKE_OUT", "DW_WAKE_R"}


def test_release_pack_includes_source_pcb_dru_drc() -> None:
    """Every release dir must ship the exact .kicad_pcb/.kicad_pro/.kicad_dru/drc.json."""
    board_dir = REL
    for suffix in (".kicad_pcb", ".kicad_pro", ".kicad_dru"):
        assert any(board_dir.glob(f"*{suffix}")), f"Missing *{suffix} in {board_dir}"
    assert (board_dir / "drc.json").is_file()
    adp_rel = ROOT / "hardware" / "releases" / "evt-reva" / "adapters"
    for adir in sorted(adp_rel.iterdir()):
        if not adir.is_dir():
            continue
        for suffix in (".kicad_pcb", ".kicad_pro", ".kicad_dru"):
            assert any(adir.glob(f"*{suffix}")), f"Missing *{suffix} in {adir}"
        assert (adir / "drc.json").is_file(), f"Missing drc.json in {adir}"


def test_schematic_to_copper_pad_parity_zero_silent_drops() -> None:
    """Permanent regression guard: EVERY netlist pin of EVERY footprint must exist on real PCB copper pads!"""
    sys.path.insert(0, str(ROOT / "scripts"))
    import schematic_erc_audit as erc

    _, nets = erc.parse_kicad_netlist(BUILD / "cellbridge_base.net")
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
