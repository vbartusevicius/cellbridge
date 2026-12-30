#pragma once

#include <cstddef>
#include <cstdint>

namespace cellbridge::adapter {

// "Mark" is the idle level of a serial line and a 1 bit, "space" the start bit and a 0 bit. The pins of a brand decide
// which voltage that is.
struct SerialFormat {
    uint16_t bit_us;
    uint8_t stop_bits;
    bool even_parity;
    bool msb_first;
};

// Half-duplex UART for pins without one. A timer calls nextLevel() once per bit while sending(); edges of the receive
// pin come with their time in microseconds (16 bits, wrapping). It listens only from its own last stop bit on,
// because on a one-wire line it would hear itself.
class SoftUart final {
public:
    static constexpr std::size_t kReplyMax = 768U;  // HiKOKI's longest register that is read has about 500 characters

    void open(const SerialFormat& format) noexcept;
    void close() noexcept;  // the last reply stays readable until the next send()
    void send(const uint8_t* bytes, std::size_t len) noexcept;  // the bytes must stay valid until sending() is false

    [[nodiscard]] bool nextLevel() noexcept;  // true: mark
    void onEdge(bool mark, uint16_t at_us) noexcept;
    void onTime(uint16_t now_us) noexcept;    // at least every few ms: a byte may end without an edge

    [[nodiscard]] bool sending() const noexcept { return sending_; }
    [[nodiscard]] std::size_t received() const noexcept { return reply_len_; }
    [[nodiscard]] const uint8_t* reply() const noexcept { return reply_; }
    [[nodiscard]] bool disturbed() const noexcept { return disturbed_; }

private:
    [[nodiscard]] uint8_t receiveBits() const noexcept { return format_.even_parity ? 11U : 10U; }
    [[nodiscard]] uint16_t frameOf(uint8_t byte) const noexcept;
    void fillUpTo(uint8_t position) noexcept;
    void finishByte() noexcept;

    SerialFormat format_{208U, 1U, false, false};
    const uint8_t* tx_{nullptr};
    std::size_t tx_len_{0U};
    std::size_t tx_byte_{0U};
    uint16_t tx_frame_{0U};
    uint8_t tx_bit_{0U};
    volatile bool sending_{false};

    volatile bool listening_{false};
    volatile bool disturbed_{false};
    bool in_byte_{false};
    bool level_{true};
    uint16_t started_us_{0U};
    uint16_t rx_frame_{0U};
    uint8_t rx_bit_{0U};
    volatile std::size_t reply_len_{0U};
    uint8_t reply_[kReplyMax]{};
};

}  // namespace cellbridge::adapter
