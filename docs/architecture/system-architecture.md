# CellBridge Rev B — Smart-Edge System & 18-Pin Vertical I²C Dock Architecture

## 1. Architectural Partitioning: Single-MCU `0–70 V` Base + Brand-Encapsulated `STM32G031` Cartridges

CellBridge Rev B enforces **100% hardware and firmware brand isolation**:
- **Universal Base Console (`105 × 66 × 30 mm`, `86 × 54 mm` 4L PCB, `149` SMT parts, `0805` SMDs):** Owns *only* the universal `0–70 V DC` power path (`2 A` `250 V` fuse, `SMCJ70CA`, `10 mΩ` Kelvin `INA228`), `V_pack / 37.7 Ω` load pulse, hardware-capped at ~5.2 ms (`TLC555IDR` + `Q13` + `150 V` `AOD2544`), `<= 85 mA` `K1` safe-wake pre-charge, `2.4"` IPS LCD + 1-pin `ADC1` 3-button ladder + hidden RGB LEDs, `16 MB` `MD25Q128SIG` Snapshot Vault, `ESP32-S3-WROOM-1-N8R2` Wi-Fi/USB-C Web-UI, and the universal **`18P` (`2×9`) vertical blind-mate I²C dock**. It knows **nothing** about DeWalt `C1–C4`, Makita 1-Wire timing, Milwaukee J2, or HiKOKI serial data.
- **Swappable Brand Adapter Cartridge (`60 × 38 mm` 2L PCB inside 2-piece bolted shell, one outline for all):** Each brand cartridge runs its own **`STM32G031F8P6` (`C529334`) + `M24C02` (`C7562`)** acting as a standardized CRC-8 I²C slave to the Base and encapsulates 100% of that brand's contacts, data line drivers and cell-tap balancing.

```mermaid
flowchart TB
  PWR["Dual SELV Power<br/>USB-C 5V + DC Jack 12-24V 5A<br/>(AO4421 -60V Ideal-OR)"] --> REG["Power Tree<br/>TPS54360B 5.035V · SY8089 3.33V"]
  MCU["ESP32-S3-WROOM-1-N8R2 (Quad PSRAM)<br/>SafetyHealthGate · Wi-Fi / USB-C WebUI<br/>16MB MD25Q128 Snapshot Vault"] --> UI["2.4in SPI IPS LCD (GMT024-08)<br/>1-Pin ADC1 3-Button Ladder<br/>3x Hidden SK6805 LEDs"]
  MCU --> GUARD["Hardware Safety Guard<br/>TLC555IDR + Q13 5V Trigger (~5.2 ms Hard Cap)<br/>INA228 ALERT_N -> Pin 4 RESET"]
  GUARD --> LOAD["0-70V Power Front-End<br/>2A 250V Fuse · SMCJ70CA (113V Clamp)<br/>AOD2544 150V Load Pulse · K1 <=85 mA Wake<br/>10 mOhm Kelvin Shunt + INA228 (I2C0)"]
  MCU --> DOCK["Keyed 18P (2x9) Vertical Blind-Mate I2C Dock (J1, C42372517)<br/>PACK+/- + Dual 70V NC Guards + Switched VBUS/3V3<br/>I2C_DOCK + NRST + BOOT0 + INT_N"]
  LOAD --> DOCK
  DOCK --> CART["Swappable Brand Cartridge (STM32G031F8P6 + M24C02)<br/>100% Brand-Local OEM Block, Data Lines & Balance<br/>Unbrickable about 2 s In-Dock Flashing via ST AN4221 (I2C 0x56)"]
```

---

## 2. Universal `18P` (`2×9`) Vertical Blind-Mate I²C Dock Pinout (`J1`: base header `C42372517`, adapter socket `C22373914`)

Base PCB `J1` (`B.Cu`) mates straight down (`-Z`) onto Adapter PCB `J1` (`F.Cu`) with `< 0.05 mm` 1:1 pin-for-pin alignment:

| Pins | Net | Voltage / Rating | Role |
|---|---|---|---|
| **1–3** | `PACK_POS_RAW` | `0–70 V DC` continuous (`2 A` `250 V` fuse) | Main `B+` (`3×` parallel pins) → Base `F1`, `SMCJ70CA`, load pulse & `K1` safe-wake |
| **4–5** | **NC Guard #1** | High-voltage creepage barrier | Unconnected `PACK+ ↔ PACK−` isolation pins |
| **6–8** | `PACK_NEG` | `0–0.2 V` Kelvin return | Main `B−` (`3×` parallel pins) → Base `10 mΩ` `INA228` low-side Kelvin shunt |

**INA228 sign convention (Rev B fix):** `IN+ = GND` (own line from the shunt pad through `R72`), `IN- = PACK_NEG`. Discharge/pulse current (flowing `GND → PACK_NEG` through `R39`) reads **positive**; charge/wake current reads **negative**. `Q2` source sits on `GND` so the load pulse traverses the shunt and the INA228 SOL alert can cut the `TLC555` pulse. The firmware driver (`ina228.cpp`) programs the alert limit (~`25 mV` = `2.5 A` across `10 mΩ`); the monostable window is now `~5.2 ms` (was `24.2 ms`, `R28 = 4.7 kΩ × 1 µF → 1.1·R·C = 5.17 ms`), within which the `~1.1 ms` INA228 conversion must be sampled. **Pulse duty limit:** the 8× parallel `SR2512JK-7W300RL` (`C20167104`, 2 W pulse-rated 2512) bank dissipates `18.75 W` per resistor for the `5.17 ms` shot at `75 V` (SR2512 pulse curve ≈ `50 W` @ 5 ms → `2.7×` margin). Single-shot only — firmware enforces a **minimum 30 s pause between pulses** (`<= 0.017 %` duty) so the bank's average temperature stays in rating; no back-to-back retriggering.
| **9–10** | **NC Guard #2** | `EN 61010-1` HV ↔ SELV barrier | Unconnected isolation barrier between battery power and logic bay |
| **11** | `SGND` | `0 V` | Clean logic & analog ground reference |
| **12** | `ADAPT_VBUS` | `5 V` or `12–24 V` (`1.5 A` PPTC, `AO4421` switched) | Supply for cartridges; the Makita XGT cartridge makes its 5 V from it |
| **13** | `ADAPT_3V3` | `3.3 V` (`AO3401A` switched) | Switched clean logic rail for cartridge `STM32G031`, `M24C02`, NFC, or ADC |
| **14–15** | `I2C_DOCK_SDA` / `SCL` | `3.3 V` hardware `I2C1` + `SRV05-4` ESD | **Dual-role bus:** runtime CRC-8 telemetry protocol **AND** `100 kHz` ST `AN4221` firmware flashing |
| **16–17** | `ADAPT_NRST` / `ADAPT_BOOT0` | `3.3 V` Base-controlled | Hardware-forced entry into ST factory ROM I²C bootloader (100% unbrickable) |
| **18** | `ADAPT_INT_N` | `3.3 V` open-drain interrupt | Instant cartridge alert (pack inserted, over-temp fault) |

---

## 3. Unbrickable In-Dock Cartridge Flashing (`ST AN4221`)

1. Blank `STM32G031F8P6` cartridge goes straight into the Base underside bay — zero ST-Link, SWD header, or pogo jig required.
2. Base enables `ADAPT_3V3`, reads the cartridge's **`M24C02` ID EEPROM (`I2C 0x50`)** to identify the brand (`makita_lxt`, `dewalt_20v_60v`, `milwaukee_m18`, `hikoki_multivolt`, or `makita_xgt`).
3. If the cartridge is blank or outdated, Base asserts **`ADAPT_BOOT0 = HIGH`**, pulses **`ADAPT_NRST = LOW → HIGH`**, and streams the verified brand image from its `16 MB` flash vault (or Wi-Fi Web-UI) to ST's permanent factory ROM I²C bootloader at **`0x56`** in `about 2 s` (`firmware/include/cellbridge/SmartAdapterProtocol.hpp`).
4. Base releases `ADAPT_BOOT0 = LOW`, resets `ADAPT_NRST`, and validates the cartridge's CRC-8 capability banner before enabling any pack operation.

---

## 4. Brand-Encapsulated Cartridge Hardware (First Revision + Future)

Every signal contact of these packs is treated as if it could carry the full pack voltage: `47 kΩ` into the MCU pin with a `BAT54S` clamp, or a divider. `hardware/tests/test_system_spice.py` puts the pack voltage on every contact, with the MCU on, off and driving.

The case of an adapter is a **2-piece bolted shell** (`4× M3` bolts into heat-set inserts). Its shoe is a channel whose two lips reach under the rails of the pack. Flat tabs (TE 62409-1) stand in slots of its deck; a clamp between the two halves keeps them down. `14 AWG` silicone wires go to `P1/P2`, 24 AWG wires to `J2`, all tied to the clamp. Sizes and sources: [battery packs](../pack-measurements.md). What each brand's contacts do:

- **Makita 18V LXT:** `B+` and `B−` on tabs, data and enable through a yellow signal plug, + a `470 Ω` strong pull-up to 3.3 V that the firmware never uses. The data contact is position 2 and the enable contact position 6 of the pack's yellow connector, counted from `B−`; both go to 3.3 V through `4.7 kΩ`, as in the [published circuit](https://github.com/rosvall/makita-lxt-protocol). `STAR` and `TH` stay unwired: no source names their contacts, and the pack tells its own temperature.
- **Milwaukee M18:** five contacts, four wired. `J2` carries data into the pack, `J1` out of it, 4800 baud, both at pack voltage. A PNP transistor on `B+` drives `J2` through two `10 kΩ` in parallel, which keep it near the 9 to 12 V of published adapters; another `10 kΩ` pulls it low when idle, because a pack takes a high `J2` for a charger. The MCU's bootloader may drive it high, so load the adapter's firmware without a pack. The fifth contact is for charging and can carry pack voltage, so it stays unwired. Sources: [m18-protocol](https://github.com/mnh-jansson/m18-protocol), [m18-usb-interface](https://github.com/fred314159265/m18-usb-interface). **On the first pack:** measure `J2` while it is driven. If it is above about 13 V, raise `R6` and `R7`.
- **HiKOKI / Hitachi MultiVolt (18/36V):** seven contacts `C+`, `+`, `T`, `V`, `LS`, `−`, `LD`. `T` carries serial data from the pack; `V` and `LS` carry it to the pack, driven through `1.5 kΩ 2 W` so that even `42 V` on the contact does no harm; `LD` is the stop-discharge contact. The user must press the pack's charge-level button first. `C+` feeds the cells directly and stays unwired: no source supports waking a pack through it. Sources: patents US20190259985A1 and US20200127339A1, [PocketOBI-BSL](https://github.com/TheRepairforge/PocketOBI-BSL).
  PocketOBI-BSL reads real packs with 3.3 V levels and `4.7 kΩ` on `T`, as here; it drives `LS` harder than this board does, so a pack that loads `LS` with less than about `5 kΩ` could still fail here.
  **Before soldering the wires of `J2`:** measure `T`, `V`, `LS` and `LD` to `B−` with a 10 MΩ meter, asleep and after pressing the charge-level button, and stop if one is above 3.3 V. Then pull `LS` and `V` to 3.3 V through `2.2 kΩ` and `T` through `4.7 kΩ`, and note the voltages. Then pull `V` and `LS` to `B−` through `1.5 kΩ`: each should fall below 1 V. Leave `LD` unsoldered: the reader does not use it and its polarity is unknown. Solder the other three only when all these values are right. The firmware holds `LS` low only during a reading; at other times both transistors are off and `LS` rests at 3.3 V.
- **Makita data pins:** `MAK_1W`, `MAK_STAR` and `MAK_CHG_EN` each get `4.7 kΩ` + `BZT52C4V3` (`R4`/`DZ1`, `R6`/`DZ2`, `R7`/`DZ3`) and `MAK_TH` gets `4.7 kΩ` + `BAT54S` (`R8`/`D3`), since the strong `470 Ω` line-side pull-up can back-drive an unpowered `STM32G031` past its `4.0 V` non-FT abs-max.
- **DeWalt 20V MAX (and FlexVolt as 20 V):** eight contacts in five slots; `TH`/`ID`, `C1`/`C2` and `C3`/`C4` sit one above the other. Short tabs in the deck reach `TH`, `C1` and `C3`; tabs through the stop wall reach `C2` and `C4` from the front; `ID` is not wired. [How the two rows are kept apart](../pack-measurements.md#dewalt-contacts-at-two-heights). The board has `C1–C4` cell taps with bleed (`<= 10 mA`), and `TH`. The thermistor sits between `B+` and `TH`, so the MCU reads both through equal dividers of `0.1 %` resistors (with `1 %` a pack at 45 °C could read 35 °C) and `R_ntc = 29.2 kΩ × (V_pack / V_th − 1) − 0.1 kΩ`. A FlexVolt pack gives 60 V only when a 60 V tool moves its slider **and** bridges `C1` and `C3` (US11133772B2). **Never add that bridge:** without the slider it shorts cells. The pack therefore stays in its 20 V state here, and the base wakes it like any other 20 V pack. The dividers draw about 1.4 mA from a docked pack all the time, about 34 mAh a day. **Before ordering more than the first set:** flash one blank board through the dock, because `R17` holds a pin low that the ROM loader also listens on.
- **Future Plug-In Cartridges (Zero Base Redesign):** **EGO 56V**, **Festool BP 18**, **Metabo CAS**, **Parkside**, and **Universal Internal Balance Clip**.

### Makita XGT 40V max

Six contacts: `B+`, `B−` and four small ones. Seen from the pack's release button, `TR` and `CS` come first, with `DS` behind `TR` and `DT` behind `CS`; `TR` and `DS` are on the `B−` side ([contact photos and messages](https://github.com/Malvineous/makita-xgt-serial), [patent US20210075243A1](https://patents.google.com/patent/US20210075243A1/en)).

| Contact | Role | Cartridge |
|---|---|---|
| `TR` | serial data both ways, 9600 baud, 8E1, inverted: idle 0 V, pulses of 5 V. A copy of the pack was seen with 33 V here | `5 V` through `Q2`, `D1` and `470 Ω`; read through `47 kΩ` and `BAT54S` |
| `DS` | present while the pack allows discharging; a charger feeds it to wake a pack that has shut down | read only; it floats without a pack, so read it with the MCU's pull-down on |
| `DT`, `CS` | charger present, charging allowed | unwired |

- **What a pack tells:** model, charge count, capacity, charge level, two temperatures, pack voltage, all ten cell voltages and failure bytes. Two sources agree on the messages: [a recording of Makita's own tester](https://sites.google.com/view/xgtdata/home) and the [XGT-Tester](https://github.com/twaymouth/XGT-Tester) code, which needs only `TR` and `B−`. [Another reader](https://coredump.ws/repos/m5din-makita-xgt.git/) calls the same contact `DT` in its photo; the print on the pack's board says `TR`.
- **Reset:** two of these projects publish a reset command. It also erases the charge count and history, and its authors warn that it can ruin the pack's electronics. CellBridge does not send it.
- **Waking a dead pack:** no source gives the voltage for `DS`, so nothing drives it. The `DT` reader above wakes a dead pack by joining `B+` to the contact beside `TR`, which its photos show to be `CS`. That differs from the patent, where the charger wakes the pack through `DS`. This cartridge does not wire `CS` and only reads `DS`, so it cannot wake a pack through either.
- **`TR` is never driven when idle:** the pack answers on the same line. `R2` keeps the driver off while the MCU's pin is open, and the base switches `ADAPT_VBUS` off and waits 500 ms before it starts the MCU's bootloader, which may drive that pin.
- **Measure first:** the places of `TR` and `DS` come from a photo, see [battery packs](../pack-measurements.md). On the first pack, measure `TR` and `DS` before docking.

### Bosch, Dyson and Hilti

No cartridge is planned for these brands.

- **Bosch 18V:** five contacts: `B−`, `COD1` (read by the charger), `NTC`, `COD2` (read by the tool) and `B+` ([board photos and measurements](https://www.78294.ru/forum/125-221-1), [patent US12166225](https://patents.google.com/patent/US12166225B2/en)). No cell taps outside the pack and no published data protocol, so only voltage, temperature and resistance under load could be shown. The load pulse is about 0.5 A and the contacts alone vary by about 15 mΩ: that finds a clearly bad pack, not one weak cell.
- **Dyson:** V6, V7 and V8 packs have two power contacts and no data contact ([FW-Dyson-BMS](https://github.com/tinfever/FW-Dyson-BMS), [open-dyson-battery](https://github.com/dr-mark-roberts/open-dyson-battery)). V10 packs send only fixed messages ([V10_Dyson_BMS](https://codeberg.org/davidmpye/V10_Dyson_BMS)). V11 and V15 packs report charge level, runtime and trigger state, but no cell voltages, and only after a handshake that switches the output on ([notes](https://g3gg0.de/dyson-v15-battery-notes), [battery-BMS-Analyzer](https://github.com/shubietah/battery-BMS-Analyzer/blob/main/docs/DYSON.md)).
- **Hilti B22 before Nuron:** no published data protocol, contact resistances or terminal part number. One [opened pack](https://toolcroze.com/hilti-b22-battery-pinout-wiring-diagram/) shows five contacts, which its author names temperature, `−`, data, `+` and sense; only the two power contacts are certain. These packs have no radio and no link to Hilti, so no theft, fleet or exchange lock is known for them (`LEG-3` does not arise). What repairers report is a protection latch after a deep or uneven discharge: packs made up to about 2020 come back by themselves once the cells are equal and the pack sits in the original charger ([forum](https://www.werkzeug-news.de/threads/hilti-akku-reparieren-elektronik-problem.46297/), [forum](https://www.badcaps.net/forum/troubleshooting-hardware-devices-and-electronics-theory/troubleshooting-game-consoles-other-weird-devices/3283220-hilti-battery-b22-4-0-blink-green-but-not-responding)); later packs are reported not to, and nobody has published why. That is the `LEG-7` case, and the health gate is what the published home methods lack. A cartridge would need measurements on real packs first: [Hilti B 22: owner repair](../compliance/hilti-b22-owner-repair.md).
- **Hilti Nuron:** nobody has published the messages between pack and charger. One [teardown thread](https://www.eevblog.com/forum/repair/hilti-nuron-battery-b22-red-light-blink-fix/) found an STM32 microcontroller, a BQ769xx cell monitor, a CAN transceiver and an NFC tag under hard epoxy. Its posters disagree whether the data is CAN or a 9600 baud serial link sent through the CAN transceiver, and one of them bricked a pack by using its debug port. Hilti documents one lock: a connected charger locks a pack after it was exchanged for a replacement. CellBridge never lifts a theft, fleet or exchange lock (`LEG-3`) and never gets past authentication (`LEG-1`). A fault latch may be reset only under `LEG-7`, and nobody has shown that a Nuron pack has one that a plain command clears. Sources, law and open questions: [Hilti Nuron: owner repair](../compliance/hilti-nuron-owner-repair.md).

---

## 5. Workshop Ingress & Safety Hardening (Target `IP54`)

- **Base Enclosure (`105 × 66 × 30 mm`):** TPU cover for the empty dock (`accessories/cellbridge_dock_blank_plug.step`), three guide posts and three stops that keep a reversed adapter off the pins, two latches with squeeze buttons on the long sides, whose hooks hold the adapter in the middle of each side (calculated for a 2.06 kg pack shaken with 3 g at 25 MPa or less, not tested; a drop is not covered), `0.75 mm` Z-overlap clamshell tongue-and-groove, flush `1.20 mm` LCD recess (`52.2 × 40.0 × 0.75 mm` clear PC lens + `0.45 mm` 3M VHB closed-cell foam gasket), tightened USB-C/DC bores with tethered silicone bungs, and **mandatory EVT acrylic conformal coat** (masked off contacts/buttons/shunt).
