"""Verify adapter U1 (STM32G031F8P6, TSSOP-20) pad->net maps against the
binding contract table AND against the pads firmware actually uses
(firmware/target/stm32g031/pins.h P<pad> refs in main.cpp per brand).

Boards: hardware/layout/revb/adapter_*/*.kicad_pcb.
Exit 1 on any mismatch.
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Binding pad->net table (contract "PA3 hardware state per adapter (r3)" +
# LEAD ADDENDUM 2026-12-27): pad10 = PA3 = pull-up only on every adapter.
EXPECTED = {
    "makita_lxt": {
        1: "I2C_DOCK_SDA", 3: "ADAPT_INT_N", 4: "ADAPT_3V3", 5: "SGND",
        6: "ADAPT_NRST", 7: "MAK_TH_MCU", 8: "MAK_1W_RX", 9: "MAK_1W_TX",
        10: "MAK_SPU_EN", 11: "MAK_STAR_MCU", 12: "MAK_CHG_EN_MCU",
        19: "ADAPT_BOOT0", 20: "I2C_DOCK_SCL",
    },
    "milwaukee_m18": {
        1: "I2C_DOCK_SDA", 3: "ADAPT_INT_N", 4: "ADAPT_3V3", 5: "SGND",
        6: "ADAPT_NRST", 7: "MIL_TH_ID", 8: "MIL_RXD", 9: "MIL_TXD",
        10: "PA3_PU", 11: "MIL_SLP_N", 12: "MIL_J1_WAKE",
        19: "ADAPT_BOOT0", 20: "I2C_DOCK_SCL",
    },
    "hikoki_multivolt": {
        1: "I2C_DOCK_SDA", 3: "ADAPT_INT_N", 4: "ADAPT_3V3", 5: "SGND",
        6: "ADAPT_NRST", 7: "HIK_T_NTC", 9: "HIK_LD_DATA_MCU",
        10: "PA3_PU", 11: "BST_EN", 19: "ADAPT_BOOT0", 20: "I2C_DOCK_SCL",
    },
    "dewalt_20v_60v": {
        1: "I2C_DOCK_SDA", 2: "BST_EN", 3: "ADAPT_INT_N", 4: "ADAPT_3V3",
        5: "SGND", 6: "ADAPT_NRST", 7: "ADC_C1", 8: "ADC_C2", 9: "ADC_C3",
        10: "PA3_PU", 11: "BLD_1", 12: "BLD_2", 13: "BLD_3", 14: "BLD_4",
        15: "DW_FV_SW", 16: "DW_TH", 17: "DW_ID", 18: "ADC_C4",
        19: "ADAPT_BOOT0", 20: "I2C_DOCK_SCL",
    },
    "dyson_v6_v15": {
        1: "I2C_DOCK_SDA", 3: "ADAPT_INT_N", 4: "ADAPT_3V3", 5: "SGND",
        6: "ADAPT_NRST", 7: "DYS_TH", 8: "DYS_DATA_MCU", 9: "DYS_C1_SNS",
        10: "PA3_PU", 11: "DYS_C3_SNS", 12: "DYS_C4_SNS", 13: "DYS_C5_SNS",
        14: "DYS_C2_SNS", 19: "ADAPT_BOOT0", 20: "I2C_DOCK_SCL",
    },
}

# Firmware pads used per brand: all P<pad> refs in main.cpp's per-brand kIo
# row + referenced kTaps*/kBleed* arrays.
BRAND_ORDER = ["makita", "milwaukee", "hikoki", "dewalt", "dyson"]


def board_pads(pcb: Path) -> dict:
    s = pcb.read_text()
    i = s.find("TSSOP-20")
    if i < 0:
        raise SystemExit(f"{pcb}: no TSSOP-20 footprint (U1)")
    seg = s[i:]
    seg = seg[: seg.find("(footprint", 50)]
    pads = {}
    for pm in re.finditer(r'\(pad "(\d+)"', seg):
        nxt = seg.find('(pad "', pm.end())
        blk = seg[pm.start(): nxt if nxt > 0 else len(seg)]
        nm = re.search(r'\(net "([^"]+)"\)', blk)
        pads[int(pm.group(1))] = nm.group(1) if nm else None
    return pads


def firmware_pads(main_cpp: Path) -> dict:
    s = main_cpp.read_text()
    arrays = {
        name: {int(p) for p in re.findall(r"apins::P(\d+)", body)}
        for name, body in re.findall(
            r"constexpr\s+apins::GpioRef\s+(\w+)\[\]\s*=\s*\{([^}]+)\}", s)
    }
    out = {}
    rows = re.findall(r"/\*(\w+)\*/\s*\{([^}]+)\}", s)
    for brand, row in rows:
        pads = {int(p) for p in re.findall(r"apins::P(\d+)", row)}
        for var in re.findall(r"\b(kTaps\w+|kBleed\w+)\b", row):
            pads |= arrays.get(var, set())
        out[brand] = pads
    # hal_stm32.cpp: pads used inside `#if ADAPTER_BRAND == N` blocks
    hal = (main_cpp.parent / "hal_stm32.cpp").read_text()
    for m in re.finditer(r"#if\s+ADAPTER_BRAND\s*==\s*(\d+)(.*?)#endif", hal, re.DOTALL):
        brand = BRAND_ORDER[int(m.group(1))]
        out.setdefault(brand, set()).update(
            int(p) for p in re.findall(r"apins::P(\d+)", m.group(2)))
    return out


def main() -> int:
    fails = 0
    fw = firmware_pads(ROOT / "firmware/target/stm32g031/main.cpp")
    boards = sorted((ROOT / "hardware/layout/revb").glob("adapter_*/*.kicad_pcb"))
    if len(boards) != len(EXPECTED):
        raise SystemExit(f"expected {len(EXPECTED)} adapter boards, found {len(boards)}")
    for pcb in boards:
        brand = pcb.stem.replace("adapter_", "")
        exp = EXPECTED.get(brand)
        if exp is None:
            print(f"FAIL {brand}: no expected table")
            fails += 1
            continue
        got = board_pads(pcb)
        for pad, net in sorted(exp.items()):
            if got.get(pad) != net:
                print(f"FAIL {brand} pad{pad}: board={got.get(pad)!r} expected={net!r}")
                fails += 1
        for pad, net in sorted(got.items()):
            if net is not None and pad not in exp:
                print(f"FAIL {brand} pad{pad}: unexpected net {net!r}")
                fails += 1
        # pad10 must be pull-up-only on every adapter
        if got.get(10) not in ("PA3_PU", "MAK_SPU_EN"):
            print(f"FAIL {brand} pad10 PA3 not pull-up-only: {got.get(10)!r}")
            fails += 1
        # firmware pad usage subset of board pads, and never pad10
        used = fw.get(brand.split("_")[0], set())
        for pad in sorted(used):
            if pad == 10:
                print(f"FAIL {brand}: firmware touches pad10 (PA3)")
                fails += 1
            elif pad not in exp:
                print(f"FAIL {brand}: firmware uses pad{pad} not on board")
                fails += 1
        # every MCU-owned signal pad on the board must have a firmware mapping
        # (power/dock/pads 1..6,19,20 are fixed functions, not firmware GPIO)
        # pad10 (PA3) is pull-up-only by contract — excluded from "unmapped".
        passive = {1, 3, 4, 5, 6, 10, 19, 20}
        unmapped = [p for p in exp if p not in passive and p not in used]
        if unmapped:
            print(f"WARN {brand}: board pads {unmapped} not modeled in main.cpp "
                  "(ok only for unimplemented vendor/SPU functions)")
    print(f"{'FAIL' if fails else 'PASS'}: adapter pad check, {fails} failure(s)")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
