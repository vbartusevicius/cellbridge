// The whole way of a Makita LXT reading: base protocol, dock mailbox, adapter core, 1-Wire bits, pack.
// The pack is simulated with the timing of a recorded exchange and with answers printed in
// github.com/rosvall/makita-lxt-protocol. This does not replace a test on a real pack.
#include "../adapter/AdapterCore.hpp"
#include "../adapter/Brands.hpp"
#include "../adapter/I2cMailbox.hpp"
#include "../adapter/OneWire.hpp"
#include "cellbridge/CellBridgeService.hpp"

#include <cstdio>
#include <map>
#include <string>
#include <vector>

namespace {

using namespace cellbridge;
using Bytes = std::vector<uint8_t>;

int failures = 0;
#define CHECK(cond) do { if (!(cond)) { std::printf("FAIL %s:%d %s\n", __FILE__, __LINE__, #cond); ++failures; } } while (0)

const Bytes kInfoCommand{0xCC, 0xAA, 0x00};
const Bytes kVoltageCommand{0xCC, 0xD7, 0x00, 0x00, 0x0C};
const Bytes kTemperatureCommand{0xCC, 0xD7, 0x0E, 0x00, 0x02};
const Bytes kModelCommand{0xCC, 0xDC, 0x0C};

// A BL1850B, as printed in the README of the protocol notes: type 18, 5.2 Ah, 6 charges, no failure.
const Bytes kPublishedInfo{0xF1, 0x36, 0xB6, 0xC3, 0x18, 0x58, 0x00, 0x00, 0x94, 0x94, 0x40, 0x21, 0x01, 0x80, 0x02, 0x09,
                           0x43, 0xD0, 0x8E, 0x1B, 0xF0, 0x65, 0x00, 0x01, 0x02, 0x02, 0x0E, 0x60, 0x00, 0x40, 0x01, 0xD1};
const Bytes kPublishedTemperature{0x9D, 0x0B, 0x06};  // the recorded waveform: 2973 = 297.3 K
const Bytes kPublishedModel{'B', 'L', '1', '8', '5', '0', 'B', 0, 0, 0, 0, 0, 0, 0, 0, 0};

Bytes voltages(const std::vector<uint16_t>& cells) {
    uint32_t sum = 0U;
    for (const uint16_t mv : cells) { sum += mv; }
    Bytes reply{static_cast<uint8_t>(sum), static_cast<uint8_t>(sum >> 8U)};
    for (const uint16_t mv : cells) {
        reply.push_back(static_cast<uint8_t>(mv));
        reply.push_back(static_cast<uint8_t>(mv >> 8U));
    }
    reply.push_back(0x06);
    return reply;
}

class SimulatedPack final : public adapter::IOneWireLine {
public:
    bool docked{true};
    std::map<Bytes, Bytes> answers{{kInfoCommand, kPublishedInfo},
                                   {kVoltageCommand, voltages({3901, 3902, 3903, 3904, 3905})},
                                   {kTemperatureCommand, kPublishedTemperature},
                                   {kModelCommand, kPublishedModel}};
    std::vector<Bytes> commands{};
    int disturbed_answers{0};  // so many answers arrive with one wrong bit
    uint64_t now_us{0};

    void enable(bool on) {
        if (on && !enabled_) { enabled_since_us_ = now_us; }
        enabled_ = on;
        if (!on) { listening_ = false; }
    }
    [[nodiscard]] bool isEnabled() const { return enabled_; }

    void pullLow() override {
        fell_at_us_ = now_us;
        master_low_ = true;
        if (answering() && !nextAnswerBit()) { hold(now_us, now_us + kZeroUs); }
    }
    void release() override {
        if (!master_low_) { return; }
        master_low_ = false;
        const uint64_t low_us = now_us - fell_at_us_;
        if (low_us >= kResetUs) {
            beginSession();
        } else if (answering()) {
            ++answer_bit_;
        } else if (listening_) {
            CHECK((low_us >= 1U && low_us <= 15U) || (low_us >= 60U && low_us <= 120U));
            takeBit(low_us <= 15U);
        }
    }
    bool isHigh() const override { return !master_low_ && !(now_us >= held_from_us_ && now_us < held_until_us_); }
    void delayUs(uint32_t us) override { now_us += us; }
    void beginTimed() override {}
    void endTimed() override {}

private:
    static constexpr uint64_t kWakeUs = 400000U, kResetUs = 480U, kZeroUs = 30U;

    void hold(uint64_t from, uint64_t until) { held_from_us_ = from; held_until_us_ = until; }
    void beginSession() {
        listening_ = docked && enabled_ && now_us - enabled_since_us_ >= kWakeUs;
        command_.clear();
        command_bit_ = 0U;
        answer_.clear();
        answer_bit_ = 0U;
        if (listening_) { hold(now_us + 30U, now_us + 130U); }
    }
    void takeBit(bool one) {
        if (command_bit_ % 8U == 0U) { command_.push_back(0U); }
        if (one) { command_.back() = static_cast<uint8_t>(command_.back() | (1U << (command_bit_ % 8U))); }
        ++command_bit_;
        if (command_bit_ % 8U != 0U) { return; }
        const auto found = answers.find(command_);
        if (found == answers.end()) { return; }
        commands.push_back(command_);
        answer_ = found->second;
        if (disturbed_answers > 0) { answer_[static_cast<std::size_t>(disturbed_answers--)] ^= 0x10U; }
    }
    [[nodiscard]] bool answering() const { return listening_ && answer_bit_ < answer_.size() * 8U; }
    [[nodiscard]] bool nextAnswerBit() const { return ((answer_[answer_bit_ / 8U] >> (answer_bit_ % 8U)) & 1U) != 0U; }

    bool enabled_{false}, listening_{false}, master_low_{false};
    uint64_t enabled_since_us_{0}, fell_at_us_{0}, held_from_us_{0}, held_until_us_{0};
    Bytes command_{}, answer_{};
    std::size_t command_bit_{0}, answer_bit_{0};
};

class SimulatedAdapterHal final : public adapter::IAdapterHal {
public:
    explicit SimulatedAdapterHal(SimulatedPack& pack) : pack_(pack) {}
    uint16_t readCellTapMv(uint8_t) override { return 0; }
    adapter::Temperature readTemperature() override { return {adapter::TempState::kOpen, 0}; }  // TH not wired
    void setBleedMask(uint8_t) override {}
    void setVendorLineDrive(uint8_t line, bool on) override { CHECK(line == 1U); pack_.enable(on); }
    bool exchangeOneWire(const uint8_t* tx, std::size_t tx_len, uint8_t* rx, std::size_t rx_len) override {
        return adapter::oneWireExchange(pack_, tx, tx_len, rx, rx_len);
    }
    void raiseFaultIrq() override {}
    void allOutputsOff() override { pack_.enable(false); }
    uint32_t millis() const override { return static_cast<uint32_t>(pack_.now_us / 1000U); }

private:
    SimulatedPack& pack_;
};

// The dock as the base sees it. While the base waits, the adapter's main loop runs.
class SimulatedDock final : public II2cBus {
public:
    explicit SimulatedDock(SimulatedPack& pack) : hal_(pack), pack_(pack) {}

    bool write(uint8_t, const uint8_t* data, std::size_t len) override {
        mailbox_.onAddressed(false);
        for (std::size_t i = 0; i < len; ++i) { mailbox_.onReceived(data[i]); }
        mailbox_.onStop();
        return true;
    }
    bool read(uint8_t, uint8_t*, std::size_t) override { return false; }
    bool writeRead(uint8_t, const uint8_t* tx, std::size_t tx_len, uint8_t* rx, std::size_t rx_len) override {
        mailbox_.onAddressed(false);
        for (std::size_t i = 0; i < tx_len; ++i) { mailbox_.onReceived(tx[i]); }
        mailbox_.onAddressed(true);
        for (std::size_t i = 0; i < rx_len; ++i) { rx[i] = mailbox_.nextToSend(); }
        mailbox_.onStop();
        return true;
    }
    void setAdapterReset(bool) override {}
    void setAdapterBoot0(bool) override {}
    void setAdapter3v3(bool) override {}
    void setAdapterVbus(bool) override {}
    void delayMs(uint32_t ms) override {
        const uint64_t until = pack_.now_us + ms * 1000ULL;
        while (pack_.now_us < until) {
            (void)core_.tick();
            if (core_.beginPackExchange()) { core_.finishPackExchange(core_.runPackExchange()); }
            pack_.now_us += 1000U;
        }
    }

private:
    SimulatedAdapterHal hal_;
    SimulatedPack& pack_;
    adapter::AdapterCore core_{*adapter::findBrand(adapter::brand::kMakitaLxt), hal_};
    adapter::I2cMailbox mailbox_{core_};
};

class NoFlasher final : public IAdapterFlasher {
    FlashStatus flashAndVerify(const uint8_t*, std::size_t, uint32_t) override { return FlashStatus::kInvalidImage; }
};
class NoImages final : public IAdapterFirmwareStore {
    bool findImage(uint8_t, FirmwareImageView&) const override { return false; }
};

class Comms final : public ICommsBusHal {
public:
    explicit Comms(SmartAdapterProxy& proxy) : proxy_(proxy) {}
    bool readAdapterIdEeprom(AdapterDescriptor& out) override { out.vendor = VendorId::MakitaLxt18V; return true; }
    std::size_t oneWireTransact(const uint8_t* tx, std::size_t n, uint8_t* rx, std::size_t m) override {
        return proxy_.oneWireTransact(tx, n, rx, m);
    }
    std::size_t uartTransact(uint32_t, uint8_t, bool, const uint8_t*, std::size_t, uint8_t*, std::size_t) override { return 0; }

private:
    SmartAdapterProxy& proxy_;
};

class Power final : public IPowerStageHal {
public:
    int switched_on{0};
    Millivolts readPackVoltage() override { return Millivolts{19500}; }
    Milliamps readPackCurrent() override { return {}; }
    bool isExternal24VPresent() const override { return true; }
    bool isHardwareFaultLatched() const override { return false; }
    void setHvContactor(bool on) override { switched_on += on ? 1 : 0; }
    void setWakeTrickleCurrent(bool on) override { switched_on += on ? 1 : 0; }
    void runLoadPulse(Milliamps, uint16_t) override { ++switched_on; }
    void setBalanceBleedMask(uint8_t mask) override { switched_on += mask != 0U ? 1 : 0; }
    PulseIrRaw runPulseIrSampling() override { ++switched_on; return {}; }
};

class NoStorage final : public ISnapshotStorageHal {
    bool writeSector(uint32_t, const uint8_t*, std::size_t) override { return false; }
    bool readSector(uint32_t, uint8_t*, std::size_t) const override { return false; }
};

class Screen final : public IUiHal {
public:
    std::string verdict{};
    void renderLines(std::string_view, std::string_view, std::string_view, std::string_view l4) override { verdict = l4; }
    void setStatusLeds(RgbColor, RgbColor, RgbColor) override {}
};

struct Bench {
    SimulatedPack pack{};
    SimulatedDock dock{pack};
    NoFlasher flasher{};
    NoImages images{};
    SmartAdapterProxy proxy{dock, flasher, images};
    Comms comms{proxy};
    Power power{};
    NoStorage storage{};
    Screen screen{};
    ProtocolRegistry registry{};
    CellBridgeService service{power, comms, storage, screen, registry};
    PackTelemetry telemetry{};

    Bench() {
        ProtocolRegistry::registerDefaultProtocols(registry);
        service.setAdapterBridge(&proxy);
    }
    OperationResult inspect() {
        AdapterDescriptor adapter{};
        return service.inspectPack(telemetry, adapter, static_cast<uint32_t>(pack.now_us / 1000U));
    }
};

void testPublishedPackIsRead() {
    Bench bench;
    CHECK(bench.inspect().ok);
    const PackTelemetry& t = bench.telemetry;
    CHECK(t.pack_answered && !t.soft_locked && !t.cell_failure && t.fault_code == 0U);
    CHECK(t.cycle_count == 6U);
    CHECK(t.cells_known && t.cell_count == 5U && t.cell_mv[0].value == 3901 && t.cell_mv[4].value == 3905);
    CHECK(t.temp_known && t.temp.value == 242 && t.temp_fault == 0U);  // the open TH contact does not matter
    CHECK(std::string(t.model.data()) == "BL1850B");
    CHECK(bench.screen.verdict == "GRN: PACK HEALTHY");
    CHECK(bench.pack.isEnabled());
    bench.dock.delayMs(200U);
    CHECK(!bench.pack.isEnabled());                                    // the pack may sleep again
    CHECK(bench.inspect().ok && bench.telemetry.cycle_count == 6U);
}

void testNoPackAndDisturbedLine() {
    Bench bench;
    bench.pack.docked = false;
    CHECK(!bench.inspect().ok && !bench.telemetry.pack_answered && !bench.telemetry.cells_known);
    CHECK(bench.screen.verdict == "YLW: VOLTAGE ONLY");

    bench.pack.docked = true;
    bench.pack.disturbed_answers = 1;                                  // must not be shown as a locked pack
    CHECK(!bench.inspect().ok && !bench.telemetry.soft_locked);
    CHECK(bench.inspect().ok && !bench.telemetry.soft_locked);
}

void testLockedAndDamagedPacks() {
    Bench bench;
    Bytes& info = bench.pack.answers[kInfoCommand];
    info[21] ^= 0x01U;                                                 // checksum of half bytes 16 to 31
    CHECK(bench.inspect().ok && bench.telemetry.soft_locked && bench.screen.verdict == "YLW: PACK LOCKED");

    info = kPublishedInfo;
    info[20] = 0xF1U;                                                  // failure code 1, its checksum follows
    info[21] = 0x75U;
    CHECK(bench.inspect().ok && bench.telemetry.soft_locked && bench.telemetry.fault_code == 1U);

    info[20] = 0xF5U;                                                  // 5 is a warning: the pack still works
    info[21] = 0xB5U;
    CHECK(bench.inspect().ok && !bench.telemetry.soft_locked && bench.telemetry.fault_code == 5U);
    CHECK(bench.screen.verdict == "YLW: PACK FAULT");

    info = kPublishedInfo;
    bench.pack.answers[kVoltageCommand] = voltages({3900, 3900, 1900, 3900, 3900});
    CHECK(bench.inspect().ok && bench.screen.verdict == "RED: CELL TOO LOW");
}

void testOddAnswersLeaveValuesUnknown() {
    Bench bench;
    Bytes& volts = bench.pack.answers[kVoltageCommand];
    volts.back() = 0xFFU;                                              // the pack does not know the command
    bench.pack.answers[kTemperatureCommand].back() = 0xFFU;
    bench.pack.answers[kModelCommand] = Bytes(16U, 0xFFU);
    CHECK(bench.inspect().ok && !bench.telemetry.cells_known && !bench.telemetry.temp_known);
    CHECK(bench.telemetry.model[0] == '\0' && bench.telemetry.cycle_count == 6U);

    volts = voltages({3900, 3900, 3900, 3900, 3900});
    volts[1] ^= 0x08U;                                                 // cells and pack voltage disagree by 2 V
    CHECK(bench.inspect().ok && !bench.telemetry.cells_known);

    volts = voltages({3900, 3900, 3900, 3900, 0});                     // BL14xx: four cells
    Bytes& info = bench.pack.answers[kInfoCommand];
    info[11] = 0xC0U;
    info[21] = static_cast<uint8_t>((info[21] & 0xF0U) | 0x0EU);
    CHECK(bench.inspect().ok && bench.telemetry.cells_known && bench.telemetry.cell_count == 4U);
}

void testAdapterSendsReadCommandsOnly() {
    Bench bench;
    const std::vector<Bytes> refused{{0xCC, 0xD9, 0x96, 0xA5}, {0xCC, 0xF0, 0x00}, {0xCC, 0xDA, 0x04}, {0x33}};
    for (const Bytes& command : refused) {
        bench.pack.answers[command] = {0x06};
        uint8_t reply[1]{};
        CHECK(bench.proxy.oneWireTransact(command.data(), command.size(), reply, 1U) == 0U);
    }
    CHECK(bench.pack.commands.empty() && !bench.pack.isEnabled());

    CHECK(bench.inspect().ok);
    bench.dock.delayMs(1000U);
    CHECK(bench.inspect().ok);
    for (const PowerOp op : {PowerOp::kSoftLockoutReset, PowerOp::kExternalBalance, PowerOp::kPulseIr,
                             PowerOp::kWakePrecharge}) {
        bench.dock.delayMs(1000U);
        const uint32_t now = static_cast<uint32_t>(bench.pack.now_us / 1000U);
        CHECK(bench.service.requestPowerOp(op, now));
        CHECK(bench.service.confirmPowerOp(now).reason == SafetyDenialReason::ProtocolReadOnly);
    }
    CHECK(bench.power.switched_on == 0);
    for (const Bytes& command : bench.pack.commands) {
        CHECK(command == kInfoCommand || command == kVoltageCommand || command == kTemperatureCommand ||
              command == kModelCommand);
    }
}

void testOutputsOffDuringAnExchangeDropTheAnswer() {
    SimulatedPack pack;
    SimulatedAdapterHal hal(pack);
    adapter::AdapterCore core(*adapter::findBrand(adapter::brand::kMakitaLxt), hal);
    Bytes frame{adapter::reg::kPackCommand, 32U, 0xCC, 0xAA, 0x00};
    frame.push_back(adapter::crc8(frame.data(), frame.size()));
    CHECK(core.onWrite(frame.data(), frame.size()));
    CHECK(!core.onWrite(frame.data(), frame.size()));                  // one at a time
    CHECK(!core.beginPackExchange());
    pack.now_us += adapter::kPackWakeMs * 1000ULL;
    CHECK(core.beginPackExchange());
    const bool answered = core.runPackExchange();
    Bytes broken = frame;
    broken.back() ^= 0x5AU;
    CHECK(answered && !core.onWrite(broken.data(), broken.size()) && !pack.isEnabled());
    core.finishPackExchange(answered);
    uint8_t reply[40]{};
    CHECK(core.onRead(adapter::reg::kPackReply, reply, sizeof(reply)) == 34U && reply[0] == 0U && reply[1] == 0U);
}

}  // namespace

int main() {
    testPublishedPackIsRead();
    testNoPackAndDisturbedLine();
    testLockedAndDamagedPacks();
    testOddAnswersLeaveValuesUnknown();
    testAdapterSendsReadCommandsOnly();
    testOutputsOffDuringAnExchangeDropTheAnswer();
    if (failures == 0) { std::printf("test_makita_link: ALL PASS\n"); }
    return failures == 0 ? 0 : 1;
}
