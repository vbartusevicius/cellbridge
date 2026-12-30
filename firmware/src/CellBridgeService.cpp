#include "cellbridge/CellBridgeService.hpp"

#include <array>

namespace cellbridge {

namespace {

// The pack voltage closes the top cell, so n taps give n + 1 cells. The voltage of an open tap wire goes to the cell
// above it: such a reading leaves the cells unknown, and the gate refuses.
void mergeCellTaps(const NormalizedAdapterTelemetry& adapter, PackTelemetry& t) noexcept {
    constexpr int32_t kMaxPlausibleCellMv = 5000;
    if (t.cells_known || adapter.tap_count == 0U || !t.pack_voltage_known) { return; }
    std::array<Millivolts, PackTelemetry::kMaxCells> cells{};
    int32_t below_mv = 0;
    for (uint8_t i = 0; i <= adapter.tap_count; ++i) {
        const int32_t top_mv = i < adapter.tap_count ? adapter.tap_mv[i] : t.pack_voltage.value;
        cells[i] = Millivolts{top_mv - below_mv};
        if (cells[i].value <= 0 || cells[i].value > kMaxPlausibleCellMv) { return; }
        below_mv = top_mv;
    }
    t.cell_mv = cells;
    t.cell_count = static_cast<uint8_t>(adapter.tap_count + 1U);
    t.cells_known = true;
}

}  // namespace

CellBridgeService::CellBridgeService(IPowerStageHal& power,
                                     ICommsBusHal& comms,
                                     ISnapshotStorageHal& storage,
                                     IUiHal& ui,
                                     const ProtocolRegistry& registry) noexcept
    : power_(power), comms_(comms), vault_(storage), ui_(ui), registry_(registry) {}

// Merge the adapter-cartridge NTC reading, unless the pack has just told its own temperature (the base has no pack
// thermistor). On a failed mailbox read, a cached
// reading <= kMaxAdapterTelemetryAgeMs is still valid; anything older is
// reported stale and the gate refuses every power op.
OperationResult CellBridgeService::mergeAdapterTelemetry(PackTelemetry& t, uint32_t now_ms) {
    if (t.temp_known) { return {true, SafetyDenialReason::Allowed, 0, "temperature told by the pack"}; }
    if (adapter_bridge_ == nullptr) {
        t.temp_known = false;
        return {false, SafetyDenialReason::PackTemperatureUnknown, 0,
                "No adapter bridge wired: pack temperature unprovable"};
    }
    NormalizedAdapterTelemetry at{};
    if (adapter_bridge_->readTelemetry(at)) {
        adapter_tel_ever_read_ = true;
        last_adapter_tel_ms_ = now_ms;
        last_temp_state_ = at.temp_state;
        last_temp_deci_c_ = at.temp_deci_c;
        mergeCellTaps(at, t);
    }
    const uint32_t age = adapter_tel_ever_read_ ? (now_ms - last_adapter_tel_ms_)
                                                : kMaxAdapterTelemetryAgeMs + 1U;
    if (age > kMaxAdapterTelemetryAgeMs) {
        t.temp_known = false;
        t.temp_fault = 3U;  // stale (>2 s) mailbox reading
        return {false, SafetyDenialReason::AdapterTelemetryStale, 0,
                "Adapter NTC mailbox stale/absent: temperature unprovable"};
    }
    if (last_temp_state_ == 0U) {
        t.temp_known = false;
        return {false, SafetyDenialReason::PackTemperatureUnknown, 0,
                "Adapter reports no NTC: temperature unprovable"};
    }
    if (last_temp_state_ == 2U || last_temp_state_ == 3U) {
        t.temp_known = false;
        t.temp_fault = last_temp_state_ == 2U ? 1U : 2U;  // open / short
        return {false, SafetyDenialReason::TemperatureSensorFault, 0,
                "Adapter NTC open or shorted: temperature unprovable"};
    }
    t.temp = DeciCelsius{last_temp_deci_c_};
    t.temp_known = true;
    t.temp_fault = 0U;
    return {true, SafetyDenialReason::Allowed, 0, "adapter NTC merged"};
}

// dV/dt is PROVEN, not assumed: it needs two pack-voltage samples with
// timestamps. The first measurement after boot/insertion cannot produce it.
SafetyGateDecision CellBridgeService::evalWakeBalance(
    const PackTelemetry& t, const AdapterDescriptor& a,
    const ProtocolCapabilities& c, uint32_t now_ms) {
    int32_t dv_dt = 0;
    bool dv_known = false;
    // prev_pack_* = the sample BEFORE the current inspection (two distinct,
    // timestamped measurements). Current sample itself is not a rate.
    if (pack_prev_valid_ && t.pack_voltage_known && now_ms > prev_pack_ms_) {
        const int64_t num = static_cast<int64_t>(t.pack_voltage.value) - prev_pack_mv_;
        dv_dt = static_cast<int32_t>((num * 1000) / static_cast<int64_t>(now_ms - prev_pack_ms_));
        dv_known = true;
    }
    return safety_gate_.evaluateWakeOrBalance(
        t, a, c, power_.isExternal24VPresent(), power_.isHardwareFaultLatched(),
        dv_dt, dv_known);
}

SafetyGateDecision CellBridgeService::evalPulseOrWake(
    const PackTelemetry& t, const AdapterDescriptor& a,
    const ProtocolCapabilities& c, uint32_t now_ms) {
    const SafetyGateDecision gate = evalWakeBalance(t, a, c, now_ms);
    if (gate.allowed && !a.pulse_and_wake_released) {
        return {false, SafetyDenialReason::ProtocolReadOnly, "Pulse and wake are not released: no tested test mode"};
    }
    return gate;
}

OperationResult CellBridgeService::inspectPack(PackTelemetry& out_telemetry, AdapterDescriptor& out_adapter,
                                               uint32_t now_ms) {
    out_telemetry.pack_voltage = power_.readPackVoltage();
    out_telemetry.pack_voltage_known = out_telemetry.pack_voltage.value >= 0;
    if (!comms_.readAdapterIdEeprom(out_adapter)) {
        return {false, SafetyDenialReason::AdapterMismatchOrMissing, 0, "No keyed adapter detected"};
    }

    const IBatteryProtocol* proto = registry_.find(out_adapter.vendor);
    if (proto == nullptr) {
        return {false, SafetyDenialReason::AdapterMismatchOrMissing, 0, "No protocol plugin for adapter"};
    }
    if (!proto->readTelemetry(comms_, power_, out_telemetry)) {
        const SafetyGateDecision silent{false, SafetyDenialReason::CellVoltagesUnknown, "Pack comms timeout"};
        OledViewModel::renderToUi(OledViewModel::buildScreen(out_telemetry, silent, proto->name()), ui_,
                                  power_.isExternal24VPresent());
        return {false, SafetyDenialReason::AdapterMismatchOrMissing, 0, silent.message};
    }

    (void)mergeAdapterTelemetry(out_telemetry, now_ms);

    const SafetyGateDecision gate = safety_gate_.evaluateReset(
        out_telemetry, out_adapter, proto->capabilities(), power_.isHardwareFaultLatched());
    const OledScreenState screen = OledViewModel::buildScreen(
        out_telemetry, gate, proto->name(), last_pulse_ir_);
    OledViewModel::renderToUi(screen, ui_, power_.isExternal24VPresent());
    // Shift the pack-V history: prev_ = the sample before this inspection,
    // last_ = this sample. evalWakeBalance rates current vs prev_ only.
    if (out_telemetry.pack_voltage_known && now_ms != last_pack_ms_) {
        pack_prev_valid_ = (last_pack_mv_ >= 0);
        prev_pack_mv_ = last_pack_mv_;
        prev_pack_ms_ = last_pack_ms_;
        last_pack_mv_ = out_telemetry.pack_voltage.value;
        last_pack_ms_ = now_ms;
    }
    return {true, gate.reason, 0, gate.message};
}

OperationResult CellBridgeService::executeHealthGatedReset(uint32_t snapshot_slot, uint32_t now_ms) {
    // A running wake or balance must never overlap a reset: drop it first.
    if (wake_active_) { stopWake(now_ms); }
    if (balance_active_) { stopBalance(); }
    AdapterDescriptor adapter{};
    PackTelemetry telemetry{};
    const OperationResult insp = inspectPack(telemetry, adapter, now_ms);
    if (!insp.ok) {
        return insp;
    }
    const IBatteryProtocol* proto = registry_.find(adapter.vendor);
    const SafetyGateDecision gate = safety_gate_.evaluateReset(
        telemetry, adapter, proto->capabilities(), power_.isHardwareFaultLatched());
    if (!gate.allowed) {
        return {false, gate.reason, 0, gate.message};
    }

    // Mandatory Anti-Brick Pre-Write EEPROM Snapshot Vault (CRC-32 + pack-UID bound!)
    std::array<uint8_t, SnapshotVault::kMaxImageBytes> backup{};
    const std::size_t img_len = proto->readEepromImage(comms_, backup.data(), backup.size());
    uint32_t crc32 = 0;
    if (img_len == 0 || !vault_.saveSnapshot(snapshot_slot, backup.data(), img_len, crc32, adapter.ds28e07_uid)) {
        return {false, SafetyDenialReason::SnapshotVaultWriteFailed, 0, "Pre-write snapshot failed: aborted"};
    }

    if (!proto->writeSoftLockoutReset(comms_)) {
        // Automatic anti-brick rollback on failed write!
        std::array<uint8_t, SnapshotVault::kMaxImageBytes> restore_buf{};
        if (vault_.restoreSnapshot(snapshot_slot, restore_buf.data(), img_len, crc32, adapter.ds28e07_uid)) {
            (void)proto->restoreEepromImage(comms_, restore_buf.data(), img_len);
        }
        return {false, SafetyDenialReason::SnapshotVaultWriteFailed, crc32, "Reset write failed: rolled back"};
    }

    return {true, SafetyDenialReason::Allowed, crc32, "Soft lockout cleared & verified"};
}

OperationResult CellBridgeService::executeExternalBalanceStep(Millivolts spread_threshold_mv, uint32_t now_ms) {
    // A running wake must never overlap a balance: drop it first.
    if (wake_active_) { stopWake(now_ms); }
    AdapterDescriptor adapter{};
    PackTelemetry telemetry{};
    const OperationResult insp = inspectPack(telemetry, adapter, now_ms);
    if (!insp.ok) {
        stopBalance();
        return insp;
    }
    const IBatteryProtocol* proto = registry_.find(adapter.vendor);
    const SafetyGateDecision gate = evalWakeBalance(
        telemetry, adapter, proto->capabilities(), now_ms);
    if (!gate.allowed) {
        stopBalance();
        return {false, gate.reason, 0, gate.message};
    }

    const uint8_t mask = proto->computeBalanceMask(telemetry, spread_threshold_mv);
    if (mask == 0U) {
        stopBalance();
        return {true, SafetyDenialReason::Allowed, 0,
                telemetry.cellSpread() > spread_threshold_mv ? "Bleed would load low cells too: not started"
                                                             : "Cells already balanced"};
    }
    if (!adapter_bridge_->commandBalanceMask(mask)) {  // the gate has passed, so there is a bridge
        stopBalance();
        return {false, SafetyDenialReason::AdapterMismatchOrMissing, 0, "Adapter did not take the bleed command"};
    }
    if (!balance_active_) { balance_started_ms_ = now_ms; }
    balance_active_ = true;
    balance_spread_ = spread_threshold_mv;
    balance_checked_ms_ = now_ms;
    balance_kept_alive_ms_ = now_ms;
    return {true, SafetyDenialReason::Allowed, 0, "Active balance bleed engaged"};
}

void CellBridgeService::stopBalance() noexcept {
    balance_active_ = false;
    // If this does not arrive, the adapter's own limits end the bleed
    if (adapter_bridge_ != nullptr) { (void)adapter_bridge_->commandBalanceMask(0U); }
}

void CellBridgeService::superviseBalance(uint32_t now_ms) noexcept {
    if (!balance_active_) { return; }
    if (now_ms - balance_started_ms_ >= kMaxBalanceMs) {
        stopBalance();
    } else if (now_ms - balance_checked_ms_ >= kBalanceRecheckMs) {
        (void)executeExternalBalanceStep(balance_spread_, now_ms);
    } else if (now_ms - balance_kept_alive_ms_ >= kBalanceKeepAliveMs) {
        balance_kept_alive_ms_ = now_ms;
        NormalizedAdapterTelemetry unused{};
        if (!adapter_bridge_->readTelemetry(unused)) { stopBalance(); }
    }
}

OperationResult CellBridgeService::executePulseIrTest(uint32_t now_ms) {
    // A running wake or balance must never overlap a pulse: drop it first.
    if (wake_active_) { stopWake(now_ms); }
    if (balance_active_) { stopBalance(); }
    AdapterDescriptor adapter{};
    PackTelemetry telemetry{};
    const OperationResult insp = inspectPack(telemetry, adapter, now_ms);
    if (!insp.ok) {
        return insp;
    }
    const IBatteryProtocol* proto = registry_.find(adapter.vendor);
    const SafetyGateDecision gate = evalPulseOrWake(
        telemetry, adapter, proto->capabilities(), now_ms);
    if (!gate.allowed) {
        return {false, gate.reason, 0, gate.message};
    }
    if (pulse_fired_ && now_ms - last_pulse_ms_ < SafetyHealthGate::kMinPulseIntervalMs) {
        return {false, SafetyDenialReason::PulseCooldownActive, 0,
                "Pulse-IR cooldown: SR2512 bank needs >=30 s between shots"};
    }

    // Timing-critical sampling: HV_SENSE_EN on, settle, average, fire, sample.
    // Runs with the service mutex held by the caller (total < 40 ms).
    const IPowerStageHal::PulseIrRaw raw = power_.runPulseIrSampling();
    if (!raw.read_ok) {
        last_pulse_ir_ = {};
        return {false, SafetyDenialReason::HardwareComparatorTripped, 0,
                "Pulse-IR: INA228 I2C read failure"};
    }

    // Cross-check: INA228 VBUS and ESP pack ADC must agree within 5 %.
    const int32_t ina_pack_mv = static_cast<int32_t>(
        static_cast<int64_t>(raw.bus_before_uv) *
        static_cast<int64_t>(kDivDenominator) /
        static_cast<int64_t>(kDivNumerator) / 1000LL);
    const int32_t esp_pack_mv = telemetry.pack_voltage_known
        ? telemetry.pack_voltage.value : ina_pack_mv;
    if (ina_pack_mv > 0 && esp_pack_mv > 0) {
        const int32_t diff = ina_pack_mv > esp_pack_mv
            ? ina_pack_mv - esp_pack_mv : esp_pack_mv - ina_pack_mv;
        if (diff * 20 > esp_pack_mv) {  // >5 % disagreement
            last_pulse_ir_ = {};
            last_pulse_ms_ = now_ms;
            pulse_fired_ = true;
            return {false, SafetyDenialReason::PulseIrCrossCheckFailed, 0,
                    "Pulse-IR: INA228/ESP pack ADC disagree >5%"};
        }
    }

    // Portable integer maths: compute pack IR from raw samples.
    const uint16_t fixture = fixtureMilliohm(adapter.vendor);
    last_pulse_ir_ = computePackIr(
        raw.bus_before_uv, raw.bus_during_uv, raw.shunt_during_uv,
        fixture, raw.alert_tripped, raw.rail_drift_mv);

    last_pulse_ms_ = now_ms;
    pulse_fired_ = true;

    if (!last_pulse_ir_.valid) {
        return {false, last_pulse_ir_.reason, 0, "Pulse-IR: measurement invalid"};
    }

    // Display rounding: "R 85 mOhm approx. incl. contacts"
    // JSON keeps both raw and corrected values.
    return {true, SafetyDenialReason::Allowed, last_pulse_ir_.raw_ir_mohm,
            "Pulse-IR measured"};
}

void CellBridgeService::stopWake(uint32_t now_ms) noexcept {
    // Contactor OFF first (breaks the HV path), then drop the trickle current.
    power_.setHvContactor(false);
    power_.setWakeTrickleCurrent(false);
    if (wake_active_) {
        wake_active_ = false;
        wake_ended_ms_ = now_ms;
    }
}

OperationResult CellBridgeService::executeWakePrecharge(uint32_t now_ms) {
    if (balance_active_) { stopBalance(); }
    AdapterDescriptor adapter{};
    PackTelemetry telemetry{};
    const OperationResult insp = inspectPack(telemetry, adapter, now_ms);
    if (!insp.ok) {
        // A running wake must be dropped on any inspection failure so its
        // outputs never stay on after a refusal (e.g. stale adapter NTC).
        if (wake_active_) { stopWake(now_ms); }
        return insp;
    }
    const IBatteryProtocol* proto = registry_.find(adapter.vendor);
    const SafetyGateDecision gate = evalPulseOrWake(
        telemetry, adapter, proto->capabilities(), now_ms);
    if (!gate.allowed) {
        stopWake(now_ms);
        return {false, gate.reason, 0, gate.message};
    }
    // K1 feeds the pack from the 12-24 V input: USB alone cannot.
    if (!power_.isExternal24VPresent()) {
        stopWake(now_ms);
        return {false, SafetyDenialReason::ExternalPowerRequiredForHv, 0, "Wake needs the external 12-24V supply"};
    }
    // Refuse on a pack already at >= 4.10 V/cell average: wake not needed.
    if (telemetry.cells_known && telemetry.cell_count > 0) {
        const int32_t sum = [telemetry]() {
            int32_t s = 0;
            for (uint8_t i = 0; i < telemetry.cell_count; ++i) {
                s += telemetry.cell_mv[i].value;
            }
            return s;
        }();
        const int32_t avg_mv = sum / static_cast<int32_t>(telemetry.cell_count);
        if (avg_mv >= kMaxWakeCellAvg.value) {
            stopWake(now_ms);
            return {false, SafetyDenialReason::WakePackAlreadyCharged, 0,
                    "Pack already charged: wake not needed"};
        }
    }
    // Refuse while a wake is already running.
    if (wake_active_) {
        stopWake(now_ms);
        return {false, SafetyDenialReason::WakeAlreadyActive, 0,
                "Wake already active: refused"};
    }
    // Refuse within kMinWakeRestMs of the previous wake's END (wrap-safe).
    if (wake_ever_ && (now_ms - wake_ended_ms_) < kMinWakeRestMs) {
        return {false, SafetyDenialReason::PulseCooldownActive, 0,
                "Wake rest: wait >=10 s after the previous wake ended"};
    }
    // Safe-wake sequence: current-limited trickle FIRST (K1 pre-charge path),
    // then the HV contactor. The stop voltage is the target: 4.10 V/cell.
    // The supervisor ends the run when the pack reaches it (catches a
    // pulled/charged pack whose voltage rises during the wake).
    wake_stop_pack_mv_ = Millivolts{kMaxWakeCellAvg.value * static_cast<int32_t>(telemetry.cell_count)};
    power_.setWakeTrickleCurrent(true);
    power_.setHvContactor(true);
    wake_active_ = true;
    wake_ever_ = true;
    wake_started_ms_ = now_ms;
    return {true, SafetyDenialReason::Allowed, 0, "Wake path armed (trickle + K1)"};
}

void CellBridgeService::serviceTick(uint32_t now_ms) noexcept {
    superviseBalance(now_ms);
    if (!wake_active_) { return; }
    // Wrap-safe unsigned subtraction: now - start >= kMaxWakeMs.
    if (now_ms - wake_started_ms_ >= kMaxWakeMs) {
        stopWake(now_ms);
        return;
    }
    // ADC failure (readPackVoltage returns negative on a channel fault).
    const Millivolts v = power_.readPackVoltage();
    if (v.value < 0) {
        stopWake(now_ms);
        return;
    }
    // Pack reached the stop voltage: a pulled/charged pack ends the wake.
    if (v.value >= wake_stop_pack_mv_.value) {
        stopWake(now_ms);
        return;
    }
    // Latched hardware fault (INA228 ALERT_N held): drop everything.
    if (power_.isHardwareFaultLatched()) {
        stopWake(now_ms);
        return;
    }
}

// ============================================================================
// Two-step confirmed power path — the ONLY UI entry into power outputs.
// ============================================================================
bool CellBridgeService::requestPowerOp(PowerOp op, uint32_t now_ms, Millivolts arg_mv) noexcept {
    armed_op_ = op;
    armed_arg_ = arg_mv;
    armed_at_ms_ = now_ms;
    armed_ = true;
    return true;
}

void CellBridgeService::cancelPowerOp(uint32_t now_ms) noexcept {
    // BACK button: drop any armed op AND any active wake (rest window starts) or balance.
    armed_ = false;
    if (wake_active_) { stopWake(now_ms); }
    if (balance_active_) { stopBalance(); }
}

OperationResult CellBridgeService::confirmPowerOp(uint32_t now_ms) {
    if (!armed_ || now_ms - armed_at_ms_ > kConfirmWindowMs) {
        armed_ = false;
        return {false, SafetyDenialReason::ConfirmationRequired, 0,
                "No armed operation (or confirmation expired): refused"};
    }
    const PowerOp op = armed_op_;
    const Millivolts arg = armed_arg_;
    armed_ = false;  // one-shot: every execution consumes its confirmation
    switch (op) {
        case PowerOp::kSoftLockoutReset:
            return executeHealthGatedReset(0U, now_ms);
        case PowerOp::kExternalBalance:
            return executeExternalBalanceStep(arg.value > 0 ? arg : Millivolts{50}, now_ms);
        case PowerOp::kPulseIr:
            return executePulseIrTest(now_ms);
        case PowerOp::kWakePrecharge:
            return executeWakePrecharge(now_ms);
    }
    return {false, SafetyDenialReason::ConfirmationRequired, 0, "Unknown op"};
}

}  // namespace cellbridge
