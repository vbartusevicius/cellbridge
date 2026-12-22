#pragma once

#include "cellbridge/Types.hpp"

#include <array>
#include <cstddef>
#include <cstdint>

namespace cellbridge {

// ============================================================================
// Focused Hardware I2C & Boot-Control Abstraction (ISP / DIP)
// ============================================================================
class II2cBus {
public:
    virtual ~II2cBus() = default;
    [[nodiscard]] virtual bool write(uint8_t addr7, const uint8_t* data, std::size_t len) = 0;
    [[nodiscard]] virtual bool read(uint8_t addr7, uint8_t* out, std::size_t len) = 0;
    [[nodiscard]] virtual bool writeRead(
        uint8_t addr7, const uint8_t* tx, std::size_t tx_len, uint8_t* rx, std::size_t rx_len) = 0;
    virtual void setAdapterReset(bool assert_low) = 0;
    virtual void setAdapterBoot0(bool assert_high) = 0;
    virtual void setAdapter3v3(bool enable) = 0;
    virtual void delayMs(uint32_t ms) = 0;
};

// ============================================================================
// Adapter Firmware Image Store Extension Point (W25Q128 16 MB Flash / WebUI)
// ============================================================================
struct FirmwareImageView {
    uint8_t brand_code{0};
    uint16_t fw_version{0};
    const uint8_t* bytes{nullptr};
    std::size_t size{0};
    uint32_t crc32{0};
};

class IAdapterFirmwareStore {
public:
    virtual ~IAdapterFirmwareStore() = default;
    [[nodiscard]] virtual bool findImage(uint8_t brand_code, FirmwareImageView& out_img) const = 0;
};

// ============================================================================
// Adapter Capabilities Bitmask (Extensible for Future Hilti CAN-FD / NFC / etc.)
// ============================================================================
namespace adapter_cap {
constexpr uint32_t kOneWire        = 1U << 0U;
constexpr uint32_t kHvUart         = 1U << 1U;
constexpr uint32_t kCanFd          = 1U << 2U;  // Future Hilti Nuron / Bosch / EGO
constexpr uint32_t kNfcTag         = 1U << 3U;  // Future Hilti Nuron NFC
constexpr uint32_t kLocalHvBoost   = 1U << 4U;  // HiKOKI 42V / DeWalt 50V
constexpr uint32_t kExternalCellTap = 1U << 5U; // DeWalt C1-C4 / Dyson 6S probe
constexpr uint32_t kFlexVoltSwitch = 1U << 6U;  // DeWalt 60V interlock
}  // namespace adapter_cap

// ============================================================================
// Standardized CRC-8 Framed Base <-> Smart-Edge Adapter Register Protocol
// ============================================================================
struct SmartAdapterIdentity {
    uint8_t brand_code{0};
    uint8_t hw_rev{0};
    uint16_t fw_version{0};
    uint32_t capabilities{0};
    uint16_t max_pack_mv{21000};
};

struct NormalizedAdapterTelemetry {
    uint16_t cell_mv[6]{};
    uint8_t cell_count{0};
    int16_t temp_deci_c{250};
    uint16_t cycle_count{0};
    uint8_t lock_flags{0};
    bool interlock_closed{true};
    bool adapter_fault{false};
};

enum class FlashStatus : uint8_t {
    kOk = 0,
    kNoBootloaderAck,
    kEraseFailed,
    kWriteFailed,
    kVerifyMismatch,
    kInvalidImage,
};

// ============================================================================
// Unbrickable In-Dock Flasher Interface & ST AN4221 ROM I2C Implementation
// ============================================================================
class IAdapterFlasher {
public:
    virtual ~IAdapterFlasher() = default;
    [[nodiscard]] virtual FlashStatus flashAndVerify(
        const uint8_t* image, std::size_t size, uint32_t base_addr = 0x08000000U) = 0;
};

class Stm32An4221Flasher final : public IAdapterFlasher {
public:
    static constexpr uint8_t kRomBootloaderAddr = 0x56U;  // STM32G031 AN2606 I2C1 ROM address
    static constexpr uint8_t kAck = 0x79U;
    static constexpr uint8_t kNack = 0x1FU;
    static constexpr std::size_t kChunkBytes = 256U;

    explicit Stm32An4221Flasher(II2cBus& bus) noexcept : bus_(bus) {}

    [[nodiscard]] FlashStatus flashAndVerify(
        const uint8_t* image, std::size_t size, uint32_t base_addr = 0x08000000U) override;

    static uint8_t xorChecksum(const uint8_t* data, std::size_t len) noexcept;

private:
    [[nodiscard]] bool waitAck();
    [[nodiscard]] bool sendCmd(uint8_t cmd);
    [[nodiscard]] bool sendAddr(uint32_t addr);
    void enterBootloader();
    void exitBootloader();

    II2cBus& bus_;
};

// ============================================================================
// Brand-Agnostic Base <-> Adapter Bridge Proxy (with Auto-Sync / Auto-Flash!)
// ============================================================================
class IAdapterBridge {
public:
    virtual ~IAdapterBridge() = default;
    [[nodiscard]] virtual bool discoverAndSync(SmartAdapterIdentity& out_id) = 0;
    [[nodiscard]] virtual bool readTelemetry(NormalizedAdapterTelemetry& out_tel) = 0;
    [[nodiscard]] virtual bool commandLocalHvBoost(bool enable, uint16_t target_mv) = 0;
    [[nodiscard]] virtual bool commandBalanceMask(uint8_t cell_mask) = 0;
    [[nodiscard]] virtual bool commandVendorServiceOp(uint8_t op_code, uint8_t arg) = 0;
};

class SmartAdapterProxy final : public IAdapterBridge {
public:
    static constexpr uint8_t kIdEepromAddr = 0x50U;   // AT24C02 Hardware Brand ID EEPROM
    static constexpr uint8_t kAdapterMcuAddr = 0x42U; // Runtime STM32G031 I2C Slave Address

    static constexpr uint8_t kRegIdentity = 0x00U;
    static constexpr uint8_t kRegTelemetry = 0x10U;
    static constexpr uint8_t kRegHvBoost = 0x20U;
    static constexpr uint8_t kRegBalanceMask = 0x22U;
    static constexpr uint8_t kRegServiceOp = 0x30U;

    SmartAdapterProxy(II2cBus& bus, IAdapterFlasher& flasher, const IAdapterFirmwareStore& store) noexcept
        : bus_(bus), flasher_(flasher), store_(store) {}

    [[nodiscard]] bool discoverAndSync(SmartAdapterIdentity& out_id) override;
    [[nodiscard]] bool readTelemetry(NormalizedAdapterTelemetry& out_tel) override;
    [[nodiscard]] bool commandLocalHvBoost(bool enable, uint16_t target_mv) override;
    [[nodiscard]] bool commandBalanceMask(uint8_t cell_mask) override;
    [[nodiscard]] bool commandVendorServiceOp(uint8_t op_code, uint8_t arg) override;

    static uint8_t crc8(const uint8_t* data, std::size_t len) noexcept;

private:
    [[nodiscard]] bool readHardwareBrandCode(uint8_t& out_brand_code);
    [[nodiscard]] bool readRuntimeIdentity(SmartAdapterIdentity& out_id);

    II2cBus& bus_;
    IAdapterFlasher& flasher_;
    const IAdapterFirmwareStore& store_;
};

}  // namespace cellbridge
