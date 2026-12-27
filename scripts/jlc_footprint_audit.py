#!/usr/bin/env python3
"""Does every JLC-assembled part land on its own copper, pin for pin?

`fetch` (host, network): stores JLC/EasyEDA land patterns for all BOM lines in hardware/product/jlc_pads.json.
`check` (eda container): puts each stored pattern on the board with the CPL position + rotation and requires every
part pad to touch a board pad, all part pads on one board pad number to be consistent, and no board pad to be shared by
two part pins.  A wrong footprint (12 mm buzzer land for a 5 mm part) or a wrong rotation fails."""
from __future__ import annotations

import csv
import gzip
import json
import math
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REL = ROOT / "hardware/releases/evt-reva"
STORE = ROOT / "hardware/product/jlc_pads.json"
UNIT = 0.254
BOARDS = [REL / "board/cellbridge_base.kicad_pcb", *sorted(REL.glob("adapters/*/adapter_*.kicad_pcb"))]


def tables(pcb: Path) -> tuple[dict[str, str], dict[str, tuple[float, float, str, float]]]:
    stem = pcb.with_suffix("")
    bom = {d: r["LCSC Part #"] for r in csv.DictReader(open(f"{stem}_bom_jlc.csv")) for d in r["Designator"].split(",")}
    cpl = {r["Designator"]: (float(r["Mid X"][:-2]), float(r["Mid Y"][:-2]), r["Layer"], float(r["Rotation"]))
           for r in csv.DictReader(open(f"{stem}_cpl_jlc.csv"))}
    return bom, cpl


def fetch() -> int:
    store = json.loads(STORE.read_text()) if STORE.exists() else {}
    for code in sorted({c for b in BOARDS for c in tables(b)[0].values()} - set(store)):
        url = f"https://easyeda.com/api/products/{code}/components?version=6.5.40"
        for attempt in range(6):
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (X11; Linux x86_64)", "Accept": "application/json", "Accept-Encoding": "gzip"})
                raw = urllib.request.urlopen(req, timeout=30).read()
                d = json.loads(gzip.decompress(raw) if raw[:2] == b"\x1f\x8b" else raw).get("result")
                break
            except Exception as e:  # noqa: BLE001 - the service answers 403 when asked too fast
                print(code, "retry", e)
                time.sleep(10 * (attempt + 1))
        else:
            return 1
        if not d:
            store[code] = {"mpn": "?", "package": "no EasyEDA land pattern", "pads": []}
            STORE.write_text(json.dumps(store, indent=0, sort_keys=True))
            continue
        h = d["packageDetail"]["dataStr"]["head"]
        pads = []
        for s in d["packageDetail"]["dataStr"]["shape"]:
            if s.startswith("PAD~"):
                q = s.split("~")
                w, ht = float(q[4]) * UNIT, float(q[5]) * UNIT
                if q[11:12] and q[11] and abs(float(q[11])) % 180 == 90:
                    w, ht = ht, w
                pads.append([q[8], round((float(q[2]) - float(h["x"])) * UNIT, 3), round(-(float(q[3]) - float(h["y"])) * UNIT, 3), round(w, 3), round(ht, 3)])
        store[code] = {"mpn": d["title"], "package": d["packageDetail"]["title"], "pads": pads}
        STORE.write_text(json.dumps(store, indent=0, sort_keys=True))
        time.sleep(1)
    print(f"{len(store)} land patterns in {STORE}")
    return 0


def check_board(pcb: Path, override: dict | None = None) -> list[str]:
    import pcbnew

    store = json.loads(STORE.read_text()) | (override or {})
    bom, cpl = tables(pcb)
    board = pcbnew.LoadBoard(str(pcb))
    out = []
    for ref, code in bom.items():
        if code not in store:
            out.append(f"{ref} {code}: no stored land pattern (run fetch)")
            continue
        if not store[code]["pads"]:
            out.append(f"NOTE {ref} {code}: JLC has no land pattern online, check by hand")
            continue
        x, y, side, rot = cpl[ref]
        a = math.radians(rot)
        layer = pcbnew.B_Cu if side == "Bottom" else pcbnew.F_Cu
        ours = [p for p in board.FindFootprintByReference(ref).Pads() if p.GetNumber()]
        pads = [p for p in store[code]["pads"] if p[0]]
        cx = (min(p[1] for p in pads) + max(p[1] for p in pads)) / 2
        cy = (min(p[2] for p in pads) + max(p[2] for p in pads)) / 2
        hit: dict[int, set[str]] = {}
        for n, px, py, w, h in pads:
            px, py = px - cx, py - cy
            qx, qy = px * math.cos(a) - py * math.sin(a), px * math.sin(a) + py * math.cos(a)
            if side == "Bottom":
                qx = -qx
            pos = pcbnew.VECTOR2I(pcbnew.FromMM(x + qx), pcbnew.FromMM(-(y + qy)))
            on = [i for i, p in enumerate(ours) if (p.IsOnLayer(layer)) and p.GetEffectiveShape(layer).Collide(pos, pcbnew.FromMM(0.10))]
            if not on:
                out.append(f"{ref} {code} {store[code]['mpn']}: part pin {n} lands on no copper of {board.FindFootprintByReference(ref).GetFPIDAsString()}")
            for i in on:
                hit.setdefault(i, set()).add(n)
        for i, ns in hit.items():
            if len(ns) > 1 and not all(m.isdigit() is False for m in ns):
                out.append(f"{ref} {code}: part pins {sorted(ns)} share board pad {ours[i].GetNumber()}")
        nets: dict[str, set[str]] = {}
        for i, ns in hit.items():
            for n in ns:
                nets.setdefault(n, set()).add(ours[i].GetNetname())
        out += [f"{ref} {code}: part pin {n} touches nets {sorted(v)}" for n, v in nets.items() if len(v) > 1]
        same = [n for i, ns in hit.items() for n in ns if n == ours[i].GetNumber()]
        yield_map = {n: ours[i].GetNumber() for i, ns in hit.items() for n in ns}
        if len(set(same)) < len(yield_map) and len(yield_map) > 2:
            out.append(f"NOTE {ref} {code} {store[code]['mpn']}: pin numbering differs {({k: v for k, v in yield_map.items() if k != v})}")
    return out


def main() -> int:
    if sys.argv[1:] == ["fetch"]:
        return fetch()
    bad = 0
    for pcb in BOARDS:
        res = check_board(pcb)
        errs = [r for r in res if not r.startswith("NOTE")]
        bad += len(errs)
        print(f"{pcb.stem}: {len(tables(pcb)[0])} parts, {len(errs)} mismatches")
        print("\n".join(f"  {r}" for r in res))
    return bad > 0


if __name__ == "__main__":
    raise SystemExit(main())
