#include "cellbridge/PulseIrMath.hpp"

namespace cellbridge {

PulseIrResult computePackIr(
    int32_t bus_before_uv,
    int32_t bus_during_uv,
    int32_t shunt_during_uv,
    uint16_t fixture_mohm,
    bool alert_tripped,
    int32_t rail_drift_mv) noexcept {

    PulseIrResult r{};

    // 1. ALERT tripped during the pulse -> hardware fault, refuse.
    if (alert_tripped) {
        r.reason = SafetyDenialReason::HardwareComparatorTripped;
        return r;
    }

    // 2. Rail not stable before the pulse -> drift > 10 mV.
    if (rail_drift_mv > kMaxRailDriftMv) {
        r.reason = SafetyDenialReason::RateOfChangeUnknown;
        return r;
    }

    // 3. dV_bus = VBUS_before - VBUS_during (in µV). Must be positive
    //    (voltage drops during the load pulse).
    const int32_t dv_bus_uv = bus_before_uv - bus_during_uv;
    if (dv_bus_uv <= 0) {
        r.reason = SafetyDenialReason::HardwareComparatorTripped;
        return r;
    }

    // 4. Shunt voltage must be positive (current flows during the pulse).
    if (shunt_during_uv <= 0) {
        r.reason = SafetyDenialReason::HardwareComparatorTripped;
        return r;
    }

    // 5. Pulse current I (mA) = V_shunt (µV) / R_shunt (mOhm).
    //    V(A) = V_shunt(µV) * 1e-6, R(Ohm) = R_shunt(mOhm) * 1e-3
    //    I(A) = V/R = V_shunt(µV) / (R_shunt(mOhm) * 1000)
    //    I(mA) = V_shunt(µV) / R_shunt(mOhm)
    const int32_t current_ma = shunt_during_uv / static_cast<int32_t>(kShuntMilliohm);
    if (current_ma < kMinPulseCurrentMa) {
        r.reason = SafetyDenialReason::HardwareComparatorTripped;
        return r;
    }

    // 6. dV_pack (µV) = dV_bus (µV) / k = dV_bus * kDenominator / kNumerator.
    //    Use int64_t to avoid overflow: dv_bus_uv up to ~500000 µV,
    //    kDenominator = 100000 -> product up to 5e10, fits in int64.
    const int64_t dv_pack_uv = static_cast<int64_t>(dv_bus_uv) *
                               static_cast<int64_t>(kDivDenominator) /
                               static_cast<int64_t>(kDivNumerator);

    // 7. R_total (mOhm) = dV_pack (mV) * 1000 / I (mA)
    //    = dV_pack (µV) / I (mA)
    //    Use int64 for the division.
    const int64_t r_total = dv_pack_uv / current_ma;
    if (r_total > kMaxTotalMilliohm) {
        r.reason = SafetyDenialReason::HardwareComparatorTripped;
        return r;
    }
    const int32_t r_total_mohm = static_cast<int32_t>(r_total);

    // 8. V_pack overflow check: V_pack = VBUS_before / k.
    //    V_pack (mV) = bus_before_uv * kDenominator / kNumerator / 1000.
    const int32_t v_pack_mv = static_cast<int32_t>(
        static_cast<int64_t>(bus_before_uv) *
        static_cast<int64_t>(kDivDenominator) /
        static_cast<int64_t>(kDivNumerator) / 1000LL);
    if (v_pack_mv > kMaxPackMv) {
        r.reason = SafetyDenialReason::PackOvervoltageEnvelope;
        return r;
    }

    // 9. pack_ir = R_total - fixture. Slightly below the fixture is contact spread; clearly below is a bad reading.
    r.raw_ir_mohm = static_cast<uint16_t>(r_total_mohm);
    const int32_t ir = r_total_mohm - fixture_mohm;
    if (ir < -kFixtureToleranceMilliohm) {
        r.reason = SafetyDenialReason::HardwareComparatorTripped;
        return r;
    }
    r.pack_ir_mohm = ir > 0 ? roundTo5(static_cast<uint16_t>(ir)) : 0U;

    r.valid = true;
    r.reason = SafetyDenialReason::Allowed;
    return r;
}

}  // namespace cellbridge
