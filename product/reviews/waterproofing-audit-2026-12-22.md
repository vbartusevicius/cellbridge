# CellBridge Rev B — Forensic Environmental Sealing & Workshop Ingress Audit (Post-Fix Re-Audit)

- **Date:** 2026-12-22 (Initial `WILL_LEAK_FAIL` → Remediated & Independently Re-Audited)
- **Auditor:** `hardware-product-os:sealing-waterproofing-engineer` (STRICTLY READ-ONLY)
- **Target Environment:** Garage & tool-repair workshop (conductive metal swarf/filings, abrasive dust, coolant/oil splash, condensation, `0–70 V DC` battery pins; **non-submerged**, target **IP54**)
- **Baseline CAD (`cad_audit.py`):** Base (`3` parts), `cellbridge_dock_blank_plug` (`1` part), and all 5 two-piece Adapters (`10` halves) all `Solids = 1`, `Valid = True`, `0.0 mm³` overlap.
- **Achievable IP Rating:** Bare printed shells `≈ IP30–IP40` → **Credible `IP54`** with the listed elastomer kit & mandatory EVT acrylic conformal coat installed.
- **Verdict:** **`CONDITIONAL-PASS` (EVT-5 Bench with Listed Elastomer Kit & Mandatory Acrylic Conformal Coat)**

---

## Leak-Path & Tolerance Closure Table

| # | Path | Post-Fix Geometry & Tolerance Math | Verdict | Notes / DVT Polish |
|---|---|---|---|---|
| 1 | **18P dock aperture (`0,0`, underside)** | Captive snap-fit `cellbridge_dock_blank_plug.step` (`Solids=1`, `0.0 mm³` clash) covers `65.4×45.4 mm` bay + `25.2×8.2 mm` seal boss (`0.40 mm/side` annulus vs `26×9` aperture, blocks 1 mm IP5X probe & coarse swarf) retained by Base click-hooks. | **CONDITIONAL-PASS** | Add lanyard tether hole + `0.5 mm` foam wipe lip on boss top at DVT. |
| 2 | **Base latch pockets (`X = ±41.6 mm`)** | `latch_pkt` raised to `Z = +0.80..4.70 mm` → **solid `0.80 mm` bottom floor** (`test_cad.py` `isInside` guarded) + `0.90 mm` solid ceiling below PCB cavity. Bumper release slots covered by BOM `2× 13×6×0.3 mm` TPU seals. | **PASS (EVT) / RISK (pocket-to-bay sliver)** | Widen pocket-to-bay sliver wall `>= 0.8 mm` at DVT; verify latch freedom after swarf test. |
| 3 | **C-shaped living-hinge buttons (`SW1–3`)** | `0.60 mm` living-hinge slots backed by mandatory BOM **`0.30 mm` die-cut TPU membrane** (`vendor_connectors_bom.yaml`). | **CONDITIONAL-PASS** | Add modeled underside bonding land + adhesion check at DVT. |
| 4 | **LCD window & PC lens (`-10.5, 0`)** | Bezel recess deepened to `1.20 mm`, sized **`52.56 × 40.32 mm`**; BOM lens corrected to **`52.2 × 40.0 × 0.75 mm`** (`0.18 mm/side` clearance) + dedicated **`0.45 mm` die-cut 3M VHB closed-cell foam gasket** (`0.75 + 0.45 = 1.20 mm` flush!). | **PASS (w/ kit)** | Dimensional mismatch caught on re-audit (`53×41`) fixed to `52.2×40.0`. |
| 5 | **USB-C (`J2`) & DC Jack (`J5`) cutouts** | Tightened to `9.0 × 3.4 mm` (`0.3 mm/side` around Type-C shell) & `Ø9.0 mm` DC bore + tethered silicone port bungs in BOM. | **CONDITIONAL-PASS** | Fit bungs during bench splash/dust verification. |
| 6 | **Clamshell split seam (`Z = 16.0 mm`)** | Integrated `1.0 mm` Tray perimeter tongue (`Z = 15.4..16.8`) mating into `1.6 mm` Lid groove (`Z = 16.05..17.15`) → **`0.75 mm` real Z-overlap labyrinth**, `0.30 mm` radial clearance. | **PASS (IP54 dust)** | Optional mid-edge foam strip for IPX4 splash margin at DVT. |
| 7 | **Adapter wire tunnel (`wire_tunnel`)** | Added **2-bend Z-labyrinth** (floor rib at `X = -9.0, h = 1.7 mm` + opposing roof rib at `X = -2.5, h = 1.4 mm`, fused into both `±Y` shoe walls, `Solids = 1` across all 5 adapters). | **PASS** | Add foam strip on adapter `Z = -14.25` seam at DVT. |
| 8 | **70 V creepage & conformal coat** | Acrylic conformal coat (masked off dock pins, USB-C, switches, Kelvin shunt) elevated to **EVT MANDATORY** in `spec.yaml` & `economics.yaml`. | **PASS** | Include keepout mask drawing on EVT-5 coating PO. |
| 9–11 | **Wall permeability, hidden LEDs (`0.40 mm`), blind buzzer (`0.90 mm`), blind standoffs** | Zero through-apertures; all guarded by automated `isInside()` probes in `test_cad.py`. | **PASS** | — |

---

## Mandatory EVT-5 Environmental Bench Tests (Before Claiming IP54)
1. **IP5X Dust/Swarf Chamber:** 8-hour talcum + fine steel-filings exposure (both blanking-plug fitted AND docked) → open & photograph PCB/dock (`0` conductive tracks across `18P` pins).
2. **IPX4 Splash:** 5-minute omnidirectional spray with PC lens, TPU membranes & port bungs fitted → `0` internal droplets.
3. **Post-Cycle Insulation Resistance:** `10×` thermal cycles (`0 → +50 °C`), then measure `>= 100 MΩ @ 500 V DC` (`PACK_POS` to `GND` & adjacent SELV dock pins).
4. **Latch-Jam Verification:** Cycle both side release buttons after swarf exposure with zero binding.
