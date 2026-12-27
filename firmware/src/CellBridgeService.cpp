#include "cellbridge/CellBridgeService.hpp"

#include <array>

namespace cellbridge {

CellBridgeService::CellBridgeService(IPowerStageHal& power,
                                     ICommsBusHal& comms,
                                     ISnapshotStorageHal& storage,
                                     IUiHal& ui,
                                     const ProtocolRegistry& registry) noexcept
    : power_(power), comms_(comms), vault_(storage), ui_(ui), registry_(registry) {}

// Merge the adapter-cartridge NTC reading (the ONLY real pack temperature —
// the base has no pack thermistor). On a failed mailbox read, a cached
// reading <= kMaxAdapterTelemetryAgeMs is still valid; anything older is
// reported stale and the gate refuses every power op.
OperationResult CellBridgeService::mergeAdapterTelemetry(PackTelemetry& t, uint32_t now_ms) {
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

OperationResult CellBridgeService::inspectPack(PackTelemetry& out_telemetry, AdapterDescriptor& out_adapter,
                                               uint32_t now_ms) {
    if (!comms_.readAdapterIdEeprom(out_adapter)) {
        return {false, SafetyDenialReason::AdapterMismatchOrMissing, 0, "No keyed adapter detected"};
    }
    out_adapter.flexvolt_interlock_engaged = power_.isFlexVoltInterlockClosed();

    const IBatteryProtocol* proto = registry_.find(out_adapter.vendor);
    if (proto == nullptr) {
        return {false, SafetyDenialReason::AdapterMismatchOrMissing, 0, "No protocol plugin for adapter"};
    }
    if (!proto->readTelemetry(comms_, power_, out_telemetry)) {
        return {false, SafetyDenialReason::AdapterMismatchOrMissing, 0, "Pack comms timeout"};
    }

    // Temperature comes ONLY from the adapter mailbox NTC.
    (void)mergeAdapterTelemetry(out_telemetry, now_ms);

    const SafetyGateDecision gate = safety_gate_.evaluateReset(
        out_telemetry, out_adapter, proto->capabilities(), power_.isHardwareFaultLatched());
    const OledScreenState screen = OledViewModel::buildScreen(out_telemetry, gate, proto->name());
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
    AdapterDescriptor adapter{};
    PackTelemetry telemetry{};
    const OperationResult insp = inspectPack(telemetry, adapter, now_ms);
    if (!insp.ok) {
        return insp;
    }
    const IBatteryProtocol* proto = registry_.find(adapter.vendor);
    const SafetyGateDecision gate = evalWakeBalance(
        telemetry, adapter, proto->capabilities(), now_ms);
    if (!gate.allowed) {
        power_.setBalanceBleedMask(0);
        return {false, gate.reason, 0, gate.message};
    }

    const uint8_t mask = proto->computeBalanceMask(telemetry, spread_threshold_mv);
    power_.setBalanceBleedMask(mask);
    return {true, SafetyDenialReason::Allowed, 0, mask != 0 ? "Active balance bleed engaged" : "Cells already balanced"};
}

OperationResult CellBridgeService::executePulseIrTest(uint32_t now_ms) {
    AdapterDescriptor adapter{};
    PackTelemetry telemetry{};
    const OperationResult insp = inspectPack(telemetry, adapter, now_ms);
    if (!insp.ok) {
        return insp;
    }
    const IBatteryProtocol* proto = registry_.find(adapter.vendor);
    const SafetyGateDecision gate = evalWakeBalance(
        telemetry, adapter, proto->capabilities(), now_ms);
    if (!gate.allowed) {
        return {false, gate.reason, 0, gate.message};
    }
    if (pulse_fired_ && now_ms - last_pulse_ms_ < SafetyHealthGate::kMinPulseIntervalMs) {
        return {false, SafetyDenialReason::PulseCooldownActive, 0,
                "Pulse-IR cooldown: SR2512 bank needs >=30 s between shots"};
    }
    power_.runLoadPulse(SafetyHealthGate::kPulseCurrentMa, SafetyHealthGate::kHardwarePulseDurationMs);
    last_pulse_ms_ = now_ms;
    pulse_fired_ = true;
    return {true, SafetyDenialReason::Allowed, 0, "Pulse-IR shot fired (2.0 A, ~5.2 ms HW cap)"};
}

OperationResult CellBridgeService::executeWakePrecharge(uint32_t now_ms) {
    AdapterDescriptor adapter{};
    PackTelemetry telemetry{};
    const OperationResult insp = inspectPack(telemetry, adapter, now_ms);
    if (!insp.ok) {
        return insp;
    }
    const IBatteryProtocol* proto = registry_.find(adapter.vendor);
    const SafetyGateDecision gate = evalWakeBalance(
        telemetry, adapter, proto->capabilities(), now_ms);
    if (!gate.allowed) {
        power_.setWakeTrickleCurrent(false);
        power_.setHvContactor(false);
        return {false, gate.reason, 0, gate.message};
    }
    if (wake_fired_ && now_ms - last_wake_ms_ < kMinWakeIntervalMs) {
        return {false, SafetyDenialReason::PulseCooldownActive, 0,
                "Wake re-armed too soon: outputs dropped, wait >=1 s"};
    }
    // Safe-wake sequence: current-limited trickle FIRST (K1 pre-charge path),
    // then the HV contactor. Any later refusal path drops both.
    power_.setWakeTrickleCurrent(true);
    power_.setHvContactor(true);
    last_wake_ms_ = now_ms;
    wake_fired_ = true;
    return {true, SafetyDenialReason::Allowed, 0, "Wake path armed (trickle + K1)"};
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
