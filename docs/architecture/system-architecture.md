# CellBridge Rev A — System & Universal Bridge Architecture

## 1. Architectural Partitioning: Smart 0–75 V Base + Keyed Swappable Adapters

CellBridge separates **universal high-precision measurement, safety enforcement, and protocol engines** (in the rugged Base Unit) from **brand-specific mechanical rails, voltage step-up circuits, and mechanical interlocks** (in cheap €12–€20 swappable Adapter Cartridges):

```mermaid
flowchart LR
  PWR["Dual Power Input<br/>USB-C PD 5-20V + XT60 12-24V"] --> REG["Power Tree<br/>TPS54360B 5V · SY8089 3.3V<br/>TPS7A1633 Always-On MCU"]
  MCU["STM32H723VGT6 (550 MHz)<br/>SafetyHealthGate · ADC · Protocols<br/>16MB W25Q128 Snapshot Vault"] --> REL["4x Omron G6K-2F-Y Relays<br/>+ 75V TVS/PPTC HV Front-End"]
  MCU --> LOAD["10A Short-Pulse IR Load<br/>(<=50ms HW-Gated) + INA226 Shunt"]
  MCU --> BAL["5S/6S Fused Balance &<br/>0.05-2A Safe CC Wake"]
  MCU --> UI["1.3in OLED + 3x Living-Hinge<br/>Buttons + 3x RGB LED + 4kHz Buzzer"]
  MCU <--> ESP["ESP32-S3-MINI-1-N8<br/>Zero-App USB-C CDC-NCM / Wi-Fi Web-UI<br/>+ Passive BLE Scanner (Festool/Parkside)"]
  REL & LOAD & BAL --> DOCK["Keyed Universal Bridge Dock<br/>J1_PWR (2P 60A/75V) + J1_SIG (14P)"]
  DOCK --> CART["Swappable Brand Adapter Cartridge<br/>DS28E07 Auto-ID + Brand Rails<br/>+ Local >24V Step-Up / Interlocks"]
```

## 2. Universal Bridge Dock Pinout Specification (`J1_PWR` + `J1_SIG`)

Every current and future vendor adapter mates to the Base Unit through a **mechanically polarized 2+14-pin Universal Dock**:

### High-Current Power Bay (`J1_PWR`, XT60PW-F / 60 A 75 V rated)
| Pin | Net | Rating | Function |
| --- | --- | --- | --- |
| P1 | `PACK_POS` | `0..75 V DC`, 15 A fused / 10 A pulse | Pack positive terminal (80 V TVS clamped; high-side relay/MOSFET gated) |
| P2 | `PACK_NEG` | `PGND` via `10 mΩ` Kelvin shunt | Pack negative return (`INA226` low-side current sense keeps Vcm < 0.2 V even on 75 V packs!) |

### Keyed 14-Pin Signal, Balance & Auto-ID Dock (`J1_SIG`, 2×7 2.54 mm shrouded gold header)
| Pin | Net | Protection | Function & Multi-Vendor Mapping |
| --- | --- | --- | --- |
| 1 | `ADAPT_ID` | `10 kΩ` pull-up + ESD | Mandatory `DS28E07` 1-Wire EEPROM + ID resistor; firmware & hardware lock out relays if unknown |
| 2 | `ADAPT_VBUS_OUT` | `1.5 A` PPTC fused | Switched `12–24 V` (from `VIN_EXT`) or `5 V` rail powering vendor-local boost/level-shift circuits inside cartridges |
| 3 | `COM_A` | `G6K-2F-Y` + PPTC + TVS | Makita LXT 1-Wire (`Pin 2`) · Makita XGT `TR` · Milwaukee M18 `J1` RX · HiKOKI `T` · Metabo `D` / `CANH` · SMBus `SDA` |
| 4 | `COM_B` | `G6K-2F-Y` + PPTC + TVS | Milwaukee M18 `J2` TX · Makita LXT Enable (`Pin 6`) · HiKOKI `LS` · Metabo `CANL` · SMBus `SCL` · Parkside `CS` |
| 5 | `COM_C` | Series `1 kΩ` + clamp | HiKOKI `V` / `LD` · DeWalt FlexVolt **mechanical slide-switch sense interlock** · Dyson/Ryobi `SWDIO` |
| 6 | `COM_D` | Series `1 kΩ` + clamp | Makita XGT `CS`/`DT` · Dyson/Ryobi `SWCLK` · Future vendor wake/control |
| 7 | `NTC_SENSE` | `K4` selectable ref | Precision thermistor input (GND-referenced for Makita/Bosch/M12/Parkside/Metabo; `PACK_POS`-referenced via `K4` for DeWalt `TH`) |
| 8 | `ID_RES_SENSE` | `10 kΩ` bridge + clamp | Analog pack ID resistor (DeWalt `320 Ω`/`800 Ω`, Bosch `2.37–13.46 kΩ`, HiKOKI `1–92 kΩ`) |
| 9–13 | `BAL_C1`..`BAL_C5` | `500 mA` PPTC + 100 V divider + bleed | External cell-group taps: DeWalt 20V (`C1–C4`), Bosch 18V (`C1–C4`), Milwaukee M12 (`C1+, C2+`), Dyson 6S (`C1–C5`), or Universal Internal Balance Harness |
| 14 | `SGND` | Kelvin return | Signal ground reference |

## 3. Vendor-Specific Step-Up & Interlock Strategy Inside Cartridges

Per architectural design, vendor-specific voltages and mechanical traps live **inside the inexpensive brand cartridge**, keeping the Base Unit compact, SELV-safe, and future-proof:
- **Milwaukee M18 Cartridge:** Uses `ADAPT_VBUS_OUT` (`12 V`) with a local `2N7002`/`MMBT5551` open-drain level shifter to drive `J2` at `12 V` (`>= 8 V` threshold) while idling `J2` strictly `< 1 V` to avoid triggering Milwaukee's `0x901E` "dumb charge" counter.
- **DeWalt 60 V FlexVolt Cartridge:** Embeds a **mechanical microswitch** engaged by the FlexVolt rail slide-switch wired to `COM_C`. Hardware + firmware refuse `60 V` mode unless the slide-switch is confirmed depressed *before* any `C1–C3` link — eliminating the instant-brick hazard. Optional local `24 V → 63 V` isolated boost module handles >24 V trickle wake.
- **Makita XGT 40 V Cartridge:** Includes a `36 V`-clamped optical/MOSFET UART isolator on `TR` so counterfeit XGT clones driving `33 V` on `TR` can never damage `COM_A`.
- **Dyson V6–V15 Cartridge:** Maps `BAL_C1..C5` + `PACK_POS` for full 6S (V6/V7/V8) cell voltage/imbalance triage and exposes `SWDIO`/`SWCLK` on `COM_C`/`COM_D` for clean `FW-Dyson-BMS` diagnostics.
- **Universal Internal Balance & Service Harness:** Passive keyed cartridge breaking out `PACK_POS/NEG` + `BAL_C1..C5` + `NTC` + `SWD` to insulated spring test clips — enabling safe 5S/6S rebalancing of opened Milwaukee M18 8.0/12.0 HO, Festool BP 18, Metabo LiHD, Parkside, and Ryobi 18V packs.
