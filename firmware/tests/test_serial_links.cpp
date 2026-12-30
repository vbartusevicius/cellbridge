// The whole way of a Milwaukee, Makita XGT or HiKOKI reading: base protocol, dock mailbox, adapter core, serial bits,
// pack. The pack is simulated with published answers of real packs:
//   Milwaukee  docs/Protocol.ods in github.com/mnh-jansson/m18-protocol
//   XGT        the recording at sites.google.com/view/xgtdata
//   HiKOKI     the register values printed in github.com/TheRepairforge/PocketOBI-BSL
// This does not replace a test on a real pack.
#include "../adapter/AdapterCore.hpp"
#include "../adapter/Brands.hpp"
#include "../adapter/I2cMailbox.hpp"
#include "link_bench.hpp"

#include <algorithm>
#include <cstdio>
#include <functional>
#include <map>
#include <string>
#include <vector>

namespace {

using namespace cellbridge;
using Bytes = std::vector<uint8_t>;

int failures = 0;
#define CHECK(cond) do { if (!(cond)) { std::printf("FAIL %s:%d %s\n", __FILE__, __LINE__, #cond); ++failures; } } while (0)

Bytes text(const std::string& s) { return Bytes(s.begin(), s.end()); }

// ---------------------------------------------------------------- a pack's own serial port, sampling in mid-bit
class SimulatedPack {
public:
    double bit_us{104.17};
    bool even_parity{false}, msb_first{false};
    bool docked{true};
    bool talks_without_end{false};  // then the base may ask while it talks
    std::map<Bytes, Bytes> answers{};
    std::vector<Bytes> heard{};
    std::function<bool(const Bytes&, double)> is_awake_for = [](const Bytes&, double) { return true; };
    int disturbed_answers{0};
    double answer_delay_us{3000.0};

    // Returns the pack's level. true: mark
    bool step(bool line, double now_us) {
        listen(line, now_us);
        if (!command_.empty() && now_us - last_byte_us_ > 4.0 * 11.0 * bit_us) {
            understand(now_us);
            command_.clear();
        }
        return speak(now_us);
    }
    [[nodiscard]] bool isSpeaking() const { return !tx_.empty(); }

private:
    void listen(bool line, double now_us) {
        if (rx_bit_ < 0) {
            if (last_line_ && !line) { rx_bit_ = 0; rx_start_us_ = now_us; rx_ = 0U; }
        } else if (now_us >= rx_start_us_ + (rx_bit_ + 0.5) * bit_us) {
            const int bits = even_parity ? 11 : 10;
            if (line) { rx_ |= 1U << rx_bit_; }
            if (++rx_bit_ == bits) {
                rx_bit_ = -1;
                uint8_t byte = 0U;
                int ones = 0;
                for (int i = 0; i < 8; ++i) {
                    const unsigned bit = (rx_ >> (i + 1)) & 1U;
                    ones += static_cast<int>(bit);
                    byte = static_cast<uint8_t>(byte | (bit << (msb_first ? 7 - i : i)));
                }
                CHECK((rx_ & 1U) == 0U && ((rx_ >> (bits - 1)) & 1U) == 1U);
                if (even_parity) { CHECK(((rx_ >> 9) & 1U) == static_cast<unsigned>(ones % 2)); }
                CHECK(!isSpeaking() || talks_without_end);
                command_.push_back(byte);
                last_byte_us_ = now_us;
            }
        }
        last_line_ = line;
    }
    void understand(double now_us) {
        heard.push_back(command_);
        const auto found = answers.find(command_);
        if (!docked || !is_awake_for(command_, now_us) || found == answers.end()) { return; }
        tx_ = found->second;
        if (disturbed_answers > 0) { --disturbed_answers; tx_[1] ^= 0x10U; }
        tx_start_us_ = now_us + answer_delay_us;
    }
    bool speak(double now_us) {
        if (tx_.empty() || now_us < tx_start_us_) { return true; }
        const int bits = even_parity ? 11 : 10;
        const auto at = static_cast<std::size_t>((now_us - tx_start_us_) / bit_us);
        if (at / static_cast<std::size_t>(bits) >= tx_.size()) { tx_.clear(); return true; }
        const uint8_t byte = tx_[at / static_cast<std::size_t>(bits)];
        const int bit = static_cast<int>(at % static_cast<std::size_t>(bits));
        if (bit == 0) { return false; }
        if (bit <= 8) { return ((byte >> (msb_first ? 8 - bit : bit - 1)) & 1U) != 0U; }
        if (bit == 9 && even_parity) { return __builtin_popcount(byte) % 2 != 0; }
        return true;
    }

    bool last_line_{true};
    int rx_bit_{-1};
    double rx_start_us_{0}, last_byte_us_{0}, tx_start_us_{0};
    unsigned rx_{0};
    Bytes command_{}, tx_{};
};

// ---------------------------------------------------------------- the adapter's pins and timer
class SimulatedPort final : public adapter::ISerialPort {
public:
    SimulatedPack pack{};
    bool foreign_voltage{false}, is_open{false};
    bool one_wire{false};  // both sides on one contact: the adapter hears itself
    uint64_t now_us{0};
    double longest_idle_ms{0}, shortest_rest_ms{1e9};

    bool open(const adapter::SerialFormat& format) override {
        if (foreign_voltage) { return false; }
        bit_us_ = format.bit_us;
        uart_.open(format);
        is_open = true;
        shortest_rest_ms = std::min(shortest_rest_ms, static_cast<double>(now_us - closed_us_) / 1000.0);
        opened_us = idle_since_us_ = now_us;
        return true;
    }
    void close() override {
        if (is_open) { closed_us_ = now_us; }
        uart_.close();
        is_open = false;
        line_ = true;
    }
    void send(const uint8_t* bytes, std::size_t len) override { uart_.send(bytes, len); next_bit_us_ = now_us + bit_us_; }
    const adapter::SoftUart& uart() const override { return uart_; }

    void runOneMs() {
        constexpr uint64_t kStepUs = 4U;
        for (uint64_t until = now_us + 1000U; now_us < until;) {
            now_us += kStepUs;
            if (uart_.sending() && now_us >= next_bit_us_) {
                line_ = uart_.nextLevel();
                next_bit_us_ += bit_us_;
            }
            if (!is_open || !line_) { idle_since_us_ = now_us; }
            longest_idle_ms = std::max(longest_idle_ms, static_cast<double>(now_us - idle_since_us_) / 1000.0);
            const bool from_pack = pack.step(line_, static_cast<double>(now_us));
            const bool level = from_pack && (line_ || !one_wire);
            if (level != pack_level_) { uart_.onEdge(level, static_cast<uint16_t>(now_us)); }
            pack_level_ = level;
        }
        uart_.onTime(static_cast<uint16_t>(now_us));
    }

    uint64_t opened_us{0};

private:
    adapter::SoftUart uart_{};
    uint64_t next_bit_us_{0}, idle_since_us_{0}, closed_us_{0};
    uint16_t bit_us_{104};
    bool line_{true}, pack_level_{true};
};

class SimulatedAdapterHal final : public adapter::IAdapterHal {
public:
    SimulatedPort port{};
    uint16_t readCellTapMv(uint8_t) override { return 0; }
    adapter::Temperature readTemperature() override { return {}; }
    void setBleedMask(uint8_t) override {}
    adapter::ISerialPort* serialPort() override { return &port; }
    void raiseFaultIrq() override {}
    void allOutputsOff() override { port.close(); }
    uint32_t millis() const override { return static_cast<uint32_t>(port.now_us / 1000U); }
};

class SimulatedDock final : public II2cBus {
public:
    explicit SimulatedDock(uint8_t brand) : core{*adapter::findBrand(brand), hal} {}
    SimulatedAdapterHal hal{};
    adapter::AdapterCore core;
    adapter::I2cMailbox mailbox{core};
    bool adapter_gone{false};
    uint32_t failed_reads{0};

    bool write(uint8_t, const uint8_t* data, std::size_t len) override {
        mailbox.onAddressed(false);
        for (std::size_t i = 0; i < len; ++i) { mailbox.onReceived(data[i]); }
        mailbox.onStop();
        return true;
    }
    bool read(uint8_t, uint8_t*, std::size_t) override { return false; }
    bool writeRead(uint8_t, const uint8_t* tx, std::size_t tx_len, uint8_t* rx, std::size_t rx_len) override {
        if (adapter_gone) { ++failed_reads; return false; }
        mailbox.onAddressed(false);
        for (std::size_t i = 0; i < tx_len; ++i) { mailbox.onReceived(tx[i]); }
        mailbox.onAddressed(true);
        for (std::size_t i = 0; i < rx_len; ++i) { rx[i] = mailbox.nextToSend(); }
        mailbox.onStop();
        return true;
    }
    void setAdapterReset(bool) override {}
    void setAdapterBoot0(bool) override {}
    void setAdapter3v3(bool) override {}
    void setAdapterVbus(bool) override {}
    void delayMs(uint32_t ms) override {
        for (uint32_t i = 0; i < ms; ++i) {
            hal.port.runOneMs();
            (void)core.tick();
        }
    }
};

class Comms final : public ICommsBusHal {
public:
    Comms(SmartAdapterProxy& proxy, VendorId vendor) : proxy_(proxy), vendor_(vendor) {}
    bool readAdapterIdEeprom(AdapterDescriptor& out) override { out.vendor = vendor_; return true; }
    std::size_t oneWireTransact(const uint8_t*, std::size_t, uint8_t*, std::size_t) override { return 0; }
    std::size_t serialTransact(const uint8_t* tx, std::size_t n, uint8_t* rx, std::size_t m) override {
        return proxy_.serialTransact(tx, n, rx, m);
    }

private:
    SmartAdapterProxy& proxy_;
    VendorId vendor_;
};

struct Bench {
    SimulatedDock dock;
    NoFlasher flasher{};
    NoImages images{};
    SmartAdapterProxy proxy{dock, flasher, images};
    Comms comms;
    Power power{};
    NoStorage storage{};
    Screen screen{};
    ProtocolRegistry registry{};
    CellBridgeService service{power, comms, storage, screen, registry};
    PackTelemetry telemetry{};
    SimulatedPort& port{dock.hal.port};
    SimulatedPack& pack{dock.hal.port.pack};

    explicit Bench(VendorId vendor) : dock(static_cast<uint8_t>(vendor)), comms(proxy, vendor) {
        ProtocolRegistry::registerDefaultProtocols(registry);
        service.setAdapterBridge(&proxy);
    }
    OperationResult inspect() {
        AdapterDescriptor adapter{};
        return service.inspectPack(telemetry, adapter, dock.hal.millis());
    }
    [[nodiscard]] std::string model() const { return telemetry.model.data(); }
};

// ---------------------------------------------------------------- the three packs
Bytes milwaukeeQuery(uint16_t address, uint8_t len) {
    Bytes q{0x01, 0x04, 0x03, static_cast<uint8_t>(address >> 8U), static_cast<uint8_t>(address), len};
    unsigned sum = 0U;
    for (const uint8_t b : q) { sum += b; }
    q.push_back(static_cast<uint8_t>(sum >> 8U));
    q.push_back(static_cast<uint8_t>(sum));
    return q;
}

Bytes milwaukeeAnswer(const Bytes& data) {
    Bytes a{0x81, 0x04, static_cast<uint8_t>(data.size())};
    a.insert(a.end(), data.begin(), data.end());
    unsigned sum = 0U;
    for (const uint8_t b : a) { sum += b; }
    a.push_back(static_cast<uint8_t>(sum >> 8U));
    a.push_back(static_cast<uint8_t>(sum));
    return a;
}

const Bytes kTypeQuery = milwaukeeQuery(0x0004, 5), kCellQuery = milwaukeeQuery(0x400A, 10);
const Bytes kAdcQuery = milwaukeeQuery(0x4014, 2), kForgeTempQuery = milwaukeeQuery(0x401F, 2);
const Bytes kCountQuery = milwaukeeQuery(0x901A, 4);

struct MilwaukeeBench : Bench {
    bool synced{false};
    uint64_t synced_session{0};

    MilwaukeeBench() : Bench(VendorId::MilwaukeeM18) {
        pack.bit_us = 208.33;
        pack.msb_first = true;
        pack.answers = {{{0xAA}, {0xAA}},
                        {kTypeQuery, {0x81, 0x04, 0x05, 0x01, 0x32, 0xD7, 0x5E, 0x77, 0x02, 0x69}},
                        {kCellQuery, {0x81, 0x04, 0x0A, 0x0D, 0xF3, 0x0E, 0x0B, 0x0E, 0x14, 0x0E, 0x0F, 0x0E, 0x24, 0x02, 0x19}},
                        {kAdcQuery, {0x81, 0x04, 0x02, 0x02, 0xC9, 0x01, 0x52}},
                        {kForgeTempQuery, {0x82, 0x04}},
                        {kCountQuery, milwaukeeAnswer({0x00, 0x00, 0x00, 0x7B})}};
        // J2 has to be high for a while, then the pack wants the sync byte, once in every session.
        pack.is_awake_for = [this](const Bytes& command, double now_us) {
            if (command == Bytes{0xAA}) {
                synced = now_us - static_cast<double>(port.opened_us) > 250000.0;
                synced_session = port.opened_us;
                return synced;
            }
            return synced && synced_session == port.opened_us;
        };
    }
};

Bytes xgt(uint8_t high, uint8_t low, uint16_t value = 0U) {
    Bytes m{0xCC, 0, 0xC0, high, low, 0, 0, 0x33};
    if (value != 0U) { m[4] = static_cast<uint8_t>(value); m[5] = static_cast<uint8_t>(value >> 8U); }
    unsigned sum = 0U;
    for (const uint8_t b : m) { sum += b; }
    m[1] = static_cast<uint8_t>(sum);
    return m;
}

const Bytes kXgtModelQuery{0xA5, 0xA5, 0x00, 0x1A, 0x50, 0x2B, 0x4D, 0x4C, 0x00, 0xCB, 0x13, 0x07, 0x00, 0x06, 0x00, 0x03,
                           0x00, 0x01, 0x13, 0x0B, 0x02, 0x3B, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF};

struct XgtBench : Bench {
    double woken_us{0};

    XgtBench() : Bench(VendorId::MakitaXgt40V) {
        port.one_wire = true;
        pack.even_parity = true;
        pack.msb_first = true;
        pack.answer_delay_us = 10000.0;
        pack.answers = {
            {{0xCC, 0x13, 0xC0, 0x00, 0x54, 0x00, 0x00, 0x33}, {0xCC, 0xE9, 0xC0, 0x00, 0x2A, 0x00, 0x00, 0x33}},
            {{0xCC, 0x1F, 0xC0, 0x00, 0x60, 0x00, 0x00, 0x33}, xgt(0x00, 0x00)},  // not in the recording
            {{0xCC, 0xC2, 0xC0, 0x03, 0x00, 0x00, 0x00, 0x33}, {0xCC, 0xC6, 0xC0, 0x03, 0x64, 0xA0, 0x00, 0x33}},
            {{0xCC, 0xDC, 0xC0, 0x03, 0x1A, 0x00, 0x00, 0x33}, {0xCC, 0x4B, 0xC0, 0x03, 0x7E, 0x0B, 0x00, 0x33}},
            {kXgtModelQuery, {0xA5, 0xA5, 0x00, 0x12, 0x90, 0x1F, 0x4D, 0x4C, 0x00, 0xCB, 0x33, 0x07, 0x00, 0x0E, 0x00, 0x01,
                              0x00, 0x00, 0x13, 0x0B, 0x20, 0x46, 0x30, 0x35, 0x30, 0x34, 0x4C, 0x42, 0x04, 0x49, 0xFF, 0xFF}}};
        const uint16_t recorded_mv[] = {4106, 4106, 4104, 4107, 4106, 4106, 4104, 4106, 4107, 4109};
        for (uint8_t i = 0; i < 10U; ++i) {
            pack.answers[xgt(0x03, static_cast<uint8_t>(2U * (i + 1U)))] = xgt(0x03, 0x00, recorded_mv[i]);
        }
        pack.is_awake_for = [this](const Bytes& command, double now_us) {
            if (command == Bytes{0x00}) { woken_us = now_us; }
            return woken_us > 0.0 && now_us - woken_us > 100000.0;  // deaf for 100 ms after the wake byte
        };
    }
};

std::string hikokiAnswer(int number, const std::vector<unsigned>& fields) {
    std::string a = "A" + std::to_string(number) + "\r\n" + std::to_string(fields.size() + 1U) + "\r\n";
    unsigned sum = 0U;
    for (const unsigned f : fields) { sum += f; a += std::to_string(f) + "\r\n"; }
    return a + std::to_string(sum & 0xFFFFU) + "\r\n";
}

struct HikokiBench : Bench {
    std::vector<unsigned> live{200, 1, 1, 31, 14417, 3655, 3646, 3637, 3479, 0, 13945, 0, 29,
                               0, 29, 0, 64, 3, 0, 0, 0, 0, 16, 0, 0};
    std::size_t wakes_heard{0};

    HikokiBench() : Bench(VendorId::HikokiMultiVolt) {
        setModel(2U);
        setLive();
        std::vector<unsigned> usage(48U, 0U);
        usage[2] = 417U;
        usage[15] = 10088U;
        pack.answers[text("R1010\r\n")] = text(hikokiAnswer(1010, usage));
        setErrors({26, 173, 180, 178, 173, 179, 102, 179, 101, 15});
        setSeventhLockByte(0U);
        pack.is_awake_for = [this](const Bytes& command, double) {
            if (command == Bytes(8U, 0x80)) { ++wakes_heard; }
            return wakes_heard >= 40U;
        };
    }
    void setModel(unsigned id) {
        std::vector<unsigned> model{200, 1, id, 18, 1, 1, 1, 0, 19, 1, 26, 13, 42, 20};
        model.resize(71U, 0U);
        pack.answers[text("R1001\r\n")] = text(hikokiAnswer(1001, model));
    }
    void setErrors(const std::vector<unsigned>& codes) {
        std::vector<unsigned> log{200, 1, 64, 3, 0, 0, 0, 0};
        log.insert(log.end(), codes.begin(), codes.end());
        // data of the codes: the 8 here is no code
        log.insert(log.end(), {1, 250, 1, 1, 250, 1, 1, 8, 3, 1, 417, 2, 3, 3, 3, 3, 3, 7, 7, 7});
        pack.answers[text("R1003\r\n")] = text(hikokiAnswer(1003, log));
    }
    void setSeventhLockByte(unsigned bits) {
        std::vector<unsigned> snapshot(80U, 10088U);       // 560 characters
        snapshot[68] = bits;
        pack.answers[text("R1016\r\n")] = text(hikokiAnswer(1016, snapshot));
    }
    void setLive() { pack.answers[text("R1004\r\n")] = text("\r\n" + hikokiAnswer(1004, live)); }
    void makeHealthy() {
        live = {200, 1, 0, 0, 19500, 3900, 3901, 3902, 3899, 3898, 19480, 0, 24, 0, 24, 0, 0, 1, 0, 0, 0, 0, 16, 0, 0};
        setLive();
    }
};

// ---------------------------------------------------------------- tests
void testPublishedMilwaukeePackIsRead() {
    MilwaukeeBench b;
    CHECK(b.inspect().ok);
    const PackTelemetry& t = b.telemetry;
    CHECK(t.pack_answered && b.model() == "XC 5.0Ah" && t.cycle_count == 123U && !t.soft_locked);
    CHECK(t.cells_known && t.cell_count == 5U && t.cell_mv[0].value == 3571 && t.cell_mv[4].value == 3620);
    CHECK(t.temp_known && t.temp.value == 217);
    CHECK(b.pack.heard.size() == 5U);                      // the sync byte and 4 queries, none asked twice
    CHECK(b.screen.verdict == "GRN: PACK HEALTHY");
    b.dock.delayMs(150U);
    CHECK(!b.port.is_open);
    CHECK(b.inspect().ok);
    // The pack counts 480 ms of J2 high as a charge.
    CHECK(b.port.longest_idle_ms < 450.0);
}

void testMilwaukeeOddPacks() {
    MilwaukeeBench forge;
    forge.pack.answers[kTypeQuery] = milwaukeeAnswer({0x01, 0x7F, 1, 2, 3});
    forge.pack.answers[kForgeTempQuery] = milwaukeeAnswer({0x18, 0x80});
    CHECK(forge.inspect().ok && forge.model() == "Forge 8.0Ah" && forge.telemetry.temp.value == 245);

    MilwaukeeBench unknown;
    unknown.pack.answers[kTypeQuery] = milwaukeeAnswer({0x03, 0xE7, 1, 2, 3});
    unknown.pack.answers[kAdcQuery] = {0x82, 0x04};
    unknown.pack.answers[kCellQuery] = {0x82, 0x04};
    unknown.pack.answers[kCountQuery] = milwaukeeAnswer({0, 1, 0, 0});
    CHECK(unknown.inspect().ok && unknown.model() == "type 999" && !unknown.telemetry.temp_known);
    CHECK(!unknown.telemetry.cells_known && unknown.screen.verdict == "YLW: VOLTAGE ONLY");
    CHECK(unknown.telemetry.cycle_count == 0xFFFFU);

    MilwaukeeBench low;
    low.pack.answers[kCellQuery] = milwaukeeAnswer({0x0F, 0, 0x0F, 0, 0x07, 0, 0x0F, 0, 0x0F, 0});
    CHECK(low.inspect().ok && low.screen.verdict == "RED: CELL TOO LOW");
}

void testSilentMilwaukeePackIsLeftAloneSoon() {
    MilwaukeeBench b;
    b.pack.docked = false;
    CHECK(!b.inspect().ok && !b.telemetry.pack_answered && b.screen.verdict == "YLW: VOLTAGE ONLY");
    CHECK(!b.port.is_open && b.port.longest_idle_ms < 450.0);
    CHECK(b.port.shortest_rest_ms >= 300.0);               // asked twice, and J2 was low for as long as the source keeps it

    MilwaukeeBench deaf;                                   // syncs, then says nothing more
    deaf.pack.answers.erase(kTypeQuery);
    CHECK(!deaf.inspect().ok);
    deaf.dock.delayMs(300U);
    CHECK(!deaf.port.is_open && deaf.port.longest_idle_ms < 450.0);
}

void testNoiseDoesNotKeepJ2High() {
    MilwaukeeBench b;
    b.pack.talks_without_end = true;
    b.pack.answers[kTypeQuery] = Bytes(600U, 0x55);        // 1.3 s without a pause
    CHECK(!b.inspect().ok);
    b.dock.delayMs(150U);
    CHECK(!b.port.is_open && b.port.longest_idle_ms < 480.0);
}

void testAdapterTakenOffEndsTheReading() {
    HikokiBench b;
    b.dock.adapter_gone = true;
    CHECK(!b.inspect().ok);
    CHECK(b.dock.failed_reads <= 20U);                     // two queries, and no waiting for the wake-up
}

void testRecordedXgtPackIsRead() {
    XgtBench b;
    CHECK(b.inspect().ok);
    const PackTelemetry& t = b.telemetry;
    CHECK(t.pack_answered && b.model() == "BL4050F" && t.cycle_count == 42U && !t.soft_locked);
    CHECK(t.cells_known && t.cell_count == 10U && t.cell_mv[0].value == 4106 && t.cell_mv[9].value == 4109);
    CHECK(t.temp_known && t.temp.value == 211);
    CHECK(b.pack.heard.size() == 16U);                     // the wake byte and 15 queries, none asked twice
    CHECK(b.screen.verdict == "GRN: PACK HEALTHY");
}

void testLockedAndOddXgtPacks() {
    XgtBench b;
    b.pack.answers[xgt(0x00, 0x60)] = xgt(0x00, 0x03);
    b.pack.answers[xgt(0x03, 0x1A)] = xgt(0x05, 0x00, 2942U);  // an answer to something else
    b.pack.answers[kXgtModelQuery][25] ^= 0x01U;
    CHECK(b.inspect().ok && b.telemetry.soft_locked && b.telemetry.fault_code == 3U);
    CHECK(!b.telemetry.temp_known && b.model().empty() && b.screen.verdict == "YLW: PACK LOCKED");

    XgtBench cell;
    cell.pack.answers[xgt(0x03, 0x08)] = xgt(0x03, 0x00, 1000U);
    CHECK(cell.inspect().ok && !cell.telemetry.cells_known);  // 3 V away from the pack voltage it tells
}

void testPublishedHikokiPackIsRead() {
    HikokiBench b;
    CHECK(b.inspect().ok);
    const PackTelemetry& t = b.telemetry;
    CHECK(t.pack_answered && b.model() == "BSL36A18" && t.cycle_count == 417U);
    CHECK(t.cells_known && t.cell_count == 5U && t.cell_mv[0].value == 3655 && t.cell_mv[4].value == 0);
    CHECK(t.temp_known && t.temp.value == 290 && t.soft_locked && t.fault_code == 0x0140U);
    CHECK(b.screen.verdict == "RED: CELL TOO LOW");
    CHECK(b.port.is_open);
    b.dock.delayMs(150U);
    CHECK(!b.port.is_open);
}

void testHikokiFlagsAndBanks() {
    HikokiBench b;
    b.makeHealthy();
    CHECK(b.inspect().ok && !b.telemetry.soft_locked && b.screen.verdict == "GRN: PACK HEALTHY");
    b.setModel(10U);                                       // with Bluetooth the same flag is a lock
    CHECK(b.inspect().ok && b.telemetry.soft_locked && b.telemetry.fault_code == 0x0201U);
    b.setModel(2U);
    b.live[10] = 16100U;                                   // one of the five hidden cells is nearly empty
    b.live[11] = 1U;
    b.setLive();
    CHECK(b.inspect().ok && b.telemetry.cell_failure && b.screen.verdict == "YLW: PACK FAULT");
    CHECK(b.telemetry.temp.value == -240);
    b.setModel(13U);                                       // an 18 V pack has one bank
    CHECK(b.inspect().ok && !b.telemetry.cell_failure);
    b.live[24] = 1U;
    b.setLive();
    CHECK(b.inspect().ok && b.telemetry.blown_physical_fuse && b.screen.verdict == "RED: FUSE BLOWN");
    b.setModel(6U);                                        // 12 V
    CHECK(b.inspect().ok && !b.telemetry.cells_known && b.model().empty());
}

void testHikokiLogAndSeventhLockByte() {
    HikokiBench b;
    b.makeHealthy();
    b.setErrors({0, 0, 108, 0, 0, 0, 0, 0, 0, 0});         // over-charged once
    CHECK(b.inspect().ok && b.telemetry.cell_failure && b.screen.verdict == "YLW: PACK FAULT");
    b.setErrors(std::vector<unsigned>(10U, 0U));
    b.setSeventhLockByte(1U);
    CHECK(b.inspect().ok && b.telemetry.fault_code == 0x0701U && b.screen.verdict == "YLW: PACK LOCKED");
    b.pack.answers.erase(text("R1016\r\n"));               // some packs do not know it
    CHECK(b.inspect().ok && b.screen.verdict == "GRN: PACK HEALTHY");
    b.pack.answers.erase(text("R1003\r\n"));               // all packs know this one
    CHECK(!b.inspect().ok && !b.telemetry.cell_failure);
}

void testBrokenHikokiAnswersAreRefused() {
    const std::string good = hikokiAnswer(1001, {200, 1, 2});
    const std::string broken[] = {"O\r\n", "A\r\n", "A1001", "A1002" + good.substr(5), "A1001\r\n0\r\n0\r\n",
                                  "A1001\r\n99\r\n1\r\n", "A1001\r\n4\r\n200\r\n1\r\n2\r\n204\r\n",
                                  "A1001\r\n4\r\n200\r\n1\r\n2\r\n203", "A1001\r\n4\r\n2x0\r\n1\r\n2\r\n203\r\n",
                                  "A1001\r\n4\r\n9999999\r\n1\r\n2\r\n203\r\n"};
    for (const std::string& answer : broken) {
        HikokiBench b;
        b.pack.answers[text("R1001\r\n")] = text(answer);
        CHECK(!b.inspect().ok && !b.telemetry.pack_answered);
    }
    HikokiBench b;
    b.live.resize(20U);                                    // the fuse would be missing
    b.setLive();
    CHECK(!b.inspect().ok);
}

void testForeignVoltageKeepsHikokiLinesOff() {
    HikokiBench b;
    b.port.foreign_voltage = true;
    CHECK(!b.inspect().ok && !b.port.is_open && b.pack.heard.empty());
}

template <typename BrandBench>
void testClockErrorAndDisturbance() {
    for (const double error : {0.97, 1.03}) {
        BrandBench b;
        b.pack.bit_us *= error;
        CHECK(b.inspect().ok && b.telemetry.cells_known && !b.model().empty());
    }
    BrandBench b;
    CHECK(b.inspect().ok);
    b.pack.disturbed_answers = 1;                          // one wrong bit: asked again, never shown
    const Millivolts first = b.telemetry.cell_mv[0];
    (void)b.inspect();
    CHECK(!b.telemetry.cells_known || b.telemetry.cell_mv[0] == first);
}

template <typename BrandBench>
void testOnlyReadQueriesReachThePack(const std::vector<Bytes>& refused) {
    BrandBench b;
    for (const Bytes& command : refused) {
        uint8_t reply[64]{};
        CHECK(b.proxy.serialTransact(command.data(), command.size(), reply, sizeof(reply)) == 0U);
    }
    CHECK(!b.port.is_open && b.pack.heard.empty());

    CHECK(b.inspect().ok);
    for (const PowerOp op : {PowerOp::kSoftLockoutReset, PowerOp::kExternalBalance, PowerOp::kPulseIr,
                             PowerOp::kWakePrecharge}) {
        b.dock.delayMs(1000U);
        CHECK(b.service.requestPowerOp(op, b.dock.hal.millis()));
        CHECK(!b.service.confirmPowerOp(b.dock.hal.millis()).ok);
    }
    CHECK(b.power.switched_on == 0);
    for (const Bytes& command : b.pack.heard) {
        CHECK(std::find(refused.begin(), refused.end(), command) == refused.end());
    }
}

// Milwaukee stays closed for 300 ms first.
template <typename BrandBench>
bool opensInTime(BrandBench& b) {
    for (int ms = 0; ms < 400 && !b.port.is_open; ++ms) { b.dock.delayMs(1U); }
    return b.port.is_open;
}

template <typename BrandBench>
void testBadFrameOrSilenceClosesTheLine(const Bytes& query) {
    BrandBench b;
    Bytes frame{adapter::reg::kSerialQuery};
    frame.insert(frame.end(), query.begin(), query.end());
    frame.push_back(adapter::crc8(frame.data(), frame.size()));
    CHECK(b.dock.core.onWrite(frame.data(), frame.size()));
    CHECK(!b.dock.core.onWrite(frame.data(), frame.size()));  // one at a time
    CHECK(opensInTime(b));
    Bytes broken = frame;
    broken.back() ^= 0x5AU;
    CHECK(!b.dock.core.onWrite(broken.data(), broken.size()) && !b.port.is_open);
    uint8_t reply[40]{};
    CHECK(b.dock.core.onRead(adapter::reg::kSerialReply, reply, sizeof(reply)) == 37U && reply[0] == 0U);
    b.dock.delayMs(50U);
    CHECK(!b.port.is_open);

    CHECK(b.dock.core.onWrite(frame.data(), frame.size()));
    CHECK(opensInTime(b));
    b.dock.delayMs(adapter::kI2cSilenceFailsafeMs + 2U);      // the base says nothing more
    CHECK(!b.port.is_open);
}

void testWrongParityIsNoticed() {
    for (const bool right : {true, false}) {
        adapter::SoftUart uart;
        uart.open({104U, 1U, true, false});
        const uint8_t query = 0x55U;
        uart.send(&query, 1U);
        while (uart.sending()) { (void)uart.nextLevel(); }
        uart.onEdge(false, 0U);                            // 0x01: start, one mark, seven spaces, parity, stop
        uart.onEdge(true, 104U);
        uart.onEdge(false, 208U);
        uart.onEdge(true, right ? 9U * 104U : 10U * 104U);
        uart.onTime(11U * 104U);
        CHECK(uart.received() == 1U && uart.reply()[0] == 0x01U && uart.disturbed() == !right);
    }
}

void testBrandsWithoutASerialLineRefuse() {
    for (const uint8_t brand : {adapter::brand::kMakitaLxt, adapter::brand::kDewaltFlexVolt}) {
        SimulatedDock dock(brand);
        Bytes frame{adapter::reg::kSerialQuery};
        frame.insert(frame.end(), kTypeQuery.begin(), kTypeQuery.end());
        frame.push_back(adapter::crc8(frame.data(), frame.size()));
        CHECK(!dock.core.onWrite(frame.data(), frame.size()));
        dock.delayMs(20U);
        CHECK(!dock.hal.port.is_open);
    }
}

}  // namespace

int main() {
    testPublishedMilwaukeePackIsRead();
    testMilwaukeeOddPacks();
    testSilentMilwaukeePackIsLeftAloneSoon();
    testNoiseDoesNotKeepJ2High();
    testAdapterTakenOffEndsTheReading();
    testRecordedXgtPackIsRead();
    testLockedAndOddXgtPacks();
    testPublishedHikokiPackIsRead();
    testHikokiFlagsAndBanks();
    testHikokiLogAndSeventhLockByte();
    testBrokenHikokiAnswersAreRefused();
    testForeignVoltageKeepsHikokiLinesOff();
    testClockErrorAndDisturbance<MilwaukeeBench>();
    testClockErrorAndDisturbance<XgtBench>();
    testClockErrorAndDisturbance<HikokiBench>();
    // The write command of an M18 pack, its charger commands, an unlisted address, a wrong sum
    testOnlyReadQueriesReachThePack<MilwaukeeBench>({{0x01, 0x05, 0x03, 0x00, 0x23, 0x41, 0x00, 0x6D},
                                                     {0x01, 0x05, 0x03, 0x40, 0x0A, 0x0A, 0x00, 0x5D},
                                                     {0x60, 0x04, 0x08, 0x01, 0x2C, 0x17, 0x70, 0x17, 0x70, 0x02, 0x0D, 0x01, 0xB6},
                                                     {0x55, 0x04, 0x00, 0x00, 0x59},
                                                     milwaukeeQuery(0x0023, 20),
                                                     {0x01, 0x04, 0x03, 0x40, 0x0A, 0x0A, 0x00, 0x00}});
    // Both parts of the published XGT reset, the histograms, a wrong sum
    testOnlyReadQueriesReachThePack<XgtBench>({{0xCC, 0x13, 0xD9, 0x96, 0xA5, 0x00, 0x00, 0x33},
                                               {0xCC, 0x00, 0xD2, 0x2F, 0x00, 0x00, 0x00, 0x33},
                                               xgt(0x00, 0x24), xgt(0x03, 0x1E),
                                               {0xCC, 0x00, 0xC0, 0x03, 0x02, 0x00, 0x00, 0x33}});
    testOnlyReadQueriesReachThePack<HikokiBench>({text("R1012\r\n"), text("W1012\r\n"), text("R1001"), text("R1004\r\r"), {0x80}});
    testBadFrameOrSilenceClosesTheLine<MilwaukeeBench>(kTypeQuery);
    testBadFrameOrSilenceClosesTheLine<XgtBench>(xgt(0x00, 0x54));
    testBadFrameOrSilenceClosesTheLine<HikokiBench>(text("R1001\r\n"));
    testWrongParityIsNoticed();
    testBrandsWithoutASerialLineRefuse();
    if (failures == 0) { std::printf("test_serial_links: ALL PASS\n"); }
    return failures == 0 ? 0 : 1;
}
