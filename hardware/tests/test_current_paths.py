"""Supply currents flow through copper of the planned width from end to end."""

from __future__ import annotations

import sys
from pathlib import Path

import pcbnew
import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "hardware" / "scripts"))

import current_paths

LAYOUTS = ROOT / "hardware" / "layout" / "revb"
PLANS = ROOT / "hardware" / "circuits" / "variants" / "revb"
BOARDS = sorted(path.name for path in LAYOUTS.iterdir() if path.is_dir())


def _strip(widths: list[float]) -> pcbnew.BOARD:
    """Two pads 10 mm apart, joined by one row of tracks with the given widths."""
    board = pcbnew.BOARD()
    net = pcbnew.NETINFO_ITEM(board, "SUPPLY")
    board.Add(net)
    for ref, x in (("R1", 0.0), ("R2", 10.0)):
        part = pcbnew.FOOTPRINT(board)
        part.SetReference(ref)
        pad = pcbnew.PAD(part)
        pad.SetNumber("1")
        pad.SetAttribute(pcbnew.PAD_ATTRIB_SMD)
        pad.SetShape(pcbnew.PAD_SHAPE_RECT)
        pad.SetSize(pcbnew.VECTOR2I_MM(1.0, 1.0))
        pad.SetLayerSet(pcbnew.PAD.SMDMask())
        pad.SetPosition(pcbnew.VECTOR2I_MM(x, 0.0))
        part.Add(pad)
        board.Add(part)
        pad.SetNet(net)
    step = 10.0 / len(widths)
    for index, width in enumerate(widths):
        track = pcbnew.PCB_TRACK(board)
        track.SetStart(pcbnew.VECTOR2I_MM(index * step, 0.0))
        track.SetEnd(pcbnew.VECTOR2I_MM((index + 1) * step, 0.0))
        track.SetWidth(pcbnew.FromMM(width))
        track.SetLayer(pcbnew.F_Cu)
        board.Add(track)
        track.SetNet(net)
    return board


PATH = current_paths.CurrentPath("SUPPLY", ("R1.1", "R2.1"), 0.8)


def test_one_thin_piece_is_a_fault() -> None:
    assert current_paths.faults(_strip([0.8, 0.8, 0.8]), [PATH]) == []
    assert len(current_paths.faults(_strip([0.8, 0.127, 0.8]), [PATH])) == 1


def test_an_unknown_pad_is_refused() -> None:
    with pytest.raises(ValueError, match=r"R9\.1"):
        current_paths.faults(_strip([0.8]), [current_paths.CurrentPath("SUPPLY", ("R1.1", "R9.1"), 0.8)])


@pytest.mark.parametrize("name", BOARDS)
def test_supply_paths_of_the_stored_board(name: str) -> None:
    plan = yaml.safe_load((PLANS / f"layout_{name}.yaml").read_text(encoding="utf-8"))
    board = pcbnew.LoadBoard(str(LAYOUTS / name / f"{name}.kicad_pcb"))
    assert current_paths.faults(board, current_paths.CurrentPath.from_layout(plan)) == []
