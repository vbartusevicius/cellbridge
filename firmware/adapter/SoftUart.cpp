#include "SoftUart.hpp"

namespace cellbridge::adapter {

namespace {
constexpr uint8_t kDataBits = 8U;
constexpr uint16_t kAllMarks = 0xFFFFU;

uint8_t reversed(uint8_t byte) noexcept {
    uint8_t out = 0U;
    for (uint8_t i = 0; i < kDataBits; ++i) { out = static_cast<uint8_t>((out << 1U) | ((byte >> i) & 1U)); }
    return out;
}

bool hasOddOnes(uint8_t byte) noexcept {
    bool odd = false;
    for (; byte != 0U; byte = static_cast<uint8_t>(byte & (byte - 1U))) { odd = !odd; }
    return odd;
}
}  // namespace

// Start bit in bit 0, then the data, the parity bit if there is one, and marks from there on.
uint16_t SoftUart::frameOf(uint8_t byte) const noexcept {
    const uint8_t wire = format_.msb_first ? reversed(byte) : byte;
    uint16_t frame = static_cast<uint16_t>((kAllMarks << (kDataBits + 1U)) | (static_cast<uint16_t>(wire) << 1U));
    if (format_.even_parity && !hasOddOnes(byte)) { frame = static_cast<uint16_t>(frame & ~(1U << (kDataBits + 1U))); }
    return frame;
}

void SoftUart::open(const SerialFormat& format) noexcept {
    close();
    format_ = format;
}

void SoftUart::close() noexcept {
    sending_ = false;
    listening_ = false;
    in_byte_ = false;
}

void SoftUart::send(const uint8_t* bytes, std::size_t len) noexcept {
    listening_ = false;
    in_byte_ = false;
    disturbed_ = false;
    reply_len_ = 0U;
    tx_ = bytes;
    tx_len_ = len;
    tx_byte_ = 0U;
    tx_bit_ = 0U;
    sending_ = len > 0U;
}

bool SoftUart::nextLevel() noexcept {
    if (!sending_) { return true; }
    if (tx_bit_ == receiveBits() - 1U + format_.stop_bits) {
        tx_bit_ = 0U;
        ++tx_byte_;
    }
    if (tx_byte_ == tx_len_) {
        sending_ = false;
        return true;
    }
    if (tx_bit_ == 0U) { tx_frame_ = frameOf(tx_[tx_byte_]); }
    if (tx_byte_ + 1U == tx_len_ && tx_bit_ == receiveBits() - 1U) { listening_ = true; }
    return ((tx_frame_ >> tx_bit_++) & 1U) != 0U;
}

void SoftUart::fillUpTo(uint8_t position) noexcept {
    for (; rx_bit_ < position && rx_bit_ < receiveBits(); ++rx_bit_) {
        if (level_) { rx_frame_ = static_cast<uint16_t>(rx_frame_ | (1U << rx_bit_)); }
    }
}

void SoftUart::finishByte() noexcept {
    in_byte_ = false;
    const uint8_t wire = static_cast<uint8_t>(rx_frame_ >> 1U);
    const uint8_t byte = format_.msb_first ? reversed(wire) : wire;
    const uint16_t valid_bits = static_cast<uint16_t>((1U << receiveBits()) - 1U);
    if (rx_frame_ != (frameOf(byte) & valid_bits)) { disturbed_ = true; }  // start, parity or stop bit
    if (reply_len_ == kReplyMax) {
        disturbed_ = true;
        return;
    }
    reply_[reply_len_] = byte;
    reply_len_ = reply_len_ + 1U;
}

void SoftUart::onEdge(bool mark, uint16_t at_us) noexcept {
    if (!listening_) { return; }
    if (in_byte_) {
        const uint16_t since_start = static_cast<uint16_t>(at_us - started_us_);
        const uint32_t position = (since_start + format_.bit_us / 2U) / format_.bit_us;
        fillUpTo(static_cast<uint8_t>(position < receiveBits() ? position : receiveBits()));
        level_ = mark;
        if (rx_bit_ < receiveBits()) { return; }
        finishByte();
    }
    if (mark) { return; }
    in_byte_ = true;
    level_ = false;
    started_us_ = at_us;
    rx_frame_ = 0U;
    rx_bit_ = 0U;
}

void SoftUart::onTime(uint16_t now_us) noexcept {
    if (!in_byte_ || static_cast<uint16_t>(now_us - started_us_) < receiveBits() * format_.bit_us) { return; }
    fillUpTo(receiveBits());
    finishByte();
}

}  // namespace cellbridge::adapter
