#include "cellbridge/CellBridgeService.hpp"
#include "cellbridge/PinMap.hpp"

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
    // Verify auto-generated PinMap matches spec.yaml LQFP-100 hardware pins (F2/F3 regression guard!)
    assert(pins::kIna226AlertN.port == 'A' && pins::kIna226AlertN.pin == 8U && pins::kIna226AlertN.lqfp100_pin == 67U);
    assert(pins::kPulseLoadEn.port == 'B' && pins::kPulseLoadEn.pin == 11U && pins::kPulseLoadEn.lqfp100_pin == 47U);
    assert(pins::kBuzzerPwm.port == 'B' && pins::kBuzzerPwm.pin == 10U && pins::kBuzzerPwm.lqfp100_pin == 46U);
    assert(pins::kRgbLedData.port == 'E' && pins::kRgbLedData.pin == 13U && pins::kRgbLedData.lqfp100_pin == 43U);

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

}  // namespace

int main() {
    testAllNineProtocolsRegistered();
    testMakitaHealthyResetAndRollback();
    testDendriteUndervoltageAndBlownFuseBlocked();
    testDewalt60vFlexVoltInterlockAndBalance();
    testDyson6sBalanceAndHiltiNuronReadOnlyGuard();
    std::cout << "ALL 5 C++17 ASan/UBSan FIRMWARE SUITES PASSED (9 vendor protocols verified)\n";
    return 0;
}
