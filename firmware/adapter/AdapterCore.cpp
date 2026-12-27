#include "AdapterCore.hpp"

#include <cstring>

namespace cellbridge::adapter {

namespace {
void putLe16(uint8_t* p, uint16_t v) noexcept {
    p[0] = static_cast<uint8_t>(v & 0xFFU);
    p[1] = static_cast<uint8_t>((v >> 8U) & 0xFFU);
}
void putLe32(uint8_t* p, uint32_t v) noexcept {
    p[0] = static_cast<uint8_t>(v & 0xFFU);
    p[1] = static_cast<uint8_t>((v >> 8U) & 0xFFU);
    p[2] = static_cast<uint8_t>((v >> 16U) & 0xFFU);
    p[3] = static_cast<uint8_t>((v >> 24U) & 0xFFU);
}
uint16_t getLe16(const uint8_t* p) noexcept {
    return static_cast<uint16_t>(p[0]) | static_cast<uint16_t>(static_cast<uint16_t>(p[1]) << 8U);
}
}  // namespace

uint8_t crc8(const uint8_t* data, std::size_t len) noexcept {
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

AdapterCore::AdapterCore(const BrandConfig& cfg, IAdapterHal& hal) noexcept
    : cfg_(cfg), hal_(hal) {
    hal_.allOutputsOff();
}

void AdapterCore::noteActivity() noexcept { last_i2c_ms_ = hal_.millis(); }

void AdapterCore::enterSafeState() noexcept {
    boost_on_ = false;
    bleed_mask_ = 0;
    hal_.allOutputsOff();
    hal_.raiseFaultIrq();
    safe_ = false;
}

bool AdapterCore::onWrite(const uint8_t* frame, std::size_t len) noexcept {
    if (frame == nullptr || len < 2U) {
        return false;
    }
    if (crc8(frame, len - 1U) != frame[len - 1U]) {
        ++crc_errors_;
        enterSafeState();  // corrupt command -> every output off
        return false;
    }
    noteActivity();
    safe_ = true;
    const uint8_t reg = frame[0];
    switch (reg) {
        case reg::kHvBoost:
            return handleBoost(frame + 1U, len - 2U);
        case reg::kBalanceMask:
            return handleBalance(frame + 1U, len - 2U);
        case reg::kServiceOp:
            return handleService(frame + 1U, len - 2U);
        default:
            return false;
    }
}

std::size_t AdapterCore::onRead(uint8_t reg, uint8_t* out, std::size_t cap) noexcept {
    noteActivity();
    switch (reg) {
        case reg::kIdentity:
            return buildIdentity(out, cap);
        case reg::kTelemetry:
            return buildTelemetry(out, cap);
        default:
            return 0U;
    }
}

std::size_t AdapterCore::buildIdentity(uint8_t* out, std::size_t cap) const noexcept {
    constexpr std::size_t kLen = 11U;
    if (cap < kLen) {
        return 0U;
    }
    out[0] = cfg_.brand_code;
    out[1] = cfg_.hw_rev;
    putLe16(out + 2U, cfg_.fw_version);
    putLe32(out + 4U, cfg_.capabilities);
    putLe16(out + 8U, cfg_.max_pack_mv);
    out[10] = crc8(out, 10U);
    return kLen;
}

std::size_t AdapterCore::buildTelemetry(uint8_t* out, std::size_t cap) noexcept {
    constexpr std::size_t kLen = 20U;
    if (cap < kLen) {
        return 0U;
    }
    out[0] = cfg_.cell_tap_count;
    for (uint8_t i = 0; i < 6U; ++i) {
        uint16_t cell_mv = 0U;
        if (i < cfg_.cell_tap_count) {
            // cell_mv = adc_pin_mv * num/den (e.g. Dyson 227/27, DeWalt 21/1)
            const uint32_t pin_mv = hal_.readCellTapMv(i);
            cell_mv = static_cast<uint16_t>((pin_mv * cfg_.adc_num) / cfg_.adc_den);
        }
        putLe16(out + 1U + 2U * i, cell_mv);
    }
    putLe16(out + 13U, static_cast<uint16_t>(hal_.readTempDeciC()));
    putLe16(out + 15U, 0U);  // cycle count: vendor-line only, not proven
    out[17] = lock_flags_;
    uint8_t flags = 0U;
    if (!cfg_.has_interlock || hal_.interlockClosed()) {
        flags |= 0x01U;  // interlock closed (or absent)
    }
    if (!safe_) {
        flags |= 0x02U;  // adapter fault latched
    }
    flags |= static_cast<uint8_t>((hal_.readTempState() & 0x03U) << 2U);  // NTC state
    out[18] = flags;
    out[19] = crc8(out, 19U);
    return kLen;
}

bool AdapterCore::handleBoost(const uint8_t* p, std::size_t len) noexcept {
    if (len < 5U || (cfg_.capabilities & cap::kLocalHvBoost) == 0U) {
        return false;
    }
    const bool want_on = p[0] != 0U;
    const uint16_t target_mv = getLe16(p + 1U);
    const uint16_t vin_mv = getLe16(p + 3U);   // base-measured VIN_BUS (proxy)
    if (!want_on) {
        boost_on_ = false;
        hal_.setBoostEnable(false);
        return true;
    }
    if (target_mv == 0U || target_mv > cfg_.boost_target_mv) {
        return false;
    }
    if (vin_mv < kBoostMinInputMv || vin_mv > kBoostMaxInputMv) {
        return false;  // refuse: out of LM51581 safe input window
    }
    if (cfg_.boost_needs_interlock && !hal_.interlockClosed()) {
        return false;
    }
    boost_target_mv_ = target_mv;
    boost_on_since_ = hal_.millis();
    boost_on_ = true;
    hal_.setBoostEnable(true);
    return true;
}

bool AdapterCore::handleBalance(const uint8_t* p, std::size_t len) noexcept {
    if (len < 1U || (cfg_.capabilities & cap::kExternalCellTap) == 0U) {
        return false;
    }
    const uint8_t mask = static_cast<uint8_t>(p[0] & ((1U << cfg_.cell_tap_count) - 1U));
    bleed_mask_ = mask;
    bleed_on_since_ = hal_.millis();
    hal_.setBleedMask(mask);
    return true;
}

bool AdapterCore::handleService(const uint8_t* p, std::size_t len) noexcept {
    if (len < 2U) {
        return false;
    }
    const uint8_t op = p[0];
    if (op == svc::kVendorTelemetry) {
        if (cfg_.vendor_line == 0U || vendor_busy_) {
            return false;
        }
        vendor_busy_ = true;
        hal_.setVendorLineDrive(cfg_.vendor_line, true);
        return true;
    }
    if (op == svc::kExperimentalWrite) {
        return kEnableExperimentalWrites;  // always false today (legal rules)
    }
    return false;
}

bool AdapterCore::tick() noexcept {
    const uint32_t now = hal_.millis();
    if (now - last_i2c_ms_ > kI2cSilenceFailsafeMs) {
        if (boost_on_ || bleed_mask_ != 0U || safe_) {
            enterSafeState();
        }
        return false;
    }
    if (boost_on_) {
        // drop boost if the base stops refreshing within 1 s (item: keep-alive)
        const bool timeout = (now - boost_on_since_) > kBoostRefreshTimeoutMs;
        const bool ilock_lost = cfg_.boost_needs_interlock && !hal_.interlockClosed();
        if (timeout || ilock_lost) {
            boost_on_ = false;
            hal_.setBoostEnable(false);
            if (ilock_lost) {
                hal_.raiseFaultIrq();
            }
        }
    }
    if (bleed_mask_ != 0U && (now - bleed_on_since_) > kBleedMaxOnMs) {
        bleed_mask_ = 0;
        hal_.setBleedMask(0);
    }
    return true;
}

}  // namespace cellbridge::adapter
