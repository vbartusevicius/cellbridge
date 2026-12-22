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

}  // namespace

// ============================================================================
// Stm32An4221Flasher
// ============================================================================
uint8_t Stm32An4221Flasher::xorChecksum(const uint8_t* data, std::size_t len) noexcept {
    uint8_t x = 0U;
    for (std::size_t i = 0; i < len; ++i) {
        x ^= data[i];
    }
    return x;
}

bool Stm32An4221Flasher::waitAck() {
    uint8_t resp = 0U;
    if (!bus_.read(kRomBootloaderAddr, &resp, 1U)) {
        return false;
    }
    return resp == kAck;
}

bool Stm32An4221Flasher::sendCmd(uint8_t cmd) {
    const uint8_t frame[2] = {cmd, static_cast<uint8_t>(cmd ^ 0xFFU)};
    return bus_.write(kRomBootloaderAddr, frame, sizeof(frame)) && waitAck();
}

bool Stm32An4221Flasher::sendAddr(uint32_t addr) {
    const uint8_t frame[5] = {
        static_cast<uint8_t>((addr >> 24U) & 0xFFU),
        static_cast<uint8_t>((addr >> 16U) & 0xFFU),
        static_cast<uint8_t>((addr >> 8U) & 0xFFU),
        static_cast<uint8_t>(addr & 0xFFU),
        0U,
    };
    uint8_t out[5];
    std::memcpy(out, frame, 4U);
    out[4] = xorChecksum(out, 4U);
    return bus_.write(kRomBootloaderAddr, out, sizeof(out)) && waitAck();
}

void Stm32An4221Flasher::enterBootloader() {
    bus_.setAdapter3v3(true);
    bus_.setAdapterBoot0(true);
    bus_.setAdapterReset(true);
    bus_.delayMs(5U);
    bus_.setAdapterReset(false);
    bus_.delayMs(15U);
}

void Stm32An4221Flasher::exitBootloader() {
    bus_.setAdapterBoot0(false);
    bus_.setAdapterReset(true);
    bus_.delayMs(5U);
    bus_.setAdapterReset(false);
    bus_.delayMs(20U);
}

FlashStatus Stm32An4221Flasher::flashAndVerify(
    const uint8_t* image, std::size_t size, uint32_t base_addr) {
    if (image == nullptr || size == 0U || size > 65536U) {
        return FlashStatus::kInvalidImage;
    }

    enterBootloader();

    // 1. Probe ROM bootloader with GetVersion (0x01)
    if (!sendCmd(0x01U)) {
        exitBootloader();
        return FlashStatus::kNoBootloaderAck;
    }
    uint8_t ver_byte = 0U;
    if (!bus_.read(kRomBootloaderAddr, &ver_byte, 1U) || !waitAck()) {
        exitBootloader();
        return FlashStatus::kNoBootloaderAck;
    }

    // 2. Global Mass Erase via Extended Erase (0x44, special code 0xFFFF + checksum 0x00)
    if (!sendCmd(0x44U)) {
        exitBootloader();
        return FlashStatus::kEraseFailed;
    }
    const uint8_t mass_erase[3] = {0xFFU, 0xFFU, 0x00U};
    if (!bus_.write(kRomBootloaderAddr, mass_erase, sizeof(mass_erase)) || !waitAck()) {
        exitBootloader();
        return FlashStatus::kEraseFailed;
    }

    // 3. Chunked Write Memory (0x31) — 256 bytes max per AN4221 frame
    std::array<uint8_t, kChunkBytes + 2U> pkt{};
    for (std::size_t off = 0U; off < size; off += kChunkBytes) {
        const std::size_t chunk = std::min(kChunkBytes, size - off);
        if (!sendCmd(0x31U) || !sendAddr(base_addr + static_cast<uint32_t>(off))) {
            exitBootloader();
            return FlashStatus::kWriteFailed;
        }
        pkt[0] = static_cast<uint8_t>(chunk - 1U);
        std::memcpy(&pkt[1], image + off, chunk);
        pkt[1U + chunk] = xorChecksum(pkt.data(), 1U + chunk);
        if (!bus_.write(kRomBootloaderAddr, pkt.data(), chunk + 2U) || !waitAck()) {
            exitBootloader();
            return FlashStatus::kWriteFailed;
        }
    }

    // 4. Readback Verify (0x11) across full image
    std::array<uint8_t, kChunkBytes> rx{};
    for (std::size_t off = 0U; off < size; off += kChunkBytes) {
        const std::size_t chunk = std::min(kChunkBytes, size - off);
        if (!sendCmd(0x11U) || !sendAddr(base_addr + static_cast<uint32_t>(off))) {
            exitBootloader();
            return FlashStatus::kVerifyMismatch;
        }
        const uint8_t n_minus_1 = static_cast<uint8_t>(chunk - 1U);
        const uint8_t len_frame[2] = {n_minus_1, static_cast<uint8_t>(n_minus_1 ^ 0xFFU)};
        if (!bus_.write(kRomBootloaderAddr, len_frame, sizeof(len_frame)) || !waitAck()) {
            exitBootloader();
            return FlashStatus::kVerifyMismatch;
        }
        if (!bus_.read(kRomBootloaderAddr, rx.data(), chunk)) {
            exitBootloader();
            return FlashStatus::kVerifyMismatch;
        }
        if (std::memcmp(rx.data(), image + off, chunk) != 0) {
            exitBootloader();
            return FlashStatus::kVerifyMismatch;
        }
    }

    exitBootloader();
    return FlashStatus::kOk;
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

bool SmartAdapterProxy::readHardwareBrandCode(uint8_t& out_brand_code) {
    // AT24C02 EEPROM header at byte 0: ['C', 'B', brand_code, crc8]
    const uint8_t reg0 = 0x00U;
    uint8_t hdr[4]{};
    if (!bus_.writeRead(kIdEepromAddr, &reg0, 1U, hdr, sizeof(hdr))) {
        return false;
    }
    if (hdr[0] != 'C' || hdr[1] != 'B' || crc8(hdr, 3U) != hdr[3]) {
        return false;
    }
    out_brand_code = hdr[2];
    return true;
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

bool SmartAdapterProxy::discoverAndSync(SmartAdapterIdentity& out_id) {
    bus_.setAdapter3v3(true);
    bus_.setAdapterBoot0(false);
    bus_.setAdapterReset(false);

    // 1. Read immutable AT24C02 Hardware Brand ID EEPROM first
    uint8_t hw_brand = 0U;
    if (!readHardwareBrandCode(hw_brand)) {
        return false;
    }

    // 2. Check if adapter STM32G031 is already running matching up-to-date firmware
    FirmwareImageView target_img{};
    const bool have_img = store_.findImage(hw_brand, target_img);

    SmartAdapterIdentity live_id{};
    const bool live_ok = readRuntimeIdentity(live_id);
    if (live_ok && live_id.brand_code == hw_brand && (!have_img || live_id.fw_version >= target_img.fw_version)) {
        out_id = live_id;
        return true;
    }

    // 3. Blank or outdated cartridge -> Auto-flash over I2C via ST AN4221!
    if (!have_img) {
        return false;
    }
    if (flasher_.flashAndVerify(target_img.bytes, target_img.size) != FlashStatus::kOk) {
        return false;
    }
    if (!readRuntimeIdentity(live_id) || live_id.brand_code != hw_brand) {
        return false;
    }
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
    out_tel.cell_count = std::min<uint8_t>(buf[0], 6U);
    for (uint8_t i = 0; i < 6U; ++i) {
        out_tel.cell_mv[i] = readLe16(&buf[1U + i * 2U]);
    }
    out_tel.temp_deci_c = static_cast<int16_t>(readLe16(&buf[13]));
    out_tel.cycle_count = readLe16(&buf[15]);
    out_tel.lock_flags = buf[17];
    out_tel.interlock_closed = (buf[18] & 0x01U) != 0U;
    out_tel.adapter_fault = (buf[18] & 0x02U) != 0U;
    return true;
}

bool SmartAdapterProxy::commandLocalHvBoost(bool enable, uint16_t target_mv) {
    uint8_t frame[5]{};
    frame[0] = kRegHvBoost;
    frame[1] = enable ? 1U : 0U;
    frame[2] = static_cast<uint8_t>(target_mv & 0xFFU);
    frame[3] = static_cast<uint8_t>((target_mv >> 8U) & 0xFFU);
    frame[4] = crc8(frame, 4U);
    return bus_.write(kAdapterMcuAddr, frame, sizeof(frame));
}

bool SmartAdapterProxy::commandBalanceMask(uint8_t cell_mask) {
    uint8_t frame[3]{};
    frame[0] = kRegBalanceMask;
    frame[1] = cell_mask;
    frame[2] = crc8(frame, 2U);
    return bus_.write(kAdapterMcuAddr, frame, sizeof(frame));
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
