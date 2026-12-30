#pragma once

// Shared adapter-cartridge logic: compiled identically into the STM32G031
// target image AND into host unit tests. No OS, no HAL headers, no STL
// containers — pure C++17, no exceptions/RTTI.

#include <cstddef>
#include <cstdint>

#include "SerialLink.hpp"

namespace cellbridge::adapter {

// Brand codes match VendorId in Types.hpp (Makita=1, Milwaukee=2, HiKOKI=3,
// DeWalt=4, Makita XGT=6). Kept numeric here so this header stays MCU-only.
namespace brand {
constexpr uint8_t kMakitaLxt = 1U;
constexpr uint8_t kMilwaukeeM18 = 2U;
constexpr uint8_t kHikokiMultiVolt = 3U;
constexpr uint8_t kDewaltFlexVolt = 4U;
constexpr uint8_t kXgt40V = 6U;
}  // namespace brand

// Bits 4 (boost converter) and 6 (FlexVolt switch) belonged to hardware revision 1: do not use them again.
namespace cap {
constexpr uint32_t kOneWire = 1U << 0U;
constexpr uint32_t kPackUart = 1U << 1U;
constexpr uint32_t kExternalCellTap = 1U << 5U;
}  // namespace cap

// Register map mirrors SmartAdapterProxy (firmware/include/cellbridge).
// 0x20 switched the boost converter of hardware revision 1: do not use it again.
namespace reg {
constexpr uint8_t kIdentity = 0x00U;
constexpr uint8_t kTelemetry = 0x10U;
constexpr uint8_t kBalanceMask = 0x22U;
constexpr uint8_t kServiceOp = 0x30U;
constexpr uint8_t kPackCommand = 0x31U;  // write: reply length, command bytes
constexpr uint8_t kPackReply = 0x32U;    // read: PackReplyState, reply bytes
constexpr uint8_t kSerialQuery = 0x33U;  // write: query bytes
// write: number of a 32-byte block. Read: PackReplyState, length of the whole reply (LE16), CRC-8, the block, CRC-8
constexpr uint8_t kSerialReply = 0x34U;
}  // namespace reg

// Service op codes (reg 0x30). Op 0x01 drove J2 of a Milwaukee pack without sending: do not use it again. Write ops that cannot be proven without a real
// pack stay EXPERIMENTAL and are hard-disabled below.
namespace svc {
constexpr uint8_t kExperimentalWrite = 0x7FU;  // blocked unless kEnableExperimental
}  // namespace svc

// Compile-time policy: unproven pack writes are disabled (AGENTS legal rules).
constexpr bool kEnableExperimentalWrites = false;

constexpr uint32_t kI2cSilenceFailsafeMs = 500U;
constexpr uint32_t kBleedMaxOnMs = 30000U;
// Per cell below the tap. More means a wrong pack state or a slipped wire, and the bleed resistor would overheat.
constexpr uint32_t kBleedMaxCellMv = 5000U;
constexpr uint32_t kVendorExchangeMaxMs = 100U;
// A Makita pack needs its enable contact high this long before the first command (ArduinoOBI).
constexpr uint32_t kPackWakeMs = 400U;
constexpr std::size_t kPackCommandMax = 8U;
constexpr std::size_t kPackReplyMax = 32U;
constexpr std::size_t kSerialBlockLen = 32U;

struct BrandConfig {
    uint8_t brand_code;
    uint8_t hw_rev;
    uint16_t fw_version;
    uint32_t capabilities;
    uint16_t max_pack_mv;
    uint8_t cell_tap_count;   // external ADC cell taps (0 = none)
    uint8_t bleed_count;      // taps with a bleed transistor (0 = measure only)
    uint16_t adc_num;         // cell_mv = adc_pin_mv * num/den
    uint16_t adc_den;         // DeWalt: 200k/27k -> 227/27
    uint8_t vendor_line;      // 0 none, 1 onewire, 2 serial (SerialBrands.cpp)
};

enum class TempState : uint8_t { kAbsent = 0, kOk = 1, kOpen = 2, kShort = 3 };  // telemetry byte 18, bits 2-3

struct Temperature {
    TempState state{TempState::kAbsent};
    int16_t deci_c{0};  // valid only with kOk
};

// Target-provided hardware hooks (implemented in target/stm32g031/ and in
// host test doubles). All outputs must be off before any call here.
class IAdapterHal {
public:
    virtual ~IAdapterHal() = default;
    [[nodiscard]] virtual uint16_t readCellTapMv(uint8_t tap) = 0;  // raw pin mV
    [[nodiscard]] virtual Temperature readTemperature() = 0;
    virtual void setBleedMask(uint8_t mask) = 0;
    virtual void setOneWireEnable(bool /*on*/) {}
    [[nodiscard]] virtual ISerialPort* serialPort() { return nullptr; }
    // Blocks for up to 40 ms. False: no pack answered.
    [[nodiscard]] virtual bool exchangeOneWire(const uint8_t* /*tx*/, std::size_t /*tx_len*/,
                                               uint8_t* /*rx*/, std::size_t /*rx_len*/) { return false; }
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

    // Call every scheduler tick (~1 ms): enforces the silence failsafe and the bleed limits, runs the serial link and
    // ends a 1-Wire session. Returns true while healthy.
    [[nodiscard]] bool tick() noexcept;

    // The exchange with the pack runs between these two with interrupts on, so that the dock stays answered.
    // begin and finish need them off, like tick().
    [[nodiscard]] bool beginPackExchange() noexcept;
    [[nodiscard]] bool runPackExchange() noexcept;
    void finishPackExchange(bool answered) noexcept;

    [[nodiscard]] bool outputsAreSafe() const noexcept { return safe_; }
    [[nodiscard]] uint32_t crcErrors() const noexcept { return crc_errors_; }
    [[nodiscard]] uint8_t bleedMask() const noexcept { return bleed_mask_; }

private:
    void enterSafeState() noexcept;
    void noteActivity() noexcept;
    [[nodiscard]] std::size_t buildIdentity(uint8_t* out, std::size_t cap) const noexcept;
    [[nodiscard]] std::size_t buildTelemetry(uint8_t* out, std::size_t cap) noexcept;
    [[nodiscard]] uint32_t tapMv(uint8_t tap) noexcept;
    [[nodiscard]] bool tapsAllowBleed() noexcept;
    void stopBleed() noexcept;
    void endVendorExchange() noexcept;
    [[nodiscard]] bool handleBalance(const uint8_t* p, std::size_t len) noexcept;
    [[nodiscard]] bool handleService(const uint8_t* p, std::size_t len) noexcept;
    [[nodiscard]] bool handlePackCommand(const uint8_t* p, std::size_t len) noexcept;
    [[nodiscard]] std::size_t buildPackReply(uint8_t* out, std::size_t cap) const noexcept;
    [[nodiscard]] std::size_t buildSerialReply(uint8_t* out, std::size_t cap) const noexcept;

    const BrandConfig& cfg_;
    IAdapterHal& hal_;
    SerialLink serial_;
    uint8_t serial_block_{0};
    uint32_t last_i2c_ms_{0};
    uint32_t bleed_on_since_{0};
    uint32_t vendor_on_since_{0};
    uint32_t vendor_last_use_{0};
    uint8_t pack_command_[kPackCommandMax]{};
    uint8_t pack_reply_[kPackReplyMax]{};
    std::size_t pack_command_len_{0};
    std::size_t pack_reply_len_{0};
    PackReplyState pack_reply_state_{PackReplyState::kNone};
    bool pack_exchange_running_{false};
    uint8_t bleed_mask_{0};
    uint32_t crc_errors_{0};
    uint8_t lock_flags_{0};
    bool safe_{true};
    bool vendor_busy_{false};
};

}  // namespace cellbridge::adapter
