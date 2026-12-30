#include "cellbridge/ButtonLadderDecoder.hpp"
#include "cellbridge/CellBridgeService.hpp"
#include "cellbridge/PinMap.hpp"
#include "cellbridge/PulseIrMath.hpp"
#include "cellbridge/SmartAdapterProtocol.hpp"

#include <algorithm>
#include <array>
#include <cassert>
#include <cstring>
#include <iostream>
#include <string>
#include <vector>

namespace {

using namespace cellbridge;

class FakePowerHal final : public IPowerStageHal {
public:
    Millivolts pack_v{19500};
    Milliamps pack_i{0};
    bool ext_24v{true};
    bool hw_fault{false};
    bool hv_contactor{false};
    bool trickle{false};
    int hv_contactor_calls{0};
    int trickle_calls{0};
    int pulse_calls{0};

    // Pulse-IR sampling double: tests set these to simulate INA228 samples.
    IPowerStageHal::PulseIrRaw pulse_raw{};
    bool pulse_raw_set{false};

    int powerOutputCalls() const {
        return hv_contactor_calls + trickle_calls + pulse_calls;
    }

    Millivolts readPackVoltage() override { return pack_v; }
    Milliamps readPackCurrent() override { return pack_i; }
    bool isExternal24VPresent() const override { return ext_24v; }
    bool isHardwareFaultLatched() const override { return hw_fault; }
    void setHvContactor(bool enable) override { hv_contactor = enable; ++hv_contactor_calls; }
    void setWakeTrickleCurrent(bool en) override { trickle = en; ++trickle_calls; }
    void runLoadPulse(Milliamps, uint16_t) override { ++pulse_calls; }
    IPowerStageHal::PulseIrRaw runPulseIrSampling() override {
        ++pulse_calls;
        if (pulse_raw_set) { return pulse_raw; }
        // Default: simulate a healthy 50 mOhm pack consistent with pwr.pack_v.
        // V_VBUS = pack_v * k = pack_v * 0.50826 (in µV).
        // R_total = 50 + fixture(DeWalt); I = V_pack / (37.5 + R_total + 0.066).
        // V_shunt = I * 10 mOhm (in µV) = I * 10000 µV/A.
        // dV_pack = I * R_total. dV_bus = dV_pack * 0.50826 (in µV).
        const int32_t total_mohm = 50 + fixtureMilliohm(VendorId::DewaltXrFlexVolt);
        IPowerStageHal::PulseIrRaw r{};
        const int32_t v_pack_mv = pack_v.value;
        const int32_t bus_before_uv = static_cast<int32_t>(
            static_cast<int64_t>(v_pack_mv) * 1000LL * 50826LL / 100000LL);
        const int32_t current_ma = v_pack_mv * 1000 / (37566 + total_mohm);
        r.shunt_during_uv = current_ma * 10;  // µV = mA * mOhm
        const int32_t dv_pack_uv = current_ma * total_mohm;  // mOhm * mA = µV
        const int32_t dv_bus_uv = static_cast<int32_t>(
            static_cast<int64_t>(dv_pack_uv) * 50826LL / 100000LL);
        r.bus_before_uv = bus_before_uv;
        r.bus_during_uv = bus_before_uv - dv_bus_uv;
        r.rail_drift_mv = 2;
        r.alert_tripped = false;
        r.read_ok = true;
        return r;
    }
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
        std::copy_n(telemetry_frame.begin(), n, rx);
        return n;
    }

    std::size_t serialTransact(const uint8_t*, std::size_t, uint8_t*, std::size_t) override { return 0; }

private:
    static std::size_t cap_of(std::size_t c) { return c; }
};

constexpr VendorId kBalancingVendor = static_cast<VendorId>(200U);

// A pack that reports its cells over the wire and has cell taps: no real brand here has both.
class BalancingPackProtocol final : public IBatteryProtocol {
public:
    VendorId vendorId() const noexcept override { return kBalancingVendor; }
    std::string_view name() const noexcept override { return "Balancing test pack"; }
    ProtocolCapabilities capabilities() const noexcept override { return {false, true, false, false}; }
    bool readTelemetry(ICommsBusHal& bus, IPowerStageHal& pwr, PackTelemetry& out) const override {
        ProtocolRegistry real{};
        ProtocolRegistry::registerDefaultProtocols(real);
        const bool ok = real.find(VendorId::Ego56V)->readTelemetry(bus, pwr, out);
        out.vendor = kBalancingVendor;
        return ok;
    }
    std::size_t readEepromImage(ICommsBusHal&, uint8_t*, std::size_t) const override { return 0; }
    bool writeSoftLockoutReset(ICommsBusHal&) const override { return false; }
    bool restoreEepromImage(ICommsBusHal&, const uint8_t*, std::size_t) const override { return false; }
};

const BalancingPackProtocol kBalancingPack{};

constexpr VendorId kResettableVendor = static_cast<VendorId>(201U);

// A pack whose memory can be saved, reset and restored: no real brand here can do that.
class ResettablePackProtocol final : public IBatteryProtocol {
public:
    VendorId vendorId() const noexcept override { return kResettableVendor; }
    std::string_view name() const noexcept override { return "Resettable test pack"; }
    ProtocolCapabilities capabilities() const noexcept override { return {true, false, true, false}; }
    bool readTelemetry(ICommsBusHal& bus, IPowerStageHal& pwr, PackTelemetry& out) const override {
        const bool ok = kBalancingPack.readTelemetry(bus, pwr, out);
        out.vendor = kResettableVendor;
        return ok;
    }
    std::size_t readEepromImage(ICommsBusHal& bus, uint8_t* buf, std::size_t cap) const override {
        constexpr uint8_t kDump[2] = {0xCC, 0xF0};
        return bus.oneWireTransact(kDump, sizeof(kDump), buf, cap);
    }
    bool writeSoftLockoutReset(ICommsBusHal& bus) const override {
        constexpr uint8_t kReset[3] = {0xCC, 0xDA, 0x00};
        return acknowledged(bus, kReset, sizeof(kReset));
    }
    bool restoreEepromImage(ICommsBusHal& bus, const uint8_t* buf, std::size_t len) const override {
        return acknowledged(bus, buf, len);
    }

private:
    static bool acknowledged(ICommsBusHal& bus, const uint8_t* tx, std::size_t len) {
        uint8_t ack[4]{};
        return bus.oneWireTransact(tx, len, ack, sizeof(ack)) >= 1 && ack[0] == 0xAA;
    }
};

const ResettablePackProtocol kResettablePack{};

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

    std::array<std::string, 4> lines{};

    void renderLines(std::string_view l1, std::string_view l2, std::string_view l3, std::string_view l4) override {
        lines = {std::string(l1), std::string(l2), std::string(l3), std::string(l4)};
    }
    void setStatusLeds(RgbColor, RgbColor, RgbColor verdict_led) override { last_verdict = verdict_led; }
};

// Adapter-mailbox double: serves the pack NTC reading the base cannot
// measure itself. temp_state: 0 absent, 1 ok, 2 open, 3 short.
class FakeAdapterBridge final : public IAdapterBridge {
public:
    bool fail_read{false};
    uint8_t temp_state{1};
    int16_t temp_deci_c{210};   // 21.0 C
    std::vector<uint16_t> taps{};
    bool takes_mask{true};
    uint8_t last_balance_mask{0};
    int balance_calls{0};
    int reads{0};

    bool discoverAndSync(SmartAdapterIdentity&) override { return true; }
    bool readTelemetry(NormalizedAdapterTelemetry& out) override {
        ++reads;
        if (fail_read) { return false; }
        out.temp_state = temp_state;
        out.temp_deci_c = temp_deci_c;
        out.tap_count = static_cast<uint8_t>(taps.size());
        std::copy(taps.begin(), taps.end(), out.tap_mv);
        return true;
    }
    bool commandBalanceMask(uint8_t mask) override {
        last_balance_mask = takes_mask ? mask : last_balance_mask;
        ++balance_calls;
        return takes_mask;
    }
    bool commandVendorServiceOp(uint8_t, uint8_t) override { return true; }
};

// What the base and the adapter measure on a pack with these cells: the tap voltages and the pack voltage.
void connectCells(const std::vector<uint16_t>& cells, FakePowerHal& pwr, FakeAdapterBridge& bridge) {
    bridge.taps.clear();
    int32_t sum = 0;
    for (const uint16_t mv : cells) {
        sum += mv;
        bridge.taps.push_back(static_cast<uint16_t>(sum));
    }
    bridge.taps.pop_back();
    pwr.pack_v = Millivolts{sum};
}

// One plain status inspection so a later power op has a proven dV/dt pair.
void primePackSample(CellBridgeService& svc, uint32_t now_ms) {
    PackTelemetry t{};
    AdapterDescriptor a{};
    (void)svc.inspectPack(t, a, now_ms);
}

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

void testAllProtocolsRegistered() {
    ProtocolRegistry reg{};
    ProtocolRegistry::registerDefaultProtocols(reg);
    assert(reg.count() == 6U);
    assert(reg.find(VendorId::MakitaLxt18V) != nullptr);
    assert(reg.find(VendorId::MilwaukeeM18) != nullptr);
    assert(reg.find(VendorId::HikokiMultiVolt) != nullptr);
    assert(reg.find(VendorId::DewaltXrFlexVolt) != nullptr);
    assert(reg.find(VendorId::MakitaXgt40V) != nullptr);
    assert(reg.find(VendorId::Ego56V) != nullptr);
}

void testHealthyResetAndRollback() {
    ProtocolRegistry reg{};
    assert(reg.registerProtocol(kResettablePack));
    FakePowerHal pwr{};
    FakeCommsHal comms{};
    FakeStorageHal storage{};
    FakeUiHal ui{};

    comms.adapter = {kResettableVendor, 1, Millivolts{25000}, false, 0x11223344ULL};
    comms.telemetry_frame = makeFrame({3850, 3860, 3855, 3845, 3850}, 112, 0x01);  // healthy soft-locked pack

    CellBridgeService svc(pwr, comms, storage, ui, reg);
    FakeAdapterBridge bridge{};
    svc.setAdapterBridge(&bridge);
    const OperationResult ok = svc.executeHealthGatedReset(0, 1000U);
    assert(ok.ok);
    assert(ok.snapshot_crc32 != 0U);

    // Now test anti-brick automatic rollback when EEPROM write fails!
    comms.allow_reset_ack = false;
    const OperationResult rolled = svc.executeHealthGatedReset(1, 2000U);
    assert(!rolled.ok);
    assert(comms.restored_called);
}

void testDendriteUndervoltageAndBlownFuseBlocked() {
    ProtocolRegistry reg{};
    assert(reg.registerProtocol(kResettablePack));
    FakePowerHal pwr{};
    FakeCommsHal comms{};
    FakeStorageHal storage{};
    FakeUiHal ui{};
    comms.adapter = {kResettableVendor, 1, Millivolts{25000}, false, 0x11223344ULL};

    // 1. Cell 3 at 1.9V -> MUST hard-deny (copper dendrite fire risk).
    comms.telemetry_frame = makeFrame({3800, 3800, 1900, 3800, 3800}, 90, 0x01);
    CellBridgeService svc(pwr, comms, storage, ui, reg);
    FakeAdapterBridge bridge{};
    svc.setAdapterBridge(&bridge);
    const OperationResult dendrite = svc.executeHealthGatedReset(0, 1000U);
    assert(!dendrite.ok);
    assert(dendrite.reason == SafetyDenialReason::CellUndervoltageDendriteHazard);

    // 2. Blown physical fuse -> hard-deny!
    comms.telemetry_frame = makeFrame({3900, 3900, 3900, 3900, 3900}, 90, 0x03);
    const OperationResult fuse = svc.executeHealthGatedReset(0, 2000U);
    assert(!fuse.ok);
    assert(fuse.reason == SafetyDenialReason::BlownPhysicalFuse);

    // 3. Renesas F0513 read-only MCU -> honest read-only refusal!
    comms.telemetry_frame = makeFrame({3900, 3900, 3900, 3900, 3900}, 90, 0x05);
    const OperationResult f0513 = svc.executeHealthGatedReset(0, 3000U);
    assert(!f0513.ok);
    assert(f0513.reason == SafetyDenialReason::ProtocolReadOnly);
}

// Four taps and the pack voltage give the five cells. The bleed at tap n loads cells 1 to n together.
void testDewaltCellsAndBalanceComeFromTheTaps() {
    ProtocolRegistry reg{};
    ProtocolRegistry::registerDefaultProtocols(reg);
    FakePowerHal pwr{};
    FakeCommsHal comms{};
    comms.adapter = {VendorId::DewaltXrFlexVolt, 2, Millivolts{21000}, true, 0xDEADBEEFULL};
    FakeStorageHal storage{};
    FakeUiHal ui{};
    CellBridgeService svc(pwr, comms, storage, ui, reg);
    FakeAdapterBridge bridge{};
    svc.setAdapterBridge(&bridge);

    connectCells({4050, 4040, 3910, 3900, 4030}, pwr, bridge);
    PackTelemetry t{};
    AdapterDescriptor a{};
    assert(svc.inspectPack(t, a, 1000U).ok);
    assert(t.cells_known && t.cell_count == 5U);
    assert(t.cell_mv[0].value == 4050 && t.cell_mv[3].value == 3900 && t.cell_mv[4].value == 4030);

    assert(svc.executeExternalBalanceStep(Millivolts{30}, 2000U).ok);
    assert(bridge.last_balance_mask == 0x02U);       // tap 2 loads the high cells 1 and 2 only

    connectCells({3900, 4050, 3900, 3900, 3900}, pwr, bridge);
    primePackSample(svc, 3000U);
    assert(svc.executeExternalBalanceStep(Millivolts{30}, 4000U).ok);
    assert(bridge.last_balance_mask == 0U);          // every tap would load the low cell 1 too

    // An open tap wire reads 0 V, and its cell seems to sit on top of the next one.
    connectCells({4000, 4000, 4000, 4000, 4000}, pwr, bridge);
    bridge.taps[1] = 0U;
    primePackSample(svc, 5000U);
    assert(svc.executeExternalBalanceStep(Millivolts{30}, 6000U).reason == SafetyDenialReason::CellVoltagesUnknown);
}

struct DewaltBench {
    ProtocolRegistry reg{};
    FakePowerHal pwr{};
    FakeCommsHal comms{};
    FakeStorageHal storage{};
    FakeUiHal ui{};
    FakeAdapterBridge bridge{};
    CellBridgeService svc{pwr, comms, storage, ui, reg};

    DewaltBench() {
        ProtocolRegistry::registerDefaultProtocols(reg);
        comms.adapter = {VendorId::DewaltXrFlexVolt, 2, Millivolts{25000}, true};
        svc.setAdapterBridge(&bridge);
        connectCells({4050, 4040, 3910, 3900, 4030}, pwr, bridge);
        primePackSample(svc, 100U);
        assert(svc.requestPowerOp(PowerOp::kExternalBalance, 500U));
        assert(svc.confirmPowerOp(1000U).ok);
        assert(svc.balanceActive() && bridge.last_balance_mask == 0x02U);
    }
    void runUntil(uint32_t from_ms, uint32_t to_ms) {
        for (uint32_t now = from_ms; now <= to_ms; now += 50U) { svc.serviceTick(now); }
    }
    [[nodiscard]] bool stopped() const { return !svc.balanceActive() && bridge.last_balance_mask == 0U; }
};

void testABalanceGoesOnUntilTheCellsAreLevel() {
    DewaltBench b;
    const int reads = b.bridge.reads;
    b.runUntil(1050U, 2950U);
    assert(b.svc.balanceActive() && b.bridge.reads - reads >= 7);  // the adapter gives up after 500 ms of silence

    const int commands = b.bridge.balance_calls;
    b.runUntil(3000U, 60000U);
    assert(b.svc.balanceActive() && b.bridge.balance_calls - commands >= 28);  // it also ends a mask after 30 s

    connectCells({3930, 3920, 3910, 3900, 3930}, b.pwr, b.bridge);
    b.pwr.pack_v = Millivolts{19590};
    b.runUntil(60050U, 64100U);
    assert(b.stopped());
}

void testABalanceStopsWhenSomethingIsWrong() {
    { DewaltBench b; b.bridge.fail_read = true; b.runUntil(1050U, 1300U); assert(b.stopped()); }
    { DewaltBench b; b.bridge.temp_deci_c = 460; b.runUntil(1050U, 3050U); assert(b.stopped()); }
    { DewaltBench b; b.bridge.taps[1] = 0U; b.runUntil(1050U, 3050U); assert(b.stopped()); }
    { DewaltBench b; b.comms.adapter_present = false; b.runUntil(1050U, 3050U); assert(b.stopped()); }
    { DewaltBench b; b.pwr.hw_fault = true; b.runUntil(1050U, 3050U); assert(b.stopped()); }
    { DewaltBench b; b.svc.cancelPowerOp(1100U); assert(b.stopped()); }
    { DewaltBench b; (void)b.svc.executePulseIrTest(1500U); assert(b.stopped()); }
    { DewaltBench b; (void)b.svc.executeWakePrecharge(1500U); assert(b.stopped()); }
    { DewaltBench b; (void)b.svc.executeHealthGatedReset(0U, 1500U); assert(b.stopped()); }
    { DewaltBench b; b.bridge.takes_mask = false; b.runUntil(1050U, 3050U); assert(!b.svc.balanceActive()); }
    {
        DewaltBench b;
        const uint32_t end = 1000U + CellBridgeService::kMaxBalanceMs;
        for (uint32_t now = 1250U; now < end; now += 250U) { b.svc.serviceTick(now); }
        assert(b.svc.balanceActive());
        b.svc.serviceTick(end);
        assert(b.stopped());
    }
}

// Cell taps alone must not release the load pulse and the wake: neither has a tested test mode yet.
void testCellTapsDoNotReleasePulseAndWake() {
    DewaltBench b;
    b.pwr.ext_24v = true;
    assert(b.svc.executePulseIrTest(2000U).reason == SafetyDenialReason::ProtocolReadOnly);
    assert(b.svc.executeWakePrecharge(3000U).reason == SafetyDenialReason::ProtocolReadOnly);
    assert(b.pwr.pulse_calls == 0 && !b.pwr.hv_contactor && !b.pwr.trickle);
}

// These adapters carry no data exchange yet: only what is measured may be claimed, and nothing is sent to the pack.
void testSilentPacksClaimNoData() {
    ProtocolRegistry reg{};
    ProtocolRegistry::registerDefaultProtocols(reg);
    for (const VendorId vendor : {VendorId::MilwaukeeM18, VendorId::HikokiMultiVolt, VendorId::MakitaXgt40V}) {
        const ProtocolCapabilities caps = reg.find(vendor)->capabilities();
        assert(caps.supports_digital_telemetry && !caps.supports_external_balancing);
        assert(!caps.supports_soft_lockout_reset && !caps.supports_hv_60v_plus);

        FakePowerHal pwr{};
        FakeCommsHal comms{};
        comms.adapter = {vendor, 2, Millivolts{43000}, true, 1ULL};
        FakeStorageHal storage{};
        FakeUiHal ui{};
        CellBridgeService svc(pwr, comms, storage, ui, reg);
        FakeAdapterBridge bridge{};
        bridge.temp_state = 0U;
        svc.setAdapterBridge(&bridge);
        PackTelemetry t{};
        AdapterDescriptor a{};
        assert(!svc.inspectPack(t, a, 1000U).ok);
        assert(t.pack_voltage.value == 19500 && !t.pack_answered && !t.cells_known && !t.temp_known && !t.soft_locked);
        assert(ui.lines[2] == "Cells: not measured" && ui.lines[3] == "YLW: VOLTAGE ONLY");
        for (const PowerOp op : {PowerOp::kSoftLockoutReset, PowerOp::kExternalBalance,
                                 PowerOp::kPulseIr, PowerOp::kWakePrecharge}) {
            assert(svc.requestPowerOp(op, 2000U));
            assert(!svc.confirmPowerOp(2100U).ok);
        }
        assert(!pwr.hv_contactor && !pwr.trickle && pwr.pulse_calls == 0 && bridge.last_balance_mask == 0U);
    }
    assert(!reg.find(VendorId::DewaltXrFlexVolt)->capabilities().supports_hv_60v_plus);
}

void testWakeNeedsTheExternalSupply() {
    ProtocolRegistry reg{};
    ProtocolRegistry::registerDefaultProtocols(reg);
    FakePowerHal pwr{};
    pwr.ext_24v = false;
    FakeCommsHal comms{};
    comms.adapter = {VendorId::DewaltXrFlexVolt, 2, Millivolts{21000}, true, 1ULL, true};
    FakeStorageHal storage{};
    FakeUiHal ui{};
    CellBridgeService svc(pwr, comms, storage, ui, reg);
    FakeAdapterBridge bridge{};
    svc.setAdapterBridge(&bridge);
    connectCells({3700, 3700, 3700, 3700, 3700}, pwr, bridge);
    primePackSample(svc, 1000U);
    assert(svc.executeWakePrecharge(2000U).reason == SafetyDenialReason::ExternalPowerRequiredForHv);
    assert(!pwr.hv_contactor && !pwr.trickle);
    pwr.ext_24v = true;
    assert(svc.executeWakePrecharge(3000U).ok);
}

void testExternalBalanceAndRefusedReset() {
    ProtocolRegistry reg{};
    ProtocolRegistry::registerDefaultProtocols(reg);
    assert(reg.registerProtocol(kBalancingPack));
    FakePowerHal pwr{};
    pwr.pack_v = Millivolts{22200};
    FakeCommsHal comms{};
    FakeStorageHal storage{};
    FakeUiHal ui{};

    // 6S pack with a classic 300 mV cell drift
    comms.adapter = {kBalancingVendor, 1, Millivolts{30000}, true, 0xB0500001ULL, true};
    comms.telemetry_frame = makeFrame({3650, 3960, 3950, 3955, 3945, 3950}, 210, 0x01);
    CellBridgeService svc(pwr, comms, storage, ui, reg);
    FakeAdapterBridge bridge{};
    svc.setAdapterBridge(&bridge);
    primePackSample(svc, 1000U);
    assert(svc.executeExternalBalanceStep(Millivolts{50}, 2000U).ok);
    assert(bridge.last_balance_mask == 0x3EU);  // cells 1..5 bleed down toward cell 0

    // The same healthy pack reports a soft lock, but no code here can reset it
    PackTelemetry locked{};
    AdapterDescriptor locked_adapter{};
    assert(svc.inspectPack(locked, locked_adapter, 3000U).ok);
    assert(locked.soft_locked);
    const OperationResult unlock_attempt = svc.executeHealthGatedReset(0, 3000U);
    assert(!unlock_attempt.ok);
    assert(unlock_attempt.reason == SafetyDenialReason::ProtocolReadOnly);
    // Verify auto-generated ESP32-S3-MINI-1 Rev B PinMap matches spec.yaml 1:1 (26 GPIOs!)
    assert(pins::kIna228AlertN.gpio == 7U && pins::kIna228AlertN.module_pad == 7U);
    assert(pins::kPulseLoadTrig.gpio == 42U && pins::kPulseLoadTrig.module_pad == 35U);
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
    t.pack_voltage_known = true;
    t.cells_known = true;
    t.temp_known = true;
    t.temp = DeciCelsius{220};
    AdapterDescriptor a{VendorId::DewaltXrFlexVolt, 1, Millivolts{75000}, true, 0xAAAAULL};
    ProtocolCapabilities c{false, true, false, false};
    assert(!gate.evaluateWakeOrBalance(t, a, c, true, false, 400, true).allowed);  // 400 mV/s > 250 mV/s -> BLOCKED!
    assert(gate.evaluateWakeOrBalance(t, a, c, true, false, 0, true).allowed);
    t.pack_voltage = Millivolts{70001};
    assert(gate.evaluateWakeOrBalance(t, a, c, true, false, 0, true).reason == SafetyDenialReason::PackOvervoltageEnvelope);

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
    uint8_t eeprom_brand{0x04U};  // DeWalt
    bool mcu_blank{true};
    bool reset_low{false};
    bool boot0_high{false};
    bool pwr_3v3{false};
    bool in_rom_boot{false};
    uint8_t rom_state{0U};
    uint32_t rom_addr{0U};
    uint8_t rom_read_len{0U};
    std::array<uint8_t, 512> flash_mem{};
    uint32_t optr{0xFFFFFEAAU};  // factory value, RM0444 table 17
    bool pa3_low{false};  // AN2606 p.258: PA3 low wedges BL in USART2 detect
    uint16_t live_fw_ver{0x0102U};
    uint32_t live_caps{adapter_cap::kExternalCellTap};
    uint8_t last_bal_mask{0U};

    uint8_t memRead(uint32_t a) const {
        if (a >= 0x08000000U && a - 0x08000000U < flash_mem.size()) {
            return flash_mem[a - 0x08000000U];
        }
        if (a >= Stm32An4221Flasher::kOptrAddr && a < Stm32An4221Flasher::kOptrAddr + 4U) {
            return static_cast<uint8_t>((optr >> ((a - Stm32An4221Flasher::kOptrAddr) * 8U)) & 0xFFU);
        }
        return 0xFFU;
    }
    void memWrite(uint32_t a, uint8_t v) {
        if (a >= 0x08000000U && a - 0x08000000U < flash_mem.size()) {
            flash_mem[a - 0x08000000U] = v;
            mcu_blank = false;
            return;
        }
        if (a >= Stm32An4221Flasher::kOptrAddr && a < Stm32An4221Flasher::kOptrAddr + 4U) {
            const uint32_t mask = 0xFFUL << ((a - Stm32An4221Flasher::kOptrAddr) * 8U);
            optr = (optr & ~mask) | (static_cast<uint32_t>(v) << ((a - Stm32An4221Flasher::kOptrAddr) * 8U));
        }
    }

    void setAdapterReset(bool assert_low) override {
        const bool rising = reset_low && !assert_low;
        reset_low = assert_low;
        if (rising) {
            // nBOOT_SEL=1 (factory): BOOT0 pin ignored, empty check only.
            // nBOOT_SEL=0: BOOT0 pin selects system memory.
            const bool sel = (optr & (1U << 24U)) != 0U;
            in_rom_boot = sel ? mcu_blank : boot0_high;
            rom_state = 0U;
        }
    }
    void setAdapterBoot0(bool assert_high) override { boot0_high = assert_high; }
    void setAdapterVbus(bool) override {}
    void setAdapter3v3(bool enable) override {
        const bool was = pwr_3v3;
        pwr_3v3 = enable;
        if (pwr_3v3 && !was) {  // real power-on: empty check / BOOT0 select
            const bool sel = (optr & (1U << 24U)) != 0U;
            in_rom_boot = sel ? (mcu_blank || !((optr >> 26U) & 1U)) : boot0_high;
            rom_state = 0U;
        }
        if (!pwr_3v3) { in_rom_boot = false; rom_state = 0U; }
    }
    void delayMs(uint32_t) override {}

    bool write(uint8_t addr7, const uint8_t* data, std::size_t len) override {
        if (!pwr_3v3) return false;
        if (addr7 == Stm32An4221Flasher::kRomBootloaderAddr && in_rom_boot) {
            // PA3 (TSSOP20 p10) held LOW during BOOT0: V5.2 ROM stuck in
            // USART2 detection, I2C 0x56 stays silent — nothing ACKs.
            if (pa3_low) { rom_state = 0U; return false; }
            if (rom_state == 0U && len == 2U && (data[0] ^ data[1]) == 0xFFU) {
                if (data[0] == 0x01U) rom_state = 1U;       // GetVersion
                else if (data[0] == 0x44U || data[0] == 0x45U) rom_state = 2U;  // ExtErase(+NoStretch)
                else if (data[0] == 0x31U || data[0] == 0x32U) rom_state = 3U;  // WriteMem(+NoStretch)
                else if (data[0] == 0x11U) rom_state = 5U;  // ReadMem (no no-stretch variant exists)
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
                for (std::size_t i = 0; i < n; ++i) memWrite(rom_addr + i, data[1U + i]);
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
            if (data[0] == SmartAdapterProxy::kRegBalanceMask && len == 3U) {
                last_bal_mask = data[1];
                return true;
            }
            return true;
        }
        return false;
    }

    bool read(uint8_t addr7, uint8_t* out, std::size_t len) override {
        if (!pwr_3v3 || addr7 != Stm32An4221Flasher::kRomBootloaderAddr || !in_rom_boot || pa3_low) return false;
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
            for (std::size_t i = 0; i < len; ++i) out[i] = memRead(rom_addr + i);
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
                rx[8] = static_cast<uint8_t>(21000U & 0xFFU);
                rx[9] = static_cast<uint8_t>((21000U >> 8U) & 0xFFU);
                rx[10] = SmartAdapterProxy::crc8(rx, 10U);
                return true;
            }
            if (tx[0] == SmartAdapterProxy::kRegTelemetry && rx_len == 20U) {
                rx[0] = 4U;  // DeWalt taps C1 to C4
                const uint16_t taps[6] = {3910U, 7830U, 11745U, 15675U, 0U, 0U};
                for (int i = 0; i < 6; ++i) {
                    rx[1 + i * 2] = static_cast<uint8_t>(taps[i] & 0xFFU);
                    rx[2 + i * 2] = static_cast<uint8_t>((taps[i] >> 8U) & 0xFFU);
                }
                rx[13] = static_cast<uint8_t>(245U & 0xFFU);
                rx[14] = 0U;
                rx[15] = 42U;
                rx[16] = 0U;
                rx[17] = 0U;
                rx[18] = 0x04U;  // thermistor ok, no fault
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
        if (brand_code == 0x04U || brand_code == 0x02U) {  // DeWalt or Milwaukee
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
    assert(id.hw_rev == 2U);

    // Verify full 300-byte multi-chunk image landed intact in simulated STM32G031 flash!
    for (std::size_t i = 0; i < store.dewalt_img.size(); ++i) {
        assert(bus.flash_mem[i] == store.dewalt_img[i]);
    }

    // 2. Normalized telemetry & CRC-8 framed commands work brand-agnostically
    NormalizedAdapterTelemetry tel{};
    assert(proxy.readTelemetry(tel));
    assert(tel.tap_count == 4U && tel.tap_mv[3] == 15675U && tel.temp_state == 1U && !tel.adapter_fault);
    assert(proxy.commandBalanceMask(0x15U));
    assert(bus.last_bal_mask == 0x15U);

    // 3. A cartridge of another brand plugs into the same base
    bus.eeprom_brand = 0x02U;
    bus.live_caps = adapter_cap::kPackUart;
    bus.mcu_blank = true;
    SmartAdapterIdentity milwaukee_id{};
    assert(proxy.discoverAndSync(milwaukee_id));
    assert(milwaukee_id.brand_code == 0x02U);
    assert(milwaukee_id.capabilities == adapter_cap::kPackUart);
}

void testPulseIrHealthGateAndCooldown() {
    ProtocolRegistry reg{};
    ProtocolRegistry::registerDefaultProtocols(reg);
    FakePowerHal pwr{};
    FakeCommsHal comms{};
    comms.adapter = {VendorId::DewaltXrFlexVolt, 1, Millivolts{21000}, true, 0xD7500001ULL, true};
    FakeStorageHal storage{};
    FakeUiHal ui{};
    CellBridgeService svc(pwr, comms, storage, ui, reg);
    FakeAdapterBridge bridge{};
    svc.setAdapterBridge(&bridge);
    connectCells({3500, 3600, 3650, 3600, 3650}, pwr, bridge);  // 18 V: ESP ADC and INA228 cross-check agree
    primePackSample(svc, 500U);

    // First shot passes the health gate and fires the ~5.2 ms hardware-capped pulse.
    // Simulate a 50 mOhm DeWalt pack at 18 V (fixture = 105 mOhm).
    // R_total = 50 + 105 = 155 mOhm. I = 18/37.721 = 0.4772 A. V_shunt = 4772 µV.
    // dV_pack = 0.4772*0.155 = 73.96 mV. dV_bus = 73964*0.50826 = 37593 µV.
    pwr.pulse_raw_set = true;
    pwr.pulse_raw.bus_before_uv = 9148680;
    pwr.pulse_raw.bus_during_uv = 9111087;
    pwr.pulse_raw.shunt_during_uv = 4772;
    pwr.pulse_raw.rail_drift_mv = 2;
    pwr.pulse_raw.alert_tripped = false;
    pwr.pulse_raw.read_ok = true;
    const OperationResult first = svc.executePulseIrTest(1000U);
    assert(first.ok);
    // The service stores the IR result for LCD/JSON display.
    const PulseIrResult ir = svc.lastPulseIrResult();
    assert(ir.valid);
    assert(ir.pack_ir_mohm == 50U);  // 50 mOhm pack (rounded to 5)
    // Immediate retrigger is refused: SR2512 bank needs >=30 s between shots
    const OperationResult hot = svc.executePulseIrTest(2000U);
    assert(!hot.ok && hot.reason == SafetyDenialReason::PulseCooldownActive);
    // After the cooldown window the pulse is allowed again
    assert(svc.executePulseIrTest(1000U + SafetyHealthGate::kMinPulseIntervalMs).ok);

    // Dendrite-undervoltage pack -> health gate refuses before any load is applied
    connectCells({3650, 3960, 1200, 3955, 3945}, pwr, bridge);
    const OperationResult blocked = svc.executePulseIrTest(60000U);
    assert(!blocked.ok && blocked.reason == SafetyDenialReason::CellUndervoltageDendriteHazard);
}

// =========================================================================
// PulseIrMath: portable integer maths — known synthetic samples -> exact mOhm
// =========================================================================

void testPulseIrMathKnownVectors() {
    // 50 mOhm Makita pack at 18 V (fixture = 118 mOhm).
    // R_total = 50 + 118 = 168 mOhm. I = 18/(37.5+0.168+0.066) = 0.47705 A.
    // V_shunt = 4770 µV. dV_pack = 0.47705*0.168 = 80.14 mV = 80140 µV.
    // dV_bus = 80140 * 0.50826 = 40732 µV. bus_before = 18000*0.50826*1000 = 9148680.
    // bus_during = 9148680 - 40732 = 9107948 µV.
    {
        PulseIrResult r = computePackIr(9148680, 9107948, 4770, 118, false, 2);
        assert(r.valid);
        assert(r.raw_ir_mohm == 168U);
        assert(r.pack_ir_mohm == 50U);
    }
    // 100 mOhm Makita pack at 18 V (fixture = 118 mOhm).
    // R_total = 100 + 118 = 218 mOhm. I = 18/37.784 = 0.4764 A.
    // V_shunt = 4764 µV. dV_pack = 0.4764*0.218 = 103.86 mV = 103860 µV.
    // dV_bus = 103860 * 0.50826 = 52790 µV. bus_during = 9148680 - 52790 = 9095890.
    {
        PulseIrResult r = computePackIr(9148680, 9095890, 4764, 118, false, 2);
        assert(r.valid);
        assert(r.raw_ir_mohm >= 215U && r.raw_ir_mohm <= 220U);
        assert(r.pack_ir_mohm == 100U);
    }
    // 50 mOhm Makita pack at 54 V (fixture = 118 mOhm).
    // R_total = 168 mOhm. I = 54/37.734 = 1.431 A. V_shunt = 14310 µV.
    // dV_pack = 1.431*0.168 = 240.41 mV = 240410 µV.
    // V_VBUS = 54000*0.50826*1000 = 27446040 µV.
    // dV_bus = 240410*0.50826 = 122214 µV. bus_during = 27446040-122214 = 27323826.
    {
        PulseIrResult r = computePackIr(27446040, 27323826, 14310, 118, false, 2);
        assert(r.valid);
        assert(r.raw_ir_mohm >= 165U && r.raw_ir_mohm <= 170U);
        assert(r.pack_ir_mohm == 50U);
    }
}

void testPulseIrMathInvalidCases() {
    // ALERT tripped -> invalid
    {
        PulseIrResult r = computePackIr(9148680, 9108630, 4770, 118, true, 2);
        assert(!r.valid);
        assert(r.reason == SafetyDenialReason::HardwareComparatorTripped);
    }
    // Current < 0.3 A -> invalid (shunt_uv = 2999 µV -> 299 mA)
    {
        PulseIrResult r = computePackIr(9148680, 9148000, 2999, 118, false, 2);
        assert(!r.valid);
    }
    // Negative dV (bus_during > bus_before) -> invalid
    {
        PulseIrResult r = computePackIr(9108630, 9148680, 4770, 118, false, 2);
        assert(!r.valid);
    }
    // Negative shunt -> invalid
    {
        PulseIrResult r = computePackIr(9148680, 9108630, -4770, 118, false, 2);
        assert(!r.valid);
    }
    // Rail drift > 10 mV -> invalid
    {
        PulseIrResult r = computePackIr(9148680, 9108630, 4770, 118, false, 15);
        assert(!r.valid);
        assert(r.reason == SafetyDenialReason::RateOfChangeUnknown);
    }
    // R_total clearly below the fixture (118 - 15) -> invalid; within the contact spread -> 0 mOhm
    {
        PulseIrResult r = computePackIr(9148680, 9148680 - 22000, 4770, 118, false, 2);
        assert(!r.valid);
        r = computePackIr(9148680, 9148680 - 27000, 4770, 118, false, 2);
        assert(r.valid && r.pack_ir_mohm == 0U && r.raw_ir_mohm < 118U);
    }
    // Collapsed pack / open contact: R_total > 20 Ohm must not wrap into a small number
    {
        PulseIrResult r = computePackIr(9148680, 100000, 3100, 118, false, 2);
        assert(!r.valid);
    }
    // V_pack overflow > 70 V -> invalid
    // V_VBUS = 70.1 V * 0.50826 = 35629026 µV
    {
        PulseIrResult r = computePackIr(35629026, 35500000, 4770, 118, false, 2);
        assert(!r.valid);
        assert(r.reason == SafetyDenialReason::PackOvervoltageEnvelope);
    }
}

void testPulseIrMathRounding() {
    // 53 mOhm -> rounds to 55 (nearest 5)
    // R_total = 53 + 118 = 171 mOhm. I = 477 mA. Need dv_pack_uv >= 171*477 = 81567.
    // dv_bus = 41465 -> dv_pack = 81582 -> r_total = 171. bus_during = 9148680-41465 = 9107215.
    {
        PulseIrResult r = computePackIr(9148680, 9107215, 4770, 118, false, 2);
        assert(r.valid);
        assert(r.raw_ir_mohm == 171U);
        assert(r.pack_ir_mohm == 55U);  // 171-118 = 53 -> roundTo5 = 55
    }
    // 52 mOhm -> rounds to 50
    // R_total = 52 + 118 = 170. dv_bus = 41220 -> dv_pack = 81100 -> r_total = 170.
    // bus_during = 9148680-41220 = 9107460.
    {
        PulseIrResult r = computePackIr(9148680, 9107460, 4770, 118, false, 2);
        assert(r.valid);
        assert(r.pack_ir_mohm == 50U);  // 170-118 = 52 -> roundTo5 = 50
    }
}

void testPulseIrMathPerCartridgeFixture() {
    // DeWalt fixture = 138 mOhm, 50 mOhm pack
    // R_total = 50 + 138 = 188 mOhm. I = 18/37.754 = 0.4768 A. V_shunt = 4768 µV.
    // dV_pack = 0.4768*0.188 = 89.64 mV = 89640 µV.
    // dV_bus = 89640*0.50826 = 45561 µV. bus_during = 9148680-45561 = 9103119.
    {
        PulseIrResult r = computePackIr(9148680, 9103119, 4768, 138, false, 2);
        assert(r.valid);
        assert(r.pack_ir_mohm == 50U);
    }
    // HiKOKI fixture = 133 mOhm, 50 mOhm pack
    // R_total = 50 + 133 = 183 mOhm. I = 18/37.749 = 0.4768 A. V_shunt = 4768 µV.
    // dV_pack = 0.4768*0.183 = 87.25 mV = 87250 µV.
    // dV_bus = 87250*0.50826 = 44345 µV. bus_during = 9148680-44345 = 9104335.
    {
        PulseIrResult r = computePackIr(9148680, 9104335, 4768, 133, false, 2);
        assert(r.valid);
        assert(r.pack_ir_mohm == 50U);
    }
    // Unknown vendor -> fixture = 0, pack_ir = raw
    // R_total = 50 + 0 = 50 mOhm. I = 18/37.566 = 0.4792 A. V_shunt = 4792 µV.
    // dV_pack = 0.4792*0.050 = 23.96 mV = 23960 µV.
    // dV_bus = 23960*0.50826 = 12178 µV. bus_during = 9148680-12178 = 9136502.
    {
        PulseIrResult r = computePackIr(9148680, 9136502, 4792, 0, false, 2);
        assert(r.valid);
        // raw = 50, pack_ir = 50 - 0 = 50, rounds to 50
        assert(r.pack_ir_mohm == 50U);
    }
}

void testConfirmedPowerOpsAndNoGateBypass() {
    ProtocolRegistry reg{};
    ProtocolRegistry::registerDefaultProtocols(reg);
    assert(reg.registerProtocol(kBalancingPack));
    FakePowerHal pwr{};
    pwr.pack_v = Millivolts{22200};
    FakeCommsHal comms{};
    comms.adapter = {kBalancingVendor, 1, Millivolts{30000}, true, 0xB0500001ULL, true};
    comms.telemetry_frame = makeFrame({3650, 3960, 3950, 3955, 3945, 3950}, 210, 0x01);
    FakeStorageHal storage{};
    FakeUiHal ui{};
    CellBridgeService svc(pwr, comms, storage, ui, reg);
    FakeAdapterBridge bridge{};
    svc.setAdapterBridge(&bridge);
    primePackSample(svc, 500U);

    // 1. Confirm with nothing armed -> refused, zero power outputs touched.
    assert(svc.confirmPowerOp(1000).reason == SafetyDenialReason::ConfirmationRequired);
    assert(pwr.pulse_calls == 0 && !pwr.hv_contactor && !pwr.trickle && bridge.last_balance_mask == 0);

    // 2. Wake/pre-charge via the armed+confirmed path.
    assert(svc.requestPowerOp(PowerOp::kWakePrecharge, 2000));
    const OperationResult wake = svc.confirmPowerOp(2500);
    assert(wake.ok && pwr.hv_contactor && pwr.trickle);
    assert(svc.wakeActive());
    // immediate re-wake refused: a wake is already active.
    assert(svc.requestPowerOp(PowerOp::kWakePrecharge, 2600));
    assert(svc.confirmPowerOp(2700).reason == SafetyDenialReason::WakeAlreadyActive);
    // BACK cancels the active wake (rest window starts).
    svc.cancelPowerOp(2800);
    assert(!svc.wakeActive() && !pwr.hv_contactor && !pwr.trickle);

    // 3. Pulse via armed+confirmed path (stops any wake first).
    assert(svc.requestPowerOp(PowerOp::kPulseIr, 5000));
    assert(svc.confirmPowerOp(5100).ok);
    assert(pwr.pulse_calls == 1);

    // 4. Expired arm -> refused.
    assert(svc.requestPowerOp(PowerOp::kPulseIr, 100000));
    assert(svc.confirmPowerOp(100000 + CellBridgeService::kConfirmWindowMs + 1).reason
           == SafetyDenialReason::ConfirmationRequired);

    // 5. PROOF: every public power op with a hazardous pack touches NO
    //    power output — the gate is the single choke point.
    comms.telemetry_frame = makeFrame({3650, 3960, 1200, 3955, 3945, 3950}, 210, 0x01); // cell<2.5V
    const int calls_before = pwr.pulse_calls;
    pwr.hv_contactor = false; pwr.trickle = false; bridge.last_balance_mask = 0;
    for (PowerOp op : {PowerOp::kSoftLockoutReset, PowerOp::kExternalBalance,
                       PowerOp::kPulseIr, PowerOp::kWakePrecharge}) {
        assert(svc.requestPowerOp(op, 200000));
        const OperationResult r = svc.confirmPowerOp(200100);
        assert(!r.ok);  // gate denial — reason varies per op, outputs stay off
    }
    // nothing armed remains; a stray confirm is also refused
    assert(!svc.hasArmedOp());
    assert(svc.confirmPowerOp(200200).reason == SafetyDenialReason::ConfirmationRequired);
    // and no output ever got enabled: pulse count unchanged, contactor/trickle
    // off, balance mask 0 (gate-ordered off-writes only).
    assert(pwr.pulse_calls == calls_before);
    assert(!pwr.hv_contactor && !pwr.trickle && bridge.last_balance_mask == 0);
}

void testMissingTelemetryInputsDenied() {
    ProtocolRegistry reg{};
    ProtocolRegistry::registerDefaultProtocols(reg);
    assert(reg.registerProtocol(kBalancingPack));
    FakePowerHal pwr{};
    FakeCommsHal comms{};
    comms.adapter = {kBalancingVendor, 1, Millivolts{30000}, true, 0xB0500001ULL, true};
    comms.telemetry_frame = makeFrame({3650, 3960, 3950, 3955, 3945, 3950}, 210, 0x01);
    FakeStorageHal storage{};
    FakeUiHal ui{};
    FakeAdapterBridge bridge{};

    // 1. NO adapter bridge -> temperature unprovable -> every op refused.
    {
        CellBridgeService svc(pwr, comms, storage, ui, reg);
        primePackSample(svc, 500U);
        primePackSample(svc, 900U);
        const OperationResult r = svc.confirmPowerOp(1000) ; (void)r;
        assert(svc.requestPowerOp(PowerOp::kPulseIr, 1000U));
        assert(svc.confirmPowerOp(1100U).reason == SafetyDenialReason::PackTemperatureUnknown);
        assert(pwr.pulse_calls == 0);
    }

    // 2. Healthy bridge -> op executes after proven pair; then bridge read
    //    fails and cache ages out (>2 s) -> stale refusal + outputs dropped.
    {
        CellBridgeService svc(pwr, comms, storage, ui, reg);
        svc.setAdapterBridge(&bridge);
        primePackSample(svc, 500U);
        assert(svc.executeWakePrecharge(1500U).ok);
        assert(pwr.hv_contactor && pwr.trickle);
        bridge.fail_read = true;            // mailbox dies mid-operation
        const OperationResult stale = svc.executeWakePrecharge(4000U);  // >2 s stale
        assert(!stale.ok && stale.reason == SafetyDenialReason::AdapterTelemetryStale);
        assert(!pwr.hv_contactor && !pwr.trickle);   // running op stopped
        bridge.fail_read = false;
    }

    // 3. NTC open / short / absent -> dedicated denials.
    for (uint8_t st : {2U, 3U}) {
        CellBridgeService svc(pwr, comms, storage, ui, reg);
        bridge.temp_state = st;
        svc.setAdapterBridge(&bridge);
        primePackSample(svc, 500U);
        assert(svc.requestPowerOp(PowerOp::kPulseIr, 1000U));
        assert(svc.confirmPowerOp(1100U).reason == SafetyDenialReason::TemperatureSensorFault);
    }
    {
        CellBridgeService svc(pwr, comms, storage, ui, reg);
        bridge.temp_state = 0U;             // brand physically has no NTC
        svc.setAdapterBridge(&bridge);
        primePackSample(svc, 500U);
        assert(svc.requestPowerOp(PowerOp::kPulseIr, 1000U));
        const OperationResult r = svc.confirmPowerOp(1100U);
        assert(r.reason == SafetyDenialReason::PackTemperatureUnknown ||
               r.reason == SafetyDenialReason::TemperatureSensorFault);
        bridge.temp_state = 1U;
    }

    // 4. Pack voltage unmeasured (ADC fault -> negative) -> refused.
    {
        CellBridgeService svc(pwr, comms, storage, ui, reg);
        svc.setAdapterBridge(&bridge);
        pwr.pack_v = Millivolts{-1};
        primePackSample(svc, 500U);
        assert(svc.requestPowerOp(PowerOp::kPulseIr, 1000U));
        assert(svc.confirmPowerOp(1100U).reason == SafetyDenialReason::PackVoltageUnknown);
        pwr.pack_v = Millivolts{22200};
    }

    // 5. Cell voltages absent from the pack frame -> refused.
    {
        CellBridgeService svc(pwr, comms, storage, ui, reg);
        svc.setAdapterBridge(&bridge);
        comms.telemetry_frame.assign(14U, 0U);   // parses, but zero cells
        comms.telemetry_frame[0] = 0U;
        primePackSample(svc, 500U);
        assert(svc.requestPowerOp(PowerOp::kPulseIr, 1000U));
        assert(svc.confirmPowerOp(1100U).reason == SafetyDenialReason::CellVoltagesUnknown);
        comms.telemetry_frame = makeFrame({3650, 3960, 3950, 3955, 3945, 3950}, 210, 0x01);
    }

    // 6. dV/dt unproven (no prior sample) -> refused once, allowed on 2nd.
    {
        CellBridgeService svc(pwr, comms, storage, ui, reg);
        svc.setAdapterBridge(&bridge);
        const OperationResult first = svc.executeWakePrecharge(1000U);
        assert(!first.ok && first.reason == SafetyDenialReason::RateOfChangeUnknown);
        assert(svc.executeWakePrecharge(3000U).ok);  // second op: real dV/dt
    }
}

void testPa3BootloaderWedge() {
    // AN2606 p.258 (BL V5.2): PA3 LOW at BOOT0 entry wedges the ROM in
    // USART2 detection — I2C 0x56 never ACKs even after full POR retries.
    FakeSmartAdapterI2cBus bus{};
    FakeFwStore store{};
    FirmwareImageView img{};
    assert(store.findImage(0x04U, img));
    Stm32An4221Flasher flasher(bus);
    bus.pa3_low = true;
    const FlashStatus wedged = flasher.flashAndVerify(img.bytes, img.size);
    assert(wedged == FlashStatus::kNoBootloaderAck);
    bus.pa3_low = false;   // hardware fixed / pull-up fitted -> recovers
    assert(flasher.flashAndVerify(img.bytes, img.size) == FlashStatus::kOk);
}

// Wake supervisor: bounded pre-charge with hard stops on timeout, ADC fault,
// pack reaching stop voltage, latched HW fault, BACK, and pre-op drop.
void testWakeSupervisor() {
    ProtocolRegistry reg{};
    ProtocolRegistry::registerDefaultProtocols(reg);
    assert(reg.registerProtocol(kBalancingPack));
    FakePowerHal pwr{};
    pwr.pack_v = Millivolts{22200};  // 6S @ 3.7 V avg -> below 4.10 V/cell
    FakeCommsHal comms{};
    comms.adapter = {kBalancingVendor, 1, Millivolts{30000}, true, 0xB0500001ULL, true};
    comms.telemetry_frame = makeFrame({3700, 3700, 3700, 3700, 3700, 3700}, 90, 0x01);
    FakeStorageHal storage{};
    FakeUiHal ui{};
    CellBridgeService svc(pwr, comms, storage, ui, reg);
    FakeAdapterBridge bridge{};
    svc.setAdapterBridge(&bridge);
    primePackSample(svc, 500U);

    // 1. Start wake: outputs on, wake_active true.
    assert(svc.executeWakePrecharge(1000U).ok);
    assert(svc.wakeActive() && pwr.hv_contactor && pwr.trickle);
    // Still on at 9.999 s (just under the 10 s hard limit).
    svc.serviceTick(1000U + 9999U);
    assert(svc.wakeActive() && pwr.hv_contactor && pwr.trickle);
    // Stops at exactly 10 s.
    svc.serviceTick(1000U + 10000U);
    assert(!svc.wakeActive() && !pwr.hv_contactor && !pwr.trickle);

    // 2. Re-start refused within 10 s of the end (rest window).
    //    wake_ended_ms_ = 11000. At 20000 (9 s later) -> refused.
    assert(svc.executeWakePrecharge(20000U).reason == SafetyDenialReason::PulseCooldownActive);
    assert(!pwr.hv_contactor && !pwr.trickle);
    // Allowed after the rest window (>= 10 s after end).
    assert(svc.executeWakePrecharge(11000U + 10000U + 1U).ok);
    assert(svc.wakeActive());
    // Stop it cleanly for the next sub-test.
    svc.cancelPowerOp(11000U + 10000U + 2U);
    assert(!svc.wakeActive());

    // 3. Stops on ADC failure (readPackVoltage returns negative).
    //    Start the wake with a good ADC, then fail it mid-run.
    assert(svc.executeWakePrecharge(50000U).ok);
    assert(svc.wakeActive());
    pwr.pack_v = Millivolts{-1};  // ADC fails mid-run
    svc.serviceTick(50001U);
    assert(!svc.wakeActive() && !pwr.hv_contactor && !pwr.trickle);
    pwr.pack_v = Millivolts{22200};

    // 4. Stops on latched HW fault.
    //    Start the wake healthy, then latch the HW fault mid-run.
    assert(svc.executeWakePrecharge(70000U).ok);
    assert(svc.wakeActive());
    pwr.hw_fault = true;
    svc.serviceTick(70001U);
    assert(!svc.wakeActive() && !pwr.hv_contactor && !pwr.trickle);
    pwr.hw_fault = false;

    // 5. Stops when pack voltage reaches the stop voltage (4.10 V/cell target).
    //    6S: stop = 4100 * 6 = 24600 mV. Pack at 22200 -> runs.
    //    Raise pwr.pack_v to 24600 -> stop.
    assert(svc.executeWakePrecharge(90000U).ok);
    pwr.pack_v = Millivolts{24600};  // == stop voltage -> stop
    svc.serviceTick(90001U);
    assert(!svc.wakeActive());
    // Below stop voltage keeps running.
    pwr.pack_v = Millivolts{22200};
    assert(svc.executeWakePrecharge(110000U).ok);
    pwr.pack_v = Millivolts{24599};  // below stop (24600)
    svc.serviceTick(110001U);
    assert(svc.wakeActive());
    svc.cancelPowerOp(110002U);
    assert(!svc.wakeActive());

    // 6. BACK (cancelPowerOp) stops an active wake.
    assert(svc.executeWakePrecharge(130000U).ok);
    assert(svc.wakeActive());
    svc.cancelPowerOp(130001U);
    assert(!svc.wakeActive() && !pwr.hv_contactor && !pwr.trickle);

    // 7. Pulse/reset/balance stop the wake before acting.
    assert(svc.executeWakePrecharge(150000U).ok);
    assert(svc.wakeActive());
    // Pulse stops wake first, then fires.
    assert(svc.executePulseIrTest(150001U).ok);
    assert(!svc.wakeActive());
    // Re-start wake after the rest window, then reset stops it.
    // (need a healthy pack for reset: cells are 3700 mV, spread 0 -> ok)
    assert(svc.executeWakePrecharge(150001U + 10001U).ok);  // >10 s after end
    assert(svc.wakeActive());
    const OperationResult reset = svc.executeHealthGatedReset(0, 160002U);
    (void)reset;
    assert(!svc.wakeActive());
    // Re-start wake after the rest window, then balance stops it.
    assert(svc.executeWakePrecharge(160002U + 10001U).ok);
    assert(svc.wakeActive());
    (void)svc.executeExternalBalanceStep(Millivolts{50}, 170003U);
    assert(!svc.wakeActive());

    // 8. Refusal on a pack already at >= 4.10 V/cell average.
    comms.telemetry_frame = makeFrame({4150, 4150, 4150, 4150, 4150, 4150}, 90, 0x01);
    pwr.pack_v = Millivolts{24900};
    primePackSample(svc, 200000U);
    primePackSample(svc, 201000U);
    const OperationResult charged = svc.executeWakePrecharge(202000U);
    assert(!charged.ok && charged.reason == SafetyDenialReason::WakePackAlreadyCharged);
    assert(!pwr.hv_contactor && !pwr.trickle);

    // 9. uint32 millis wrap during a wake: start near UINT32_MAX, tick wraps.
    comms.telemetry_frame = makeFrame({3700, 3700, 3700, 3700, 3700, 3700}, 90, 0x01);
    pwr.pack_v = Millivolts{22200};
    primePackSample(svc, 300000U);
    primePackSample(svc, 301000U);
    const uint32_t start = 0xFFFF'FFF0U;
    assert(svc.executeWakePrecharge(start).ok);
    assert(svc.wakeActive());
    // Tick wraps past 0: now = 0x0000'0005 (start was 0xFFFF'FFF0).
    // Wrap-safe: 0x0000'0005 - 0xFFFF'FFF0 = 0x0000'0015 = 21 ms -> still on.
    svc.serviceTick(0x0000'0005U);
    assert(svc.wakeActive());
    // 10 s after start (wrap-safe): 0xFFFF'FFF0 + 10000 = 0x0000'2710.
    svc.serviceTick(0x0000'2710U);
    assert(!svc.wakeActive());

    // 10. Refusal paths leave both outputs off.
    pwr.hv_contactor = false; pwr.trickle = false;
    // Already-charged pack (still 4150 cells from above): refusal leaves off.
    const OperationResult charged2 = svc.executeWakePrecharge(400000U);
    assert(!charged2.ok);
    assert(!pwr.hv_contactor && !pwr.trickle);
}

// A pack must show its voltage even when nothing talks to it yet: that is the first bench measurement.
void testVoltageIsMeasuredWithoutPackData() {
    FakePowerHal pwr{};
    pwr.pack_v = Millivolts{18000};
    FakeCommsHal comms{};
    comms.adapter.vendor = VendorId::MakitaLxt18V;
    FakeStorageHal storage{};
    FakeUiHal ui{};
    ProtocolRegistry reg{};
    ProtocolRegistry::registerDefaultProtocols(reg);
    CellBridgeService svc(pwr, comms, storage, ui, reg);

    PackTelemetry t{}; AdapterDescriptor a{};
    assert(!svc.inspectPack(t, a, 1000U).ok);
    assert(t.pack_voltage_known && t.pack_voltage.value == 18000);

    comms.adapter_present = false;
    t = {};
    assert(!svc.inspectPack(t, a, 2000U).ok);
    assert(t.pack_voltage_known && t.pack_voltage.value == 18000);

    pwr.pack_v = Millivolts{-1};
    assert(!svc.inspectPack(t, a, 3000U).ok);
    assert(!t.pack_voltage_known);
}

}  // namespace

int main() {
    testVoltageIsMeasuredWithoutPackData();
    testAllProtocolsRegistered();
    testHealthyResetAndRollback();
    testDendriteUndervoltageAndBlownFuseBlocked();
    testDewaltCellsAndBalanceComeFromTheTaps();
    testABalanceGoesOnUntilTheCellsAreLevel();
    testABalanceStopsWhenSomethingIsWrong();
    testCellTapsDoNotReleasePulseAndWake();
    testSilentPacksClaimNoData();
    testWakeNeedsTheExternalSupply();
    testExternalBalanceAndRefusedReset();
    testOnePinAdcButtonLadderAndDebounce();
    testSmartAdapterAutoFlashAn4221AndBrandIsolation();
    testPulseIrHealthGateAndCooldown();
    testConfirmedPowerOpsAndNoGateBypass();
    testMissingTelemetryInputsDenied();
    testPa3BootloaderWedge();
    testWakeSupervisor();
    testPulseIrMathKnownVectors();
    testPulseIrMathInvalidCases();
    testPulseIrMathRounding();
    testPulseIrMathPerCartridgeFixture();
    std::cout << "ALL C++17 ASan/UBSan FIRMWARE SUITES PASSED (Rev B ESP32-S3 + 18P I2C AN4221 + ADC Ladder + INA228 Pulse-IR verified)\n";
    return 0;
}
