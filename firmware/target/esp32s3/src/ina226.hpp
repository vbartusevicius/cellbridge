#pragma once
// INA226 (U7) low-side shunt monitor on internal I2C0 (0x40 default strap;
// verify A0/A1 against schematic ERC audit at EVT).
//
// Timing contract (docs/architecture/system-architecture.md §2):
//   TLC555 monostable pulse window ~5.17 ms (R28 4.7k x 1uF, 1.1RC).
//   Chosen averaging=1, VshCT=1.1 ms, VbusCT=140 us -> first result ~1.25 ms
//   inside the pulse; SOL (shunt-over-voltage) alert + latch hard-kills the
//   pulse via ALERT_N -> NE555 RESET.
//   Alert limit 25 mV = 2.5 A across 10 mOhm Kelvin shunt (R39).
//   Every alert config is written AND read back; pulse is refused on mismatch.
#include <cstdint>

class II2cRaw {
public:
    virtual ~II2cRaw() = default;
    virtual bool writeReg16(uint8_t addr7, uint8_t reg, uint16_t value) = 0;
    virtual bool readReg16(uint8_t addr7, uint8_t reg, uint16_t& value) = 0;
};

class Ina226 {
public:
    static constexpr uint8_t  kAddr7        = 0x40U;   // A1=A0=GND (BENCH: confirm strap)
    static constexpr uint16_t kMfgId        = 0x5449U; // reg 0xFE "TI"
    static constexpr uint16_t kDieId        = 0x2260U; // reg 0xFF
    static constexpr uint16_t kShuntMilliOhm = 10U;
    static constexpr uint16_t kAlertLimitMv  = 25U;    // 2.5 A on 10 mOhm
    static constexpr uint16_t kCalib512      = 512U;   // Current LSB = 1 mA

    explicit Ina226(II2cRaw& bus) noexcept : bus_(bus) {}

    // Probe + program + read-back verify. Returns false on any failure:
    // caller must REFUSE pulses and report "INA226 alert path unverified".
    [[nodiscard]] bool initAndVerifyAlert() noexcept;

    [[nodiscard]] bool readShuntMv(int32_t& uv_x1000_out) noexcept;  // signed uV
    [[nodiscard]] int32_t shuntCurrentMa() noexcept;                 // sign per doc
    [[nodiscard]] bool alertLatched() noexcept;

private:
    II2cRaw& bus_;
};
