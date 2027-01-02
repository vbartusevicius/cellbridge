# CellBridge — Engineering & Product Operating Rules

This repository is governed by `hardware-product-os`. All core laws in the plugin operating charter apply, plus the product-specific rules below.

**Current Stage:** `STAGE_1_PROTOTYPE_AND_VERIFICATION` (`0` physical EVT units built; Rev B pre-EVT-5 gate = `CONDITIONAL-GO` pending physical bench proofs). Stage gates pass **only** on real bench measurements committed under `bench/results/` or cited datasheets/vendor quotes. Keep EVT shells unbranded until EUIPO/USPTO trademark clearance is completed (`docs/compliance/legal-risk-register.md`).

---

## Binding Product Requirements (Rev B Smart-Edge Architecture)

1. **Non-Bypassable Anti-Fire & Anti-Brick Hardware Health Gate:** Every write/reset, trickle-wake, or cell-balance command passes through `SafetyHealthGate` **plus** a standalone **`TLC555IDR` (`C6987`) + `Q13` (`2N7002`) `5 V` level-shifted hardware monostable (~5.2 ms hard pulse cutoff, `<= 25 ms` limit)** wired directly to **`INA228 ALERT_N` (`RESET`)** so a frozen MCU can never latch the `70 V` load on. Hard-refuse charge or PF reset if any cell `< 2.50 V`, pack is shorted, `ΔV > 500 mV` on blind wake, or pack temperature is outside `5..45 °C`. Mandatory pre-write raw EEPROM snapshot committed with CRC-32 into the onboard **16 MB SPI NOR Snapshot Vault (`MD25Q128SIG` `C2832662`)** before mutating BMS memory.
2. **True Brand Encapsulation via `18P` Vertical I²C Dock (`0–70 V DC` Continuous):** Compact single-MCU **`ESP32-S3-WROOM-1-N8R2`** (`C2913204`, Quad PSRAM → `IO35–37` free) Base PCB (`86 × 54 mm`, 4-layer, `149` parts, `0805` SMDs) mating straight down (`-Z`) via a keyed **`18P` (`2×9`, `2.54 mm`) blind-mate vertical dock (base header `C42372517`, adapter socket `C22373914`)** with dual `70 V` NC isolation guards (`Pins 4–5`, `9–10`), `PACK_POS/NEG`, switched `ADAPT_VBUS`/`ADAPT_3V3`, hardware `I2C_DOCK_SDA/SCL`, `ADAPT_NRST`, `ADAPT_BOOT0`, and `ADAPT_INT_N`. Protection stack: **`2 A / 250 V` fuse (`C136382`)**, **`SMCJ70CA` (`C438223`, `113 V` max clamp)**, **`150 V` HV FETs (`Q2` `AOD2544`, `Q3` `SI2325DS`)**, and **`-60 V` `AO4421` (`Q1`/`Q5`/`Q6`)**.
3. **Smart-Edge `STM32G031` Brand Cartridges (Unbrickable In-Dock Flashing):** Each swappable 2-piece bolted adapter cartridge (`60 × 38 mm` PCB, one outline for all) owns **100%** of its brand's physical rails, contacts (flat tabs; DeWalt's double contacts get one tab each from the deck and from the stop wall, never one tab across both), data line drivers and clamps, and external `C1–C4` cell balancing, driven by **`STM32G031F8P6` (`C529334`) + `M24C02` (`C7562`)**. Base automatically flashes blank cartridges over `I2C` in `about 2 s` via ST's factory ROM bootloader (`AN4221`, address `0x56`) — zero ST-Link needed.
4. **Compact IP54-Hardened Garage Console (`105 × 66 × 30 mm`) + Zero-App Wi-Fi/USB-C Web-UI:** Dual SELV power via **USB-C (`5 V`)** + **`12–24 V` `5 A` DC barrel jack (`CUI PJ-002AH`)**. Standalone **`2.4"` `240×320` SPI IPS LCD (`GMT024-08-SPI8P`)** behind a flush **`52.2 × 40.0 × 0.75 mm` PC lens + `0.45 mm` VHB foam gasket**, **3× hidden `0.40 mm`-skin `SK6805` RGB LEDs**, **3× printed spring levers on a 1-pin `ADC1` resistor ladder**, a dock that takes an adapter one way round only (`mechanical/cad/dock.py` and holds it with two squeeze latches), `0.75 mm` clamshell tongue-and-groove, a TPU cover for the empty dock, and **mandatory EVT acrylic conformal coat** — plus offline **`ESP32-S3` Wi-Fi / USB-C Web-UI**.
5. **Active Diagnostics & Multi-Vendor Coverage:** load pulse of `V_pack / 37.7 Ω` (about `0.5 A` at 18 V, `1.7 A` at 63 V, hardware-capped at ~5.2 ms) read by `INA228` for pack resistance, `<= 85 mA` `K1` safe-wake pre-charge (`R60` 300 Ω; firmware stops at 10 s or 4.1 V/cell), and cartridge-local cell balancing. First-revision cartridges: **Makita LXT 18V** (`+`, `−` and the yellow signal plug), **Milwaukee M18**, **HiKOKI MultiVolt 18/36V**, **Makita XGT 40V** and **DeWalt 20V** (a FlexVolt pack reads as 20 V; never bridge `C1` and `C3`); protocol packs & future `18P` I²C extensibility for **Festool 18V**, **EGO 56V**, **Metabo CAS**, **Parkside**, and **Ryobi**.
6. **Clean SOLID / OOP Modularity:** Strict dependency inversion (`II2cBus`, `IAdapterFlasher`, `IAdapterBridge`, `IBatteryProtocol`, `ProtocolRegistry`), generated `firmware/include/cellbridge/PinMap.hpp` synced 1:1 to `hardware/product/spec.yaml`, `-Wall -Wextra -Werror` C++17 + `ruff` / typed Python 3.12.
7. **Honest Legal & Safety Red Lines (`LEG-1`..`LEG-7`):** Never ship cryptographic authentication bypasses, Hilti Fleet/stolen-asset unlocks, OEM binary firmware/EEPROM golden dumps, blind PF-flag override buttons, cells `< 2.0 V` forced charging, or cycle-count/date forgery. Theft, fleet and exchange locks are never lifted on any pack. A fault-latch reset is allowed only under the five conditions of `LEG-7` (lock reason read and shown, plain command, health gate passed, no history change).

---

## Single Sources of Truth & Repository Layout

- **Hardware Spec (Rev B SSOT):** `hardware/product/spec.yaml` & `hardware/product/vendor_connectors_bom.yaml`
- **Product Ledgers & Gate Reviews:** `product/state.yaml`, `product/economics.yaml`, `product/reviews/`
- **Boards:** circuits `hardware/circuits/`, finished layouts `hardware/layout/revb/<board>/`, routing and silkscreen `hardware/scripts/`, tests `hardware/tests/`, order files `hardware/releases/evt-reva/<board>/`
- **Mechanical CAD (Base + 18P Blanking Plug + 5 Bolted Adapters):** `mechanical/cad/`, `mechanical/tests/`, `mechanical/drawings/`
- **Embedded Firmware:** `firmware/` (C++17 core + generated `PinMap.hpp`, `SmartAdapterProtocol.hpp`, `ButtonLadderDecoder.hpp`)
- **Companion Workbench, HIL Battery Simulator & 7 Vendor Packs:** `software/`

---

## Docker-First Verification Commands

Run every tool in the images of `compose.yaml` ([hardware-toolchains](https://github.com/vbartusevicius/hardware-toolchains), pinned by tag and digest). This repository has no Dockerfiles: change a tool there, then move the pins here and rerun all tests.

- **Circuits, order files and board tests** (`JLC_LIVE=0` uses the committed part data; without it stock is checked live):
  `docker compose run --rm -T -e JLC_LIVE=0 eda "board circuits && board release && python3 -m pytest hardware/tests -q"`
- **Copper:** a stored board keeps its placement. Route again only with the plugin's `/hardware-product-os:route-board`; `layout_<board>.yaml` lists the supply nets, their width and the copper to keep. After a circuit change, `python3 hardware/scripts/layout.py <board> sync` updates values or names what no longer matches.
- **Parts:** facts about this product's parts are in `hardware/circuits/project.py`, `hardware/product/{jlc_pad_maps,pinouts,package_heights}.yaml`. After a part change run `board jlc snapshot`, then `board jlc check`.
- **Pin maps against the firmware:** `docker compose run --rm -T eda "python3 scripts/gen_pinmap.py && python3 scripts/pinmap_check.py && python3 scripts/check_adapter_pads.py"`
- **Enclosure:** after a board change run `python3 hardware/scripts/export_envelopes.py` in `eda`, then
  `docker compose run --rm -T cad "python3 -m pytest mechanical/tests -q"`
- **Firmware:** `docker compose run --rm -T fw "bash scripts/fw_build.sh"` (host tests, adapter images, base image)
- **Companion software and lint:** `docker compose run --rm -T eda "python3 -m pytest software/tests -q"` and `docker compose run --rm lint check .`
- **Before an order:** `/hardware-product-os:check order cellbridge`
