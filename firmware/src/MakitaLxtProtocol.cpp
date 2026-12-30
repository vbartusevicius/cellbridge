#include "cellbridge/MakitaLxtProtocol.hpp"

#include <algorithm>
#include <cstdlib>

namespace cellbridge {

namespace {

constexpr uint8_t kReadInfo[] = {0xCC, 0xAA, 0x00};
constexpr uint8_t kReadVoltages[] = {0xCC, 0xD7, 0x00, 0x00, 0x0C};
constexpr uint8_t kReadTemperature[] = {0xCC, 0xD7, 0x0E, 0x00, 0x02};
constexpr uint8_t kReadModel[] = {0xCC, 0xDC, 0x0C};
constexpr uint8_t kAccepted = 0x06;  // last byte of an answer to a D7 command the pack knows

template <std::size_t CommandLen, std::size_t ReplyLen>
bool query(ICommsBusHal& bus, const uint8_t (&command)[CommandLen], std::array<uint8_t, ReplyLen>& reply) {
    return bus.oneWireTransact(command, CommandLen, reply.data(), ReplyLen) == ReplyLen;
}

uint16_t readLe16(const uint8_t* p) noexcept { return static_cast<uint16_t>(p[0] | (p[1] << 8U)); }

// The 32-byte answer counts in half bytes, the low half of each byte first. Numbers start with their highest one.
class BasicInfo {
public:
    std::array<uint8_t, 32> bytes{};

    [[nodiscard]] uint8_t batteryType() const noexcept { return pair(22U); }
    [[nodiscard]] uint8_t failureCode() const noexcept { return nibble(40U); }
    [[nodiscard]] bool cellFailure() const noexcept { return (nibble(44U) & 0x4U) != 0U; }
    [[nodiscard]] uint16_t chargeCount() const noexcept {
        return static_cast<uint16_t>(((nibble(52U) & 1U) << 12U) | (nibble(53U) << 8U) | pair(54U));
    }
    [[nodiscard]] bool usageIsIntact() const noexcept {
        return checksum(44U, 47U) == nibble(62U) && checksum(48U, 61U) == nibble(63U);
    }
    // Makita's own tester calls a pack dead on a failure code other than 0 and 5, and on a wrong checksum here.
    [[nodiscard]] bool isLocked() const noexcept {
        constexpr uint8_t kNoFailure = 0U, kWarning = 5U;
        const bool intact = checksum(0U, 15U) == nibble(41U) && checksum(16U, 31U) == nibble(42U) &&
                            checksum(32U, 40U) == nibble(43U);
        return !intact || (failureCode() != kNoFailure && failureCode() != kWarning);
    }
    // An idle or shorted line reads all ones or all zeros.
    [[nodiscard]] bool isBlank() const noexcept {
        return std::all_of(bytes.begin(), bytes.end(), [this](uint8_t b) { return b == bytes[0]; }) &&
               (bytes[0] == 0x00U || bytes[0] == 0xFFU);
    }

private:
    [[nodiscard]] uint8_t nibble(std::size_t i) const noexcept {
        return (bytes[i / 2U] >> ((i % 2U) * 4U)) & 0x0FU;
    }
    [[nodiscard]] uint8_t pair(std::size_t i) const noexcept {
        return static_cast<uint8_t>((nibble(i) << 4U) | nibble(i + 1U));
    }
    [[nodiscard]] uint8_t checksum(std::size_t first, std::size_t last) const noexcept {
        unsigned sum = 0U;
        for (std::size_t i = first; i <= last; ++i) { sum += nibble(i); }
        return static_cast<uint8_t>(std::min(sum, 0xFFU) & 0x0FU);
    }
};

// A locked pack answers with wrong checksums, and so does a disturbed line: only the same answer twice is believed.
bool readInfo(ICommsBusHal& bus, BasicInfo& info) {
    if (!query(bus, kReadInfo, info.bytes) || info.isBlank()) { return false; }
    if (!info.isLocked() && info.usageIsIntact()) { return true; }
    BasicInfo again{};
    return query(bus, kReadInfo, again.bytes) && again.bytes == info.bytes;
}

void readCells(ICommsBusHal& bus, uint8_t battery_type, PackTelemetry& out) {
    constexpr uint8_t kFirstFiveCellType = 13U, kTenCellType = 30U;
    constexpr int32_t kMaxPlausibleCellMv = 5000;
    constexpr int32_t kMaxSumErrorMv = 1000;  // the answer has no checksum, but it also carries the pack voltage
    if (battery_type >= kTenCellType) { return; }
    std::array<uint8_t, 13> reply{};
    if (!query(bus, kReadVoltages, reply) || reply.back() != kAccepted) { return; }

    const uint8_t cells = battery_type < kFirstFiveCellType ? 4U : 5U;
    std::array<Millivolts, PackTelemetry::kMaxCells> cell_mv{};
    int32_t sum = 0;
    for (uint8_t i = 0; i < cells; ++i) {
        cell_mv[i] = Millivolts{readLe16(&reply[2U + 2U * i])};
        if (cell_mv[i].value > kMaxPlausibleCellMv) { return; }
        sum += cell_mv[i].value;
    }
    if (std::abs(sum - readLe16(&reply[0])) > kMaxSumErrorMv) { return; }
    out.cell_mv = cell_mv;
    out.cell_count = cells;
    out.cells_known = true;
}

void readTemperature(ICommsBusHal& bus, PackTelemetry& out) {
    constexpr int32_t kZeroCelsiusDeciK = 2731, kMinDeciC = -400, kMaxDeciC = 1000;
    std::array<uint8_t, 3> reply{};
    if (!query(bus, kReadTemperature, reply) || reply.back() != kAccepted) { return; }
    const int32_t deci_c = readLe16(&reply[0]) - kZeroCelsiusDeciK;
    if (deci_c < kMinDeciC || deci_c > kMaxDeciC) { return; }
    out.temp = DeciCelsius{static_cast<int16_t>(deci_c)};
    out.temp_known = true;
}

void readModel(ICommsBusHal& bus, PackTelemetry& out) {
    std::array<uint8_t, 16> reply{};
    if (!query(bus, kReadModel, reply)) { return; }
    const auto end = std::find(reply.begin(), reply.end(), uint8_t{0U});
    const auto is_model_letter = [](uint8_t c) {
        return (c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') || c == '-';
    };
    if (std::all_of(reply.begin(), end, is_model_letter)) { std::copy(reply.begin(), end, out.model.begin()); }
}

}  // namespace

bool MakitaLxtProtocol::readTelemetry(ICommsBusHal& bus, IPowerStageHal& pwr, PackTelemetry& out) const {
    out = PackTelemetry{};
    out.vendor = vendorId();
    out.pack_voltage = pwr.readPackVoltage();
    out.pack_voltage_known = out.pack_voltage.value >= 0;

    BasicInfo info{};
    if (!readInfo(bus, info)) { return false; }
    out.pack_answered = true;
    out.soft_locked = info.isLocked();
    out.fault_code = info.failureCode();
    out.cell_failure = info.cellFailure();
    out.cycle_count = info.chargeCount();
    readCells(bus, info.batteryType(), out);
    readTemperature(bus, out);
    readModel(bus, out);
    return true;
}

}  // namespace cellbridge
