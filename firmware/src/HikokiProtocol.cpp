#include "cellbridge/HikokiProtocol.hpp"

#include <algorithm>
#include <cstdio>
#include <cstdlib>

namespace cellbridge {

namespace {

constexpr uint16_t kModelRegister = 1001U, kErrorRegister = 1003U, kLiveRegister = 1004U;
constexpr uint16_t kUsageRegister = 1010U, kSnapshotRegister = 1016U;

// An answer in text, one number per line: "A" with the register, count, fields, sum of the fields. The count includes
// the sum.
class RegisterReply {
public:
    [[nodiscard]] bool parse(const char* text, std::size_t len, uint16_t expected_register) noexcept {
        const char* const end = text + len;
        const char* at = std::find(text, end, 'A');
        if (at == end) { return false; }
        ++at;
        uint32_t number = 0U;
        if (!nextNumber(at, end, number) || number != expected_register) { return false; }
        uint32_t declared = 0U;
        if (!nextNumber(at, end, declared) || declared == 0U || declared - 1U > fields_.size()) { return false; }
        count_ = declared - 1U;
        uint32_t sum = 0U;
        for (std::size_t i = 0; i < count_; ++i) {
            if (!nextNumber(at, end, fields_[i])) { return false; }
            sum += fields_[i];
        }
        return nextNumber(at, end, number) && number == (sum & 0xFFFFU);
    }
    [[nodiscard]] std::size_t count() const noexcept { return count_; }
    [[nodiscard]] uint32_t operator[](std::size_t i) const noexcept { return fields_[i]; }

private:
    // Moves past the line end that must follow the digits: a cut answer has none.
    static bool nextNumber(const char*& at, const char* end, uint32_t& out) noexcept {
        constexpr int kMaxDigits = 6;
        out = 0U;
        int digits = 0;
        for (; at != end && *at >= '0' && *at <= '9'; ++at, ++digits) {
            if (digits == kMaxDigits) { return false; }
            out = out * 10U + static_cast<uint32_t>(*at - '0');
        }
        if (digits == 0 || at == end || (*at != '\r' && *at != '\n')) { return false; }
        while (at != end && (*at == '\r' || *at == '\n')) { ++at; }
        return true;
    }

    std::array<uint32_t, 80> fields_{};
    std::size_t count_{0U};
};

bool readRegister(ICommsBusHal& bus, uint16_t number, RegisterReply& out) {
    std::array<char, 9> query{};
    const int query_len = std::snprintf(query.data(), query.size(), "R%u\r\n", static_cast<unsigned>(number));
    for (int attempt = 0; attempt < 2; ++attempt) {
        std::array<uint8_t, 768> reply{};
        const std::size_t n = bus.serialTransact(reinterpret_cast<const uint8_t*>(query.data()),
                                                 static_cast<std::size_t>(query_len), reply.data(), reply.size());
        if (n > 0U && out.parse(reinterpret_cast<const char*>(reply.data()), n, number)) { return true; }
    }
    return false;
}

const char* productOf(uint32_t model) noexcept {
    switch (model) {
        case 2: return "BSL36A18";
        case 3: return "BSL36B18";
        case 9: return "BSL36C18";
        case 10: return "BSL36A18B";
        case 11: return "BSL36B18B";
        case 13: return "BSL1820M";
        case 14: return "BSL1830M";
        case 15: return "BSL1840M";
        case 16: return "BSL1850MA";
        case 17: case 25: return "BSL36A18X";
        case 18: case 27: return "BSL36B18X";
        case 19: case 26: return "BSL36A18BX";
        case 20: case 28: return "BSL36B18BX";
        case 22: return "BSL3640MVT";
        case 23: return "BSL3640MVBT";
        default: return nullptr;  // the 12 V packs have another cell layout, which no source has read yet
    }
}

bool hasOneBank(uint32_t model) noexcept { return model >= 13U && model <= 16U; }

bool isLockFlagOfModel(uint32_t model, std::size_t flag_byte, uint32_t bits) noexcept {
    // Bit 0 of the second byte was seen on working packs. Only on the packs with Bluetooth is it a lock.
    const bool has_bluetooth = model == 10U || model == 11U || model == 19U || model == 20U || model == 23U ||
                               model == 26U || model == 28U;
    return (flag_byte == 1U && !has_bluetooth ? bits & ~1U : bits) != 0U;
}

// Codes in the pack's log that the source treats as lasting damage: over-charge, internal short, broken thermistor.
bool isDamageCode(uint32_t code) noexcept {
    switch (code) {
        case 8: case 9: case 108: case 109: case 216: case 217:
        case 186: case 187: case 188:
        case 67: case 68: case 69: case 70: case 75: case 167: case 168: case 169: case 170: case 175:
            return true;
        default:
            return false;
    }
}

bool logShowsDamage(const RegisterReply& errors) noexcept {
    constexpr std::size_t kFirstCode = 8U, kCodes = 10U;
    for (std::size_t i = 0; i < kCodes; ++i) {
        if (isDamageCode(errors[kFirstCode + i])) { return true; }
    }
    return false;
}

void readLiveValues(const RegisterReply& live, uint32_t model, PackTelemetry& out) {
    constexpr std::size_t kLowBank = 4U, kFirstCell = 5U, kHighBank = 10U, kTempSign = 11U, kTemp = 12U;
    constexpr std::size_t kLockFlags = 16U, kLockFlagBytes = 6U, kFuse = 24U;
    constexpr uint8_t kCells = 5U;
    constexpr int32_t kMaxPlausibleCellMv = 5000, kMaxSumErrorMv = 1000;
    constexpr int32_t kMaxBankDifferenceMv = 500;
    constexpr uint32_t kMaxPlausibleC = 100U;

    for (std::size_t i = 0; i < kLockFlagBytes && out.fault_code == 0U; ++i) {
        const uint32_t bits = std::min<uint32_t>(live[kLockFlags + i], 0xFFU);
        if (isLockFlagOfModel(model, i, bits)) { out.fault_code = static_cast<uint16_t>(((i + 1U) << 8U) | bits); }
    }
    out.soft_locked = out.fault_code != 0U;
    out.blown_physical_fuse = live[kFuse] != 0U;
    if (live[kTemp] <= kMaxPlausibleC) {
        const int32_t deci_c = static_cast<int32_t>(live[kTemp]) * 10;
        out.temp = DeciCelsius{static_cast<int16_t>(live[kTempSign] != 0U ? -deci_c : deci_c)};
        out.temp_known = true;
    }
    if (productOf(model) == nullptr) { return; }

    const int32_t low_bank_mv = static_cast<int32_t>(live[kLowBank]);
    const int32_t high_bank_mv = static_cast<int32_t>(live[kHighBank]);
    std::array<Millivolts, PackTelemetry::kMaxCells> cell_mv{};
    int32_t sum = 0;
    for (uint8_t i = 0; i < kCells; ++i) {
        cell_mv[i] = Millivolts{static_cast<int32_t>(live[kFirstCell + i])};
        if (cell_mv[i].value > kMaxPlausibleCellMv) { return; }
        sum += cell_mv[i].value;
    }
    if (std::abs(sum - low_bank_mv) > kMaxSumErrorMv) { return; }
    out.cell_mv = cell_mv;
    out.cell_count = kCells;
    out.cells_known = true;
    // A 36 V pack tells the other five cells only as one voltage: without this a dead cell there would look healthy.
    out.cell_failure = out.cell_failure || (!hasOneBank(model) && std::abs(high_bank_mv - low_bank_mv) > kMaxBankDifferenceMv);
}

}  // namespace

bool HikokiProtocol::readTelemetry(ICommsBusHal& bus, IPowerStageHal& pwr, PackTelemetry& out) const {
    constexpr std::size_t kLiveFields = 25U, kErrorFields = 18U, kModelField = 2U, kChargesField = 2U;
    constexpr std::size_t kSeventhLockByte = 68U;
    out = PackTelemetry{};
    out.vendor = vendorId();
    out.pack_voltage = pwr.readPackVoltage();
    out.pack_voltage_known = out.pack_voltage.value >= 0;

    // The model decides what the flags and voltages mean. Without the log a damaged pack could look healthy.
    RegisterReply reply{};
    if (!readRegister(bus, kModelRegister, reply) || reply.count() <= kModelField) { return false; }
    const uint32_t model = reply[kModelField];
    if (!readRegister(bus, kErrorRegister, reply) || reply.count() < kErrorFields) { return false; }
    out.cell_failure = logShowsDamage(reply);
    if (!readRegister(bus, kLiveRegister, reply) || reply.count() < kLiveFields) {
        out.cell_failure = false;
        return false;
    }
    out.pack_answered = true;
    if (const char* const product = productOf(model); product != nullptr) {
        std::snprintf(out.model.data(), out.model.size(), "%s", product);
    }
    readLiveValues(reply, model, out);
    if (readRegister(bus, kUsageRegister, reply) && reply.count() > kChargesField) {
        out.cycle_count = static_cast<uint16_t>(std::min<uint32_t>(reply[kChargesField], 0xFFFFU));
    }
    // Some packs do not know this register.
    if (readRegister(bus, kSnapshotRegister, reply) && reply.count() > kSeventhLockByte &&
        reply[kSeventhLockByte] != 0U) {
        out.soft_locked = true;
        if (out.fault_code == 0U) {
            out.fault_code = static_cast<uint16_t>((7U << 8U) | std::min<uint32_t>(reply[kSeventhLockByte], 0xFFU));
        }
    }
    return true;
}

}  // namespace cellbridge
