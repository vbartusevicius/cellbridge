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
    virtual void setAdapterVbus(bool enable) = 0;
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
// Adapter Capabilities Bitmask
// ============================================================================
// Bits 4 (boost converter) and 6 (FlexVolt switch) belonged to hardware revision 1: do not use them again.
namespace adapter_cap {
constexpr uint32_t kOneWire        = 1U << 0U;
constexpr uint32_t kPackUart       = 1U << 1U;
constexpr uint32_t kExternalCellTap = 1U << 5U; // DeWalt C1-C4
}  // namespace adapter_cap

// Reads the brand from the adapter's ID EEPROM: header 'C','B',brand,crc8 at the first strap address that holds a valid one.
[[nodiscard]] bool readAdapterBrandCode(II2cBus& bus, uint8_t& out_brand_code);
// The same, with what this product's adapter of that brand can do.
[[nodiscard]] bool readAdapterDescriptor(II2cBus& bus, AdapterDescriptor& out);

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
    uint16_t tap_mv[6]{};     // from B- to the tap: tap n carries cells 1 to n
    uint8_t tap_count{0};
    int16_t temp_deci_c{0};   // valid ONLY when temp_state == kTempOk
    uint8_t temp_state{0};    // 0=absent 1=ok 2=open 3=short (mailbox byte18 bits2-3)
    uint16_t cycle_count{0};
    uint8_t lock_flags{0};
    bool adapter_fault{false};
};

enum class FlashStatus : uint8_t {
    kOk = 0,
    kNoBootloaderAck,
    kEraseFailed,
    kWriteFailed,
    kVerifyMismatch,
    kInvalidImage,
    kOptionByteFailed,
    kIdentityMismatch,
};

// Why an auto-flash was (not) performed — surfaced on LCD/Web/console.
enum class SyncAction : uint8_t {
    kKeptCurrent = 0,   // live fw == embedded image, no write issued
    kFlashed,           // blank / older / mismatched image -> reflashed OK
    kKeptNewer,         // adapter runs NEWER than embedded: keep, warn owner
    kFailed,            // flashing failed after all retries
    kNoAdapter,         // no EEPROM strap / no I2C answer
    kNoImage,           // strap brand has no embedded image
    kAwaitingBrand,     // EEPROM present but blank -> ask user ONCE, never guess
    kBrandProgrammed,   // blank EEPROM got the user-confirmed brand this pass
};

// Progress pipeline reported to LCD/console/web during dock sync + flash.
enum class FlashStage : uint8_t {
    kDetect = 0,        // ADAPT_3V3 on, EEPROM scan
    kAwaitingBrandSel,  // blank EEPROM, waiting for one-time brand pick
    kBrandWrite,        // programming brand EEPROM
    kBootEntry,         // BOOT0 + NRST -> ROM bootloader
    kOptionBytes,       // nBOOT_SEL=0 (BOOT0-pin recovery armed)
    kErase,
    kWrite,
    kVerify,
    kStartApp,          // BOOT0 release + NRST, identity read-back
    kDone,
    kFailedStage,
};

class IFlashObserver {
public:
    virtual ~IFlashObserver() = default;
    virtual void onFlashStage(FlashStage stage, uint8_t pct) = 0;
};

// One-shot user choice for a cartridge whose brand EEPROM is blank.
// Returns a Brands.hpp brand_code, or 0 to keep waiting (ask again later).
class IBrandSelector {
public:
    virtual ~IBrandSelector() = default;
    virtual uint8_t selectBrand() = 0;
};

struct SyncReport {
    SyncAction action{SyncAction::kNoAdapter};
    FlashStatus flash_status{FlashStatus::kOk};
    const char* hint{""};  // operator-facing root-cause hint on failure
    uint8_t attempts{0};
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
    // AN2606 Rev71 §47 "STM32G03xxx/04xxx" Table 106 (p256-257): bootloader =
    // Pattern 11 activation; I2C1 PB6(SCL)/PB7(SDA) AND I2C2 PB10/PB11, target
    // 7-bit 0b1010110x = 0x56, up to 1 MHz. Table 3 (p43): BL ID 0x54,
    // version word @0x1FFF1FFE, I2C protocol V1.2 (No-Stretch supported).
    // Table 107 (p258): V5.1 48/32-pin ONLY (TSSOP20 needs >= V5.2); V5.2 bug:
    // PA3 held LOW wedges the USART2 detect so I2C never answers — adapter
    // must not strap PA3 low. V5.4 = latest.
    static constexpr uint8_t kRomBootloaderAddr = 0x56U;
    static constexpr uint8_t kAck = 0x79U;
    static constexpr uint8_t kNack = 0x1FU;
    static constexpr uint8_t kBusy = 0x76U;   // AN4221 Rev16 p7: third ACK/NACK state
    static constexpr std::size_t kChunkBytes = 256U;     // AN4221 p21: max N+1 = 256
    static constexpr uint8_t kMaxFlashAttempts = 3U;

    // STM32G031 option bytes (RM0444 Rev6 table 17, 3.7.8): FLASH_OPTR is the first word, bit 24 nBOOT_SEL
    // (0 = BOOT0 pin, 1 = nBOOT0 bit), bit 25 nBOOT1, bit 26 nBOOT0, bits 27-28 NRST_MODE, bits 0-7 RDP.
    // nBOOT_SEL is cleared BEFORE the app image is written, so ADAPT_BOOT0 always recovers a half-written cartridge
    // (AN2606 table 2, pattern 11). Writing one option byte erases all of them (AN4221 2.6): the whole block is read,
    // changed and written back. Each word is followed by its complement (RM0444 table 16).
    // Empty-check note: NRST alone does not renew the empty flag, so entry and start both use a real ADAPT_3V3 power cycle.
    static constexpr uint32_t kOptrAddr = 0x1FFF7800U;
    static constexpr std::size_t kOptionBlockBytes = 128U;
    static constexpr uint32_t kOptrBootSelBit = 1U << 24U;
    static constexpr uint32_t kOptrReadProtectionMask = 0xFFU;
    static constexpr uint32_t kOptrUnprotected = 0xAAU;
    static constexpr uint32_t kOptionWriteMs = 200U;    // a reset during the erase and program leaves the block invalid
    static constexpr std::size_t kFlashWordBytes = 8U;  // the flash is programmed in double words (RM0444 3.3.8)

    // AN4221 Rev16 Table 2 (p6-7) command codes — verified against the PDF:
    //   Get 0x00, GetVersion 0x01, GetID 0x02, ReadMem 0x11, Go 0x21,
    //   WriteMem 0x31, Erase 0x44 (+0x45 No-Stretch), WriteMem-NS 0x32.
    // No-Stretch variants exist for WRITE/ERASE ONLY (V1.1+, list p10-11):
    // there is NO No-Stretch Read Memory (0x12 was a bug — do not reuse).
    // Erase special codes p24: 0xFFFF global mass, 0xFFFE bank1, 0xFFFD bank2.
    static constexpr uint8_t kCmdGet = 0x00U;
    static constexpr uint8_t kCmdGetVersion = 0x01U;
    static constexpr uint8_t kCmdReadMem = 0x11U;
    static constexpr uint8_t kCmdGo = 0x21U;
    static constexpr uint8_t kCmdWriteMem = 0x31U;
    static constexpr uint8_t kCmdWriteMemNoStretch = 0x32U;
    static constexpr uint8_t kCmdExtErase = 0x44U;
    static constexpr uint8_t kCmdExtEraseNoStretch = 0x45U;

    explicit Stm32An4221Flasher(II2cBus& bus, bool use_no_stretch = true) noexcept
        : bus_(bus), use_no_stretch_(use_no_stretch) {}

    void setObserver(IFlashObserver* obs) noexcept { obs_ = obs; }

    // Full unbrickable sequence: power-on -> empty-check/BOOT0 entry -> OPTR
    // nBOOT_SEL=0 (first flash only, verified) -> erase/write/verify ->
    // BOOT0 release -> power cycle -> caller re-reads 0x60 identity.
    // Retries up to kMaxFlashAttempts with a full ADAPT_3V3 power cycle
    // between attempts; every stage survives adapter removal/power cut.
    [[nodiscard]] FlashStatus flashAndVerify(
        const uint8_t* image, std::size_t size, uint32_t base_addr = 0x08000000U) override;

    // Stage hooks (public for the host bootloader simulator tests).
    [[nodiscard]] bool enterBootloader();         // power-cycle + BOOT0/empty-check entry
    void startApplication();
    [[nodiscard]] bool probeBootloader();
    [[nodiscard]] bool ensureBoot0PinSelectable();  // OPTR nBOOT_SEL=0, idempotent
    [[nodiscard]] bool readMemory(uint32_t addr, uint8_t* out, std::size_t len);
    [[nodiscard]] bool writeMemory(uint32_t addr, const uint8_t* data, std::size_t len);
    [[nodiscard]] FlashStatus eraseWriteVerifyOnce(
        const uint8_t* image, std::size_t size, uint32_t base_addr);

    static uint8_t xorChecksum(const uint8_t* data, std::size_t len) noexcept;

private:
    [[nodiscard]] bool waitAck(uint32_t timeout_ms = 50U);
    [[nodiscard]] bool sendCmd(uint8_t cmd);
    [[nodiscard]] bool sendAddr(uint32_t addr);
    [[nodiscard]] uint8_t mapCmd(uint8_t cmd) const noexcept;

    void report(FlashStage stage, uint8_t pct) const noexcept {
        if (obs_ != nullptr) { obs_->onFlashStage(stage, pct); }
    }

    II2cBus& bus_;
    IFlashObserver* obs_{nullptr};
    bool use_no_stretch_{true};
};

// ============================================================================
// Brand-Agnostic Base <-> Adapter Bridge Proxy (with Auto-Sync / Auto-Flash!)
// ============================================================================
class IAdapterBridge {
public:
    virtual ~IAdapterBridge() = default;
    [[nodiscard]] virtual bool discoverAndSync(SmartAdapterIdentity& out_id) = 0;
    [[nodiscard]] virtual bool readTelemetry(NormalizedAdapterTelemetry& out_tel) = 0;
    [[nodiscard]] virtual bool commandBalanceMask(uint8_t cell_mask) = 0;
    [[nodiscard]] virtual bool commandVendorServiceOp(uint8_t op_code, uint8_t arg) = 0;
};

class SmartAdapterProxy final : public IAdapterBridge {
public:
    static constexpr uint8_t kIdEepromAddr = 0x50U;   // AT24C02 Hardware Brand ID EEPROM
    static constexpr uint8_t kIdEepromLastAddr = 0x55U;  // one strap address per brand
    static constexpr uint8_t kAdapterMcuAddr = 0x60U; // Runtime STM32G031 mailbox addr (contract 0x60-0x6F)

    static constexpr uint8_t kRegIdentity = 0x00U;
    static constexpr uint8_t kRegTelemetry = 0x10U;
    static constexpr uint8_t kRegBalanceMask = 0x22U;
    static constexpr uint8_t kRegServiceOp = 0x30U;
    static constexpr uint8_t kRegPackCommand = 0x31U;
    static constexpr uint8_t kRegPackReply = 0x32U;
    static constexpr uint8_t kRegSerialQuery = 0x33U;
    static constexpr uint8_t kRegSerialReply = 0x34U;

    SmartAdapterProxy(II2cBus& bus, IAdapterFlasher& flasher, const IAdapterFirmwareStore& store) noexcept
        : bus_(bus), flasher_(flasher), store_(store) {}

    // A failed flash is not repeated by the 1 Hz dock poll: each try erases the chip again. Taking the adapter off, or
    // this call on the user's request, allows the next try.
    void allowFlashRetry() noexcept { flash_failed_ = false; }

    void setObserver(IFlashObserver* obs) noexcept { obs_ = obs; }
    void setBrandSelector(IBrandSelector* sel) noexcept { brand_sel_ = sel; }

    [[nodiscard]] bool discoverAndSync(SmartAdapterIdentity& out_id) override;
    [[nodiscard]] bool discoverAndSync(SmartAdapterIdentity& out_id, SyncReport& report);
    // Programs the M24C02 ID EEPROM (4B header 'C','B',brand,crc8) at the
    // strapped address after a blank EEPROM got a user-confirmed brand.
    [[nodiscard]] bool programIdEeprom(uint8_t addr7, uint8_t brand_code);
    [[nodiscard]] bool readTelemetry(NormalizedAdapterTelemetry& out_tel) override;
    [[nodiscard]] bool commandBalanceMask(uint8_t cell_mask) override;
    [[nodiscard]] bool commandVendorServiceOp(uint8_t op_code, uint8_t arg) override;

    // Has the adapter send a command to the pack and waits for exactly rx_len bytes. Returns rx_len, or 0 when no pack
    // answered or the adapter refused. The first one takes about 450 ms: the pack has to wake up.
    [[nodiscard]] std::size_t oneWireTransact(const uint8_t* tx, std::size_t tx_len, uint8_t* rx, std::size_t rx_len);
    // The same for a pack with a serial line, whose answers have no fixed length. Returns 0 also when the answer is
    // longer than rx_cap. The first query takes up to 2.3 s: the wake-up of a HiKOKI pack.
    [[nodiscard]] std::size_t serialTransact(const uint8_t* tx, std::size_t tx_len, uint8_t* rx, std::size_t rx_cap);

    static uint8_t crc8(const uint8_t* data, std::size_t len) noexcept;

private:
    // EEPROM present (ACKs) but holds no valid 'CB' header -> returns its
    // strap addr; 0 when none found.
    [[nodiscard]] uint8_t findBlankIdEeprom();
    [[nodiscard]] bool readRuntimeIdentity(SmartAdapterIdentity& out_id);
    [[nodiscard]] bool readSerialBlock(uint8_t block, uint8_t* out);
    [[nodiscard]] bool readRuntimeIdentityPatiently(SmartAdapterIdentity& out_id);
    void report(FlashStage stage, uint8_t pct) const noexcept {
        if (obs_ != nullptr) { obs_->onFlashStage(stage, pct); }
    }

    II2cBus& bus_;
    IAdapterFlasher& flasher_;
    const IAdapterFirmwareStore& store_;
    IFlashObserver* obs_{nullptr};
    IBrandSelector* brand_sel_{nullptr};
    bool flash_failed_{false};
};

}  // namespace cellbridge
