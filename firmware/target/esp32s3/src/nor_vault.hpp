#pragma once
// MD25Q128SIG (U4, 16 MB SPI NOR) driver for SnapshotVault.
// Commands (standard JEDEC): 0x9F RDID, 0x03 READ, 0x02 PAGEPROG,
// 0x20 SECTOR-ERASE 4K, 0x06 WREN, 0x05 RDSR1.
#include <cstddef>
#include <cstdint>

class INorSpi {
public:
    virtual ~INorSpi() = default;
    // One full-duplex transfer inside one chip-select frame. rx may be nullptr.
    [[nodiscard]] virtual bool exchange(const uint8_t* tx, uint8_t* rx, std::size_t len) = 0;
    virtual void delayMs(uint32_t ms) = 0;
};

class NorVault {
public:
    static constexpr uint32_t kSize          = 16u * 1024u * 1024u;
    static constexpr uint32_t kSectorBytes   = 4096u;
    static constexpr uint32_t kMaxSlots      = kSize / kSectorBytes;
    static constexpr std::size_t kHeaderBytes   = 4u;     // command + 24-bit address
    static constexpr std::size_t kPageBytes     = 256u;
    static constexpr std::size_t kMaxFrameBytes = kHeaderBytes + kPageBytes;

    explicit NorVault(INorSpi& spi) noexcept : spi_(spi) {}

    // Probes JEDEC ID (0x9F). Any 25-series 128 Mbit part is accepted;
    // returns false only if ID is all-0/all-1 or the transfer fails.
    [[nodiscard]] bool init();
    [[nodiscard]] bool read(uint32_t addr, uint8_t* out, std::size_t len) const;
    [[nodiscard]] bool writeSector(uint32_t sector, const uint8_t* data, std::size_t len);
    // Real media test on the LAST 4K sector (reserved, above vault slots):
    // erase -> program pattern -> read-back -> compare. Leaves it erased.
    [[nodiscard]] bool selfTest();
    [[nodiscard]] uint32_t jedecId() const { return jedec_; }

private:
    [[nodiscard]] bool eraseSector(uint32_t sector);
    [[nodiscard]] bool programPage(uint32_t addr, const uint8_t* data, std::size_t len);
    [[nodiscard]] bool enableWrite();
    [[nodiscard]] bool waitReady();

    INorSpi& spi_;
    uint32_t jedec_{0};
};
