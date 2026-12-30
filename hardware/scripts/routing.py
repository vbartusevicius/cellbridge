"""Route the free nets of a stored board with fastroute; the placement and the plan's `keep_nets` copper stay."""

from __future__ import annotations

import json
import shutil
import subprocess
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pcbnew
import stitching
import track_joints

SUPPLY_CLASS = "SUPPLY"
SUPPLY_CLEARANCE, SUPPLY_VIA, SUPPLY_DRILL = 0.135, 0.5, 0.25
NECK_UM = 127
EDGE_UM = 550
# KiCad deletes the C++ object with its last Python reference, which crashes while the board still uses it.
_DETACHED: list[object] = []


class RoutingFailedError(Exception):
    """The router left connections open or broke a design rule."""


@dataclass(frozen=True)
class RoutingPlan:
    supply_nets: frozenset[str]
    supply_width: float
    keep_nets: frozenset[str]

    @classmethod
    def from_layout(cls, plan: Mapping[str, Any]) -> RoutingPlan:
        frame, routing = plan["frame"], plan.get("routing", {})
        return cls(
            frozenset(frame["power_nets"]),
            float(routing.get("supply_width", frame["power_track_width"])),
            frozenset(routing.get("keep_nets", [])),
        )


def drc(path: Path, report: Path) -> dict[str, Any]:
    subprocess.run(
        ["kicad-cli", "pcb", "drc", "--format", "json", "--severity-error", "--output", str(report), str(path)],
        capture_output=True,
        check=True,
    )
    return json.loads(report.read_text(encoding="utf-8"))


def _remove(board: pcbnew.BOARD, item: pcbnew.BOARD_ITEM) -> None:
    _DETACHED.append(item)
    board.RemoveNative(item)


def _prepare(board: pcbnew.BOARD, plan: RoutingPlan) -> None:
    for track in list(board.GetTracks()):
        if track.GetNetname() in plan.keep_nets:
            track.SetLocked(True)
        else:
            _remove(board, track)
    settings = board.GetDesignSettings().m_NetSettings
    supply = pcbnew.NETCLASS(SUPPLY_CLASS)
    supply.SetTrackWidth(pcbnew.FromMM(plan.supply_width))
    supply.SetClearance(pcbnew.FromMM(SUPPLY_CLEARANCE))
    supply.SetViaDiameter(pcbnew.FromMM(SUPPLY_VIA))
    supply.SetViaDrill(pcbnew.FromMM(SUPPLY_DRILL))
    settings.SetNetclass(SUPPLY_CLASS, supply)
    for net in sorted(plan.supply_nets - plan.keep_nets):
        settings.SetNetclassPatternAssignment(net, SUPPLY_CLASS)
    board.SynchronizeNetsAndNetClasses(True)


def route(path: Path, build: Path, plan: RoutingPlan, seconds: int) -> None:
    board = pcbnew.LoadBoard(str(path))
    _prepare(board, plan)
    unrouted, dsn, ses = (build / f"{path.stem}{suffix}" for suffix in (".unrouted.kicad_pcb", ".dsn", ".ses"))
    ses.unlink(missing_ok=True)
    board.Save(str(unrouted))
    for suffix in (".kicad_pro", ".kicad_dru"):  # the pours follow these clearances when they are filled again
        shutil.copyfile(path.with_suffix(suffix), unrouted.with_suffix(suffix))
    # The pours would block the signals that cross the ground layer, so the router does not see them.
    for zone in list(board.Zones()):
        if not zone.GetIsRuleArea():
            _remove(board, zone)
    pcbnew.ExportSpecctraDSN(board, str(dsn))
    run = subprocess.run(
        [
            "fastroute", "-de", str(dsn), "-do", str(ses), f"--max-time={seconds}",
            "--router.fanout.enabled=false", f"--router.min_trace_width_um={NECK_UM}",
            f"--router.neck_width_um={NECK_UM}", f"--router.copper_to_edge_clearance_um={EDGE_UM}",
            f"--report={build / f'{path.stem}.route.json'}",
        ],
        capture_output=True,
        text=True,
        check=False,
    )  # fmt: skip
    if run.returncode or not ses.is_file():
        raise RoutingFailedError(f"fastroute failed ({run.returncode}):\n{(run.stdout + run.stderr)[-2000:]}")
    routed = pcbnew.LoadBoard(str(unrouted))
    if not pcbnew.ImportSpecctraSES(routed, str(ses)):
        raise RoutingFailedError("KiCad could not import the routed session")
    for track in routed.GetTracks():
        track.SetLocked(False)
    track_joints.clean_zero_and_dead_ends(routed)
    pcbnew.ZONE_FILLER(routed).Fill(routed.Zones())
    print(f"{path.stem}: {stitching.stitch(routed)} ground stitching vias")
    pcbnew.ZONE_FILLER(routed).Fill(routed.Zones())
    routed.Save(str(path))
