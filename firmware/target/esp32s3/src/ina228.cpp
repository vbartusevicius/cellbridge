#include "ina228.hpp"

namespace {
// Register addresses, SLYS021A table 7-3.
constexpr uint8_t REG_CONFIG     = 0x00;
constexpr uint8_t REG_ADC_CONFIG = 0x01;
constexpr uint8_t REG_VSHUNT     = 0x04;
constexpr uint8_t REG_VBUS       = 0x05;
constexpr uint8_t REG_DIAG_ALRT  = 0x0B;
constexpr uint8_t REG_SOVL       = 0x0C;
constexpr uint8_t REG_MFG        = 0x3E;
constexpr uint8_t REG_DIE        = 0x3F;

constexpr uint16_t kConfig = 0x0000U;  // ADCRANGE (bit 4) = 0: +/-163.84 mV
// MODE [15:12] = Bh continuous shunt + bus, VBUSCT [11:9] = 4h 540 us, VSHCT [8:6] = 4h 540 us, AVG [2:0] = 0
constexpr uint16_t kAdcConfig = (0xBU << 12) | (4U << 9) | (4U << 6);
constexpr uint16_t kDiagLatch = 1U << 15;      // ALATCH; CNVR, SLOWALERT, APOL = 0
constexpr uint16_t kDiagConfigMask = 0xF000U;  // the lower bits are status flags
constexpr uint16_t kDiagShuntOver = 1U << 6;   // SHNTOL
constexpr uint16_t kSovl = Ina228::kAlertLimitMv * 1000U / 5U;  // 5 uV/LSB at ADCRANGE = 0
}  // namespace

bool Ina228::initAndVerifyAlert() noexcept {
    uint16_t v = 0;
    if (!bus_.readReg16(kAddr7, REG_MFG, v) || v != kMfgId) { return false; }
    if (!bus_.readReg16(kAddr7, REG_DIE, v) || (v >> 4) != (kDieId >> 4)) { return false; }
    struct { uint8_t reg; uint16_t want; uint16_t mask; } const regs[] = {
        {REG_CONFIG, kConfig, 0xFFFFU},
        {REG_ADC_CONFIG, kAdcConfig, 0xFFFFU},
        {REG_SOVL, kSovl, 0xFFFFU},
        {REG_DIAG_ALRT, kDiagLatch, kDiagConfigMask},
    };
    for (const auto& r : regs) {
        if (!bus_.writeReg16(kAddr7, r.reg, r.want)) { return false; }
    }
    for (const auto& r : regs) {
        if (!bus_.readReg16(kAddr7, r.reg, v) || (v & r.mask) != r.want) { return false; }
    }
    return true;
}

bool Ina228::readShuntMicrovolts(int32_t& uv_out) noexcept {
    int32_t raw = 0;
    if (!bus_.readReg24(kAddr7, REG_VSHUNT, raw)) { return false; }
    uv_out = static_cast<int32_t>(static_cast<int64_t>(raw) * 3125 / 10000);  // 312.5 nV/LSB
    return true;
}

bool Ina228::readBusMicrovolts(int32_t& uv_out) noexcept {
    int32_t raw = 0;
    if (!bus_.readReg24(kAddr7, REG_VBUS, raw)) { return false; }
    uv_out = static_cast<int32_t>(static_cast<int64_t>(raw) * 1953125 / 10000);  // 195.3125 uV/LSB
    return true;
}

int32_t Ina228::shuntCurrentMa() noexcept {
    int32_t uv = 0;
    return readShuntMicrovolts(uv) ? uv / static_cast<int32_t>(kShuntMilliohm) : 0;
}

int32_t Ina228::readPackVoltageMv() noexcept {
    int32_t uv = 0;
    if (!readBusMicrovolts(uv) || uv <= 0) { return -1; }
    return static_cast<int32_t>(static_cast<int64_t>(uv) * kDivDenominator / kDivNumerator / 1000);
}

bool Ina228::alertLatched() noexcept {
    uint16_t diag = 0;
    if (!bus_.readReg16(kAddr7, REG_DIAG_ALRT, diag)) { return true; }  // fail-safe
    return (diag & kDiagShuntOver) != 0U;  // this read also releases the latch
}
