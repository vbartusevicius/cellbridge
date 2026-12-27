#pragma once
// INA228AIDGSR (U7) 85 V low-side shunt + bus monitor on internal I2C0
// (address 0x40, pin-compatible with INA226). VBUS pin 8 = HV_DIV_MID
// (pack divider tap; HV_SENSE_EN must be high to read pack voltage).
//
// Registers and bits: TI SLYS021A section 7.6.1 (tables 7-5, 7-6, 7-9, 7-10, 7-16, 7-17, 7-23, 7-24).
// Continuous shunt + bus, 540 us each, no averaging: a fresh pair every 1.08 ms inside the ~5.17 ms pulse.
// SOVL 25 mV = 2.5 A on R39 (10 mOhm), latched on ALERT_N, which resets the TLC555 and ends the pulse.
// Every setting is read back; pulses are refused on any mismatch.
#include <cstdint>

class II2cRaw {
public:
    virtual ~II2cRaw() = default;
    virtual bool writeReg16(uint8_t addr7, uint8_t reg, uint16_t value) = 0;
    virtual bool readReg16(uint8_t addr7, uint8_t reg, uint16_t& value) = 0;
    // VSHUNT/VBUS: 3 bytes, returns the sign-extended 20-bit value (bits 23..4).
    virtual bool readReg24(uint8_t addr7, uint8_t reg, int32_t& value) = 0;
};

class Ina228 {
public:
    static constexpr uint8_t  kAddr7        = 0x40U;   // A1=A0=GND (BENCH: confirm strap)
    static constexpr uint16_t kMfgId        = 0x5449U; // reg 0x3E "TI"
    static constexpr uint16_t kDieId        = 0x2281U; // reg 0x3F (upper 12 bits = 0x228)
    static constexpr uint16_t kShuntMilliohm = 10U;
    static constexpr uint16_t kAlertLimitMv  = 25U;    // 2.5 A on 10 mOhm
    // VBUS pin 8 = HV_DIV_MID. R54 30k from pack, R61 30k + R55 2k to GND,
    // loaded by INA228 ~1 MOhm VBUS input. k = 0.50826.
    // V_pack = V_VBUS / k. V_VBUS_LSB = 195.3125 uV.
    static constexpr uint32_t kDivNumerator   = 50826U;
    static constexpr uint32_t kDivDenominator = 100000U;

    explicit Ina228(II2cRaw& bus) noexcept : bus_(bus) {}

    // Probe + program + read-back verify. Returns false on any failure:
    // caller must REFUSE pulses and report "INA228 alert path unverified".
    [[nodiscard]] bool initAndVerifyAlert() noexcept;

    // Read VSHUNT (24-bit signed, 312.5 nV/LSB) -> µV across the shunt.
    [[nodiscard]] bool readShuntMicrovolts(int32_t& uv_out) noexcept;
    // Read VBUS (24-bit unsigned, 195.3125 µV/LSB) -> µV at the VBUS pin.
    [[nodiscard]] bool readBusMicrovolts(int32_t& uv_out) noexcept;
    // Shunt current in mA (sign per datasheet): V_shunt(µV) / R_shunt(mOhm).
    [[nodiscard]] int32_t shuntCurrentMa() noexcept;
    // Pack voltage in mV from VBUS via divider: V_pack = V_VBUS / k.
    // Returns -1 on failure (caller wraps into Millivolts).
    [[nodiscard]] int32_t readPackVoltageMv() noexcept;
    [[nodiscard]] bool alertLatched() noexcept;

private:
    II2cRaw& bus_;
};
