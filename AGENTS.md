# CellBridge — Engineering & Product Operating Rules

This repository is governed by `hardware-product-os`. All core laws in the plugin operating charter apply, plus the product-specific rules below.

**Current Stage:** `STAGE_1_PROTOTYPE_AND_VERIFICATION` (`0` physical EVT units built). Stage gates pass **only** on real bench measurements committed under `bench/results/` or cited datasheets/vendor quotes. Keep EVT shells unbranded until EUIPO/USPTO trademark clearance is completed (`docs/compliance/legal-risk-register.md`).

---

## Binding Product Requirements (Customer Pain Pillars)

1. **Non-Bypassable Anti-Fire & Anti-Brick Hardware Health Gate:** Every write/reset, trickle-wake, or cell-balance command passes through `SafetyHealthGate` + hardware watchdog/comparator. Hard-refuse charge or PF reset if any cell `< 2.50 V`, pack is shorted, `ΔV > 500 mV` on blind wake, or pack temperature is outside `5..45 °C`. Mandatory pre-write raw EEPROM snapshot committed with CRC-32 into the onboard **16 MB SPI NOR Snapshot Vault (`W25Q128JVSIQ` Basic `C97521`)** before mutating BMS memory.
2. **Future-Proof Universal Bridge Interface (`0–75 V` Rated From Rev A):** Rugged Smart Base (`STM32H723VGT6` + `ESP32-S3-MINI-1-N8`) exposing a keyed 2-pin high-current (`PACK_POS`/`PACK_NEG`, 75 V / 60 A) + 14-pin signal/balance/auto-ID Universal Dock (`J1_PWR` + `J1_SIG`). Hardware `ADAPT_ID` (1-Wire `DS28E07` + precision resistor) validates adapter family & voltage envelope before closing any Omron `G6K-2F-Y` relay. Vendor-specific >24 V step-up charging or mechanical interlocks (Milwaukee M18 12 V `J2`, DeWalt FlexVolt 60 V slide-switch interlock, Makita XGT 33 V clone guard) live inside cheap keyed swappable adapters.
3. **Garage-Ready Dual Power & Standalone + Zero-App Web-UI:** Dual power input via **USB-C PD (5–20 V)** + **12–24 V XT60/DC Barrel** with ideal-OR switching. Recessed **1.3" OLED (`SH1106`/`SSD1306`)** + 3 living-hinge tactile buttons (Nav/Select/Physical Write-Arm) + opaque-baffled RGB status lightbar + sealed `4 kHz` buzzer for standalone garage pass/fail verdicts, plus **zero-app browser Web-UI** served by `ESP32-S3` over driverless USB-C `CDC-NCM` (`192.168.7.1`) and Wi-Fi AP (`192.168.4.1`).
4. **Active Diagnostics Beyond Passive $49 OBI Dongles:** Includes a `10 A` short-pulse electronic load (hardware-limited `<= 50 ms` pulse) for true under-load Internal Resistance (`mΩ`) & counterfeit-cell detection, `0.05–2.0 A` controlled CC wake, and `5S/6S` fused external cell-tap balancing (`BAL_C1..C5`) plus an optional Universal Internal Balance Harness for tapless packs (Milwaukee M18 HO 8.0/12.0, Festool, Dyson, Metabo, Parkside).
5. **Highest-Impact Multi-Vendor Coverage (Including 60 V+ & Bad-Behaving Vendors):** Day-1 protocol/adapter support for Makita LXT 18V, Milwaukee M18/M12, HiKOKI 18V/36V MultiVolt, DeWalt 20V MAX/XR & 60V FlexVolt, Bosch 18V Pro/ProCORE, Makita XGT 40V, Dyson V6–V15, Festool 18V (BLE `v7` firmware triage), EGO 56V / Greenworks 60V (75 V HV envelope), plus Ryobi 18V & Universal Internal Harness.
6. **Clean SOLID / OOP Modularity:** Strict dependency inversion, Open/Closed `IBatteryProtocol` + `ProtocolRegistry`, zero composition-root business logic, zero RefactoringGuru code smells, strict typing (`-Wall -Wextra -Werror` C++17 + `ruff` / typed Python 3.12).
7. **Honest Legal & Safety Red Lines (`LEG-1`..`LEG-6`):** Never ship cryptographic authentication bypasses, Hilti Fleet/stolen-asset unlocks, OEM binary firmware/EEPROM golden dumps, blind PF-flag override buttons, cells `< 2.0 V` forced charging, or cycle-count/date forgery.

---

## Single Sources of Truth & Repository Layout

- **Hardware Spec (Rev A SSOT):** `hardware/product/spec.yaml`
- **Product Ledgers & Gate Reviews:** `product/state.yaml`, `product/economics.yaml`, `product/reviews/`
- **Hardware EDA & EVT Release Pack:** `hardware/eda/`, `hardware/tests/`, `hardware/releases/evt-reva/`
- **Mechanical CAD (Base + Swappable Adapters):** `mechanical/cad/`, `mechanical/tests/`, `mechanical/drawings/`
- **Embedded Firmware & On-Device Web-UI:** `firmware/` (C++17 STM32H723 core + generated `BoardPins.hpp`) and `webui/` (gzipped offline ESP32-S3 console)
- **Companion Workbench, HIL Battery Simulator & Vendor Packs:** `software/`

---

## Docker-First Verification Commands

Run all EDA, CAD, firmware, software, and lint commands inside pinned Docker services via `scripts/drun.py`:

- **Hardware EDA, ERC & SPICE:** `python3 scripts/drun.py eda "pytest -q hardware/tests/"`
- **Mechanical CAD & Single-Solid Audit:** `python3 scripts/drun.py cad "pytest -q mechanical/tests/"`
- **Firmware C++17 (ASan/UBSan + Cortex-M7 `-Werror`):** `python3 scripts/drun.py fw "cmake -S firmware -B /tmp/fw-build && cmake --build /tmp/fw-build && ctest --test-dir /tmp/fw-build --output-on-failure"`
- **Companion Software, Vendor Packs & Lint:** `python3 scripts/drun.py lint "pytest -q software/tests/ && ruff check software/"`
