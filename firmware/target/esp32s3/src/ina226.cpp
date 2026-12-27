#include "ina226.hpp"

namespace {
constexpr uint8_t REG_CONFIG  = 0x00;
constexpr uint8_t REG_SHUNTV  = 0x01;
constexpr uint8_t REG_CALIB   = 0x05;
constexpr uint8_t REG_MASK    = 0x06;
constexpr uint8_t REG_LIMIT   = 0x07;
constexpr uint8_t REG_MFG     = 0xFE;
constexpr uint8_t REG_DIE     = 0xFF;

// AVG=1(000)<<9 | VBUSCT=140us(000)<<6 | VSHCT=1.1ms(100)<<3 | MODE=cont shunt+bus(111)
constexpr uint16_t kConfig   = 0x0027U;
// MASK: SOL=bit15, latch enable=bit0
constexpr uint16_t kMask     = 0x8001U;
// shunt LSB = 2.5 uV -> 25 mV = 10000
constexpr uint16_t kLimitReg = static_cast<uint16_t>(Ina226::kAlertLimitMv * 400U); // 25000 uV / 2.5 uV per LSB = 10000
}  // namespace

bool Ina226::initAndVerifyAlert() noexcept {
    uint16_t v = 0;
    if (!bus_.readReg16(kAddr7, REG_MFG, v) || v != kMfgId) { return false; }
    if (!bus_.readReg16(kAddr7, REG_DIE, v) || v != kDieId) { return false; }
    // calibration 1 mA/LSB, shunt 10 mOhm
    if (!bus_.writeReg16(kAddr7, REG_CALIB, kCalib512)) { return false; }
    if (!bus_.writeReg16(kAddr7, REG_CONFIG, kConfig)) { return false; }
    if (!bus_.writeReg16(kAddr7, REG_LIMIT, kLimitReg)) { return false; }
    if (!bus_.writeReg16(kAddr7, REG_MASK, kMask)) { return false; }
    // read-back verify EVERY alert-path register; refuse on any mismatch
    struct { uint8_t reg; uint16_t want; } const checks[] = {
        {REG_CALIB, kCalib512}, {REG_CONFIG, kConfig},
        {REG_LIMIT, kLimitReg}, {REG_MASK, kMask},
    };
    for (const auto& c : checks) {
        if (!bus_.readReg16(kAddr7, c.reg, v) || v != c.want) { return false; }
    }
    return true;
}

bool Ina226::readShuntMv(int32_t& uv_out) noexcept {
    uint16_t raw = 0;
    if (!bus_.readReg16(kAddr7, REG_SHUNTV, raw)) { return false; }
    uv_out = static_cast<int16_t>(raw) * 25;  // 2.5 uV/LSB -> uV x10
    return true;
}

int32_t Ina226::shuntCurrentMa() noexcept {
    int32_t uv = 0;
    if (!readShuntMv(uv)) { return 0; }
    return uv / 10 / kShuntMilliOhm;          // uV / mOhm -> mA (x10/div: uv is x10)
}

bool Ina226::alertLatched() noexcept {
    uint16_t mask = 0;
    if (!bus_.readReg16(kAddr7, REG_MASK, mask)) { return true; }  // fail-safe
    return (mask & 0x0008U) != 0U;           // AFF flag bit3
}
