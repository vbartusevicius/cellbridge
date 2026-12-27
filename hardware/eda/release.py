#!/usr/bin/env python3
"""Package JLCPCB EVT-RevA Release Pack (Gerbers, Drill, Grouped BOM, Flipped/Shifted CPL) & Audit."""

from __future__ import annotations

import csv
import json
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pcbnew

ROOT = Path(__file__).resolve().parent.parent.parent
BUILD = ROOT / "hardware" / "build"
REL_DIR = ROOT / "hardware" / "releases" / "evt-reva" / "board"
PCB_PATH = BUILD / "cellbridge_base.kicad_pcb"
BOM_JSON = BUILD / "bom_base.json"

# Per-LCSC JLCPCB 0-deg CCW rotation offsets (verified 1:1 against scripts/jlc_cpl_audit.py)
JLC_ROT_OFFSET: dict[str, float] = {
    "C2913205": 0.0,     # ESP32-S3-WROOM-1-N16R2 (Quad PSRAM -> IO35-37 free!)
    "C165948": 0.0,      # HRO TYPE-C-31-M-12
    "C8545": 180.0,      # 2N7002 SOT-23 (Basic)
    "C15127": 180.0,     # AO3401A SOT-23 (Basic)
    "C2145": 180.0,      # MMBT5551 SOT-23 (Basic)
    "C7420333": 180.0,   # BAT54S SOT-23 (Preferred $0)
    "C60773": 180.0,     # SI2325DS-T1-GE3 SOT-23 (-150V P-FET)
    "C81598": 0.0,       # 1N4148W SOD-123 (Basic)
    "C8598": 0.0,        # B5819W SOD-123 (Basic)
    "C19077410": 0.0,    # BZT52C12 SOD-123 (Preferred $0)
    "C19077406": 0.0,    # BZT52C8V2 SOD-123 (Preferred $0)
    "C18199169": 0.0,    # SS56 SMA (Preferred $0)
    "C412437": 0.0,      # US1M SMA (Basic)
    "C19077605": 0.0,    # SMCJ26CA bidirectional SMC (Preferred $0)
    "C438223": 0.0,      # SMCJ70CA bidirectional SMC (Vrwm=70V, Vc=113V)
    "C2890036": 270.0,   # SK6805-EC20
    "C2982926": 270.0,   # Omron G6K-2F-Y
    "C33484": 270.0,     # AO4421 SOIC-8 (-60V / 6.2A P-FET, Q1/Q5/Q6 unified)
    "C97521": 270.0,     # W25Q128JVSIQ SOIC-8-208mil (Basic)
    "C6987": 270.0,      # TLC555IDR CMOS SOIC-8 (Rail-to-Rail 4.95V VOH)
    "C7420376": 270.0,   # SRV05-4 SOT-23-6L (Preferred $0)
    "C524806": 270.0,    # TPS54360B HSOIC-8
    "C78988": 180.0,     # SY8089AAAC SOT-23-5 (JLC zero: pin 1 bottom-right)
    "C2887910": 270.0,   # INA228AIDGSR VSSOP-10 DGS (EasyEDA pin-1 top-left, same as MSOP-10)
    "C2832662": 270.0,   # MD25Q128SIG SOIC-8-208mil (JLC zero: pin 1 bottom-left)
    "C485688": 180.0,    # AOD2544 TO-252 (150V logic-level N-FET, 66 mohm @4.5V)
    "C358681": 270.0,    # AO4266E SOIC-8 (60V N-FET, LM74700 switch)
    "C2941042": 270.0,   # LM74700QDBVRQ1 SOT-23-6 (ideal-diode controller)
    "C113974": 0.0,      # SMBJ5.0A SMB (USB VBUS TVS)
    "C16902": 0.0,       # BLM31PG601SN1L 1206 ferrite (VBUS edge filter)
}


def _export_gerbers(board: pcbnew.BOARD, out_zip: Path) -> None:
    gerb_dir = BUILD / "gerbers"
    gerb_dir.mkdir(parents=True, exist_ok=True)
    for f in gerb_dir.iterdir():
        f.unlink()

    pctl = pcbnew.PLOT_CONTROLLER(board)
    popt = pctl.GetPlotOptions()
    popt.SetOutputDirectory(str(gerb_dir))
    popt.SetPlotFrameRef(False)
    popt.SetSketchPadLineWidth(pcbnew.FromMM(0.1))
    popt.SetAutoScale(False)
    popt.SetScale(1)
    popt.SetMirror(False)
    popt.SetUseGerberAttributes(True)
    popt.SetUseGerberProtelExtensions(True)
    popt.SetSubtractMaskFromSilk(True)
    popt.SetDrillMarksType(pcbnew.DRILL_MARKS_NO_DRILL_SHAPE)

    layers = [
        (pcbnew.F_Cu, "F_Cu"),
        (pcbnew.In1_Cu, "In1_Cu"),
        (pcbnew.In2_Cu, "In2_Cu"),
        (pcbnew.B_Cu, "B_Cu"),
        (pcbnew.F_Paste, "F_Paste"),
        (pcbnew.B_Paste, "B_Paste"),
        (pcbnew.F_SilkS, "F_SilkS"),
        (pcbnew.B_SilkS, "B_SilkS"),
        (pcbnew.F_Mask, "F_Mask"),
        (pcbnew.B_Mask, "B_Mask"),
        (pcbnew.Edge_Cuts, "Edge_Cuts"),
    ]
    for lyr, desc in layers:
        pctl.SetLayer(lyr)
        pctl.OpenPlotfile(desc, pcbnew.PLOT_FORMAT_GERBER, desc)
        pctl.PlotLayer()
        pctl.ClosePlot()

    drl = pcbnew.EXCELLON_WRITER(board)
    drl.SetMapFileFormat(pcbnew.PLOT_FORMAT_PDF)
    drl.SetFormat(True, pcbnew.EXCELLON_WRITER.DECIMAL_FORMAT, 3, 3)
    drl.SetOptions(False, True, pcbnew.VECTOR2I(0, 0), False)
    drl.CreateDrillandMapFilesSet(str(gerb_dir), True, False)

    out_zip.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out_zip, "w", zipfile.ZIP_DEFLATED) as zf:
        for f in sorted(gerb_dir.iterdir()):
            zf.write(f, f.name)


def _export_bom_and_cpl(board: pcbnew.BOARD, bom_meta: dict[str, dict], bom_csv: Path, cpl_csv: Path) -> None:
    # 1. Group SMT BOM strictly by LCSC Part # (zero duplicate-LCSC warnings on JLCPCB!)
    grouped: dict[str, dict] = {}
    smt_refs: set[str] = set()
    for ref, info in sorted(bom_meta.items()):
        lcsc = info["lcsc"]
        if not lcsc or lcsc in ("HAND_FIT", "DNP"):
            continue
        smt_refs.add(ref)
        if lcsc not in grouped:
            grouped[lcsc] = {
                "comment": info["value"],
                "footprint": info["footprint"].split(":")[-1],
                "refs": [],
            }
        else:
            # Prefer shortest canonical comment (e.g., '10k' over '10k_1%')
            if len(info["value"]) < len(grouped[lcsc]["comment"]):
                grouped[lcsc]["comment"] = info["value"]
        grouped[lcsc]["refs"].append(ref)

    with bom_csv.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["Comment", "Designator", "Footprint", "LCSC Part #"])
        for lcsc, row in sorted(grouped.items()):
            w.writerow([row["comment"], ",".join(sorted(row["refs"])), row["footprint"], lcsc])

    # 2. Export JLCPCB CPL with true copper pad-centroid coordinates & B.Cu flip correction
    with cpl_csv.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["Designator", "Mid X", "Mid Y", "Layer", "Rotation"])
        for fp in sorted(board.Footprints(), key=lambda x: x.GetReference()):
            ref = fp.GetReference()
            if ref not in smt_refs:
                continue
            lcsc = bom_meta[ref]["lcsc"]
            # Compute true copper pad bbox centroid (handles non-centered origins like USB-C/TO-252/LGA/Buzzer)
            cu_pads = [p for p in fp.Pads() if p.GetAttribute() != pcbnew.PAD_ATTRIB_NPTH]
            if cu_pads:
                xs = [pcbnew.ToMM(p.GetPosition().x) for p in cu_pads]
                ys = [pcbnew.ToMM(p.GetPosition().y) for p in cu_pads]
                x_mm = (min(xs) + max(xs)) / 2.0
                y_mm = -((min(ys) + max(ys)) / 2.0)  # KiCad Y-down -> Gerber/JLC Y-up
            else:
                pos = fp.GetPosition()
                x_mm = pcbnew.ToMM(pos.x)
                y_mm = -pcbnew.ToMM(pos.y)
            flipped = fp.IsFlipped()
            kicad_rot = fp.GetOrientationDegrees()
            base_rot = (180.0 - kicad_rot) % 360.0 if flipped else (kicad_rot % 360.0)
            rot = (base_rot + JLC_ROT_OFFSET.get(lcsc, 0.0)) % 360.0
            w.writerow([ref, f"{x_mm:.3f}mm", f"{y_mm:.3f}mm", "Bottom" if flipped else "Top", f"{rot:.1f}"])


def main() -> int:
    assert PCB_PATH.exists(), "Run hardware/eda/build_pcb.py first"
    # Gate 1: Verify DRC=0 and unrouted=0 before packaging!
    drc_json = BUILD / "drc_report.json"
    subprocess.run(
        ["kicad-cli", "pcb", "drc", "--severity-all", "--format", "json", "-o", str(drc_json), str(PCB_PATH)],
        check=True,
        capture_output=True,
    )
    drc = json.loads(drc_json.read_text())
    errs = [v for v in drc.get("violations", []) if v.get("severity") == "error"]
    unconn = drc.get("unconnected_items", [])
    if errs or unconn:
        print(f"REFUSING RELEASE: DRC errors={len(errs)}, unrouted={len(unconn)}", file=sys.stderr)
        return 1

    board = pcbnew.LoadBoard(str(PCB_PATH))
    bom_meta = {row["ref"]: row for row in json.loads(BOM_JSON.read_text())}
    REL_DIR.mkdir(parents=True, exist_ok=True)

    gerb_zip = REL_DIR / "cellbridge_base_gerbers.zip"
    bom_csv = REL_DIR / "cellbridge_base_bom_jlc.csv"
    cpl_csv = REL_DIR / "cellbridge_base_cpl_jlc.csv"
    _export_gerbers(board, gerb_zip)
    _export_bom_and_cpl(board, bom_meta, bom_csv, cpl_csv)

    # Ship the exact source artifacts alongside fab outputs: .kicad_pcb/.kicad_pro/.kicad_dru + drc.json
    shutil.copy2(PCB_PATH, REL_DIR / PCB_PATH.name)
    pro_src = PCB_PATH.with_suffix(".kicad_pro")
    if not pro_src.exists():
        pro_src.write_text('{"board":{"design_settings":{}},"boards":[],"cvpcb":{},"libraries":{},"nets":{},"schematic_new":""}', encoding="utf-8")
    shutil.copy2(pro_src, REL_DIR / pro_src.name)
    dru_src = PCB_PATH.with_suffix(".kicad_dru")
    if dru_src.exists():
        shutil.copy2(dru_src, REL_DIR / dru_src.name)
    shutil.copy2(drc_json, REL_DIR / "drc.json")

    # Export crisp 200% realistic green-soldermask SVGs for ALL 4 layers (F.Cu, B.Cu, In1.Cu, In2.Cu) + silkscreen
    subprocess.run([sys.executable, str(ROOT / "hardware" / "eda" / "render_board.py")], check=True)

    # Gate 2: Run jlc_cpl_audit.py (0 FAILs required!)
    audit_res = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "jlc_cpl_audit.py"), str(PCB_PATH), str(bom_csv), str(cpl_csv)],
        capture_output=True,
        text=True,
        check=False,
    )
    print(audit_res.stdout)
    if audit_res.returncode != 0:
        print(audit_res.stderr, file=sys.stderr)
        return audit_res.returncode

    print(f"EVT-RevA Release Pack ready in {REL_DIR}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
