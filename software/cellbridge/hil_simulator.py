"""Multi-Vendor Hardware-in-the-Loop (HIL) Battery Bench Simulator for all 10 vendor packs."""

from __future__ import annotations

from dataclasses import dataclass

from cellbridge.workbench import DiagnosticReport, PackSnapshot, VendorPack, evaluate_pack, load_vendor_packs


@dataclass
class SimulatedBenchResult:
    vendor_id: str
    report: DiagnosticReport
    post_balance_spread_mv: int
    reset_executed: bool


class MultiVendorHilBench:
    """Deterministic multi-vendor battery pack bench simulator (no real Li-Ion packs required)."""

    def __init__(self, vendors: dict[str, VendorPack] | None = None) -> None:
        self.vendors = vendors or load_vendor_packs()

    def simulate_scenario(self, snap: PackSnapshot, balance_steps: int = 10) -> SimulatedBenchResult:
        vendor = self.vendors[snap.vendor_id]
        report = evaluate_pack(vendor, snap)
        cells = list(snap.cell_voltages_mv)
        if report.balance_allowed:
            for _ in range(balance_steps):
                floor_mv = min(cells)
                cells = [c - 10 if (c - floor_mv) >= 30 else c for c in cells]
        post_spread = max(cells) - min(cells)
        return SimulatedBenchResult(
            vendor_id=snap.vendor_id,
            report=report,
            post_balance_spread_mv=post_spread,
            reset_executed=report.reset_allowed,
        )
