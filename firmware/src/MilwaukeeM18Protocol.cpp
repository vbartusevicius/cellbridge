#include "cellbridge/MilwaukeeM18Protocol.hpp"

#include <algorithm>
#include <cstdio>
#include <numeric>

namespace cellbridge {

namespace {

constexpr uint16_t kTypeAndSerial = 0x0004U, kCellVoltages = 0x400AU, kTemperature = 0x4014U;
constexpr uint16_t kForgeTemperature = 0x401FU, kChargeCount = 0x901AU;

uint16_t readBe16(const uint8_t* p) noexcept { return static_cast<uint16_t>((p[0] << 8U) | p[1]); }

uint16_t sumOf(const uint8_t* bytes, std::size_t len) noexcept {
    return static_cast<uint16_t>(std::accumulate(bytes, bytes + len, 0U));
}

template <std::size_t Len>
bool readField(ICommsBusHal& bus, uint16_t address, std::array<uint8_t, Len>& data) {
    constexpr uint8_t kAnswer = 0x81U, kRefused = 0x82U;
    constexpr std::size_t kHead = 3U;
    std::array<uint8_t, 8> query{0x01U, 0x04U, 0x03U, static_cast<uint8_t>(address >> 8U),
                                 static_cast<uint8_t>(address & 0xFFU), static_cast<uint8_t>(Len)};
    const uint16_t query_sum = sumOf(query.data(), 6U);
    query[6] = static_cast<uint8_t>(query_sum >> 8U);
    query[7] = static_cast<uint8_t>(query_sum & 0xFFU);

    for (int attempt = 0; attempt < 2; ++attempt) {
        std::array<uint8_t, kHead + Len + 2U> reply{};
        const std::size_t n = bus.serialTransact(query.data(), query.size(), reply.data(), reply.size());
        if (n > 0U && reply[0] == kRefused) { return false; }
        if (n == reply.size() && reply[0] == kAnswer && reply[2] == Len &&
            sumOf(reply.data(), kHead + Len) == readBe16(&reply[kHead + Len])) {
            std::copy_n(reply.begin() + kHead, Len, data.begin());
            return true;
        }
    }
    return false;
}

const char* productOf(uint16_t type) noexcept {
    switch (type) {
        case 36: return "CP 1.5Ah";
        case 37: return "CP 2.0Ah";
        case 38: return "XC 3.0Ah";
        case 39: return "XC 4.0Ah";
        case 40: case 165: case 306: case 424: return "XC 5.0Ah";
        case 46: return "XC 6.0Ah";
        case 47: return "HD 9.0Ah";
        case 104: return "HO 3.0Ah";
        case 106: return "HO 6.0Ah";
        case 107: return "HO 8.0Ah";
        case 108: return "HO 12.0Ah";
        case 150: return "HO 5.5Ah";
        case 383: return "Forge 8.0Ah";
        case 384: return "Forge 12.0Ah";
        default: return nullptr;
    }
}

void readCells(ICommsBusHal& bus, PackTelemetry& out) {
    constexpr uint8_t kCells = 5U;
    constexpr int32_t kMaxPlausibleCellMv = 5000;
    std::array<uint8_t, 2U * kCells> data{};
    if (!readField(bus, kCellVoltages, data)) { return; }
    std::array<Millivolts, PackTelemetry::kMaxCells> cell_mv{};
    for (uint8_t i = 0; i < kCells; ++i) {
        cell_mv[i] = Millivolts{readBe16(&data[2U * i])};
        if (cell_mv[i].value > kMaxPlausibleCellMv) { return; }
    }
    out.cell_mv = cell_mv;
    out.cell_count = kCells;
    out.cells_known = true;
}

void setTemperature(int32_t deci_c, PackTelemetry& out) {
    constexpr int32_t kMinDeciC = -400, kMaxDeciC = 1000;
    if (deci_c < kMinDeciC || deci_c > kMaxDeciC) { return; }
    out.temp = DeciCelsius{static_cast<int16_t>(deci_c)};
    out.temp_known = true;
}

// Forge packs give 1/256 degrees at an address of their own, the others the ADC value of their thermistor.
void readTemperature(ICommsBusHal& bus, bool is_forge, PackTelemetry& out) {
    std::array<uint8_t, 2> data{};
    if (!is_forge && readField(bus, kTemperature, data) && readBe16(data.data()) != 0U) {
        // The two points that the source estimated: 384 at 50 C and 558 at 35 C, a straight line through them.
        setTemperature(500 - (readBe16(data.data()) - 384) * 150 / (558 - 384), out);
        return;
    }
    if (readField(bus, kForgeTemperature, data)) { setTemperature(readBe16(data.data()) * 10 / 256, out); }
}

void readChargeCount(ICommsBusHal& bus, PackTelemetry& out) {
    std::array<uint8_t, 4> data{};
    if (!readField(bus, kChargeCount, data)) { return; }
    const bool fits = data[0] == 0U && data[1] == 0U;
    out.cycle_count = fits ? readBe16(&data[2]) : uint16_t{0xFFFFU};
}

}  // namespace

bool MilwaukeeM18Protocol::readTelemetry(ICommsBusHal& bus, IPowerStageHal& pwr, PackTelemetry& out) const {
    out = PackTelemetry{};
    out.vendor = vendorId();
    out.pack_voltage = pwr.readPackVoltage();
    out.pack_voltage_known = out.pack_voltage.value >= 0;

    std::array<uint8_t, 5> type_and_serial{};
    if (!readField(bus, kTypeAndSerial, type_and_serial)) { return false; }
    out.pack_answered = true;
    const uint16_t type = readBe16(type_and_serial.data());
    if (const char* const product = productOf(type); product != nullptr) {
        std::snprintf(out.model.data(), out.model.size(), "%s", product);
    } else {
        std::snprintf(out.model.data(), out.model.size(), "type %u", static_cast<unsigned>(type));
    }
    readCells(bus, out);
    readTemperature(bus, type == 383U || type == 384U, out);
    readChargeCount(bus, out);
    return true;
}

}  // namespace cellbridge
