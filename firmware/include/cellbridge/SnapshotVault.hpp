#pragma once

#include "cellbridge/HalInterfaces.hpp"

#include <array>
#include <cstddef>
#include <cstdint>

namespace cellbridge {

// Anti-Brick EEPROM Snapshot Vault (CRC-32 sealed + pack-UID bound pre-write backup & rollback)
class SnapshotVault final {
public:
    static constexpr std::size_t kMaxImageBytes = 256;
    static constexpr uint32_t kMaxSlots = 64;

    explicit SnapshotVault(ISnapshotStorageHal& storage) noexcept;

    [[nodiscard]] static uint32_t computeCrc32(const uint8_t* data, std::size_t len, uint64_t pack_uid = 0) noexcept;

    [[nodiscard]] bool saveSnapshot(uint32_t slot, const uint8_t* image, std::size_t len,
                                    uint32_t& out_crc, uint64_t pack_uid = 0);
    [[nodiscard]] bool restoreSnapshot(uint32_t slot, uint8_t* out_image, std::size_t expected_len,
                                       uint32_t expected_crc, uint64_t pack_uid = 0) const;

private:
    ISnapshotStorageHal& storage_;
};

}  // namespace cellbridge
