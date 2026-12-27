#!/usr/bin/env python3
"""One-shot surgery on the frozen adapter_makita_lxt layout.

Inserts D2 (B5819W SOD-123) between Q2.3 (AO3401A drain) and R2.1, splitting
net MAK_SPU_SW into MAK_SPU_SW (Q2.3 + D2.2 anode) and MAK_SPU_R (D2.1 cathode
+ R2.1). Only the two segments of that net are replaced; all other copper,
vias, footprints and zones are untouched. Run inside the eda container.
"""

from pathlib import Path

import pcbnew

PCB = Path(__file__).resolve().parents[1] / "layout" / "adapters" / "adapter_makita_lxt.kicad_pcb"
FP_LIB = Path("/usr/share/kicad/footprints/Diode_SMD.pretty/D_SOD-123.kicad_mod")


def main() -> None:
    board = pcbnew.LoadBoard(str(PCB))
    fps = {fp.GetReference(): fp for fp in board.Footprints()}
    if "D2" in fps:  # idempotent: drop a previous insert before re-adding
        board.Remove(fps["D2"])

    net_sw = board.FindNet("MAK_SPU_SW")
    net_r = board.FindNet("MAK_SPU_R")
    if net_r is None:
        net_r = pcbnew.NETINFO_ITEM(board, "MAK_SPU_R")
        board.Add(net_r)

    # R2.1 moves to the new resistor-side net.
    r2_pad1 = next(p for p in fps["R2"].Pads() if p.GetNumber() == "1")
    r2_pad1.SetNet(net_r)

    # D2: rot +90 (kicad_pcb angles are clockwise-positive) -> pad2 (anode,
    # local +x) lands at y=-10.65 toward Q2.3, pad1 (cathode) at y=-7.35 toward R2.1.
    d2 = pcbnew.FootprintLoad(str(FP_LIB.parent), FP_LIB.stem)
    d2.SetReference("D2")
    d2.SetValue("B5819W")
    d2.SetPosition(pcbnew.VECTOR2I(pcbnew.FromMM(25.5), pcbnew.FromMM(-9.0)))
    d2.SetOrientationDegrees(90.0)
    board.Add(d2)
    for pad in d2.Pads():
        pad.SetNet(net_r if pad.GetNumber() == "1" else net_sw)

    # Replace the two old MAK_SPU_SW segments with per-net stubs.
    old = [t for t in board.GetTracks()
           if t.GetNetname() in ("MAK_SPU_SW", "MAK_SPU_R") and t.GetClass() != "PCB_VIA"]
    for t in old:
        board.Remove(t)
    for net, sx, sy, ex, ey in (
        (net_sw, 21.9375, -11.5, 25.5, -10.65),
        (net_r, 25.5, -7.35, 19.8, -7.2),
        (net_r, 19.8, -7.2, 20.0875, -6.0),
    ):
        seg = pcbnew.PCB_TRACK(board)
        seg.SetStart(pcbnew.VECTOR2I(pcbnew.FromMM(sx), pcbnew.FromMM(sy)))
        seg.SetEnd(pcbnew.VECTOR2I(pcbnew.FromMM(ex), pcbnew.FromMM(ey)))
        seg.SetWidth(pcbnew.FromMM(0.2))
        seg.SetLayer(pcbnew.F_Cu)
        seg.SetNet(net)
        board.Add(seg)

    pcbnew.ZONE_FILLER(board).Fill(board.Zones())
    board.BuildConnectivity()
    pcbnew.SaveBoard(str(PCB), board)
    print("D2 inserted; MAK_SPU_SW split -> MAK_SPU_SW / MAK_SPU_R")


if __name__ == "__main__":
    main()
