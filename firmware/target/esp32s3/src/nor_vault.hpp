#pragma once
// MD25Q128SIG (U4, 16 MB SPI NOR) raw driver for SnapshotVault.
// Commands (standard JEDEC): 0x9F RDID, 0x03 READ, 0x02 PAGEPROG,
// 0x20 SECTOR-ERASE 4K, 0x06 WREN, 0x05 RDSR1.
#include <cstdint>
#include <cstddef>

class NorVault {
public:
    static constexpr uint32_t kSize        = 16u * 1024u * 1024u;
    static constexpr uint32_t kSectorBytes = 4096u;
    static constexpr uint32_t kMaxSlots    = kSize / kSectorBytes;

    // Probes JEDEC ID (0x9F). Any 25-series 128 Mbit part is accepted with
    // its ID logged; returns false only if ID is all-0/all-1 or transfer fails.
    bool init();
    bool read(uint32_t addr, uint8_t* out, std::size_t len) const;
    bool eraseSector(uint32_t sector);
    bool programPage(uint32_t addr, const uint8_t* data, std::size_t len); // <=256B, no wrap
    // Real media test on the LAST 4K sector (reserved, above vault slots):
    // erase -> program pattern -> read-back -> compare. Leaves it erased.
    bool selfTest();
    [[nodiscard]] uint32_t jedecId() const { return jedec_; }
private:
    uint32_t jedec_{0};
    bool waitReady();
};
