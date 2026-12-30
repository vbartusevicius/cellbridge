#include "cellbridge/MakitaXgtProtocol.hpp"

#include <algorithm>
#include <cstdlib>
#include <numeric>

namespace cellbridge {

namespace {

constexpr uint16_t kChargeCount = 0x0054U, kLockState = 0x0060U;
constexpr uint16_t kPackVoltage = 0x0300U, kTemperature = 0x031AU;

// 8 bytes: CC, sum of the other seven, C0 = read, address, value (low byte first), 0, 33.
class ShortMessage {
public:
    std::array<uint8_t, 8> bytes{};

    [[nodiscard]] static ShortMessage query(uint16_t address) noexcept {
        ShortMessage m{{0xCCU, 0U, 0xC0U, static_cast<uint8_t>(address >> 8U), static_cast<uint8_t>(address & 0xFFU),
                        0U, 0U, 0x33U}};
        m.bytes[1] = m.checksum();
        return m;
    }
    [[nodiscard]] bool answers(const ShortMessage& query) const noexcept {
        return bytes[0] == query.bytes[0] && bytes[7] == query.bytes[7] && bytes[2] == query.bytes[2] &&
               bytes[3] == query.bytes[3] && bytes[1] == checksum();
    }
    [[nodiscard]] uint16_t value() const noexcept { return static_cast<uint16_t>(bytes[4] | (bytes[5] << 8U)); }

private:
    [[nodiscard]] uint8_t checksum() const noexcept {
        return static_cast<uint8_t>(std::accumulate(bytes.begin(), bytes.end(), 0U) - bytes[1]);
    }
};

bool readValue(ICommsBusHal& bus, uint16_t address, uint16_t& value) {
    const ShortMessage query = ShortMessage::query(address);
    for (int attempt = 0; attempt < 2; ++attempt) {
        ShortMessage reply{};
        if (bus.serialTransact(query.bytes.data(), query.bytes.size(), reply.bytes.data(), reply.bytes.size()) ==
                reply.bytes.size() && reply.answers(query)) {
            value = reply.value();
            return true;
        }
    }
    return false;
}

void readCells(ICommsBusHal& bus, PackTelemetry& out) {
    constexpr uint8_t kCells = 10U;
    constexpr int32_t kMaxPlausibleCellMv = 5000;
    constexpr int32_t kMaxSumErrorMv = 1000;
    uint16_t pack_mv = 0U;
    if (!readValue(bus, kPackVoltage, pack_mv)) { return; }
    std::array<Millivolts, PackTelemetry::kMaxCells> cell_mv{};
    int32_t sum = 0;
    for (uint8_t i = 0; i < kCells; ++i) {
        uint16_t mv = 0U;
        if (!readValue(bus, static_cast<uint16_t>(kPackVoltage + 2U * (i + 1U)), mv) || mv > kMaxPlausibleCellMv) { return; }
        cell_mv[i] = Millivolts{mv};
        sum += mv;
    }
    if (std::abs(sum - pack_mv) > kMaxSumErrorMv) { return; }
    out.cell_mv = cell_mv;
    out.cell_count = kCells;
    out.cells_known = true;
}

void readTemperature(ICommsBusHal& bus, PackTelemetry& out) {
    constexpr int32_t kZeroCelsiusDeciK = 2731, kMinDeciC = -400, kMaxDeciC = 1000;
    uint16_t deci_k = 0U;
    if (!readValue(bus, kTemperature, deci_k)) { return; }
    const int32_t deci_c = deci_k - kZeroCelsiusDeciK;
    if (deci_c < kMinDeciC || deci_c > kMaxDeciC) { return; }
    out.temp = DeciCelsius{static_cast<int16_t>(deci_c)};
    out.temp_known = true;
}

// Long messages count in 16-bit words with the high byte first and are filled up with FF.
void readModel(ICommsBusHal& bus, PackTelemetry& out) {
    constexpr uint8_t kQuery[] = {0xA5, 0xA5, 0x00, 0x1A, 0x50, 0x2B, 0x4D, 0x4C, 0x00, 0xCB, 0x13,
                                  0x07, 0x00, 0x06, 0x00, 0x03, 0x00, 0x01, 0x13, 0x0B, 0x02, 0x3B,
                                  0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF};
    constexpr std::size_t kReplyLen = 32U, kStart = 2U, kChecksumLen = 2U, kTextAt = 20U;
    std::array<uint8_t, kReplyLen> reply{};
    if (bus.serialTransact(kQuery, sizeof(kQuery), reply.data(), reply.size()) != kReplyLen) { return; }
    const std::size_t padding = reply[3] & 0x0FU;
    if (reply[0] != kQuery[0] || reply[1] != kQuery[1] || kTextAt + kChecksumLen + padding >= kReplyLen) { return; }
    const std::size_t text_end = kReplyLen - padding - kChecksumLen;
    const unsigned sum = std::accumulate(reply.begin() + kStart, reply.begin() + text_end, 0U);
    if (sum != ((static_cast<unsigned>(reply[text_end]) << 8U) | reply[text_end + 1U])) { return; }

    const auto is_model_letter = [](uint8_t c) { return (c >= 'A' && c <= 'Z') || (c >= '0' && c <= '9'); };
    std::size_t length = 0U;
    for (std::size_t i = text_end; i > kTextAt && is_model_letter(reply[i - 1U]); --i) {  // the text runs backwards
        out.model[length++] = static_cast<char>(reply[i - 1U]);
    }
}

}  // namespace

bool MakitaXgtProtocol::readTelemetry(ICommsBusHal& bus, IPowerStageHal& pwr, PackTelemetry& out) const {
    out = PackTelemetry{};
    out.vendor = vendorId();
    out.pack_voltage = pwr.readPackVoltage();
    out.pack_voltage_known = out.pack_voltage.value >= 0;

    uint16_t lock_state = 0U;
    if (!readValue(bus, kChargeCount, out.cycle_count) || !readValue(bus, kLockState, lock_state)) { return false; }
    out.pack_answered = true;
    out.fault_code = lock_state & 0xFFU;
    out.soft_locked = out.fault_code != 0U;
    readCells(bus, out);
    readTemperature(bus, out);
    readModel(bus, out);
    return true;
}

}  // namespace cellbridge
