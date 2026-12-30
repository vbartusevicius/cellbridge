# CellBridge Firmware

Base: `ESP32-S3-WROOM-1-N16R2` · Adapters: `STM32G031F8P6` (Makita, Milwaukee,
HiKOKI, DeWalt, Makita XGT). One shared C++17 core (`src/`, `adapter/`) is used
identically by host tests (ASan/UBSan) and both targets — thin HAL adapters
live under `target/`.

## Dock contract

- I2C dock bus @100 kHz: brand EEPROM M24C02 at `0x50..0x55`, ST ROM
  bootloader `0x56`, adapter runtime mailbox `0x60`.
- Insertion: `ADAPT_3V3` on → 5 ms → scan `0x50-0x57` → EEPROM ACK =
  brand known → `ADAPT_VBUS` on → mailbox handshake → auto-flash if the
  embedded image differs or is missing. BOOT0 + NRST pulse = ROM bootloader.
- No pack power / wake / pulse during adapter flashing. All outputs off at
  reset; adapter drops all outputs on I2C silence >500 ms or CRC error.

## Commands

```bash
# Host tests, adapter images, manifest and base image:
docker compose run --rm -T fw "bash scripts/fw_build.sh"

# One step only: host | adapters | base
docker compose run --rm -T fw "bash scripts/fw_build.sh host"

# First USB load of the base (host-only; physical USB — HOST_OK=1):
#   run it in the project folder; it loads bootloader, partitions and application:
HOST_OK=1 python3 -m esptool --chip esp32s3 -p /dev/cu.usbmodem* \
    -b 460800 write_flash 0x0 \
    firmware/target/esp32s3/.pio/build/cellbridge-base/bootloader.bin \
    0x8000 firmware/target/esp32s3/.pio/build/cellbridge-base/partitions.bin \
    0x10000 build/firmware/cellbridge-base.bin
# (or: cd firmware/target/esp32s3 && idf.py -p /dev/cu.usbmodem* flash monitor)

# Recovery if the app will not boot: short TP3(IO0) to TP4(GND) while
# plugging USB (F.Cu pads @2.54 mm), then re-run the same write_flash command.
# The ROM downloader always answers in that state regardless of app health.
```

## Bring-up order (no battery pack needed)

1. Base on a bench supply set to 5.0 V, 0.3 A, through USB-C; all power outputs must be off at boot
   (scope: PULSE_TRIG, RLY_K1_WAKE, WAKE_CC_EN, ADAPT_VBUS_EN, ADAPT_3V3_EN).
2. `status` on USB console → INA228 state, flash ID, pack voltage from both paths.
3. `selftest` → INA228 alert read-back, NOR, dock scan.
4. Dock a blank adapter → `flash-adapter` or watch auto-flash on LCD/web.
5. With adapter running: mailbox `0x60` handshake, telemetry reads.
6. Pulse-IR path LAST, on an electronic load: verify the 5.17 ms
   TLC555 cap and INA228 ALERT_N kill before any pack test.

## AN4221/AN2606/RM0444 verified facts (PDFs downloaded 2026-12-26)

- AN4221 Rev16 Table 2 (p6-7): Get `0x00`, GetVersion `0x01`, GetID `0x02`,
  ReadMem `0x11`, Go `0x21`, WriteMem `0x31`, Erase `0x44`, No-Stretch
  WriteMem `0x32`, No-Stretch Erase `0x45`. **No No-Stretch Read Memory
  exists** (no `0x12`). Status byte is tri-state: ACK `0x79`, NACK `0x1F`,
  BUSY `0x76` (p7) — the host polls until ACK.
- Frames (AN4221 p16-24): cmd+cmd^0xFF → ACK → addr4+XOR(4) → ACK →
  data frame; erase special codes `0xFFFF` global / `0xFFFE`/`0xFFFD` banks.
- AN2606 Rev71 §47 (p256-258, Table 106/107): STM32G03/G04 uses **Pattern 11**;
  I2C1 PB6/PB7 **and** I2C2 PB10/PB11 at `0x56` ≤1 MHz; BL ID `0x54`, I2C
  protocol **V1.2**. BL versions: V5.1 = 48/32-pin ONLY (TSSOP20 needs ≥V5.2),
  V5.2 bug = **PA3 held LOW wedges USART2 detection → I2C dead** (adapter
  must never strap PA3 low), V5.4 = latest.
- RM0444 Rev6 §3.7.8 (p102): FLASH_OPTR `0x1FFF7800`, bit24 `nBOOT_SEL`
  (0=BOOT0 pin), bit25 `nBOOT1`, bit26 `nBOOT0`; factory `0xFFFFFEAA`.
  Writing any option byte erases all of them, so the base reads the whole
  128-byte block, clears bit 24 only and writes the block back with its
  complements, before the app image. Pattern 11 then guarantees BOOT0-pin
  recovery of any half-written cartridge. A block with read protection is
  never written.
- The empty check runs only after a real power-on: NRST alone leaves a chip
  that was blank at its last power-on in the ROM loader. Loader entry and the
  first start of the application both use an `ADAPT_3V3` power cycle.
- **PA3 wedge (LEAD ADDENDUM):** PA3 (TSSOP20 pin 10) LOW during BOOT0 entry
  sticks BL V5.2 in USART2 detection; I2C 0x56 stays silent. FW: every flash
  attempt is a full ADAPT_3V3 POR; `kNoBootloaderAck` after 3 attempts
  surfaces the PA3 hint on the LCD (`SyncReport::hint`). The adapter board
  must pull PA3 to ADAPT_3V3 (4k7-10k) — HW fix, not an FW pin. Every
  adapter board is pull-up-only on pad 10; `scripts/check_adapter_pads.py` re-verifies all
  boards against `pins.h`/`main.cpp` and FAILs if PA3 is touched. Sim:
  `pa3_low` still models the wedge for no-ACK retry coverage.
- **Milwaukee RX on PA1 (DS12992):** PA1 has no USART2_RX/LPUART1_RX
  alternate function — MIL_RXD is received via TIM2_CH2 input capture and a
  software-UART decoder (1 MHz CNT shared with the 1 kHz tick; TX stays on
  PA2/USART2, 4800 baud 8N2). PA2 high puts J2 at pack voltage, and a pack
  counts J2 held high as a charge: PA2 is a UART output only during an
  exchange (100 ms at most) and a GPIO driven low at all other times.
- **BL V5.1 on TSSOP20:** V5.1 supports 48/32-pin packages only; TSSOP20
  needs >=V5.2 and cannot be told apart over I2C (GetVersion returns the
  protocol version, not the BL version — detection is the device date
  code/marking per AN2606 Table 106). A V5.1 TSSOP20 part recovers only via
  SWD: PA13=SWDIO pad 18, PA14=SWCLK pad 19 (shared with BOOT0). Released
  adapters expose no dedicated SWD pads — probe U1 pads 18/19 directly or
  add pads next adapter rev (HW item). No adapter uses pad 18 for
  anything else.

## What each adapter does

| Brand | Measures | Drives |
| --- | --- | --- |
| Makita LXT 18 V | everything the pack tells over 1-Wire (below), pack voltage | 1W pulled low during an exchange, EN high while one is needed |
| Milwaukee M18 | pack voltage | J2 through PA2, low outside an exchange; no request is sent yet |
| HiKOKI | pack voltage | nothing: the V and LS transistors stay off |
| DeWalt 20 V MAX | cells (C1-C4 and the pack voltage), thermistor | four bleed transistors |
| Makita XGT 40 V max | pack voltage | nothing yet: TR stays released |

- No adapter has a boost converter or a FlexVolt switch. Mailbox register
  `0x20`, capability bits 4 and 6 and telemetry flag bit 0 are reserved.
- DeWalt: a FlexVolt pack stays in its 20 V state. The thermistor hangs on B+,
  so its value comes from the ratio of two equal dividers (`packSideNtc`).
- DeWalt bleed is refused and stopped while any tap n reads above n x 5000 mV.
  The bleed at tap n loads cells 1 to n together, so the base picks a tap only
  while all cells below it are high.
- HiKOKI: a pack expects LS low and V high when idle (PocketOBI-BSL, 9600 8N1). With both transistors off
  LS is high, which a pack can take for a start bit: the data link must hold LS low between messages.
- HiKOKI: before any code turns on V or LS, all four sense inputs must read
  below the clamp level (about 3.4 V): more means a foreign voltage.

## Makita LXT data link

Protocol: [makita-lxt-protocol](https://github.com/rosvall/makita-lxt-protocol). Bit timing: ArduinoOBI of
[open-battery-information](https://github.com/mnh-jansson/open-battery-information), which its author found on real packs.

| Command | Read |
| --- | --- |
| `CC AA 00` | failure code, lock state (three checksums), charge count, battery type |
| `CC D7 00 00 0C` | pack and cell voltages in mV, last byte `06` |
| `CC D7 0E 00 02` | temperature in 0.1 K, last byte `06` |
| `CC DC 0C` | model, 16 characters |

- The base owns the commands and their meaning (`src/MakitaLxtProtocol.cpp`), the adapter the bits
  (`adapter/OneWire.cpp`). The adapter refuses every command that is not in this table: others switch a pack into its
  test mode, which locks it, or write to it. There is no reset.
- Mailbox: write `0x31` = reply length, command, CRC-8. Read `0x32` = state (0 none, 1 busy, 2 ready, 3 no answer),
  reply, CRC-8. The adapter raises EN, waits 400 ms, sends, and drops EN 100 ms after the last command.
  A whole reading takes about 0.5 s.
- A wrong checksum means a locked pack or a disturbed line, so it is believed only when the pack gives the same answer
  twice. Cell voltages are dropped when they differ from the pack voltage in the same answer by more than 1 V.
- Not covered: packs with the old F0513 chip (BTC04 "type 5") answer other commands, so they show no cells or temperature.
- `tests/test_makita_link.cpp` runs base, mailbox, adapter and a simulated pack with the published answers.
  **Not tested on a real pack.** The published circuits use 3.3 V or 5 V pull-ups; this board has 3.3 V.

## Proven-input rule (LEAD ADDENDUM)

No gate input may be invented. `PackTelemetry` carries `*_known` flags and
the SafetyHealthGate refuses with a dedicated reason per missing input:
`PackVoltageUnknown` (HV-sense ADC fail -> `readPackVoltage` returns <0),
`CellVoltagesUnknown`, `PackTemperatureUnknown` (no adapter bridge / brand
without NTC), `TemperatureSensorFault` (NTC open/short, mailbox byte18
bits2-3), `AdapterTelemetryStale` (NTC older than 2 s; a fresh cached value
is reusable), `RateOfChangeUnknown` (dV/dt needs two timestamped samples —
the first op after boot is refused). Pack temperature comes from the pack itself
(Makita LXT) or from the adapter NTC over mailbox reg 0x10 — the base has no pack thermistor. NTC
pads (pins.h): Makita P7/MAK_TH_MCU, DeWalt P16/DW_TH_SNS with P17/DW_BP_SNS.
Milwaukee, HiKOKI and Makita XGT report the temperature as absent, so the gate refuses
every power op on them.
A denied wake/balance drops its outputs immediately (running op stops).
`testMissingTelemetryInputsDenied` proves every missing input refuses.

## Web/console/UI surface

- Wi-Fi AP `CELLBRIDGE-XXXX` is WPA2-PSK with a per-device password derived
  from the eFuse MAC, shown on the LCD while no adapter is docked.
- Web POSTs require the per-boot `X-CB-Token` (GET /token, same-origin only).
- `/power-op` and `/flash-adapter` only **arm**: execution needs physical
  OK+ARM on the device (or `confirm` on USB console). Every power path is
  `CellBridgeService::requestPowerOp` → `confirmPowerOp` → SafetyHealthGate;
  `testConfirmedPowerOpsAndNoGateBypass` proves zero outputs on denial.
- Buttons: ARM cycles ops (LCD shows `ARMED <op>`), OK+ARM confirms, BACK
  cancels. Console: `arm <reset|balance|pulse|wake>` + `confirm`; `brand
  <code>` answers a docked blank-EEPROM adapter once; `display <0..3>` turns
  the picture or swaps its colours and is stored; `selftest` runs the real
  INA228/NOR/rails/dock suite that also gates OTA validity.

## Known gaps / stubs (honest status)

- ST7789: built-in 3x5 font renders boot/adapter/flashing/ready/fault lines
  (verify readable on the real panel; generic LCD not verified).
- SK6805 LEDs via RMT (GPIO48): implemented, not bench-verified. The buzzer
  (GPIO47/LEDC) was removed; GPIO47 is unused.
- Milwaukee's UART framing on the adapter: EXPERIMENTAL, writes disabled.
  Nothing reads the received bytes yet, and the PA1 decoder loses the byte
  after one whose top bit is 1.
- **Balance, wake and pulse are refused on a real base for every brand**:
  `Esp32CommsBus::readAdapterIdEeprom` never sets `has_cell_balance_taps`.
  `Esp32PowerStage::setBalanceBleedMask` is empty too, so no bleed command
  reaches the adapter. A bleed also needs some I2C traffic at least every
  500 ms, and every new mask restarts the adapter's 30 s limit.
- The DeWalt taps are not calibrated: their dividers use 0.1 % resistors, but
  the error left on a cell has not been measured against the balance threshold.
- **No vendor pack protocol has been verified against a real battery pack**;
  telemetry/reset paths are sim-tested only — the Web UI states this.
- Pack temperature: see "Proven-input rule" above — no sentinel anywhere; absent/faulty/stale NTC
  refuses all power ops.
- ESP32-S3 target: compiled via fw-esp image; see `build sizes` in CI output.
  Timing on real silicon still needs bench validation.
- Remaining stubs: ESP32 `coredump` console command (prints guidance only,
  needs CONFIG_ESP_COREDUMP_TO_FLASH at EVT);
  `uartTransact` on the base returns "unsupported" (adapter cartridges own
  vendor lines by design); ST7789 has no read-back (display
  self-test item is reported as assumed, not measured).
