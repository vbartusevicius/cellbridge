#include "cellbridge/SmartAdapterProtocol.hpp"

#include <algorithm>
#include <cstring>

namespace cellbridge {

namespace {

uint16_t readLe16(const uint8_t* p) noexcept {
    return static_cast<uint16_t>(p[0]) | static_cast<uint16_t>(static_cast<uint16_t>(p[1]) << 8U);
}

uint32_t readLe32(const uint8_t* p) noexcept {
    return static_cast<uint32_t>(p[0]) |
           (static_cast<uint32_t>(p[1]) << 8U) |
           (static_cast<uint32_t>(p[2]) << 16U) |
           (static_cast<uint32_t>(p[3]) << 24U);
}

void writeLe32(uint8_t* p, uint32_t v) noexcept {
    p[0] = static_cast<uint8_t>(v & 0xFFU);
    p[1] = static_cast<uint8_t>((v >> 8U) & 0xFFU);
    p[2] = static_cast<uint8_t>((v >> 16U) & 0xFFU);
    p[3] = static_cast<uint8_t>((v >> 24U) & 0xFFU);
}

constexpr uint32_t kVbusFallMs = 500U;  // the base's soft switch needs up to 170 ms (SPICE at 24 V)
constexpr int kIdentityReads = 5;        // a starting or briefly disturbed adapter must not be erased
constexpr uint32_t kIdentityRetryMs = 10U;
constexpr std::size_t kPackCommandMax = 8U;
constexpr std::size_t kPackReplyMax = 32U;
constexpr uint32_t kPackReplyPollMs = 10U;
constexpr int kPackReplyPolls = 60;      // the adapter needs 440 ms at most: wake-up and the longest exchange
constexpr std::size_t kSerialQueryMax = 32U;
constexpr std::size_t kSerialHead = 4U, kSerialBlock = 32U;
constexpr int kSerialPolls = 300;         // HiKOKI: 1.4 s of wake-up, then 0.8 s until the first answer
constexpr int kSerialBlockTries = 3;
constexpr int kBusErrorsMax = 10;         // the adapter was taken off
constexpr uint8_t kPackReplyBusy = 1U, kPackReplyReady = 2U;  // AdapterCore's PackReplyState

}  // namespace

// ============================================================================
// Stm32An4221Flasher — ST ROM I2C bootloader (AN2606 V5.x / AN4221)
// ============================================================================
uint8_t Stm32An4221Flasher::xorChecksum(const uint8_t* data, std::size_t len) noexcept {
    uint8_t x = 0U;
    for (std::size_t i = 0; i < len; ++i) {
        x ^= data[i];
    }
    return x;
}

uint8_t Stm32An4221Flasher::mapCmd(uint8_t cmd) const noexcept {
    if (!use_no_stretch_) {
        return cmd;
    }
    switch (cmd) {
        case kCmdWriteMem:  return kCmdWriteMemNoStretch;
        case kCmdExtErase:  return kCmdExtEraseNoStretch;
        default:            return cmd;   // no No-Stretch Read Memory exists
    }
}

bool Stm32An4221Flasher::waitAck(uint32_t timeout_ms) {
    // AN4221 Rev16 p7: the status byte is tri-state — ACK 0x79 / NACK 0x1F /
    // BUSY 0x76 (no-stretch commands while an operation runs; also plain
    // NACK or no answer). Poll until ACK; NACK is a real refusal.
    for (uint32_t waited = 0U; waited < timeout_ms; waited += 2U) {
        uint8_t resp = 0U;
        if (!bus_.read(kRomBootloaderAddr, &resp, 1U)) {
            bus_.delayMs(2U);
            continue;                       // bus busy / wedged: keep polling
        }
        if (resp == kAck) { return true; }
        // BUSY (0x76), NACK (0x1F while busy on regular commands) or garbage:
        // all mean "not done yet" — keep polling until the timeout. A command
        // that is truly refused surfaces as a failed verify/write later.
        bus_.delayMs(2U);
    }
    return false;
}

bool Stm32An4221Flasher::sendCmd(uint8_t cmd) {
    const uint8_t frame[2] = {cmd, static_cast<uint8_t>(cmd ^ 0xFFU)};
    return bus_.write(kRomBootloaderAddr, frame, sizeof(frame)) && waitAck();
}

bool Stm32An4221Flasher::sendAddr(uint32_t addr) {
    uint8_t out[5] = {
        static_cast<uint8_t>((addr >> 24U) & 0xFFU),
        static_cast<uint8_t>((addr >> 16U) & 0xFFU),
        static_cast<uint8_t>((addr >> 8U) & 0xFFU),
        static_cast<uint8_t>(addr & 0xFFU),
        0U,
    };
    out[4] = xorChecksum(out, 4U);
    return bus_.write(kRomBootloaderAddr, out, sizeof(out)) && waitAck();
}

void Stm32An4221Flasher::startApplication() {
    // The empty check runs only after a real power-on (AN2606 4.1). After NRST alone a chip that was blank at its last
    // power-on stays in the ROM loader.
    bus_.setAdapter3v3(false);
    bus_.setAdapterBoot0(false);
    bus_.setAdapterReset(false);
    bus_.delayMs(20U);
    bus_.setAdapter3v3(true);
    bus_.delayMs(15U);
}

bool Stm32An4221Flasher::enterBootloader() {
    // Assert BOOT0 + hold NRST across power-up: covers BOTH cases —
    //   virgin chip (nBOOT_SEL=1): empty check enters loader on power-on,
    //   programmed chip (nBOOT_SEL=0): BOOT0 pin selects system memory.
    bus_.setAdapterBoot0(true);
    bus_.setAdapterReset(true);
    bus_.setAdapter3v3(false);
    bus_.delayMs(20U);
    bus_.setAdapter3v3(true);
    bus_.delayMs(10U);
    bus_.setAdapterReset(false);
    bus_.delayMs(15U);
    return true;
}


bool Stm32An4221Flasher::probeBootloader() {
    if (!sendCmd(kCmdGetVersion)) {
        return false;
    }
    uint8_t ver_byte = 0U;
    return bus_.read(kRomBootloaderAddr, &ver_byte, 1U) && waitAck();
}

bool Stm32An4221Flasher::readMemory(uint32_t addr, uint8_t* out, std::size_t len) {
    while (len > 0U) {
        const std::size_t chunk = std::min(kChunkBytes, len);
        if (!sendCmd(mapCmd(kCmdReadMem)) || !sendAddr(addr)) {
            return false;
        }
        const uint8_t n_minus_1 = static_cast<uint8_t>(chunk - 1U);
        const uint8_t len_frame[2] = {n_minus_1, static_cast<uint8_t>(n_minus_1 ^ 0xFFU)};
        if (!bus_.write(kRomBootloaderAddr, len_frame, sizeof(len_frame)) || !waitAck()) {
            return false;
        }
        if (!bus_.read(kRomBootloaderAddr, out, chunk)) {
            return false;
        }
        addr += static_cast<uint32_t>(chunk);
        out += chunk;
        len -= chunk;
    }
    return true;
}

bool Stm32An4221Flasher::writeMemory(uint32_t addr, const uint8_t* data, std::size_t len) {
    std::array<uint8_t, kChunkBytes + 2U> pkt{};
    while (len > 0U) {
        const std::size_t chunk = std::min(kChunkBytes, len);
        if (!sendCmd(mapCmd(kCmdWriteMem)) || !sendAddr(addr)) {
            return false;
        }
        const std::size_t padded = (chunk + kFlashWordBytes - 1U) / kFlashWordBytes * kFlashWordBytes;
        pkt.fill(0xFFU);
        pkt[0] = static_cast<uint8_t>(padded - 1U);
        std::memcpy(&pkt[1], data, chunk);
        pkt[1U + padded] = xorChecksum(pkt.data(), 1U + padded);
        if (!bus_.write(kRomBootloaderAddr, pkt.data(), padded + 2U) || !waitAck()) {
            return false;
        }
        addr += static_cast<uint32_t>(chunk);
        data += chunk;
        len -= chunk;
    }
    return true;
}

bool Stm32An4221Flasher::ensureBoot0PinSelectable() {
    std::array<uint8_t, kOptionBlockBytes> block{};
    if (!readMemory(kOptrAddr, block.data(), block.size())) {
        return false;
    }
    const uint32_t current = readLe32(block.data());
    if ((current & kOptrBootSelBit) == 0U) {
        return true;
    }
    if ((current & kOptrReadProtectionMask) != kOptrUnprotected) {
        return false;  // a misread here would lock the chip, for RDP level 2 for good
    }
    const uint32_t wanted = current & ~kOptrBootSelBit;
    writeLe32(block.data(), wanted);
    writeLe32(block.data() + 4U, ~wanted);
    // The loader reloads the option bytes, so its last answer can be missing. The read-back decides.
    (void)writeMemory(kOptrAddr, block.data(), block.size());
    bus_.delayMs(kOptionWriteMs);
    bus_.setAdapterReset(true);
    bus_.delayMs(5U);
    bus_.setAdapterReset(false);
    bus_.delayMs(15U);
    std::array<uint8_t, 4U> verify{};
    return probeBootloader() && readMemory(kOptrAddr, verify.data(), verify.size()) && readLe32(verify.data()) == wanted;
}

FlashStatus Stm32An4221Flasher::eraseWriteVerifyOnce(
    const uint8_t* image, std::size_t size, uint32_t base_addr) {
    // Global Mass Erase via Extended Erase (special code 0xFFFF + checksum
    // 0x00). G031: 64 KB = 32 x 2 KB pages; mass erase can take >1 s, so the
    // ACK wait uses a generous timeout (loader NACKs while busy).
    report(FlashStage::kErase, 30U);
    if (!sendCmd(mapCmd(kCmdExtErase))) {
        return FlashStatus::kEraseFailed;
    }
    const uint8_t mass_erase[3] = {0xFFU, 0xFFU, 0x00U};
    if (!bus_.write(kRomBootloaderAddr, mass_erase, sizeof(mass_erase)) || !waitAck(2000U)) {
        return FlashStatus::kEraseFailed;
    }

    report(FlashStage::kWrite, 45U);
    if (!writeMemory(base_addr, image, size)) {
        return FlashStatus::kWriteFailed;
    }

    report(FlashStage::kVerify, 80U);
    std::array<uint8_t, kChunkBytes> rx{};
    for (std::size_t off = 0U; off < size; off += kChunkBytes) {
        const std::size_t chunk = std::min(kChunkBytes, size - off);
        if (!readMemory(base_addr + static_cast<uint32_t>(off), rx.data(), chunk)) {
            return FlashStatus::kVerifyMismatch;
        }
        if (std::memcmp(rx.data(), image + off, chunk) != 0) {
            return FlashStatus::kVerifyMismatch;
        }
    }
    return FlashStatus::kOk;
}

FlashStatus Stm32An4221Flasher::flashAndVerify(
    const uint8_t* image, std::size_t size, uint32_t base_addr) {
    if (image == nullptr || size == 0U || size > 65536U) {
        return FlashStatus::kInvalidImage;
    }
    // The loader may drive PA2 high (USART2_TX, AN2606 table of the STM32G031): without its supply the line driver of
    // an adapter cannot pass that on to the pack.
    bus_.setAdapterVbus(false);
    bus_.delayMs(kVbusFallMs);
    bool probed_once = false;
    for (uint8_t attempt = 0U; attempt < kMaxFlashAttempts; ++attempt) {
        report(FlashStage::kBootEntry, 10U);
        (void)enterBootloader();  // full ADAPT_3V3 power cycle every attempt
        if (!probeBootloader()) {
            continue;  // adapter removed, not powered, or PA3-held-low wedge:
                       // retry from a real POR (AN2606 p.258 V5.2 USART2 hang)
        }
        probed_once = true;
        report(FlashStage::kOptionBytes, 20U);
        if (!ensureBoot0PinSelectable()) {
            continue;
        }
        const FlashStatus st = eraseWriteVerifyOnce(image, size, base_addr);
        if (st == FlashStatus::kOk) {
            startApplication();
            return FlashStatus::kOk;
        }
        if (st == FlashStatus::kInvalidImage) {
            return st;
        }
        // Any mid-stage failure (incl. adapter removal): full power cycle
        // and retry — BOOT0 pin recovery is armed by ensureBoot0PinSelectable.
    }
    startApplication();
    // Loader never answered after kMaxFlashAttempts full power cycles: most
    // likely PA3 (TSSOP20 pin 10) held LOW — the V5.2 ROM wedges in USART2
    // detection and I2C never answers (AN2606 p.258). Not a flash fault.
    return probed_once ? FlashStatus::kWriteFailed : FlashStatus::kNoBootloaderAck;
}

// ============================================================================
// SmartAdapterProxy
// ============================================================================
uint8_t SmartAdapterProxy::crc8(const uint8_t* data, std::size_t len) noexcept {
    uint8_t crc = 0x00U;
    for (std::size_t i = 0; i < len; ++i) {
        crc ^= data[i];
        for (int b = 0; b < 8; ++b) {
            crc = (crc & 0x80U) ? static_cast<uint8_t>((crc << 1U) ^ 0x07U)
                                : static_cast<uint8_t>(crc << 1U);
        }
    }
    return crc;
}

bool readAdapterDescriptor(II2cBus& bus, AdapterDescriptor& out) {
    uint8_t brand = 0;
    if (!readAdapterBrandCode(bus, brand)) { return false; }
    out = AdapterDescriptor{};
    out.vendor = static_cast<VendorId>(brand);
    out.hardware_rev = 2;
    out.has_cell_balance_taps = out.vendor == VendorId::DewaltXrFlexVolt;
    return true;
}

bool readAdapterBrandCode(II2cBus& bus, uint8_t& out_brand_code) {
    // AT24C02 brand EEPROM may be strapped at 0x50..0x55 (0x56 = ROM loader).
    const uint8_t reg0 = 0x00U;
    for (uint8_t addr = SmartAdapterProxy::kIdEepromAddr; addr <= SmartAdapterProxy::kIdEepromLastAddr; ++addr) {
        uint8_t hdr[4]{};
        if (!bus.writeRead(addr, &reg0, 1U, hdr, sizeof(hdr))) {
            continue;
        }
        if (hdr[0] != 'C' || hdr[1] != 'B' || SmartAdapterProxy::crc8(hdr, 3U) != hdr[3]) {
            continue;
        }
        out_brand_code = hdr[2];
        return true;
    }
    return false;
}

uint8_t SmartAdapterProxy::findBlankIdEeprom() {
    // A present-but-blank M24C02 ACKs its strap address yet fails the 'CB'
    // header/CRC check (factory content 0xFF or garbage). Never guess a
    // brand from the strap address alone.
    const uint8_t reg0 = 0x00U;
    for (uint8_t addr = kIdEepromAddr; addr <= kIdEepromLastAddr; ++addr) {
        uint8_t hdr[4]{};
        if (!bus_.writeRead(addr, &reg0, 1U, hdr, sizeof(hdr))) {
            continue;
        }
        if (hdr[0] == 'C' && hdr[1] == 'B' && crc8(hdr, 3U) == hdr[3]) {
            continue;  // valid header is handled by readAdapterBrandCode
        }
        return addr;
    }
    return 0U;
}

bool SmartAdapterProxy::programIdEeprom(uint8_t addr7, uint8_t brand_code) {
    // Page write [reg][C][B][brand][crc8] then tWR + read-back verify.
    uint8_t page[5] = {0x00U, 'C', 'B', brand_code, 0U};
    page[4] = crc8(&page[1], 3U);
    if (!bus_.write(addr7, page, sizeof(page))) {
        return false;
    }
    bus_.delayMs(5U);  // M24C02 tWR max (datasheet 5 ms)
    const uint8_t reg0 = 0x00U;
    uint8_t hdr[4]{};
    return bus_.writeRead(addr7, &reg0, 1U, hdr, sizeof(hdr)) &&
           hdr[0] == 'C' && hdr[1] == 'B' && hdr[2] == brand_code &&
           crc8(hdr, 3U) == hdr[3];
}

bool SmartAdapterProxy::readRuntimeIdentity(SmartAdapterIdentity& out_id) {
    const uint8_t reg = kRegIdentity;
    uint8_t buf[11]{};
    if (!bus_.writeRead(kAdapterMcuAddr, &reg, 1U, buf, sizeof(buf))) {
        return false;
    }
    if (crc8(buf, 10U) != buf[10]) {
        return false;
    }
    out_id.brand_code = buf[0];
    out_id.hw_rev = buf[1];
    out_id.fw_version = readLe16(&buf[2]);
    out_id.capabilities = readLe32(&buf[4]);
    out_id.max_pack_mv = readLe16(&buf[8]);
    return true;
}

bool SmartAdapterProxy::readRuntimeIdentityPatiently(SmartAdapterIdentity& out_id) {
    for (int i = 0; i < kIdentityReads; ++i) {
        if (i > 0) { bus_.delayMs(kIdentityRetryMs); }
        if (readRuntimeIdentity(out_id)) { return true; }
    }
    return false;
}

bool SmartAdapterProxy::discoverAndSync(SmartAdapterIdentity& out_id) {
    SyncReport ignored{};
    return discoverAndSync(out_id, ignored);
}

bool SmartAdapterProxy::discoverAndSync(SmartAdapterIdentity& out_id, SyncReport& report) {
    report = SyncReport{};
    this->report(FlashStage::kDetect, 0U);
    bus_.setAdapter3v3(true);
    bus_.setAdapterBoot0(false);
    bus_.setAdapterReset(false);

    // 1. Read immutable AT24C02 Hardware Brand ID EEPROM first
    uint8_t hw_brand = 0U;
    if (!readAdapterBrandCode(bus_, hw_brand)) {
        // EEPROM ACKs but holds no brand -> blank cartridge: ask the user
        // ONCE (UI/console), never guess from the strap address.
        const uint8_t blank_addr = findBlankIdEeprom();
        if (blank_addr == 0U) {
            allowFlashRetry();
            report.action = SyncAction::kNoAdapter;
            return false;
        }
        this->report(FlashStage::kAwaitingBrandSel, 0U);
        const uint8_t pick = (brand_sel_ != nullptr) ? brand_sel_->selectBrand() : 0U;
        if (pick == 0U) {
            report.action = SyncAction::kAwaitingBrand;
            return false;  // keep asking on subsequent polls until answered
        }
        this->report(FlashStage::kBrandWrite, 0U);
        if (!programIdEeprom(blank_addr, pick) || !readAdapterBrandCode(bus_, hw_brand)) {
            report.action = SyncAction::kFailed;
            report.flash_status = FlashStatus::kIdentityMismatch;
            this->report(FlashStage::kFailedStage, 0U);
            return false;
        }
        report.action = SyncAction::kBrandProgrammed;  // fall through to flash
    }

    // 2. Check if adapter STM32G031 already runs matching up-to-date firmware
    FirmwareImageView target_img{};
    const bool have_img = store_.findImage(hw_brand, target_img);

    SmartAdapterIdentity live_id{};
    const bool live_ok = readRuntimeIdentityPatiently(live_id);
    if (live_ok && live_id.brand_code == hw_brand) {
        if (!have_img || live_id.fw_version == target_img.fw_version) {
            report.action = SyncAction::kKeptCurrent;  // same version: no write
            this->report(FlashStage::kDone, 100U);
            out_id = live_id;
            return true;
        }
        if (live_id.fw_version > target_img.fw_version) {
            report.action = SyncAction::kKeptNewer;    // newer: keep, warn
            this->report(FlashStage::kDone, 100U);
            out_id = live_id;
            return true;
        }
    }

    // 3. Blank, older, mismatched or CRC-bad cartridge -> auto-flash (AN4221)
    if (!have_img) {
        report.action = SyncAction::kNoImage;
        return false;
    }
    if (flash_failed_) {
        report.action = SyncAction::kFailed;
        report.hint = "take adapter off, dock again";
        return false;
    }
    const FlashStatus st = flasher_.flashAndVerify(target_img.bytes, target_img.size);
    report.flash_status = st;
    if (st == FlashStatus::kNoBootloaderAck) {
        report.hint = "ROM loader silent after POR retries: PA3 (TSSOP20 p10) "
                      "must be HIGH during BOOT0 (AN2606 p.258 V5.2 wedge)";
    }
    if (st != FlashStatus::kOk) {
        flash_failed_ = readAdapterBrandCode(bus_, hw_brand);  // taken off while flashing: the next docking may try again
        report.action = SyncAction::kFailed;
        this->report(FlashStage::kFailedStage, 0U);
        return false;
    }
    this->report(FlashStage::kStartApp, 95U);
    if (!readRuntimeIdentityPatiently(live_id) || live_id.brand_code != hw_brand) {
        flash_failed_ = true;
        report.flash_status = FlashStatus::kIdentityMismatch;
        report.action = SyncAction::kFailed;
        this->report(FlashStage::kFailedStage, 0U);
        return false;
    }
    report.action = SyncAction::kFlashed;
    this->report(FlashStage::kDone, 100U);
    out_id = live_id;
    return true;
}

bool SmartAdapterProxy::readTelemetry(NormalizedAdapterTelemetry& out_tel) {
    const uint8_t reg = kRegTelemetry;
    uint8_t buf[20]{};
    if (!bus_.writeRead(kAdapterMcuAddr, &reg, 1U, buf, sizeof(buf))) {
        return false;
    }
    if (crc8(buf, 19U) != buf[19]) {
        return false;
    }
    out_tel.tap_count = std::min<uint8_t>(buf[0], 6U);
    for (uint8_t i = 0; i < 6U; ++i) {
        out_tel.tap_mv[i] = readLe16(&buf[1U + i * 2U]);
    }
    out_tel.temp_deci_c = static_cast<int16_t>(readLe16(&buf[13]));
    out_tel.cycle_count = readLe16(&buf[15]);
    out_tel.lock_flags = buf[17];
    out_tel.adapter_fault = (buf[18] & 0x02U) != 0U;
    out_tel.temp_state = static_cast<uint8_t>((buf[18] >> 2U) & 0x03U);
    return true;
}

bool SmartAdapterProxy::commandBalanceMask(uint8_t cell_mask) {
    uint8_t frame[3]{};
    frame[0] = kRegBalanceMask;
    frame[1] = cell_mask;
    frame[2] = crc8(frame, 2U);
    return bus_.write(kAdapterMcuAddr, frame, sizeof(frame));
}

std::size_t SmartAdapterProxy::oneWireTransact(const uint8_t* tx, std::size_t tx_len,
                                               uint8_t* rx, std::size_t rx_len) {
    if (tx_len == 0U || tx_len > kPackCommandMax || rx_len == 0U || rx_len > kPackReplyMax) { return 0U; }
    std::array<uint8_t, kPackCommandMax + 3U> frame{kRegPackCommand, static_cast<uint8_t>(rx_len)};
    std::copy_n(tx, tx_len, frame.begin() + 2);
    frame[2U + tx_len] = crc8(frame.data(), 2U + tx_len);
    if (!bus_.write(kAdapterMcuAddr, frame.data(), tx_len + 3U)) { return 0U; }

    int bus_errors = 0;
    for (int i = 0; i < kPackReplyPolls; ++i) {
        bus_.delayMs(kPackReplyPollMs);
        std::array<uint8_t, kPackReplyMax + 2U> reply{};
        const std::size_t crc_at = 1U + rx_len;
        if (!bus_.writeRead(kAdapterMcuAddr, &kRegPackReply, 1U, reply.data(), crc_at + 1U) ||
            crc8(reply.data(), crc_at) != reply[crc_at]) {
            if (++bus_errors == kBusErrorsMax) { return 0U; }
            continue;
        }
        bus_errors = 0;
        if (reply[0] == kPackReplyBusy) { continue; }
        if (reply[0] != kPackReplyReady) { return 0U; }
        std::copy_n(reply.begin() + 1, rx_len, rx);
        return rx_len;
    }
    return 0U;
}

bool SmartAdapterProxy::readSerialBlock(uint8_t block, uint8_t* out) {
    std::array<uint8_t, 3> select{kRegSerialReply, block, 0U};
    select[2] = crc8(select.data(), 2U);
    std::array<uint8_t, kSerialHead + kSerialBlock + 1U> reply{};
    if (!bus_.write(kAdapterMcuAddr, select.data(), select.size()) ||
        !bus_.writeRead(kAdapterMcuAddr, &kRegSerialReply, 1U, reply.data(), reply.size()) ||
        crc8(&reply[kSerialHead], kSerialBlock) != reply.back()) {
        return false;
    }
    std::copy_n(reply.begin() + kSerialHead, kSerialBlock, out);
    return true;
}

std::size_t SmartAdapterProxy::serialTransact(const uint8_t* tx, std::size_t tx_len, uint8_t* rx, std::size_t rx_cap) {
    if (tx_len == 0U || tx_len > kSerialQueryMax) { return 0U; }
    std::array<uint8_t, kSerialQueryMax + 2U> frame{kRegSerialQuery};
    std::copy_n(tx, tx_len, frame.begin() + 1);
    frame[1U + tx_len] = crc8(frame.data(), 1U + tx_len);
    if (!bus_.write(kAdapterMcuAddr, frame.data(), tx_len + 2U)) { return 0U; }

    std::size_t reply_len = 0U;
    int bus_errors = 0;
    for (int i = 0; i < kSerialPolls && reply_len == 0U; ++i) {
        bus_.delayMs(kPackReplyPollMs);
        std::array<uint8_t, kSerialHead> head{};
        if (!bus_.writeRead(kAdapterMcuAddr, &kRegSerialReply, 1U, head.data(), head.size()) ||
            crc8(head.data(), 3U) != head[3]) {
            if (++bus_errors == kBusErrorsMax) { return 0U; }
            continue;
        }
        bus_errors = 0;
        if (head[0] == kPackReplyBusy) { continue; }
        if (head[0] != kPackReplyReady) { return 0U; }
        reply_len = readLe16(&head[1]);
        if (reply_len > rx_cap) { return 0U; }
    }
    for (std::size_t at = 0U; at < reply_len; at += kSerialBlock) {
        std::array<uint8_t, kSerialBlock> block{};
        int tries = kSerialBlockTries;
        while (!readSerialBlock(static_cast<uint8_t>(at / kSerialBlock), block.data())) {
            if (--tries == 0) { return 0U; }
        }
        std::copy_n(block.begin(), std::min(kSerialBlock, reply_len - at), rx + at);
    }
    return reply_len;
}

bool SmartAdapterProxy::commandVendorServiceOp(uint8_t op_code, uint8_t arg) {
    uint8_t frame[4]{};
    frame[0] = kRegServiceOp;
    frame[1] = op_code;
    frame[2] = arg;
    frame[3] = crc8(frame, 3U);
    return bus_.write(kAdapterMcuAddr, frame, sizeof(frame));
}

}  // namespace cellbridge
