"""The router works with the limits of the board it routes: two-layer adapters need larger holes than the base."""

from __future__ import annotations

import sys
from pathlib import Path

import pcbnew
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "hardware" / "scripts"))

import routing

LAYOUTS = ROOT / "hardware" / "layout" / "revb"
PLAN = routing.RoutingPlan(frozenset({"GND"}), 0.2, frozenset(), (), ())


@pytest.mark.parametrize(("name", "drill", "neck"), [("adapter_makita_lxt", 0.3, 150), ("cellbridge_base", 0.25, 127)])
def test_supply_vias_and_necks_follow_the_board(name: str, drill: float, neck: int) -> None:
    board = pcbnew.LoadBoard(str(LAYOUTS / name / f"{name}.kicad_pcb"))
    routing._prepare(board, PLAN)
    supply = board.GetDesignSettings().m_NetSettings.GetNetClassByName(routing.SUPPLY_CLASS)
    assert pcbnew.ToMM(supply.GetViaDrill()) == pytest.approx(drill)
    assert supply.GetViaDiameter() - supply.GetViaDrill() >= pcbnew.FromMM(0.2)
    assert routing._neck_um(board) == neck
