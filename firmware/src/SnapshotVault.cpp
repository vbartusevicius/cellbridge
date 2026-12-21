#include "cellbridge/SnapshotVault.hpp"

namespace cellbridge {

SnapshotVault::SnapshotVault(ISnapshotStorageHal& storage) noexcept : storage_(storage) {}

uint32_t SnapshotVault::computeCrc32(const uint8_t* data, std::size_t len, uint64_t pack_uid) noexcept {
    uint32_t crc = 0xFFFFFFFFU ^ static_cast<uint32_t>(pack_uid & 0xFFFFFFFFU) ^
                   static_cast<uint32_t>((pack_uid >> 32U) & 0xFFFFFFFFU);
    for (std::size_t i = 0; i < len; ++i) {
        crc ^= static_cast<uint32_t>(data[i]);
        for (int bit = 0; bit < 8; ++bit) {
            const uint32_t mask = static_cast<uint32_t>(-(static_cast<int32_t>(crc & 1U)));
            crc = (crc >> 1U) ^ (0xEDB88320U & mask);
        }
    }
    return ~crc;
}

bool SnapshotVault::saveSnapshot(uint32_t slot, const uint8_t* image, std::size_t len,
                                 uint32_t& out_crc, uint64_t pack_uid) {
    if (slot >= kMaxSlots || image == nullptr || len == 0 || len > kMaxImageBytes) {
        return false;
    }
    out_crc = computeCrc32(image, len, pack_uid);
    if (!storage_.writeSector(slot, image, len)) {
        return false;
    }
    std::array<uint8_t, kMaxImageBytes> verify{};
    if (!storage_.readSector(slot, verify.data(), len)) {
        return false;
    }
    return computeCrc32(verify.data(), len, pack_uid) == out_crc;
}

bool SnapshotVault::restoreSnapshot(uint32_t slot, uint8_t* out_image, std::size_t expected_len,
                                    uint32_t expected_crc, uint64_t pack_uid) const {
    if (slot >= kMaxSlots || out_image == nullptr || expected_len == 0 || expected_len > kMaxImageBytes) {
        return false;
    }
    if (!storage_.readSector(slot, out_image, expected_len)) {
        return false;
    }
    return computeCrc32(out_image, expected_len, pack_uid) == expected_crc;
}

}  // namespace cellbridge
