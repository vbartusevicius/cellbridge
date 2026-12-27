#pragma once

// Shared adapter-cartridge logic: compiled identically into the STM32G031
// target image AND into host unit tests. No OS, no HAL headers, no STL
// containers — pure C++17, no exceptions/RTTI.

#include <cstddef>
#include <cstdint>

namespace cellbridge::adapter {

// Brand codes match VendorId in Types.hpp (Makita=1, Milwaukee=2, HiKOKI=3,
// DeWalt=4, Dyson=7). Kept numeric here so this header stays MCU-only.
namespace brand {
constexpr uint8_t kMakitaLxt = 1U;
constexpr uint8_t kMilwaukeeM18 = 2U;
constexpr uint8_t kHikokiMultiVolt = 3U;
constexpr uint8_t kDewaltFlexVolt = 4U;
constexpr uint8_t kDysonV6V15 = 7U;
}  // namespace brand

namespace cap {
constexpr uint32_t kOneWire = 1U << 0U;
constexpr uint32_t kHvUart = 1U << 1U;
constexpr uint32_t kLocalHvBoost = 1U << 4U;
constexpr uint32_t kExternalCellTap = 1U << 5U;
constexpr uint32_t kFlexVoltSwitch = 1U << 6U;
}  // namespace cap

// Register map mirrors SmartAdapterProxy (firmware/include/cellbridge).
namespace reg {
constexpr uint8_t kIdentity = 0x00U;
constexpr uint8_t kTelemetry = 0x10U;
constexpr uint8_t kHvBoost = 0x20U;
constexpr uint8_t kBalanceMask = 0x22U;
constexpr uint8_t kServiceOp = 0x30U;
}  // namespace reg

// Service op codes (reg 0x30). Write ops that cannot be proven without a real
// pack stay EXPERIMENTAL and are hard-disabled below.
namespace svc {
constexpr uint8_t kVendorTelemetry = 0x01U;  // trigger one vendor-line poll
constexpr uint8_t kExperimentalWrite = 0x7FU;  // blocked unless kEnableExperimental
}  // namespace svc

// Compile-time policy: unproven pack writes are disabled (AGENTS legal rules).
constexpr bool kEnableExperimentalWrites = false;

constexpr uint32_t kI2cSilenceFailsafeMs = 500U;
constexpr uint32_t kBleedMaxOnMs = 30000U;
// Boost keep-alive: the base MUST refresh the boost command at <=1 s cadence
// with a fresh base-measured VIN_BUS reading (adapter has no VBUS sense pad on
// Rev B). LM51581 VIN abs-max 36 V (DS) -> hard refuse above 26.4 V (margin
// 9.6 V; a 24 V brick must work).
constexpr uint32_t kBoostRefreshTimeoutMs = 1000U;
constexpr uint16_t kBoostMinInputMv = 10000U;   // > LM51581 3.6 V UVLO, dock contract
constexpr uint16_t kBoostMaxInputMv = 26400U;   // LM51581 VIN operating 26.4 V

struct BrandConfig {
    uint8_t brand_code;
    uint8_t hw_rev;
    uint16_t fw_version;
    uint32_t capabilities;
    uint16_t max_pack_mv;
    uint8_t cell_tap_count;   // external ADC cell taps (0 = none)
    uint16_t adc_num;         // cell_mv = adc_pin_mv * num/den
    uint16_t adc_den;         // Dyson 200k/27k -> 227/27 ; DeWalt 200k/10k -> 21/1
    uint16_t boost_target_mv; // 0 = no boost stage
    bool boost_needs_interlock;
    bool has_interlock;
    uint8_t vendor_line;      // 0 none, 1 onewire, 2 uart
};

// Target-provided hardware hooks (implemented in target/stm32g031/ and in
// host test doubles). All outputs must be off before any call here.
class IAdapterHal {
public:
    virtual ~IAdapterHal() = default;
    [[nodiscard]] virtual uint16_t readCellTapMv(uint8_t tap) = 0;  // raw pin mV
    [[nodiscard]] virtual int16_t readTempDeciC() = 0;
    // NTC sensor state: 0=absent 1=ok 2=open circuit 3=short circuit.
    // Default reports absent — a target that cannot measure must say so,
    // never invent a temperature.
    [[nodiscard]] virtual uint8_t readTempState() { return 0U; }
        [[nodiscard]] virtual bool interlockClosed() = 0;
    virtual void setBoostEnable(bool on) = 0;
    virtual void setBleedMask(uint8_t mask) = 0;
    virtual void setVendorLineDrive(uint8_t /*line*/, bool /*on*/) {}
    virtual void raiseFaultIrq() = 0;
    virtual void allOutputsOff() = 0;
    [[nodiscard]] virtual uint32_t millis() const = 0;
};

// CRC-8/SMBus (poly 0x07, init 0x00) — identical to SmartAdapterProxy::crc8.
[[nodiscard]] uint8_t crc8(const uint8_t* data, std::size_t len) noexcept;

class AdapterCore final {
public:
    AdapterCore(const BrandConfig& cfg, IAdapterHal& hal) noexcept;

    // I2C slave callbacks (from ISR/deferred context on target).
    // Returns false -> NACK the transaction.
    [[nodiscard]] bool onWrite(const uint8_t* frame, std::size_t len) noexcept;
    [[nodiscard]] std::size_t onRead(uint8_t reg, uint8_t* out, std::size_t cap) noexcept;

    // Call every scheduler tick (~1 ms): enforces silence failsafe, bleed /
    // boost maximum on-times, interlock loss. Returns true while healthy.
    [[nodiscard]] bool tick() noexcept;

    [[nodiscard]] bool outputsAreSafe() const noexcept { return safe_; }
    [[nodiscard]] uint32_t crcErrors() const noexcept { return crc_errors_; }
    [[nodiscard]] bool boostActive() const noexcept { return boost_on_; }
    [[nodiscard]] uint8_t bleedMask() const noexcept { return bleed_mask_; }

private:
    void enterSafeState() noexcept;
    void noteActivity() noexcept;
    [[nodiscard]] std::size_t buildIdentity(uint8_t* out, std::size_t cap) const noexcept;
    [[nodiscard]] std::size_t buildTelemetry(uint8_t* out, std::size_t cap) noexcept;
    [[nodiscard]] bool handleBoost(const uint8_t* p, std::size_t len) noexcept;
    [[nodiscard]] bool handleBalance(const uint8_t* p, std::size_t len) noexcept;
    [[nodiscard]] bool handleService(const uint8_t* p, std::size_t len) noexcept;

    const BrandConfig& cfg_;
    IAdapterHal& hal_;
    uint32_t last_i2c_ms_{0};
    uint32_t boost_on_since_{0};
    uint32_t bleed_on_since_{0};
    uint16_t boost_target_mv_{0};
    uint8_t bleed_mask_{0};
    uint32_t crc_errors_{0};
    uint8_t lock_flags_{0};
    bool boost_on_{false};
    bool safe_{true};
    bool vendor_busy_{false};
};

}  // namespace cellbridge::adapter
