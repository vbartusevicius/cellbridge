#pragma once

#include "cellbridge/Types.hpp"

#include <cstdint>

namespace cellbridge {

// INA228 divider constant: V_pack = V_VBUS / k, k = 0.50826.
// R54 30k from switched pack rail, R61 30k + R55 2k to GND, loaded by
// INA228 ~1 MOhm VBUS input. k = (32k||1M)/(30k + 32k||1M) = 0.50826.
// The 0.8..1.2 MOhm input spread gives +/-0.35 %, so no run-time scale factor.
static constexpr uint32_t kDivNumerator   = 50826U;
static constexpr uint32_t kDivDenominator = 100000U;

// 10 mOhm Kelvin shunt (R39) on the INA228 shunt input.
static constexpr uint16_t kShuntMilliohm = 10U;

// Pulse load bank: 8x SR2512 300R/2W = 37.5 Ohm nominal. The pulse current
// is V_pack / (37.5 + R_total + 0.066) where R_total = pack_ir + fixture.
static constexpr uint32_t kLoadBankMilliohm = 37500U;
static constexpr uint32_t kExtraPathMilliohm = 66U;  // shunt + misc copper

// Minimum valid pulse current: below this the IR measurement is noise.
static constexpr int32_t kMinPulseCurrentMa = 300;

// Contact and wire spread of the fixture resistance (estimate, calibrate on the bench).
static constexpr int32_t kFixtureToleranceMilliohm = 15;

// Above this the contact is open or the pack collapsed: not a resistance reading.
static constexpr int32_t kMaxTotalMilliohm = 20000;

// Maximum rail drift before the pulse: >10 mV means the rail is not stable.
static constexpr int32_t kMaxRailDriftMv = 10;

// Overflow protection: V_pack above 75 V (75000 mV) is out of envelope.
static constexpr int32_t kMaxPackMv = 75000;

// Per-cartridge fixture resistance (wires, dock pins, fuse, board copper,
// shunt) in mOhm. COMPUTED from board copper (SPICE), calibrate on the bench.
// Named as a calibration constant: real accuracy is about +/-15 mOhm because
// contacts vary.
constexpr uint16_t fixtureMilliohm(VendorId v) noexcept {
    switch (v) {
        case VendorId::MakitaLxt18V:     return 118U;
        case VendorId::MilwaukeeM18:     return 118U;
        case VendorId::HikokiMultiVolt:  return 133U;
        case VendorId::DewaltXrFlexVolt: return 138U;
        case VendorId::DysonV6ToV15:     return 131U;
        default:                         return 0U;
    }
}

// Result of a pulse-IR measurement.
struct PulseIrResult {
    uint16_t pack_ir_mohm{0};    // corrected pack IR (raw - fixture), rounded to 5
    uint16_t raw_ir_mohm{0};     // raw R_total before fixture subtraction
    bool valid{false};
    SafetyDenialReason reason{SafetyDenialReason::Allowed};
};

// Round to the nearest 5 mOhm (display precision: "approx." on LCD/web).
constexpr uint16_t roundTo5(uint16_t v) noexcept {
    return static_cast<uint16_t>(((v + 2U) / 5U) * 5U);
}

// Portable integer maths: compute pack IR from raw INA228 samples.
//
// bus_before_uv:   averaged VBUS reading before the pulse (µV at INA228 pin)
// bus_during_uv:   averaged VBUS reading during the pulse (µV)
// shunt_during_uv: averaged VSHUNT reading during the pulse (µV across shunt)
// fixture_mohm:    per-cartridge fixture resistance (from fixtureMilliohm)
// alert_tripped:   INA228 ALERT latch set during the pulse
// rail_drift_mv:   max VBUS drift across the pre-pulse averaging window (mV)
//
// Returns {pack_ir, raw_ir, valid, reason}. Invalid when:
//   - I < 0.3 A (shunt_during_uv too small)
//   - ALERT tripped
//   - R_total negative (dV or I sign mismatch)
//   - rail drift > 10 mV before the pulse
//   - V_pack overflow > 75 V
[[nodiscard]] PulseIrResult computePackIr(
    int32_t bus_before_uv,
    int32_t bus_during_uv,
    int32_t shunt_during_uv,
    uint16_t fixture_mohm,
    bool alert_tripped,
    int32_t rail_drift_mv) noexcept;

}  // namespace cellbridge
