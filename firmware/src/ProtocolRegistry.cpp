#include "cellbridge/ProtocolRegistry.hpp"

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

// 1. Makita LXT 18V (1-Wire modified; HC908/STM32 resettable; F0513 flagged read-only)
class MakitaLxtProtocol final : public IBatteryProtocol {
public:
    VendorId vendorId() const noexcept override { return VendorId::MakitaLxt18V; }
    std::string_view name() const noexcept override { return "Makita LXT 18V"; }
    ProtocolCapabilities capabilities() const noexcept override {
        return {true, false, true, false, false};
    }
    bool readTelemetry(ICommsBusHal& bus, IPowerStageHal& pwr, PackTelemetry& out) const override {
        constexpr uint8_t kCmd[2] = {0xCC, 0xD7};
        uint8_t rx[32]{};
        const std::size_t n = bus.oneWireTransact(kCmd, sizeof(kCmd), rx, sizeof(rx));
        if (n < 14) {
            return false;
        }
        populateStandardTelemetry(rx, n, vendorId(), "BL18xx-LXT", pwr, out);
        return true;
    }
    std::size_t readEepromImage(ICommsBusHal& bus, uint8_t* buf, std::size_t cap) const override {
        constexpr uint8_t kDump[2] = {0xCC, 0xF0};
        return bus.oneWireTransact(kDump, sizeof(kDump), buf, cap);
    }
    bool writeSoftLockoutReset(ICommsBusHal& bus) const override {
        constexpr uint8_t kReset[3] = {0xCC, 0xDA, 0x00};
        uint8_t ack[4]{};
        return bus.oneWireTransact(kReset, sizeof(kReset), ack, sizeof(ack)) >= 1 && ack[0] == 0xAA;
    }
    bool restoreEepromImage(ICommsBusHal& bus, const uint8_t* buf, std::size_t len) const override {
        uint8_t ack[4]{};
        return bus.oneWireTransact(buf, len, ack, sizeof(ack)) >= 1 && ack[0] == 0xAA;
    }
};

// Packs whose data line no code here speaks, or that have none: the base measures the pack voltage, and the adapter
// adds cell taps and the thermistor where the pack has them.
class MeasuredPackProtocol : public IBatteryProtocol {
public:
    MeasuredPackProtocol(VendorId vendor, std::string_view name, std::string_view model_hint,
                         ProtocolCapabilities caps) noexcept
        : vendor_(vendor), name_(name), model_hint_(model_hint), caps_(caps) {}

    VendorId vendorId() const noexcept final { return vendor_; }
    std::string_view name() const noexcept final { return name_; }
    ProtocolCapabilities capabilities() const noexcept final { return caps_; }
    bool readTelemetry(ICommsBusHal&, IPowerStageHal& pwr, PackTelemetry& out) const override {
        populateStandardTelemetry(nullptr, 0U, vendor_, model_hint_, pwr, out);
        return true;
    }
    std::size_t readEepromImage(ICommsBusHal&, uint8_t*, std::size_t) const final { return 0; }
    bool writeSoftLockoutReset(ICommsBusHal&) const final { return false; }
    bool restoreEepromImage(ICommsBusHal&, const uint8_t*, std::size_t) const final { return false; }

private:
    VendorId vendor_;
    std::string_view name_;
    std::string_view model_hint_;
    ProtocolCapabilities caps_;
};

// 4. DeWalt 20V MAX/XR. A FlexVolt pack stays in its 20 V state on this adapter.
class DewaltProtocol final : public MeasuredPackProtocol {
public:
    DewaltProtocol() noexcept
        : MeasuredPackProtocol(VendorId::DewaltXrFlexVolt, "DeWalt 20V MAX", "5S via C1-C4",
                               {false, true, false, false, false}) {}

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

// 7. Dyson V6/V7/V8 (6S). The pack switches its own output, so a current from outside would charge the cells past the
// protection of the pack.
class DysonProtocol final : public MeasuredPackProtocol {
public:
    DysonProtocol() noexcept
        : MeasuredPackProtocol(VendorId::DysonV6ToV8, "Dyson V6/V7/V8", "Dyson-6S",
                               {false, false, false, false, false, true}) {}

    bool readTelemetry(ICommsBusHal& bus, IPowerStageHal& pwr, PackTelemetry& out) const override {
        constexpr Millivolts kOutputOffBelow{3000};  // 0.5 V per cell: no pack with cells left is that low
        const bool ok = MeasuredPackProtocol::readTelemetry(bus, pwr, out);
        out.output_off = out.pack_voltage_known && out.pack_voltage < kOutputOffBelow;
        return ok;
    }
};

// 5. Bosch 18V Professional / Classic (C1-C4 external balancing)
class BoschProProtocol final : public IBatteryProtocol {
public:
    VendorId vendorId() const noexcept override { return VendorId::BoschPro18V; }
    std::string_view name() const noexcept override { return "Bosch 18V Pro"; }
    ProtocolCapabilities capabilities() const noexcept override {
        return {false, true, false, false, false};
    }
    bool readTelemetry(ICommsBusHal& bus, IPowerStageHal& pwr, PackTelemetry& out) const override {
        constexpr uint8_t kTapReq[2] = {0xB5, 0x05};
        uint8_t rx[32]{};
        const std::size_t n = bus.oneWireTransact(kTapReq, sizeof(kTapReq), rx, sizeof(rx));
        if (n < 14) {
            return false;
        }
        populateStandardTelemetry(rx, n, vendorId(), "GBA18V/ProCORE", pwr, out);
        return true;
    }
    std::size_t readEepromImage(ICommsBusHal&, uint8_t*, std::size_t) const override { return 0; }
    bool writeSoftLockoutReset(ICommsBusHal&) const override { return false; }
    bool restoreEepromImage(ICommsBusHal&, const uint8_t*, std::size_t) const override { return false; }
};

// 6. Makita XGT 40V (9600 8E1 half-duplex UART w/ HV-protected front end)
class MakitaXgt40vProtocol final : public IBatteryProtocol {
public:
    VendorId vendorId() const noexcept override { return VendorId::MakitaXgt40V; }
    std::string_view name() const noexcept override { return "Makita XGT 40V"; }
    ProtocolCapabilities capabilities() const noexcept override {
        return {true, false, false, true, false};
    }
    bool readTelemetry(ICommsBusHal& bus, IPowerStageHal& pwr, PackTelemetry& out) const override {
        constexpr uint8_t kReq[2] = {0xA5, 0x10};
        uint8_t rx[32]{};
        const std::size_t n = bus.uartTransact(9600, 1, true, kReq, sizeof(kReq), rx, sizeof(rx));
        if (n < 14) {
            return false;
        }
        populateStandardTelemetry(rx, n, vendorId(), "BL4040-XGT", pwr, out);
        return true;
    }
    std::size_t readEepromImage(ICommsBusHal& bus, uint8_t* buf, std::size_t cap) const override {
        constexpr uint8_t kDump[2] = {0xA5, 0x20};
        return bus.uartTransact(9600, 1, true, kDump, sizeof(kDump), buf, cap);
    }
    bool writeSoftLockoutReset(ICommsBusHal&) const override { return false; }
    bool restoreEepromImage(ICommsBusHal&, const uint8_t*, std::size_t) const override { return false; }
};

// 8. EGO 56V / 60V+ High-Voltage Platform (Rev A 0-75V envelope!)
class Ego56vProtocol final : public IBatteryProtocol {
public:
    VendorId vendorId() const noexcept override { return VendorId::Ego56V; }
    std::string_view name() const noexcept override { return "EGO 56V ARC"; }
    ProtocolCapabilities capabilities() const noexcept override {
        return {true, false, false, true, false};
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

// 9. Hilti Nuron B22 — STRICTLY READ-ONLY Passive CAN-FD Telemetry (Legal Compliance Guard!)
class HiltiNuronReadOnlyProtocol final : public IBatteryProtocol {
public:
    VendorId vendorId() const noexcept override { return VendorId::HiltiNuronReadOnly; }
    std::string_view name() const noexcept override { return "Hilti Nuron (RO)"; }
    ProtocolCapabilities capabilities() const noexcept override {
        return {true, false, false, false, true};  // read_only_legal_guard = TRUE
    }
    bool readTelemetry(ICommsBusHal& bus, IPowerStageHal& pwr, PackTelemetry& out) const override {
        uint32_t can_id = 0;
        uint8_t frame[8]{};
        uint8_t len = 0;
        if (!bus.canFdReceivePassive(can_id, frame, len) || len < 6) {
            return false;
        }
        out = PackTelemetry{};
        out.vendor = vendorId();
        out.model_hint = "B22-Nuron-RO";
        const Millivolts pv = pwr.readPackVoltage();
        out.pack_voltage = pv;
        out.pack_voltage_known = (pv.value >= 0);
        // CAN-FD carries pack-level voltage only: per-cell values are NOT
        // derivable — cells_known stays false and the gate refuses.
        out.cell_count = 6;
        out.read_only_mcu_revision = true;
        out.soft_locked = (frame[0] & 0x01U) != 0U;
        return true;
    }
    std::size_t readEepromImage(ICommsBusHal&, uint8_t*, std::size_t) const override { return 0; }
    bool writeSoftLockoutReset(ICommsBusHal&) const override { return false; }  // NEVER unlocked!
    bool restoreEepromImage(ICommsBusHal&, const uint8_t*, std::size_t) const override { return false; }
};

// Stateless singleton protocol instances (zero dynamic allocation, zero mutable state)
const MakitaLxtProtocol kMakitaLxt{};
const MeasuredPackProtocol kMilwaukeeM18{VendorId::MilwaukeeM18, "Milwaukee M18", "M18", {}};
const MeasuredPackProtocol kHikoki{VendorId::HikokiMultiVolt, "HiKOKI MultiVolt", "BSL 18V/36V", {}};
const DewaltProtocol kDewalt{};
const BoschProProtocol kBosch{};
const MakitaXgt40vProtocol kMakitaXgt{};
const DysonProtocol kDyson{};
const Ego56vProtocol kEgo56v{};
const HiltiNuronReadOnlyProtocol kHiltiNuronRo{};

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
    registry.registerProtocol(kBosch);
    registry.registerProtocol(kMakitaXgt);
    registry.registerProtocol(kDyson);
    registry.registerProtocol(kEgo56v);
    registry.registerProtocol(kHiltiNuronRo);
}

}  // namespace cellbridge
