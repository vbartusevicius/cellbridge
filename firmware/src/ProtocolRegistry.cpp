#include "cellbridge/ProtocolRegistry.hpp"

#include "cellbridge/HikokiProtocol.hpp"
#include "cellbridge/MakitaLxtProtocol.hpp"
#include "cellbridge/MakitaXgtProtocol.hpp"
#include "cellbridge/MilwaukeeM18Protocol.hpp"

#include <cstring>

namespace cellbridge {

namespace {

// Shared compact helper to decode 16-bit big-endian mV fields from bus frames
uint16_t readBe16(const uint8_t* buf, std::size_t offset) noexcept {
    return static_cast<uint16_t>((static_cast<uint16_t>(buf[offset]) << 8U) | buf[offset + 1U]);
}

void populateStandardTelemetry(const uint8_t* rx, std::size_t n, VendorId vendor,
                               std::string_view hint, IPowerStageHal& pwr, PackTelemetry& out) noexcept {
    out = PackTelemetry{};
    out.vendor = vendor;
    out.model_hint = hint;
    // Pack V is a REAL base measurement: IPowerStageHal returns <0 on ADC
    // failure — only a successful read marks pack_voltage_known.
    const Millivolts pv = pwr.readPackVoltage();
    out.pack_voltage = pv;
    out.pack_voltage_known = (pv.value >= 0);
    // Pack temperature is adapter-side (NTC mailbox); the base CANNOT read it
    // — temp_known is merged later by CellBridgeService, never invented here.
    if (n >= 14) {
        const uint8_t cells = rx[0] <= PackTelemetry::kMaxCells ? rx[0] : static_cast<uint8_t>(5);
        out.cell_count = cells;
        bool parsed_all = (cells > 0U);
        for (uint8_t i = 0; i < cells && (1U + 2U * i + 1U) < n; ++i) {
            out.cell_mv[i] = Millivolts{static_cast<int32_t>(readBe16(rx, 1U + 2U * i))};
        }
        if (cells > 0U && (1U + 2U * cells) > n) { parsed_all = false; }
        out.cells_known = parsed_all;
        const std::size_t flag_idx = 1U + 2U * cells;
        if (flag_idx + 2U < n) {
            out.cycle_count = readBe16(rx, flag_idx);
            const uint8_t flags = rx[flag_idx + 2U];
            out.soft_locked = (flags & 0x01U) != 0U;
            out.blown_physical_fuse = (flags & 0x02U) != 0U;
            out.read_only_mcu_revision = (flags & 0x04U) != 0U;
        }
    }
}

// 4. DeWalt 20V MAX/XR. A FlexVolt pack stays in its 20 V state on this adapter.
// It has no data line: the base measures the pack voltage, the adapter adds the cell taps and the thermistor.
class DewaltProtocol final : public IBatteryProtocol {
public:
    VendorId vendorId() const noexcept override { return VendorId::DewaltXrFlexVolt; }
    std::string_view name() const noexcept override { return "DeWalt 20V MAX"; }
    ProtocolCapabilities capabilities() const noexcept override { return {false, true, false, false}; }
    bool readTelemetry(ICommsBusHal&, IPowerStageHal& pwr, PackTelemetry& out) const override {
        populateStandardTelemetry(nullptr, 0U, vendorId(), "5S via C1-C4", pwr, out);
        return true;
    }
    std::size_t readEepromImage(ICommsBusHal&, uint8_t*, std::size_t) const override { return 0; }
    bool writeSoftLockoutReset(ICommsBusHal&) const override { return false; }
    bool restoreEepromImage(ICommsBusHal&, const uint8_t*, std::size_t) const override { return false; }

    // The bleed at tap n loads cells 1 to n together, so it may only run while all of them are high.
    uint8_t computeBalanceMask(const PackTelemetry& telemetry, Millivolts threshold_mv) const noexcept override {
        constexpr uint8_t kTaps = 4U;
        const int32_t high_mv = telemetry.minCell().value + threshold_mv.value;
        uint8_t mask = 0U;
        for (uint8_t i = 0; i < kTaps && i < telemetry.cell_count && telemetry.cell_mv[i].value > high_mv; ++i) {
            mask = static_cast<uint8_t>(1U << i);
        }
        return mask;
    }
};

// 8. EGO 56V / 60V+ High-Voltage Platform (inside the 0-70 V envelope)
class Ego56vProtocol final : public IBatteryProtocol {
public:
    VendorId vendorId() const noexcept override { return VendorId::Ego56V; }
    std::string_view name() const noexcept override { return "EGO 56V ARC"; }
    ProtocolCapabilities capabilities() const noexcept override {
        return {true, false, false, true};
    }
    bool readTelemetry(ICommsBusHal& bus, IPowerStageHal& pwr, PackTelemetry& out) const override {
        constexpr uint8_t kReq[2] = {0xE6, 0x01};
        uint8_t rx[36]{};
        const std::size_t n = bus.oneWireTransact(kReq, sizeof(kReq), rx, sizeof(rx));
        if (n < 14) {
            return false;
        }
        populateStandardTelemetry(rx, n, vendorId(), "BA2800T-56V", pwr, out);
        return true;
    }
    std::size_t readEepromImage(ICommsBusHal&, uint8_t*, std::size_t) const override { return 0; }
    bool writeSoftLockoutReset(ICommsBusHal&) const override { return false; }
    bool restoreEepromImage(ICommsBusHal&, const uint8_t*, std::size_t) const override { return false; }
};

// Stateless singleton protocol instances (zero dynamic allocation, zero mutable state)
const MakitaLxtProtocol kMakitaLxt{};
const MilwaukeeM18Protocol kMilwaukeeM18{};
const HikokiProtocol kHikoki{};
const DewaltProtocol kDewalt{};
const MakitaXgtProtocol kMakitaXgt{};
const Ego56vProtocol kEgo56v{};

}  // namespace

bool ProtocolRegistry::registerProtocol(const IBatteryProtocol& protocol) noexcept {
    if (count_ >= kMaxProtocols) {
        return false;
    }
    for (std::size_t i = 0; i < count_; ++i) {
        if (entries_[i]->vendorId() == protocol.vendorId()) {
            entries_[i] = &protocol;
            return true;
        }
    }
    entries_[count_++] = &protocol;
    return true;
}

const IBatteryProtocol* ProtocolRegistry::find(VendorId vendor) const noexcept {
    for (std::size_t i = 0; i < count_; ++i) {
        if (entries_[i]->vendorId() == vendor) {
            return entries_[i];
        }
    }
    return nullptr;
}

void ProtocolRegistry::registerDefaultProtocols(ProtocolRegistry& registry) noexcept {
    registry.registerProtocol(kMakitaLxt);
    registry.registerProtocol(kMilwaukeeM18);
    registry.registerProtocol(kHikoki);
    registry.registerProtocol(kDewalt);
    registry.registerProtocol(kMakitaXgt);
    registry.registerProtocol(kEgo56v);
}

}  // namespace cellbridge
