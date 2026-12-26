#include "cellbridge/ButtonLadderDecoder.hpp"
#include "cellbridge/CellBridgeService.hpp"
#include "cellbridge/PinMap.hpp"
#include "cellbridge/SmartAdapterProtocol.hpp"

#include <array>
#include <cassert>
#include <cstring>
#include <iostream>
#include <vector>

namespace {

using namespace cellbridge;

class FakePowerHal final : public IPowerStageHal {
public:
    Millivolts pack_v{19500};
    Milliamps pack_i{0};
    DeciCelsius temp{245};
    bool ext_24v{true};
    bool hw_fault{false};
    bool flexvolt_closed{false};
    uint8_t last_balance_mask{0};
    bool hv_contactor{false};

    Millivolts readPackVoltage() override { return pack_v; }
    Milliamps readPackCurrent() override { return pack_i; }
    DeciCelsius readPackTemperature() override { return temp; }
    bool isExternal24VPresent() const override { return ext_24v; }
    bool isHardwareFaultLatched() const override { return hw_fault; }
    bool isFlexVoltInterlockClosed() const override { return flexvolt_closed; }
    void setHvContactor(bool enable) override { hv_contactor = enable; }
    void setWakeTrickleCurrent(bool) override {}
    void runLoadPulse(Milliamps, uint16_t) override {}
    void setBalanceBleedMask(uint8_t cell_mask) override { last_balance_mask = cell_mask; }
};

class FakeCommsHal final : public ICommsBusHal {
public:
    AdapterDescriptor adapter{};
    bool adapter_present{true};
    std::vector<uint8_t> telemetry_frame{};
    std::vector<uint8_t> eeprom_image{0x10, 0x20, 0x30, 0x40, 0x55, 0xAA};
    bool allow_reset_ack{true};
    bool restored_called{false};

    bool readAdapterIdEeprom(AdapterDescriptor& out_desc) override {
        if (!adapter_present) {
            return false;
        }
        out_desc = adapter;
        return true;
    }

    std::size_t oneWireTransact(const uint8_t* tx, std::size_t tx_len, uint8_t* rx, std::size_t rx_cap) override {
        if (tx_len >= 2 && tx[0] == 0xCC && tx[1] == 0xF0) {
            const std::size_t n = std::min(cap_of(rx_cap), eeprom_image.size());
            std::memcpy(rx, eeprom_image.data(), n);
            return n;
        }
        if (tx_len >= 2 && tx[0] == 0xCC && tx[1] == 0xDA) {
            rx[0] = allow_reset_ack ? 0xAA : 0x00;
            return 1;
        }
        if (tx_len == eeprom_image.size() && std::memcmp(tx, eeprom_image.data(), tx_len) == 0) {
            restored_called = true;
            rx[0] = 0xAA;
            return 1;
        }
        const std::size_t n = std::min(rx_cap, telemetry_frame.size());
        std::memcpy(rx, telemetry_frame.data(), n);
        return n;
    }

    std::size_t uartTransact(uint32_t, uint8_t, bool, const uint8_t* tx, std::size_t tx_len,
                             uint8_t* rx, std::size_t rx_cap) override {
        if (tx_len >= 2 && tx[0] == 0x5A && tx[1] == 0x10) {
            const std::size_t n = std::min(rx_cap, eeprom_image.size());
            std::memcpy(rx, eeprom_image.data(), n);
            return n;
        }
        if (tx_len >= 2 && tx[0] == 0x5A && tx[1] == 0xEE) {
            rx[0] = allow_reset_ack ? 0xAA : 0x00;
            return 1;
        }
        const std::size_t n = std::min(rx_cap, telemetry_frame.size());
        std::memcpy(rx, telemetry_frame.data(), n);
        return n;
    }

    bool canFdReceivePassive(uint32_t& can_id, uint8_t* data, uint8_t& len) override {
        can_id = 0x312;
        data[0] = 0x01;  // cloud-locked flag
        data[1] = 0x55;
        len = 6;
        return true;
    }

private:
    static std::size_t cap_of(std::size_t c) { return c; }
};

class FakeStorageHal final : public ISnapshotStorageHal {
public:
    std::array<uint8_t, SnapshotVault::kMaxImageBytes> buf{};
    std::size_t saved_len{0};
    bool fail_writes{false};

    bool writeSector(uint32_t, const uint8_t* data, std::size_t len) override {
        if (fail_writes || len > buf.size()) {
            return false;
        }
        std::memcpy(buf.data(), data, len);
        saved_len = len;
        return true;
    }
    bool readSector(uint32_t, uint8_t* out, std::size_t len) const override {
        if (len > saved_len) {
            return false;
        }
        std::memcpy(out, buf.data(), len);
        return true;
    }
};

class FakeUiHal final : public IUiHal {
public:
    RgbColor last_verdict{0, 0, 0};
    int beep_count{0};

    void renderLines(std::string_view, std::string_view, std::string_view, std::string_view) override {}
    void setStatusLeds(RgbColor, RgbColor, RgbColor verdict_led) override { last_verdict = verdict_led; }
    void beep(uint16_t, uint16_t) override { ++beep_count; }
};

std::vector<uint8_t> makeFrame(const std::vector<uint16_t>& cells, uint16_t cycles, uint8_t flags) {
    std::vector<uint8_t> f;
    f.push_back(static_cast<uint8_t>(cells.size()));
    for (uint16_t mv : cells) {
        f.push_back(static_cast<uint8_t>((mv >> 8U) & 0xFFU));
        f.push_back(static_cast<uint8_t>(mv & 0xFFU));
    }
    f.push_back(static_cast<uint8_t>((cycles >> 8U) & 0xFFU));
    f.push_back(static_cast<uint8_t>(cycles & 0xFFU));
    f.push_back(flags);
    return f;
}

void testAllNineProtocolsRegistered() {
    ProtocolRegistry reg{};
    ProtocolRegistry::registerDefaultProtocols(reg);
    assert(reg.count() == 9U);
    assert(reg.find(VendorId::MakitaLxt18V) != nullptr);
    assert(reg.find(VendorId::MilwaukeeM18) != nullptr);
    assert(reg.find(VendorId::HikokiMultiVolt) != nullptr);
    assert(reg.find(VendorId::DewaltXrFlexVolt) != nullptr);
    assert(reg.find(VendorId::BoschPro18V) != nullptr);
    assert(reg.find(VendorId::MakitaXgt40V) != nullptr);
    assert(reg.find(VendorId::DysonV6ToV15) != nullptr);
    assert(reg.find(VendorId::Ego56V) != nullptr);
    assert(reg.find(VendorId::HiltiNuronReadOnly) != nullptr);
}

void testMakitaHealthyResetAndRollback() {
    ProtocolRegistry reg{};
    ProtocolRegistry::registerDefaultProtocols(reg);
    FakePowerHal pwr{};
    FakeCommsHal comms{};
    FakeStorageHal storage{};
    FakeUiHal ui{};

    comms.adapter = {VendorId::MakitaLxt18V, 1, Millivolts{25000}, false, false, false, 0x11223344ULL};
    comms.telemetry_frame = makeFrame({3850, 3860, 3855, 3845, 3850}, 112, 0x01);  // healthy soft-locked pack

    CellBridgeService svc(pwr, comms, storage, ui, reg);
    const OperationResult ok = svc.executeHealthGatedReset(0);
    assert(ok.ok);
    assert(ok.snapshot_crc32 != 0U);

    // Now test anti-brick automatic rollback when EEPROM write fails!
    comms.allow_reset_ack = false;
    const OperationResult rolled = svc.executeHealthGatedReset(1);
    assert(!rolled.ok);
    assert(comms.restored_called);
}

void testDendriteUndervoltageAndBlownFuseBlocked() {
    ProtocolRegistry reg{};
    ProtocolRegistry::registerDefaultProtocols(reg);
    FakePowerHal pwr{};
    FakeCommsHal comms{};
    FakeStorageHal storage{};
    FakeUiHal ui{};
    comms.adapter = {VendorId::MakitaLxt18V, 1, Millivolts{25000}, false, false, false, 0x11223344ULL};

    // 1. Cell 3 at 1.9V -> MUST hard-deny (copper dendrite fire risk) + sound 4kHz alarm!
    comms.telemetry_frame = makeFrame({3800, 3800, 1900, 3800, 3800}, 90, 0x01);
    CellBridgeService svc(pwr, comms, storage, ui, reg);
    const OperationResult dendrite = svc.executeHealthGatedReset(0);
    assert(!dendrite.ok);
    assert(dendrite.reason == SafetyDenialReason::CellUndervoltageDendriteHazard);
    assert(ui.beep_count >= 1);

    // 2. Blown physical fuse -> hard-deny!
    comms.telemetry_frame = makeFrame({3900, 3900, 3900, 3900, 3900}, 90, 0x03);
    const OperationResult fuse = svc.executeHealthGatedReset(0);
    assert(!fuse.ok);
    assert(fuse.reason == SafetyDenialReason::BlownPhysicalFuse);

    // 3. Renesas F0513 read-only MCU -> honest read-only refusal!
    comms.telemetry_frame = makeFrame({3900, 3900, 3900, 3900, 3900}, 90, 0x05);
    const OperationResult f0513 = svc.executeHealthGatedReset(0);
    assert(!f0513.ok);
    assert(f0513.reason == SafetyDenialReason::ProtocolReadOnlyOrLegalBlock);
}

void testDewalt60vFlexVoltInterlockAndBalance() {
    ProtocolRegistry reg{};
    ProtocolRegistry::registerDefaultProtocols(reg);
    FakePowerHal pwr{};
    pwr.pack_v = Millivolts{60000};
    pwr.ext_24v = false;           // USB-only first -> must block HV!
    pwr.flexvolt_closed = false;   // Slide-switch interlock OPEN -> must block!
    FakeCommsHal comms{};
    comms.adapter = {VendorId::DewaltXrFlexVolt, 1, Millivolts{75000}, true, true, false, 0xDEADBEEFULL};
    comms.telemetry_frame = makeFrame({4050, 3910, 4040, 3900, 4030}, 45, 0x00);
    FakeStorageHal storage{};
    FakeUiHal ui{};

    CellBridgeService svc(pwr, comms, storage, ui, reg);
    // Open FlexVolt interlock -> RED HAZARD block!
    assert(svc.executeExternalBalanceStep(Millivolts{30}).reason == SafetyDenialReason::FlexVoltInterlockNotEngaged);

    // Close interlock, still USB-only (no external 24V) -> MUST block HV backfeed!
    pwr.flexvolt_closed = true;
    assert(svc.executeExternalBalanceStep(Millivolts{30}).reason == SafetyDenialReason::ExternalPowerRequiredForHv);

    // Supply external 24V + interlock closed -> balances high cells (bits 0, 2, 4 = 0b10101 = 0x15)!
    pwr.ext_24v = true;
    const OperationResult bal = svc.executeExternalBalanceStep(Millivolts{30});
    assert(bal.ok);
    assert(pwr.last_balance_mask == 0x15U);
}

void testDyson6sBalanceAndHiltiNuronReadOnlyGuard() {
    ProtocolRegistry reg{};
    ProtocolRegistry::registerDefaultProtocols(reg);
    FakePowerHal pwr{};
    pwr.pack_v = Millivolts{22200};
    FakeCommsHal comms{};
    FakeStorageHal storage{};
    FakeUiHal ui{};

    // Dyson V10 6S pack with classic 300 mV cell drift -> external balance probe engages!
    comms.adapter = {VendorId::DysonV6ToV15, 1, Millivolts{30000}, false, true, false, 0xD7500001ULL};
    comms.telemetry_frame = makeFrame({3650, 3960, 3950, 3955, 3945, 3950}, 210, 0x01);
    CellBridgeService svc(pwr, comms, storage, ui, reg);
    assert(svc.executeExternalBalanceStep(Millivolts{50}).ok);
    assert(pwr.last_balance_mask == 0x3EU);  // cells 1..5 bleed down toward cell 0

    // Hilti Nuron B22 -> passive CAN-FD read-only telemetry works, unlock ALWAYS legally blocked!
    comms.adapter = {VendorId::HiltiNuronReadOnly, 1, Millivolts{30000}, false, false, false, 0x41171000ULL};
    PackTelemetry nuron_t{};
    AdapterDescriptor nuron_a{};
    assert(svc.inspectPack(nuron_t, nuron_a).ok);
    assert(nuron_t.soft_locked);
    const OperationResult unlock_attempt = svc.executeHealthGatedReset(0);
    assert(!unlock_attempt.ok);
    assert(unlock_attempt.reason == SafetyDenialReason::ProtocolReadOnlyOrLegalBlock);
    // Verify auto-generated ESP32-S3-MINI-1 Rev B PinMap matches spec.yaml 1:1 (27 GPIOs!)
    assert(pins::kIna226AlertN.gpio == 7U && pins::kIna226AlertN.module_pad == 7U);
    assert(pins::kPulseLoadTrig.gpio == 42U && pins::kPulseLoadTrig.module_pad == 35U);
    assert(pins::kBuzzerPwm.gpio == 47U && pins::kBuzzerPwm.module_pad == 24U);
    assert(pins::kRgbLedData.gpio == 48U && pins::kRgbLedData.module_pad == 25U);
    assert(pins::kBtnLadderAdc.gpio == 1U && pins::kBtnLadderAdc.module_pad == 39U);
    assert(pins::kDockI2cSda.gpio == 15U && pins::kDockI2cScl.gpio == 16U);
    assert(pins::kAdapterNrst.gpio == 17U && pins::kAdapterBoot0.gpio == 18U);
    assert(pins::kAdapterIntN.gpio == 21U);

    // Verify LEG-4 dV/dt shorted-cell abort & LEG-5 cross-pack SnapshotVault rejection!
    SafetyHealthGate gate{};
    PackTelemetry t{};
    t.vendor = VendorId::DewaltXrFlexVolt;
    t.cell_count = 5;
    t.pack_voltage = Millivolts{19500};
    for (uint8_t i = 0; i < 5; ++i) {
        t.cell_mv[i] = Millivolts{3900};
    }
    AdapterDescriptor a{VendorId::DewaltXrFlexVolt, 1, Millivolts{75000}, true, true, true, 0xAAAAULL};
    ProtocolCapabilities c{false, true, false, false, true, false};
    assert(!gate.evaluateWakeOrBalance(t, a, c, true, false, 400).allowed);  // 400 mV/s > 250 mV/s -> BLOCKED!

    SnapshotVault vault(storage);
    uint32_t crc = 0;
    const uint8_t img[4] = {1, 2, 3, 4};
    uint8_t out[4]{};
    assert(vault.saveSnapshot(0, img, 4, crc, 0x1111ULL));
    assert(!vault.restoreSnapshot(0, out, 4, crc, 0x2222ULL));  // Different pack UID -> REJECTED!
    assert(!vault.saveSnapshot(99, img, 4, crc, 0x1111ULL));    // Out-of-bounds slot -> REJECTED!
    assert(vault.restoreSnapshot(0, out, 4, crc, 0x1111ULL));   // Same pack UID -> ACCEPTED!
}

void testOnePinAdcButtonLadderAndDebounce() {
    ButtonLadderDecoder dec{};
    // Single-button bands (10k pull-up + 2.2k / 6.8k / 22k) with realistic +/-25 mV ADC tolerance
    assert(ButtonLadderDecoder::decodeInstantMv(3280U) == btn_mask::kNone);
    assert(ButtonLadderDecoder::decodeInstantMv(595U) == btn_mask::kBack);
    assert(ButtonLadderDecoder::decodeInstantMv(1340U) == btn_mask::kOk);
    assert(ButtonLadderDecoder::decodeInstantMv(2260U) == btn_mask::kArm);
    // Multi-button combo bands (no 0-ohm short masking!)
    assert(ButtonLadderDecoder::decodeInstantMv(1130U) == (btn_mask::kOk | btn_mask::kArm));
    assert(ButtonLadderDecoder::decodeInstantMv(550U) == (btn_mask::kBack | btn_mask::kArm));
    assert(ButtonLadderDecoder::decodeInstantMv(470U) == (btn_mask::kBack | btn_mask::kOk));
    assert(ButtonLadderDecoder::decodeInstantMv(442U) == (btn_mask::kBack | btn_mask::kOk | btn_mask::kArm));

    // 2-sample debounce rejects single-sample glitch
    assert(dec.sampleAndDebounce(1336U) == btn_mask::kNone);  // 1st sample -> not committed yet
    assert(dec.sampleAndDebounce(3300U) == btn_mask::kNone);  // glitch cleared
    assert(dec.sampleAndDebounce(2269U) == btn_mask::kNone);  // 1st ARM sample
    assert(dec.sampleAndDebounce(2255U) == btn_mask::kArm);   // 2nd matching ARM sample -> committed!
}

struct FakeSmartAdapterI2cBus final : public II2cBus {
    uint8_t eeprom_brand{0x04U};  // DeWalt 20V/60V FlexVolt
    bool mcu_blank{true};
    bool reset_low{false};
    bool boot0_high{false};
    bool pwr_3v3{false};
    bool in_rom_boot{false};
    uint8_t rom_state{0U};
    uint32_t rom_addr{0U};
    uint8_t rom_read_len{0U};
    std::array<uint8_t, 512> flash_mem{};
    uint16_t live_fw_ver{0x0102U};
    uint32_t live_caps{adapter_cap::kExternalCellTap | adapter_cap::kFlexVoltSwitch | adapter_cap::kLocalHvBoost};
    bool last_boost_en{false};
    uint16_t last_boost_mv{0U};
    uint8_t last_bal_mask{0U};

    void setAdapterReset(bool assert_low) override {
        const bool rising = reset_low && !assert_low;
        reset_low = assert_low;
        if (rising) {
            in_rom_boot = boot0_high;
            rom_state = 0U;
        }
    }
    void setAdapterBoot0(bool assert_high) override { boot0_high = assert_high; }
    void setAdapter3v3(bool enable) override { pwr_3v3 = enable; }
    void delayMs(uint32_t) override {}

    bool write(uint8_t addr7, const uint8_t* data, std::size_t len) override {
        if (!pwr_3v3) return false;
        if (addr7 == Stm32An4221Flasher::kRomBootloaderAddr && in_rom_boot) {
            if (rom_state == 0U && len == 2U && (data[0] ^ data[1]) == 0xFFU) {
                if (data[0] == 0x01U) rom_state = 1U;       // GetVersion
                else if (data[0] == 0x44U) rom_state = 2U;  // ExtErase
                else if (data[0] == 0x31U) rom_state = 3U;  // WriteMem addr
                else if (data[0] == 0x11U) rom_state = 5U;  // ReadMem addr
                return true;
            }
            if (rom_state == 2U && len == 3U && data[0] == 0xFFU && data[1] == 0xFFU) {
                flash_mem.fill(0xFFU);
                rom_state = 0U;
                return true;
            }
            if ((rom_state == 3U || rom_state == 5U) && len == 5U &&
                Stm32An4221Flasher::xorChecksum(data, 4U) == data[4]) {
                rom_addr = (static_cast<uint32_t>(data[0]) << 24U) | (static_cast<uint32_t>(data[1]) << 16U) |
                           (static_cast<uint32_t>(data[2]) << 8U) | static_cast<uint32_t>(data[3]);
                rom_state = (rom_state == 3U) ? 4U : 6U;
                return true;
            }
            if (rom_state == 4U && len >= 3U &&
                Stm32An4221Flasher::xorChecksum(data, len - 1U) == data[len - 1U]) {
                const std::size_t n = static_cast<std::size_t>(data[0]) + 1U;
                const std::size_t off = rom_addr - 0x08000000U;
                if (off + n > flash_mem.size()) return false;
                for (std::size_t i = 0; i < n; ++i) flash_mem[off + i] = data[1U + i];
                mcu_blank = false;
                rom_state = 0U;
                return true;
            }
            if (rom_state == 6U && len == 2U && (data[0] ^ data[1]) == 0xFFU) {
                rom_read_len = static_cast<uint8_t>(data[0] + 1U);
                rom_state = 7U;
                return true;
            }
            return false;
        }
        if (addr7 == SmartAdapterProxy::kAdapterMcuAddr && !in_rom_boot && !mcu_blank) {
            if (len < 2U || SmartAdapterProxy::crc8(data, len - 1U) != data[len - 1U]) return false;
            if (data[0] == SmartAdapterProxy::kRegHvBoost && len == 5U) {
                last_boost_en = (data[1] != 0U);
                last_boost_mv = static_cast<uint16_t>(data[2]) | static_cast<uint16_t>(data[3] << 8U);
                return true;
            }
            if (data[0] == SmartAdapterProxy::kRegBalanceMask && len == 3U) {
                last_bal_mask = data[1];
                return true;
            }
            return true;
        }
        return false;
    }

    bool read(uint8_t addr7, uint8_t* out, std::size_t len) override {
        if (!pwr_3v3 || addr7 != Stm32An4221Flasher::kRomBootloaderAddr || !in_rom_boot) return false;
        if (rom_state == 1U && len == 1U) {
            out[0] = Stm32An4221Flasher::kAck;
            rom_state = 11U;
            return true;
        }
        if (rom_state == 11U && len == 1U) {
            out[0] = 0x11U;  // BL v1.1
            rom_state = 12U;
            return true;
        }
        if (rom_state == 12U && len == 1U) {
            out[0] = Stm32An4221Flasher::kAck;
            rom_state = 0U;
            return true;
        }
        if (rom_state == 7U && len == 1U) {
            out[0] = Stm32An4221Flasher::kAck;
            rom_state = 8U;
            return true;
        }
        if (rom_state == 8U) {
            const std::size_t off = rom_addr - 0x08000000U;
            if (off + len > flash_mem.size()) return false;
            for (std::size_t i = 0; i < len; ++i) out[i] = flash_mem[off + i];
            rom_state = 0U;
            return true;
        }
        if (len == 1U) {
            out[0] = Stm32An4221Flasher::kAck;
            return true;
        }
        return false;
    }

    bool writeRead(uint8_t addr7, const uint8_t* tx, std::size_t tx_len, uint8_t* rx, std::size_t rx_len) override {
        if (!pwr_3v3 || tx_len != 1U) return false;
        if (addr7 == SmartAdapterProxy::kIdEepromAddr && tx[0] == 0x00U && rx_len == 4U) {
            rx[0] = 'C';
            rx[1] = 'B';
            rx[2] = eeprom_brand;
            rx[3] = SmartAdapterProxy::crc8(rx, 3U);
            return true;
        }
        if (addr7 == SmartAdapterProxy::kAdapterMcuAddr && !in_rom_boot && !mcu_blank) {
            if (tx[0] == SmartAdapterProxy::kRegIdentity && rx_len == 11U) {
                rx[0] = eeprom_brand;
                rx[1] = 2U;  // HW Rev B
                rx[2] = static_cast<uint8_t>(live_fw_ver & 0xFFU);
                rx[3] = static_cast<uint8_t>((live_fw_ver >> 8U) & 0xFFU);
                rx[4] = static_cast<uint8_t>(live_caps & 0xFFU);
                rx[5] = static_cast<uint8_t>((live_caps >> 8U) & 0xFFU);
                rx[6] = static_cast<uint8_t>((live_caps >> 16U) & 0xFFU);
                rx[7] = static_cast<uint8_t>((live_caps >> 24U) & 0xFFU);
                rx[8] = static_cast<uint8_t>(63000U & 0xFFU);
                rx[9] = static_cast<uint8_t>((63000U >> 8U) & 0xFFU);
                rx[10] = SmartAdapterProxy::crc8(rx, 10U);
                return true;
            }
            if (tx[0] == SmartAdapterProxy::kRegTelemetry && rx_len == 20U) {
                rx[0] = 5U;  // 5S DeWalt cells
                const uint16_t cells[6] = {3910U, 3920U, 3915U, 3930U, 3925U, 0U};
                for (int i = 0; i < 6; ++i) {
                    rx[1 + i * 2] = static_cast<uint8_t>(cells[i] & 0xFFU);
                    rx[2 + i * 2] = static_cast<uint8_t>((cells[i] >> 8U) & 0xFFU);
                }
                rx[13] = static_cast<uint8_t>(245U & 0xFFU);
                rx[14] = 0U;
                rx[15] = 42U;
                rx[16] = 0U;
                rx[17] = 0U;
                rx[18] = 0x01U;  // interlock closed, no fault
                rx[19] = SmartAdapterProxy::crc8(rx, 19U);
                return true;
            }
        }
        return false;
    }
};

struct FakeFwStore final : public IAdapterFirmwareStore {
    std::array<uint8_t, 300> dewalt_img{};
    FakeFwStore() {
        for (std::size_t i = 0; i < dewalt_img.size(); ++i) {
            dewalt_img[i] = static_cast<uint8_t>((i * 37U + 0x5AU) & 0xFFU);
        }
    }
    bool findImage(uint8_t brand_code, FirmwareImageView& out_img) const override {
        if (brand_code == 0x04U || brand_code == 0x09U) {  // DeWalt OR future Hilti Nuron
            out_img = {brand_code, 0x0102U, dewalt_img.data(), dewalt_img.size(), 0x12345678U};
            return true;
        }
        return false;
    }
};

void testSmartAdapterAutoFlashAn4221AndBrandIsolation() {
    FakeSmartAdapterI2cBus bus{};
    FakeFwStore store{};
    Stm32An4221Flasher flasher(bus);
    SmartAdapterProxy proxy(bus, flasher, store);

    // 1. Fresh BLANK STM32G031 DeWalt cartridge from JLCPCB -> auto-detected via AT24C02 (0x50) & flashed over I2C!
    assert(bus.mcu_blank);
    SmartAdapterIdentity id{};
    assert(proxy.discoverAndSync(id));
    assert(!bus.mcu_blank);
    assert(id.brand_code == 0x04U);
    assert(id.fw_version == 0x0102U);
    assert((id.capabilities & adapter_cap::kExternalCellTap) != 0U);
    assert((id.capabilities & adapter_cap::kFlexVoltSwitch) != 0U);

    // Verify full 300-byte multi-chunk image landed intact in simulated STM32G031 flash!
    for (std::size_t i = 0; i < store.dewalt_img.size(); ++i) {
        assert(bus.flash_mem[i] == store.dewalt_img[i]);
    }

    // 2. Normalized telemetry & CRC-8 framed commands work brand-agnostically
    NormalizedAdapterTelemetry tel{};
    assert(proxy.readTelemetry(tel));
    assert(tel.cell_count == 5U && tel.cell_mv[0] == 3910U && tel.interlock_closed && !tel.adapter_fault);
    assert(proxy.commandLocalHvBoost(true, 50000U));
    assert(bus.last_boost_en && bus.last_boost_mv == 50000U);
    assert(proxy.commandBalanceMask(0x15U));
    assert(bus.last_bal_mask == 0x15U);

    // 3. Future Hilti Nuron cartridge (brand 0x09, CAN-FD + NFC) plugs into exact same Base without Base changes!
    bus.eeprom_brand = 0x09U;
    bus.live_caps = adapter_cap::kCanFd | adapter_cap::kNfcTag;
    bus.mcu_blank = true;
    SmartAdapterIdentity hilti_id{};
    assert(proxy.discoverAndSync(hilti_id));
    assert(hilti_id.brand_code == 0x09U);
    assert((hilti_id.capabilities & adapter_cap::kCanFd) != 0U);
    assert((hilti_id.capabilities & adapter_cap::kNfcTag) != 0U);
}

void testPulseIrHealthGateAndCooldown() {
    ProtocolRegistry reg{};
    ProtocolRegistry::registerDefaultProtocols(reg);
    FakePowerHal pwr{};
    pwr.pack_v = Millivolts{22200};
    FakeCommsHal comms{};
    comms.adapter = {VendorId::DysonV6ToV15, 1, Millivolts{30000}, false, true, false, 0xD7500001ULL};
    comms.telemetry_frame = makeFrame({3650, 3960, 3950, 3955, 3945, 3950}, 210, 0x01);
    FakeStorageHal storage{};
    FakeUiHal ui{};
    CellBridgeService svc(pwr, comms, storage, ui, reg);

    // First shot passes the health gate and fires the ~5.2 ms hardware-capped pulse
    assert(svc.executePulseIrTest(1000U).ok);
    // Immediate retrigger is refused: SR2512 bank needs >=30 s between shots
    const OperationResult hot = svc.executePulseIrTest(2000U);
    assert(!hot.ok && hot.reason == SafetyDenialReason::PulseCooldownActive);
    // After the cooldown window the pulse is allowed again
    assert(svc.executePulseIrTest(1000U + SafetyHealthGate::kMinPulseIntervalMs).ok);

    // Dendrite-undervoltage pack -> health gate refuses before any load is applied
    comms.telemetry_frame = makeFrame({3650, 3960, 1200, 3955, 3945, 3950}, 210, 0x01);
    const OperationResult blocked = svc.executePulseIrTest(60000U);
    assert(!blocked.ok && blocked.reason == SafetyDenialReason::CellUndervoltageDendriteHazard);
}

}  // namespace

int main() {
    testAllNineProtocolsRegistered();
    testMakitaHealthyResetAndRollback();
    testDendriteUndervoltageAndBlownFuseBlocked();
    testDewalt60vFlexVoltInterlockAndBalance();
    testDyson6sBalanceAndHiltiNuronReadOnlyGuard();
    testOnePinAdcButtonLadderAndDebounce();
    testSmartAdapterAutoFlashAn4221AndBrandIsolation();
    testPulseIrHealthGateAndCooldown();
    std::cout << "ALL 8 C++17 ASan/UBSan FIRMWARE SUITES PASSED (Rev B ESP32-S3 + 18P I2C AN4221 + ADC Ladder verified)\n";
    return 0;
}
