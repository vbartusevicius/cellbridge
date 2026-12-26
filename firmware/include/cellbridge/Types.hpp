#pragma once

#include <array>
#include <cstddef>
#include <cstdint>
#include <optional>
#include <string_view>

namespace cellbridge {

// Strongly-typed physical units (eliminates Primitive Obsession code smell)
struct Millivolts {
    int32_t value{0};
    constexpr bool operator==(Millivolts o) const noexcept { return value == o.value; }
    constexpr bool operator<(Millivolts o) const noexcept { return value < o.value; }
    constexpr bool operator<=(Millivolts o) const noexcept { return value <= o.value; }
    constexpr bool operator>(Millivolts o) const noexcept { return value > o.value; }
    constexpr bool operator>=(Millivolts o) const noexcept { return value >= o.value; }
};

struct Milliamps {
    int32_t value{0};
};

struct DeciCelsius {
    int16_t value{250};  // 25.0 C
};

struct Milliohms {
    uint16_t value{0};
};

enum class VendorId : uint8_t {
    Unknown = 0,
    MakitaLxt18V = 1,
    MilwaukeeM18 = 2,
    HikokiMultiVolt = 3,
    DewaltXrFlexVolt = 4,
    BoschPro18V = 5,
    MakitaXgt40V = 6,
    DysonV6ToV15 = 7,
    Ego56V = 8,
    HiltiNuronReadOnly = 9,
};

enum class VerdictSeverity : uint8_t {
    GreenHealthy = 0,
    YellowAttention = 1,
    RedHazard = 2,
};

enum class SafetyDenialReason : uint8_t {
    Allowed = 0,
    CellUndervoltageDendriteHazard,
    CellOvervoltageHazard,
    ThermalOutOfRange,
    PackOvervoltageEnvelope,
    AdapterMismatchOrMissing,
    FlexVoltInterlockNotEngaged,
    ExternalPowerRequiredForHv,
    HardwareComparatorTripped,
    BlownPhysicalFuse,
    ProtocolReadOnlyOrLegalBlock,
    SnapshotVaultWriteFailed,
    PulseCooldownActive,
};

struct ProtocolCapabilities {
    bool supports_digital_telemetry{false};
    bool supports_external_balancing{false};
    bool supports_soft_lockout_reset{false};
    bool supports_hv_60v_plus{false};
    bool requires_flexvolt_interlock{false};
    bool read_only_legal_guard{false};
};

struct AdapterDescriptor {
    VendorId vendor{VendorId::Unknown};
    uint8_t hardware_rev{1};
    Millivolts max_voltage{Millivolts{25000}};
    bool has_local_hv_boost{false};
    bool has_cell_balance_taps{false};
    bool flexvolt_interlock_engaged{false};
    uint64_t ds28e07_uid{0};
};

struct PackTelemetry {
    static constexpr std::size_t kMaxCells = 15;

    VendorId vendor{VendorId::Unknown};
    std::array<Millivolts, kMaxCells> cell_mv{};
    uint8_t cell_count{0};
    Millivolts pack_voltage{Millivolts{0}};
    Milliohms pack_ir{Milliohms{0}};
    DeciCelsius temp{DeciCelsius{250}};
    uint16_t cycle_count{0};
    uint16_t fault_code{0};
    bool soft_locked{false};
    bool blown_physical_fuse{false};
    bool read_only_mcu_revision{false};
    bool dumb_charge_counter_warn{false};
    std::string_view model_hint{"UNKNOWN"};

    [[nodiscard]] Millivolts minCell() const noexcept {
        if (cell_count == 0) {
            return Millivolts{0};
        }
        Millivolts m = cell_mv[0];
        for (uint8_t i = 1; i < cell_count && i < kMaxCells; ++i) {
            if (cell_mv[i] < m) {
                m = cell_mv[i];
            }
        }
        return m;
    }

    [[nodiscard]] Millivolts maxCell() const noexcept {
        if (cell_count == 0) {
            return Millivolts{0};
        }
        Millivolts m = cell_mv[0];
        for (uint8_t i = 1; i < cell_count && i < kMaxCells; ++i) {
            if (cell_mv[i] > m) {
                m = cell_mv[i];
            }
        }
        return m;
    }

    [[nodiscard]] Millivolts cellSpread() const noexcept {
        return Millivolts{maxCell().value - minCell().value};
    }
};

struct SafetyGateDecision {
    bool allowed{false};
    SafetyDenialReason reason{SafetyDenialReason::AdapterMismatchOrMissing};
    std::string_view message{"Unverified"};
};

struct OperationResult {
    bool ok{false};
    SafetyDenialReason reason{SafetyDenialReason::Allowed};
    uint32_t snapshot_crc32{0};
    std::string_view summary{"OK"};
};

}  // namespace cellbridge
