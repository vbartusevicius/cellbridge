// NorVault against a 25-series flash model: every exchange is one chip-select frame, as on the wire.
#include "nor_vault.hpp"

#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <vector>

#define CHECK(c) do { if (!(c)) { std::printf("FAIL line %d: %s\n", __LINE__, #c); std::exit(1); } } while (0)

namespace {

class Chip final : public INorSpi {
public:
    std::vector<uint8_t> mem = std::vector<uint8_t>(NorVault::kSize, 0xFF);
    uint32_t id{0x514018};
    bool present{true};
    bool stuck_busy{false};
    int busy_polls{0};

    bool exchange(const uint8_t* tx, uint8_t* rx, std::size_t len) override {
        CHECK(len >= 1 && len <= NorVault::kMaxFrameBytes);
        if (rx != nullptr) { std::memset(rx, 0xFF, len); }
        if (!present) { return true; }
        const uint32_t addr = len >= 4 ? (uint32_t(tx[1]) << 16) | (uint32_t(tx[2]) << 8) | tx[3] : 0U;
        switch (tx[0]) {
            case 0x9F:
                CHECK(rx != nullptr);
                for (std::size_t i = 1; i < len && i < 4; ++i) { rx[i] = uint8_t(id >> (8 * (3 - i))); }
                break;
            case 0x05:
                CHECK(rx != nullptr && len == 2);
                rx[1] = uint8_t((busy_polls > 0 || stuck_busy ? 1 : 0) | (write_enabled_ ? 2 : 0));
                if (busy_polls > 0) { --busy_polls; }
                break;
            case 0x06: CHECK(len == 1); write_enabled_ = true; break;
            case 0x03:
                CHECK(rx != nullptr && len > 4 && busy_polls == 0);
                for (std::size_t i = 4; i < len; ++i) { rx[i] = mem[addr + i - 4]; }
                break;
            case 0x20:
                CHECK(len == 4 && write_enabled_);
                std::memset(&mem[addr & ~0xFFFU], 0xFF, NorVault::kSectorBytes);
                write_enabled_ = false; busy_polls = 60;
                break;
            case 0x02:
                CHECK(len > 4 && write_enabled_);
                for (std::size_t i = 4; i < len; ++i) {
                    mem[(addr & ~0xFFU) | ((addr + i - 4) & 0xFFU)] &= tx[i];
                }
                write_enabled_ = false; busy_polls = 1;
                break;
            default: CHECK(false);
        }
        return true;
    }
    void delayMs(uint32_t) override {}
private:
    bool write_enabled_{false};
};

}  // namespace

int main() {
    Chip chip;
    NorVault nor(chip);
    CHECK(nor.init() && nor.jedecId() == 0x514018U);
    CHECK(nor.selfTest() && nor.selfTest());

    std::vector<uint8_t> image(600);
    for (std::size_t i = 0; i < image.size(); ++i) { image[i] = uint8_t(i * 7U); }
    CHECK(nor.writeSector(5, image.data(), image.size()));
    std::vector<uint8_t> back(image.size());
    CHECK(nor.read(5 * NorVault::kSectorBytes, back.data(), back.size()));
    CHECK(back == image);
    CHECK(chip.mem[5 * NorVault::kSectorBytes + image.size()] == 0xFF);

    CHECK(!nor.writeSector(NorVault::kMaxSlots, image.data(), 1));
    CHECK(!nor.writeSector(0, image.data(), NorVault::kSectorBytes + 1));
    CHECK(!nor.read(NorVault::kSize - 1, back.data(), 2));

    chip.stuck_busy = true;
    CHECK(!nor.selfTest());
    Chip missing;
    missing.present = false;
    NorVault none(missing);
    CHECK(!none.init() && !none.selfTest());
    std::printf("test_nor_vault: ALL PASS\n");
    return 0;
}
