#include "cellbridge/ButtonLadderDecoder.hpp"

#include <cstdlib>

namespace cellbridge {

namespace {

// Exact theoretical node voltages (mV) for Vref = 3300 mV, R_pullup = 10.0 kOhm:
//   SW1+SW2+SW3 (1.546 k) ->  442 mV
//   SW1+SW2     (1.662 k) ->  470 mV
//   SW1+SW3     (2.000 k) ->  550 mV
//   SW1         (2.200 k) ->  595 mV
//   SW2+SW3     (5.194 k) -> 1128 mV
//   SW2         (6.800 k) -> 1336 mV
//   SW3         (22.00 k) -> 2269 mV
//   IDLE        (inf)     -> 3300 mV
struct Band {
    uint16_t nominal_mv;
    uint16_t max_err_mv;
    uint8_t mask;
};

constexpr Band kBands[] = {
    {3300U, 300U, btn_mask::kNone},
    {2269U, 220U, btn_mask::kArm},
    {1336U, 120U, btn_mask::kOk},
    {1128U,  90U, static_cast<uint8_t>(btn_mask::kOk | btn_mask::kArm)},
    { 595U,  35U, btn_mask::kBack},
    { 550U,  22U, static_cast<uint8_t>(btn_mask::kBack | btn_mask::kArm)},
    { 470U,  20U, static_cast<uint8_t>(btn_mask::kBack | btn_mask::kOk)},
    { 442U,  18U, static_cast<uint8_t>(btn_mask::kBack | btn_mask::kOk | btn_mask::kArm)},
};

}  // namespace

uint8_t ButtonLadderDecoder::decodeInstantMv(uint16_t adc_mv) noexcept {
    uint8_t best_mask = btn_mask::kNone;
    int best_dist = 10000;
    for (const auto& b : kBands) {
        const int dist = std::abs(static_cast<int>(adc_mv) - static_cast<int>(b.nominal_mv));
        if (dist <= static_cast<int>(b.max_err_mv) && dist < best_dist) {
            best_dist = dist;
            best_mask = b.mask;
        }
    }
    return best_mask;
}

uint8_t ButtonLadderDecoder::sampleAndDebounce(uint16_t adc_mv) noexcept {
    const uint8_t raw = decodeInstantMv(adc_mv);
    if (raw == prev_raw_) {
        committed_ = raw;
    }
    prev_raw_ = raw;
    return committed_;
}

}  // namespace cellbridge
