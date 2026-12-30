#include "SerialBrands.hpp"

#include "AdapterCore.hpp"

#include <algorithm>
#include <iterator>

namespace cellbridge::adapter {

namespace {

// github.com/mnh-jansson/m18-protocol: read command, address, length, sum of the bytes before it.
bool isMilwaukeeReadQuery(const uint8_t* q, std::size_t len) {
    struct Field { uint16_t address; uint8_t len; };
    constexpr Field kFields[] = {
        {0x0004U, 5U},   // type and serial number
        {0x400AU, 10U},  // cell voltages
        {0x4014U, 2U},   // temperature
        {0x401FU, 2U},   // temperature of Forge packs
        {0x901AU, 4U},   // charge count
    };
    if (len != 8U || q[0] != 0x01U || q[1] != 0x04U || q[2] != 0x03U) { return false; }
    const unsigned sum = q[0] + q[1] + q[2] + q[3] + q[4] + q[5];
    if (((q[6] << 8U) | q[7]) != static_cast<int>(sum)) { return false; }
    return std::any_of(std::begin(kFields), std::end(kFields), [q](const Field& f) {
        return ((q[3] << 8U) | q[4]) == f.address && q[5] == f.len;
    });
}

// sites.google.com/view/xgtdata (Makita's own tester) and github.com/twaymouth/XGT-Tester.
bool isXgtReadQuery(const uint8_t* q, std::size_t len) {
    constexpr uint8_t kModel[] = {0xA5U, 0xA5U, 0x00U, 0x1AU, 0x50U, 0x2BU, 0x4DU, 0x4CU, 0x00U, 0xCBU, 0x13U,
                                  0x07U, 0x00U, 0x06U, 0x00U, 0x03U, 0x00U, 0x01U, 0x13U, 0x0BU, 0x02U, 0x3BU,
                                  0xFFU, 0xFFU, 0xFFU, 0xFFU, 0xFFU, 0xFFU, 0xFFU, 0xFFU, 0xFFU, 0xFFU};
    if (len == sizeof(kModel)) { return std::equal(q, q + len, kModel); }
    if (len != 8U || q[0] != 0xCCU || q[2] != 0xC0U || q[5] != 0U || q[6] != 0U || q[7] != 0x33U) { return false; }
    if (q[1] != static_cast<uint8_t>(q[0] + q[2] + q[3] + q[4] + q[7])) { return false; }
    constexpr uint8_t kChargeCount = 0x54U, kLockState = 0x60U, kLastTemperature = 0x1CU;
    if (q[3] == 0x00U) { return q[4] == kChargeCount || q[4] == kLockState; }
    return q[3] == 0x03U && q[4] <= kLastTemperature && q[4] % 2U == 0U;  // voltages, then temperatures
}

// Register numbers: github.com/TheRepairforge/PocketOBI-BSL. R1012 is its reset and must never get through.
bool isHikokiReadQuery(const uint8_t* q, std::size_t len) {
    constexpr uint8_t kRegisters[][7] = {
        {'R', '1', '0', '0', '1', '\r', '\n'},  // model
        {'R', '1', '0', '0', '3', '\r', '\n'},  // latest errors
        {'R', '1', '0', '0', '4', '\r', '\n'},  // voltages, temperature, lock flags
        {'R', '1', '0', '1', '0', '\r', '\n'},  // charge count
        {'R', '1', '0', '1', '6', '\r', '\n'},  // seventh byte of lock flags
    };
    return len == 7U && std::any_of(std::begin(kRegisters), std::end(kRegisters),
                                    [q](const uint8_t (&r)[7]) { return std::equal(q, q + 7U, r); });
}

constexpr uint8_t kMilwaukeeSync[] = {0xAAU};
constexpr uint8_t kXgtWake[] = {0x00U};
constexpr uint8_t kHikokiWake[] = {0x80U, 0x80U, 0x80U, 0x80U, 0x80U, 0x80U, 0x80U, 0x80U};

constexpr SerialBrand kSerialBrands[] = {
    // 4800 baud. A pack counts J2 high for 480 ms as a charge: no wait below may keep the idle line high that long
    {brand::kMilwaukeeM18, {208U, 2U, false, true}, 300U, 300U, kMilwaukeeSync, 1U, 1U, 100U, true, 10U, 300U, 300U,
     20U, 350U, 50U, isMilwaukeeReadQuery},
    // 9600 baud. The pack ignores everything for 100 ms after the wake byte
    {brand::kXgt40V, {104U, 1U, true, true}, 0U, 5U, kXgtWake, 1U, 1U, 0U, false, 110U, 100U, 100U, 5U, 200U, 5U,
     isXgtReadQuery},
    {brand::kHikokiMultiVolt, {104U, 1U, false, false}, 0U, 50U, kHikokiWake, 8U, 50U, 15U, false, 150U, 800U, 400U,
     40U, 1500U, 5U, isHikokiReadQuery},
};

}  // namespace

const SerialBrand* findSerialBrand(uint8_t brand_code) noexcept {
    for (const auto& b : kSerialBrands) {
        if (b.brand_code == brand_code) { return &b; }
    }
    return nullptr;
}

}  // namespace cellbridge::adapter
