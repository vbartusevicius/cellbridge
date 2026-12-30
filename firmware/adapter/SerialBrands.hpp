#pragma once

#include "SoftUart.hpp"

namespace cellbridge::adapter {

// How a pack wants to be spoken to. Times in milliseconds.
struct SerialBrand {
    uint8_t brand_code;
    SerialFormat format;
    uint16_t closed_before_open_ms;
    uint16_t idle_before_wake_ms;
    const uint8_t* wake;
    uint8_t wake_len;
    uint8_t wake_repeats;
    uint8_t wake_pause_ms;
    bool wake_is_echoed;        // the pack must send the wake byte back
    uint16_t settle_ms;
    uint16_t first_answer_ms;   // no answer after this long: to the first query after the wake-up
    uint16_t next_answer_ms;    // and to the others
    uint8_t reply_gap_ms;       // the answer is over after this long without a byte
    uint16_t longest_answer_ms;  // noise must not keep the line open
    uint8_t rest_ms;            // between an answer and the next query
    // Only what this accepts is ever sent: packs also know commands that write to them.
    bool (*is_read_query)(const uint8_t* query, std::size_t len);
};

[[nodiscard]] const SerialBrand* findSerialBrand(uint8_t brand_code) noexcept;

}  // namespace cellbridge::adapter
