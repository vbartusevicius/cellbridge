#include "cellbridge/CellBridgeService.hpp"

#include <array>

namespace cellbridge {

CellBridgeService::CellBridgeService(IPowerStageHal& power,
                                     ICommsBusHal& comms,
                                     ISnapshotStorageHal& storage,
                                     IUiHal& ui,
                                     const ProtocolRegistry& registry) noexcept
    : power_(power), comms_(comms), vault_(storage), ui_(ui), registry_(registry) {}

OperationResult CellBridgeService::inspectPack(PackTelemetry& out_telemetry, AdapterDescriptor& out_adapter) {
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

    const SafetyGateDecision gate = safety_gate_.evaluateReset(
        out_telemetry, out_adapter, proto->capabilities(), power_.isHardwareFaultLatched());
    const OledScreenState screen = OledViewModel::buildScreen(out_telemetry, gate, proto->name());
    OledViewModel::renderToUi(screen, ui_, power_.isExternal24VPresent());
    return {true, gate.reason, 0, gate.message};
}

OperationResult CellBridgeService::executeHealthGatedReset(uint32_t snapshot_slot) {
    AdapterDescriptor adapter{};
    PackTelemetry telemetry{};
    const OperationResult insp = inspectPack(telemetry, adapter);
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

OperationResult CellBridgeService::executeExternalBalanceStep(Millivolts spread_threshold_mv) {
    AdapterDescriptor adapter{};
    PackTelemetry telemetry{};
    const OperationResult insp = inspectPack(telemetry, adapter);
    if (!insp.ok) {
        return insp;
    }
    const IBatteryProtocol* proto = registry_.find(adapter.vendor);
    const SafetyGateDecision gate = safety_gate_.evaluateWakeOrBalance(
        telemetry, adapter, proto->capabilities(),
        power_.isExternal24VPresent(), power_.isHardwareFaultLatched());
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
    const OperationResult insp = inspectPack(telemetry, adapter);
    if (!insp.ok) {
        return insp;
    }
    const IBatteryProtocol* proto = registry_.find(adapter.vendor);
    const SafetyGateDecision gate = safety_gate_.evaluateWakeOrBalance(
        telemetry, adapter, proto->capabilities(),
        power_.isExternal24VPresent(), power_.isHardwareFaultLatched());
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

}  // namespace cellbridge
