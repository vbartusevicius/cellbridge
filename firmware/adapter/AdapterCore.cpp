#include "AdapterCore.hpp"

#include <algorithm>
#include <cstring>

namespace cellbridge::adapter {

namespace {
constexpr uint8_t kOneWireLine = 1U;  // BrandConfig::vendor_line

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
struct PackQuery {
    uint8_t reply_len;
    uint8_t command_len;
    uint8_t command[5];
};
// github.com/rosvall/makita-lxt-protocol. Any other command is refused: some switch a pack into its test mode, which
// locks it, and some write to it.
constexpr PackQuery kMakitaReadQueries[] = {
    {32U, 3U, {0xCCU, 0xAAU, 0x00U}},                // type, capacity, faults, charge count
    {13U, 5U, {0xCCU, 0xD7U, 0x00U, 0x00U, 0x0CU}},  // voltages
    {3U, 5U, {0xCCU, 0xD7U, 0x0EU, 0x00U, 0x02U}},   // temperature
    {16U, 3U, {0xCCU, 0xDCU, 0x0CU}},                // model
};

bool isMakitaReadQuery(uint8_t reply_len, const uint8_t* command, std::size_t command_len) noexcept {
    for (const auto& query : kMakitaReadQueries) {
        if (query.reply_len == reply_len && query.command_len == command_len &&
            std::equal(command, command + command_len, query.command)) {
            return true;
        }
    }
    return false;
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
    : cfg_(cfg), hal_(hal), serial_(findSerialBrand(cfg.brand_code), hal.serialPort()) {
    hal_.allOutputsOff();
}

void AdapterCore::noteActivity() noexcept { last_i2c_ms_ = hal_.millis(); }

void AdapterCore::enterSafeState() noexcept {
    bleed_mask_ = 0;
    vendor_busy_ = false;
    if (!pack_exchange_running_) { pack_reply_state_ = PackReplyState::kNone; }
    serial_.stop();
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
        case reg::kBalanceMask:
            return handleBalance(frame + 1U, len - 2U);
        case reg::kServiceOp:
            return handleService(frame + 1U, len - 2U);
        case reg::kPackCommand:
            return handlePackCommand(frame + 1U, len - 2U);
        case reg::kSerialQuery:
            serial_block_ = 0U;
            return serial_.request(frame + 1U, len - 2U);
        case reg::kSerialReply:
            if (len != 3U) { return false; }
            serial_block_ = frame[1];
            return true;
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
        case reg::kPackReply:
            return buildPackReply(out, cap);
        case reg::kSerialReply:
            return buildSerialReply(out, cap);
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
        const uint32_t mv = i < cfg_.cell_tap_count ? tapMv(i) : 0U;
        putLe16(out + 1U + 2U * i, static_cast<uint16_t>(mv > 0xFFFFU ? 0xFFFFU : mv));
    }
    const Temperature temp = hal_.readTemperature();
    putLe16(out + 13U, static_cast<uint16_t>(temp.deci_c));
    putLe16(out + 15U, 0U);  // cycle count: vendor-line only, not proven
    out[17] = lock_flags_;
    uint8_t flags = 0U;  // bit 0 is reserved: it was the FlexVolt interlock of hardware revision 1
    if (!safe_) {
        flags |= 0x02U;  // adapter fault latched
    }
    flags |= static_cast<uint8_t>(static_cast<uint8_t>(temp.state) << 2U);
    out[18] = flags;
    out[19] = crc8(out, 19U);
    return kLen;
}

// Voltage from the tap to B-, so tap n carries cells 1 to n.
uint32_t AdapterCore::tapMv(uint8_t tap) noexcept {
    return (static_cast<uint32_t>(hal_.readCellTapMv(tap)) * cfg_.adc_num) / cfg_.adc_den;
}

bool AdapterCore::tapsAllowBleed() noexcept {
    for (uint8_t tap = 0; tap < cfg_.bleed_count; ++tap) {
        if (tapMv(tap) > (tap + 1U) * kBleedMaxCellMv) { return false; }
    }
    return true;
}

void AdapterCore::stopBleed() noexcept {
    bleed_mask_ = 0;
    hal_.setBleedMask(0);
}

void AdapterCore::endVendorExchange() noexcept {
    vendor_busy_ = false;
    hal_.setOneWireEnable(false);
}

bool AdapterCore::handleBalance(const uint8_t* p, std::size_t len) noexcept {
    if (len < 1U || cfg_.bleed_count == 0U) {
        return false;
    }
    const uint8_t mask = static_cast<uint8_t>(p[0] & ((1U << cfg_.bleed_count) - 1U));
    if (mask != 0U && !tapsAllowBleed()) {
        stopBleed();
        return false;
    }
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
    if (op == svc::kExperimentalWrite) {
        return kEnableExperimentalWrites;  // always false today (legal rules)
    }
    return false;
}

bool AdapterCore::handlePackCommand(const uint8_t* p, std::size_t len) noexcept {
    if (cfg_.vendor_line != kOneWireLine || len < 2U || pack_reply_state_ == PackReplyState::kBusy) {
        return false;
    }
    const std::size_t command_len = len - 1U;
    if (!isMakitaReadQuery(p[0], p + 1U, command_len)) {
        pack_reply_state_ = PackReplyState::kNone;
        return false;
    }
    std::memcpy(pack_command_, p + 1U, command_len);
    pack_command_len_ = command_len;
    pack_reply_len_ = p[0];
    pack_reply_state_ = PackReplyState::kBusy;
    if (!vendor_busy_) {
        vendor_busy_ = true;
        vendor_on_since_ = hal_.millis();
        hal_.setOneWireEnable(true);
    }
    return true;
}

std::size_t AdapterCore::buildPackReply(uint8_t* out, std::size_t cap) const noexcept {
    const std::size_t crc_at = 1U + pack_reply_len_;
    if (cap < crc_at + 1U) {
        return 0U;
    }
    std::memset(out, 0, crc_at);
    out[0] = static_cast<uint8_t>(pack_reply_state_);
    if (pack_reply_state_ == PackReplyState::kReady) {
        std::memcpy(out + 1U, pack_reply_, pack_reply_len_);
    }
    out[crc_at] = crc8(out, crc_at);
    return crc_at + 1U;
}

std::size_t AdapterCore::buildSerialReply(uint8_t* out, std::size_t cap) const noexcept {
    constexpr std::size_t kHead = 4U;
    if (cap < kHead + kSerialBlockLen + 1U) {
        return 0U;
    }
    const std::size_t reply_len = serial_.replyLen();
    out[0] = static_cast<uint8_t>(serial_.state());
    putLe16(out + 1U, static_cast<uint16_t>(reply_len));
    out[3] = crc8(out, 3U);
    uint8_t* const block = out + kHead;
    std::memset(block, 0, kSerialBlockLen);
    const std::size_t from = serial_block_ * kSerialBlockLen;
    if (from < reply_len) {
        std::memcpy(block, serial_.reply() + from, std::min(kSerialBlockLen, reply_len - from));
    }
    block[kSerialBlockLen] = crc8(block, kSerialBlockLen);
    return kHead + kSerialBlockLen + 1U;
}

bool AdapterCore::beginPackExchange() noexcept {
    pack_exchange_running_ = pack_reply_state_ == PackReplyState::kBusy &&
                             hal_.millis() - vendor_on_since_ >= kPackWakeMs;
    return pack_exchange_running_;
}

bool AdapterCore::runPackExchange() noexcept {
    return hal_.exchangeOneWire(pack_command_, pack_command_len_, pack_reply_, pack_reply_len_);
}

void AdapterCore::finishPackExchange(bool answered) noexcept {
    pack_exchange_running_ = false;
    vendor_last_use_ = hal_.millis();
    if (!vendor_busy_) {  // the outputs went off during the exchange
        pack_reply_state_ = PackReplyState::kNone;
        return;
    }
    pack_reply_state_ = answered ? PackReplyState::kReady : PackReplyState::kNoAnswer;
}

bool AdapterCore::tick() noexcept {
    const uint32_t now = hal_.millis();
    if (now - last_i2c_ms_ > kI2cSilenceFailsafeMs) {
        if (bleed_mask_ != 0U || vendor_busy_ || serial_.isOpen() || safe_) {
            enterSafeState();
        }
        return false;
    }
    if (bleed_mask_ != 0U) {
        if (!tapsAllowBleed()) {
            stopBleed();
            hal_.raiseFaultIrq();
        } else if (now - bleed_on_since_ > kBleedMaxOnMs) {
            stopBleed();
        }
    }
    if (vendor_busy_ && pack_reply_state_ != PackReplyState::kBusy && now - vendor_last_use_ > kVendorExchangeMaxMs) {
        endVendorExchange();
    }
    serial_.tick(now);
    return true;
}

}  // namespace cellbridge::adapter
