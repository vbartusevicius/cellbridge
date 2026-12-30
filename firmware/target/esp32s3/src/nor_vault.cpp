#include "nor_vault.hpp"

#include <algorithm>
#include <array>
#include <cstring>

namespace {

constexpr uint8_t kReadId = 0x9F, kReadStatus = 0x05, kWriteEnable = 0x06;
constexpr uint8_t kRead = 0x03, kPageProgram = 0x02, kSectorErase = 0x20;
constexpr uint8_t kBusyBit = 0x01;
constexpr uint32_t kReadyTimeoutMs = 500;

using Frame = std::array<uint8_t, NorVault::kMaxFrameBytes>;

void putHeader(Frame& f, uint8_t command, uint32_t addr) {
    f[0] = command;
    f[1] = static_cast<uint8_t>(addr >> 16);
    f[2] = static_cast<uint8_t>(addr >> 8);
    f[3] = static_cast<uint8_t>(addr);
}

}  // namespace

bool NorVault::init() {
    const std::array<uint8_t, 4> tx{kReadId};
    std::array<uint8_t, 4> rx{};
    if (!spi_.exchange(tx.data(), rx.data(), tx.size())) { return false; }
    jedec_ = (uint32_t(rx[1]) << 16) | (uint32_t(rx[2]) << 8) | rx[3];
    return jedec_ != 0 && jedec_ != 0xFFFFFF;
}

bool NorVault::selfTest() {
    constexpr uint32_t kSector = kMaxSlots - 1;
    constexpr std::array<uint8_t, 8> kPattern{0xA5, 0x5A, 0xC1, 0x3C, 0xDE, 0xAD, 0xBE, 0xEF};
    std::array<uint8_t, kPattern.size()> back{};
    return writeSector(kSector, kPattern.data(), kPattern.size()) &&
           read(kSector * kSectorBytes, back.data(), back.size()) && back == kPattern && eraseSector(kSector);
}

bool NorVault::read(uint32_t addr, uint8_t* out, std::size_t len) const {
    if (addr > kSize || len > kSize - addr) { return false; }
    for (std::size_t done = 0; done < len;) {
        const std::size_t n = std::min(kPageBytes, len - done);
        Frame tx{}, rx{};
        putHeader(tx, kRead, addr + static_cast<uint32_t>(done));
        if (!spi_.exchange(tx.data(), rx.data(), kHeaderBytes + n)) { return false; }
        std::memcpy(out + done, rx.data() + kHeaderBytes, n);
        done += n;
    }
    return true;
}

bool NorVault::writeSector(uint32_t sector, const uint8_t* data, std::size_t len) {
    if (sector >= kMaxSlots || len > kSectorBytes || !eraseSector(sector)) { return false; }
    for (std::size_t done = 0; done < len; done += kPageBytes) {
        const std::size_t n = std::min(kPageBytes, len - done);
        if (!programPage(sector * kSectorBytes + static_cast<uint32_t>(done), data + done, n)) { return false; }
    }
    return true;
}

bool NorVault::enableWrite() { return spi_.exchange(&kWriteEnable, nullptr, 1); }

bool NorVault::waitReady() {
    const std::array<uint8_t, 2> tx{kReadStatus};
    for (uint32_t waited = 0; waited < kReadyTimeoutMs; ++waited) {
        std::array<uint8_t, 2> rx{};
        if (!spi_.exchange(tx.data(), rx.data(), tx.size())) { return false; }
        if ((rx[1] & kBusyBit) == 0) { return true; }
        spi_.delayMs(1);
    }
    return false;
}

bool NorVault::eraseSector(uint32_t sector) {
    Frame tx{};
    putHeader(tx, kSectorErase, sector * kSectorBytes);
    return enableWrite() && spi_.exchange(tx.data(), nullptr, kHeaderBytes) && waitReady();
}

bool NorVault::programPage(uint32_t addr, const uint8_t* data, std::size_t len) {
    Frame tx{};
    putHeader(tx, kPageProgram, addr);
    std::memcpy(tx.data() + kHeaderBytes, data, len);
    return enableWrite() && spi_.exchange(tx.data(), nullptr, kHeaderBytes + len) && waitReady();
}
