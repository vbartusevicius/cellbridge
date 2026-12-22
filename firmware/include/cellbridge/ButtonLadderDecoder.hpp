#pragma once

#include <cstdint>

namespace cellbridge {

// 1-Pin ADC1 Multi-Button Resistor Ladder Decoder (ESP32-S3 GPIO1 / ADC1_CH0)
// Hardware network: 10 kOhm pull-up to 3.30 V + 100 nF debounce cap:
//   SW1 (BACK)      = 2.2 kOhm  -> ~595 mV
//   SW2 (OK/RUN)    = 6.8 kOhm  -> ~1336 mV
//   SW3 (WRITE-ARM) = 22 kOhm   -> ~2269 mV
//   Combos supported cleanly via exact parallel-resistance voltage bands!
namespace btn_mask {
constexpr uint8_t kNone = 0U;
constexpr uint8_t kBack = 1U << 0U;  // SW1 (2.2k)
constexpr uint8_t kOk   = 1U << 1U;  // SW2 (6.8k)
constexpr uint8_t kArm  = 1U << 2U;  // SW3 (22k)
}  // namespace btn_mask

class ButtonLadderDecoder {
public:
    // Decode a single raw ADC sample (mV, 0..3300) into bitmask (btn_mask::*)
    [[nodiscard]] static uint8_t decodeInstantMv(uint16_t adc_mv) noexcept;

    // 2-sample debounce (~10 ms spacing): updates committed state only on 2 matching samples
    [[nodiscard]] uint8_t sampleAndDebounce(uint16_t adc_mv) noexcept;

    [[nodiscard]] uint8_t currentMask() const noexcept { return committed_; }

private:
    uint8_t prev_raw_{btn_mask::kNone};
    uint8_t committed_{btn_mask::kNone};
};

}  // namespace cellbridge
