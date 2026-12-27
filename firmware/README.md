# CellBridge Firmware

Base: `ESP32-S3-WROOM-1-N16R2` · Adapters: `STM32G031F8P6` (Makita, Milwaukee,
HiKOKI, DeWalt, Dyson). One shared C++17 core (`src/`, `adapter/`) is used
identically by host tests (ASan/UBSan) and both targets — thin HAL adapters
live under `target/`.

## Dock contract (see /tmp/gate/cellbridge-contract.md)

- I2C dock bus @100 kHz: brand EEPROM M24C02 at `0x50..0x54`, ST ROM
  bootloader `0x56`, adapter runtime mailbox `0x60`.
- Insertion: `ADAPT_3V3` on → 5 ms → scan `0x50-0x57` → EEPROM ACK =
  brand known → `ADAPT_VBUS` on → mailbox handshake → auto-flash if the
  embedded image differs or is missing. BOOT0 + NRST pulse = ROM bootloader.
- No pack power / wake / pulse during adapter flashing. All outputs off at
  reset; adapter drops all outputs on I2C silence >500 ms or CRC error.

## Commands

```bash
# Host unit tests (ASan/UBSan) + adapter images + manifest + base (if IDF present):
python3 scripts/drun.py fw "bash scripts/fw_build.sh"

# Host tests only:
python3 scripts/drun.py fw "cmake -S firmware -B /tmp/fw-build -DCMAKE_BUILD_TYPE=Debug -G Ninja && cmake --build /tmp/fw-build && /tmp/fw-build/cellbridge_tests && /tmp/fw-build/test_adapter_core && /tmp/fw-build/test_manifest && /tmp/fw-build/test_bootloader_sim"

# Adapter .bins only (needs arm-none-eabi-g++ in the fw image):
python3 scripts/drun.py fw "make -C firmware/target/stm32g031 all"

# ESP32-S3 base (PlatformIO/ESP-IDF inside the small fw-esp image;
# toolchain lands in the pio-core named volume, ~4 GB):
docker build -t cellbridge/fw-esp:1.0 docker/fw-esp
docker run --rm -v $PWD:/work -v pio-core:/opt/platformio \
    -w /work/firmware/target/esp32s3 cellbridge/fw-esp:1.0 pio run
# First USB load of the base (host-only; physical USB — HOST_OK=1):
#   exactly this one command flashes bootloader+app and opens the console:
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

1. Base on bench PSU via USB-C; all power outputs must be off at boot
   (scope: PULSE_TRIG, RLY_K1_WAKE, WAKE_CC_EN, ADAPT_VBUS_EN, ADAPT_3V3_EN).
2. `status` on USB console → INA226 + NOR JEDEC + I2C scan result.
3. `selftest` → INA226 alert read-back, NOR, dock scan.
4. Dock a blank adapter → `flash-adapter` or watch auto-flash on LCD/web.
5. With adapter running: mailbox `0x60` handshake, telemetry reads.
6. Pulse-IR path LAST, on an electronic load: verify the 5.17 ms
   TLC555 cap and INA226 ALERT_N kill before any pack test.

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
  (0=BOOT0 pin), bit26 `nBOOT1`, bit27 `nBOOT0`; factory `0xFFFFF0AA`.
  We program `0xFEFFF0AA` (nBOOT_SEL=0) before the app image — Pattern 11
  guarantees BOOT0-pin recovery of any half-written cartridge.
- Erratum honoured: empty-check flag can be cleared by a bare reset, so
  re-entry always uses a real `ADAPT_3V3` power cycle.
- **PA3 wedge (LEAD ADDENDUM):** PA3 (TSSOP20 pin 10) LOW during BOOT0 entry
  sticks BL V5.2 in USART2 detection; I2C 0x56 stays silent. FW: every flash
  attempt is a full ADAPT_3V3 POR; `kNoBootloaderAck` after 3 attempts
  surfaces the PA3 hint on the LCD (`SyncReport::hint`). The adapter board
  must pull PA3 to ADAPT_3V3 (4k7-10k) — HW fix, not an FW pin. Final r3
  adapter boards are pull-up-only on pad 10: Milwaukee MIL_RXD moved to
  PA1 (pad 8), DeWalt ADC_C4 to PA13/ADC_IN17 (pad 18), Dyson DYS_C2_SNS to
  PA7/ADC_IN7 (pad 14); `scripts/check_adapter_pads.py` re-verifies all five
  boards against `pins.h`/`main.cpp` and FAILs if PA3 is touched. Sim:
  `pa3_low` still models the wedge for no-ACK retry coverage.
- **Milwaukee RX on PA1 (DS12992):** PA1 has no USART2_RX/LPUART1_RX
  alternate function — MIL_RXD is received via TIM2_CH2 input capture and a
  software-UART decoder (1 MHz CNT shared with the 1 kHz tick; TX stays on
  PA2/USART2). Vendor framing is EXPERIMENTAL — bench-verify vs a real M18.
- **BL V5.1 on TSSOP20:** V5.1 supports 48/32-pin packages only; TSSOP20
  needs >=V5.2 and cannot be told apart over I2C (GetVersion returns the
  protocol version, not the BL version — detection is the device date
  code/marking per AN2606 Table 106). A V5.1 TSSOP20 part recovers only via
  SWD: PA13=SWDIO pad 18, PA14=SWCLK pad 19 (shared with BOOT0). Released
  adapters expose no dedicated SWD pads — probe U1 pads 18/19 directly or
  add pads next adapter rev (HW item). **DeWalt exception:** pad 18 is
  consumed by ADC_C4 (configured analog only after start-up), so SWD debug
  is unavailable on the DeWalt cartridge — field recovery/re-flash uses the
  ROM I2C bootloader (BOOT0+NRST, nBOOT_SEL=0 is already programmed); only a
  device that wedged the option bytes needs rework to free pad 18.

## Proven-input rule (LEAD ADDENDUM)

No gate input may be invented. `PackTelemetry` carries `*_known` flags and
the SafetyHealthGate refuses with a dedicated reason per missing input:
`PackVoltageUnknown` (HV-sense ADC fail -> `readPackVoltage` returns <0),
`CellVoltagesUnknown`, `PackTemperatureUnknown` (no adapter bridge / brand
without NTC), `TemperatureSensorFault` (NTC open/short, mailbox byte18
bits2-3), `AdapterTelemetryStale` (NTC older than 2 s; a fresh cached value
is reusable), `RateOfChangeUnknown` (dV/dt needs two timestamped samples —
the first op after boot is refused). Pack temperature is read ONLY from the
adapter NTC over mailbox reg 0x10 — the base has no pack thermistor. NTC
pads (pins.h): Makita P7/MAK_TH, Milwaukee P7/MIL_TH_ID (combined TH/ID line
— bench-verify), HiKOKI P7/HIK_T_NTC, DeWalt P16/DW_TH, Dyson P7/DYS_TH.
A denied wake/balance drops its outputs immediately (running op stops).
`testMissingTelemetryInputsDenied` proves every missing input refuses.

## Web/console/UI surface

- Wi-Fi AP `cellbridge-XXXX` is WPA2-PSK with a per-device password derived
  from the eFuse MAC, shown on the LCD at boot (never hard-coded).
- Web POSTs require the per-boot `X-CB-Token` (GET /token, same-origin only).
- `/power-op` and `/flash-adapter` only **arm**: execution needs physical
  OK+ARM on the device (or `confirm` on USB console). Every power path is
  `CellBridgeService::requestPowerOp` → `confirmPowerOp` → SafetyHealthGate;
  `testConfirmedPowerOpsAndNoGateBypass` proves zero outputs on denial.
- Buttons: ARM cycles ops (LCD shows `ARMED <op>`), OK+ARM confirms, BACK
  cancels. Console: `arm <reset|balance|pulse|wake>` + `confirm`; `brand
  <code>` answers a blank-EEPROM adapter once; `selftest` runs the real
  INA226/NOR/rails/dock suite that also gates OTA validity.

## Known gaps / stubs (honest status)

- ST7789: built-in 3x5 font renders boot/adapter/flashing/ready/fault lines
  (verify readable on the real panel; generic LCD not verified).
- SK6805 LEDs via RMT (GPIO48) and buzzer via LEDC (GPIO47 through Q11 FET):
  implemented, not bench-verified.
- UART vendor-line framing on adapters: EXPERIMENTAL, writes disabled.
- Boost keep-alive contract (Rev B, no adapter VIN sense pad): the base puts
  its measured VIN_BUS into every boost command; adapter refuses <10 V or
  >22 V (XL6007 DS: VIN abs-max 26 V, operating <=24 V) and drops boost after
  1 s without a refresh. Base refreshes only while `commandLocalHvBoost` is
  re-issued — call cadence <=1 s or the stage self-disables.
- Vendor line UART/1-Wire framing on adapters: EXPERIMENTAL, writes disabled.
- **No vendor pack protocol has been verified against a real battery pack**;
  telemetry/reset paths are sim-tested only — the Web UI states this.
- Pack temperature now comes ONLY from the adapter NTC mailbox (see
  "Proven-input rule" above) — no sentinel anywhere; absent/faulty/stale NTC
  refuses all power ops.
- ESP32-S3 target: compiled via fw-esp image; see `build sizes` in CI output.
  Timing on real silicon still needs bench validation.
- Remaining stubs: ESP32 `coredump` console command (prints guidance only,
  needs CONFIG_ESP_COREDUMP_TO_FLASH at EVT); `canFdReceivePassive`/
  `oneWireTransact`/`uartTransact` on the base return "unsupported" (adapter
  cartridges own vendor lines by design); ST7789 has no read-back (display
  self-test item is reported as assumed, not measured).
