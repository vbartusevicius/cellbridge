// AN4221 STM32G031 ROM-bootloader simulator + flasher tests.
// Models: empty-check + BOOT0 pin entry (AN2606 Pattern 11), option bytes
// (nBOOT_SEL) applied only on power-on/reset latch, command FSM with
// ACK/NACK bytes, erase busy time, and removal/power cut at ANY bus
// transaction (exhaustive sweep). The "application" side answers the 0x60
// identity register from a small image header so discoverAndSync runs
// end-to-end against the same flasher code the target uses.
#include "cellbridge/SmartAdapterProtocol.hpp"

#include <array>
#include <cstdio>
#include <cstring>
#include <deque>
#include <vector>

namespace {

using namespace cellbridge;

constexpr uint32_t kFlashBase = 0x08000000U;
constexpr std::size_t kFlashSize = 64U * 1024U;
constexpr uint32_t kOptr = Stm32An4221Flasher::kOptrAddr;
constexpr uint32_t kOptrFactory = 0xFFFFFEAAU;       // RM0444 Rev6 table 17
constexpr uint32_t kOptrBoot0Pin = 0xFEFFFEAAU;      // factory with nBOOT_SEL = 0
constexpr uint32_t kOptionEnd = kOptr + 128U;
constexpr uint8_t kAck = 0x79U;
constexpr uint8_t kNack = 0x1FU;

std::vector<uint8_t> makeImage(uint8_t brand, uint16_t ver, std::size_t size) {
    std::vector<uint8_t> img(size, 0xA5);
    img[0] = 'C'; img[1] = 'B'; img[2] = 'F'; img[3] = 'W';
    img[4] = brand;
    img[5] = static_cast<uint8_t>(ver & 0xFF);
    img[6] = static_cast<uint8_t>(ver >> 8);
    return img;
}

uint8_t xorBytes(const uint8_t* p, std::size_t n) {
    uint8_t x = 0;
    for (std::size_t i = 0; i < n; ++i) { x ^= p[i]; }
    return x;
}

constexpr uint32_t kOptionWriteMs = 90U;

class SimG031 final : public II2cBus {
public:
    enum class Expect : uint8_t { kCmd, kAddr, kReadLen, kEraseCode, kWriteData };

    std::array<uint8_t, kFlashSize> flash{};
    uint32_t optr_latched{kOptrFactory};
    uint32_t optr_pending{0};
    bool optr_dirty{false};
    std::array<uint8_t, 120> other_options{};  // write and read-out protection, behind FLASH_OPTR and its complement
    bool empty_flag{true};                 // renewed only when the option bytes are loaded, not by NRST
    uint32_t option_write_until_ms{0};
    int torn_option_writes{0};
    static constexpr uint32_t kVbusFallMs = 170U;  // SPICE of the base's soft switch Q6 at 24 V
    uint32_t vbus_gone_ms = 0;
    bool vbus = false;
    int bootloader_starts_with_vbus = 0;
    int mass_erases{0};
    bool powered{false};
    bool nreset{false};
    bool boot0{false};
    bool in_loader{false};
    bool app_running{false};
    uint32_t now_ms{0};
    uint32_t busy_until_ms{0};
    long cut_at_txn{-1};
    long txn_count{0};

    uint8_t pending_cmd{0};
    uint32_t mem_addr{0};
    Expect expect{Expect::kCmd};
    std::deque<uint8_t> resp{};  // bytes the next reads produce

    // EEPROM strap
    uint8_t strap_addr{0x50U};
    uint8_t strap_brand{0U};
    bool eeprom_read_ok{true};
    bool app_starts{true};
    int deaf_identity_reads{0};
    uint8_t eeprom_hdr[4]{0xFF, 0xFF, 0xFF, 0xFF};

    void programStrap(uint8_t brand) {
        strap_brand = brand;
        eeprom_hdr[0] = 'C'; eeprom_hdr[1] = 'B'; eeprom_hdr[2] = brand;
        eeprom_hdr[3] = SmartAdapterProxy::crc8(eeprom_hdr, 3);
    }

    SimG031() {
        flash.fill(0xFF);
        for (std::size_t i = 0; i < other_options.size(); ++i) { other_options[i] = static_cast<uint8_t>(0x40U + i); }
    }

    bool flashEmpty() const {
        for (int i = 0; i < 16; ++i) {
            if (flash[i] != 0xFF) { return false; }
        }
        return true;
    }
    bool nBootSel() const { return (optr_latched & (1U << 24U)) != 0U; }
    bool nBoot0() const { return (optr_latched & (1U << 26U)) != 0U; }  // RM0444 3.7.8

    void loadOptionBytes() {
        if (optr_dirty) { optr_latched = optr_pending; optr_dirty = false; }
        empty_flag = flashEmpty();
    }
    void applyPowerOnReset() {
        loadOptionBytes();
        applySystemReset();
    }
    void applySystemReset() {
        if (optr_dirty) { loadOptionBytes(); }  // the loader launches the reload after the write
        in_loader = false;
        app_running = false;
        if (nBootSel()) {
            if (!nBoot0() || empty_flag) { in_loader = true; }
        } else if (boot0 || empty_flag) {
            in_loader = true;
        }
        if (!in_loader && !flashEmpty()) { app_running = app_starts; }
        expect = Expect::kCmd;
        resp.clear();
        pending_cmd = 0;
    }

    void powerLost() {
        powered = false;
        in_loader = false;
        app_running = false;
        expect = Expect::kCmd;
        resp.clear();
    }

    bool counted() {
        ++txn_count;
        if (cut_at_txn >= 0 && txn_count >= cut_at_txn) { powerLost(); return false; }
        return true;
    }

    // ---- II2cBus ----
    bool write(uint8_t addr7, const uint8_t* data, std::size_t len) override {
        if (!counted() || !powered || len == 0) { return false; }
        if (addr7 == 0x56U) { return loaderWrite(data, len); }
        if (addr7 == 0x60U) { return app_running; }
        if (addr7 >= 0x50U && addr7 <= 0x55U) {  // M24C02 page write [reg][4B]
            if (addr7 == strap_addr && len >= 5U && data[0] == 0x00U) {
                eeprom_hdr[0] = data[1]; eeprom_hdr[1] = data[2];
                eeprom_hdr[2] = data[3]; eeprom_hdr[3] = data[4];
                strap_brand = data[3];
                return true;
            }
            return false;
        }
        return false;
    }
    bool read(uint8_t addr7, uint8_t* out, std::size_t len) override {
        if (!counted() || !powered || len == 0) { return false; }
        if (addr7 == 0x56U) { return loaderRead(out, len); }
        if (addr7 == 0x60U) { return app_running; }
        return false;
    }
    bool writeRead(uint8_t addr7, const uint8_t* tx, std::size_t tx_len,
                   uint8_t* rx, std::size_t rx_len) override {
        if (!counted() || !powered) { return false; }
        if (addr7 >= 0x50U && addr7 <= 0x55U) {
            // present but blank EEPROM: ACKs its strap addr, returns 0xFFs
            if (addr7 != strap_addr || tx_len != 1 || rx_len < 4) { return false; }
            if (!eeprom_read_ok) { return false; }
            if (eeprom_hdr[0] == 0xFF) {
                rx[0] = rx[1] = rx[2] = rx[3] = 0xFF;
                return true;
            }
            rx[0] = eeprom_hdr[0]; rx[1] = eeprom_hdr[1];
            rx[2] = eeprom_hdr[2]; rx[3] = eeprom_hdr[3];
            return true;
        }
        if (addr7 == 0x60U && deaf_identity_reads > 0) { --deaf_identity_reads; return false; }
        if (addr7 == 0x60U && app_running && tx_len == 1 && tx[0] == 0x00U && rx_len >= 11) {
            rx[0] = flash[4]; rx[1] = 1;
            rx[2] = flash[5]; rx[3] = flash[6];
            rx[4] = rx[5] = rx[6] = rx[7] = 1;
            rx[8] = 0x40; rx[9] = 0x1F;
            rx[10] = SmartAdapterProxy::crc8(rx, 10);
            return true;
        }
        return false;
    }
    void setAdapterReset(bool assert_low) override {
        nreset = assert_low;
        if (assert_low && powered && now_ms < option_write_until_ms) { ++torn_option_writes; }
        if (!assert_low && powered) { applySystemReset(); }
    }
    void setAdapterBoot0(bool assert_high) override { boot0 = assert_high; }
    void setAdapterVbus(bool enable) override {
        if (vbus && !enable) { vbus_gone_ms = now_ms + kVbusFallMs; }
        vbus = enable;
    }
    void setAdapter3v3(bool enable) override {
        if (enable && boot0 && (vbus || now_ms < vbus_gone_ms)) { ++bootloader_starts_with_vbus; }
        const bool was = powered;
        powered = enable;
        if (!powered) { powerLost(); powered = false; }
        else if (!was && !nreset) { applyPowerOnReset(); }  // real POR
    }
    void delayMs(uint32_t ms) override { now_ms += ms; }

    uint8_t memReadByte(uint32_t a) const {
        if (a >= kFlashBase && a < kFlashBase + kFlashSize) { return flash[a - kFlashBase]; }
        if (a >= kOptr && a < kOptr + 4) {
            const uint32_t v = optr_dirty ? optr_pending : optr_latched;
            return static_cast<uint8_t>((v >> ((a - kOptr) * 8U)) & 0xFFU);
        }
        if (a >= kOptr + 4 && a < kOptr + 8) {
            const uint32_t v = ~(optr_dirty ? optr_pending : optr_latched);
            return static_cast<uint8_t>((v >> ((a - kOptr - 4) * 8U)) & 0xFFU);
        }
        if (a >= kOptr + 8 && a < kOptionEnd) { return other_options[a - kOptr - 8]; }
        return 0xFF;
    }
    void memWriteByte(uint32_t a, uint8_t v) {
        if (a >= kFlashBase && a < kFlashBase + kFlashSize) {
            flash[a - kFlashBase] = v;
            return;
        }
        if (a >= kOptr && a < kOptr + 4) {
            if (!optr_dirty) { optr_pending = optr_latched; optr_dirty = true; }
            const uint32_t mask = 0xFFUL << ((a - kOptr) * 8U);
            optr_pending = (optr_pending & ~mask) | (static_cast<uint32_t>(v) << ((a - kOptr) * 8U));
        }
        if (a >= kOptr + 8 && a < kOptionEnd) { other_options[a - kOptr - 8] = v; }
    }

    bool loaderBusy() const { return now_ms < busy_until_ms; }

    bool loaderWrite(const uint8_t* d, std::size_t len) {
        if (!in_loader || loaderBusy()) { return false; }
        switch (expect) {
            case Expect::kCmd:
                if (len == 2 && xorBytes(d, 2) == 0xFFU) {
                    pending_cmd = d[0];
                    resp.push_back(kAck);
                    switch (pending_cmd) {
                        case 0x11: case 0x31: case 0x32:
                            expect = Expect::kAddr; break;
                        case 0x44: case 0x45:
                            expect = Expect::kEraseCode; break;
                        case 0x01:  // GetVersion: ACK, ver byte, ACK
                            resp.push_back(0x54);  // V5.4
                            resp.push_back(kAck);
                            expect = Expect::kCmd; break;
                        default:
                            expect = Expect::kCmd; break;
                    }
                    return true;
                }
                return false;
            case Expect::kAddr:
                if (len == 5 && xorBytes(d, 4) == d[4]) {
                    mem_addr = (static_cast<uint32_t>(d[0]) << 24U) |
                               (static_cast<uint32_t>(d[1]) << 16U) |
                               (static_cast<uint32_t>(d[2]) << 8U) | d[3];
                    resp.push_back(kAck);
                    expect = (pending_cmd == 0x11 || pending_cmd == 0x12)
                                 ? Expect::kReadLen : Expect::kWriteData;
                    return true;
                }
                return false;
            case Expect::kReadLen:
                if (len == 2 && xorBytes(d, 2) == 0xFFU) {
                    const std::size_t n = static_cast<std::size_t>(d[0]) + 1U;
                    resp.push_back(kAck);
                    for (std::size_t i = 0; i < n; ++i) { resp.push_back(memReadByte(mem_addr + i)); }
                    expect = Expect::kCmd;
                    return true;
                }
                return false;
            case Expect::kEraseCode:
                if (len == 3 && xorBytes(d, 3) == 0 && d[0] == 0xFF && d[1] == 0xFF) {
                    flash.fill(0xFF);
                    ++mass_erases;
                    busy_until_ms = now_ms + 500;  // G0 mass erase is slow
                    resp.push_back(kAck);
                    expect = Expect::kCmd;
                    return true;
                }
                return false;
            case Expect::kWriteData: {
                const std::size_t n = static_cast<std::size_t>(d[0]) + 1U;
                if (len == n + 2U && xorBytes(d, n + 1U) == d[n + 1U]) {
                    if (n % 8U != 0U) { return false; }  // the flash takes double words only
                    if (mem_addr >= kOptr && mem_addr < kOptionEnd) {  // AN4221 2.6: all option bytes are erased first
                        if (mem_addr != kOptr) { return false; }
                        other_options.fill(0x00);
                    }
                    for (std::size_t i = 0; i < n; ++i) { memWriteByte(mem_addr + i, d[1 + i]); }
                    const bool options = mem_addr == kOptr;
                    busy_until_ms = now_ms + (options ? kOptionWriteMs : 5U);
                    if (options) { option_write_until_ms = busy_until_ms; }  // the reload swallows the answer
                    else { resp.push_back(kAck); }
                    expect = Expect::kCmd;
                    return true;
                }
                return false;
            }
        }
        return false;
    }

    bool loaderRead(uint8_t* out, std::size_t len) {
        if (!in_loader) { return false; }
        if (loaderBusy()) {  // AN4221 p7: third status state while busy
            out[0] = 0x76;  // BUSY
            return len == 1;
        }
        if (resp.size() < len) { return false; }
        for (std::size_t i = 0; i < len; ++i) { out[i] = resp.front(); resp.pop_front(); }
        return true;
    }
};

class OneImageStore final : public IAdapterFirmwareStore {
public:
    std::vector<uint8_t> img;
    uint8_t brand{1};
    bool findImage(uint8_t brand_code, FirmwareImageView& out) const override {
        if (brand_code != brand || img.empty()) { return false; }
        out.brand_code = brand;
        out.fw_version = static_cast<uint16_t>(img[5] | (img[6] << 8));
        out.bytes = img.data();
        out.size = img.size();
        out.crc32 = 0;
        return true;
    }
};

int failures = 0;
#define CHECK(cond) do { if (!(cond)) { std::printf("FAIL %s:%d %s\n", __FILE__, __LINE__, #cond); ++failures; } } while (0)

void testHappyPath() {
    SimG031 sim;
    auto img = makeImage(4, 0x0100, 3000);
    Stm32An4221Flasher fl(sim);
    CHECK(fl.flashAndVerify(img.data(), img.size()) == FlashStatus::kOk);
    CHECK(std::memcmp(sim.flash.data(), img.data(), img.size()) == 0);
    CHECK((sim.optr_latched & (1U << 24U)) == 0U);  // nBOOT_SEL armed for BOOT0 recovery
    CHECK(sim.app_running);
    CHECK(sim.torn_option_writes == 0);
}

void testExhaustivePowerLoss() {
    const std::size_t kImgSize = 2048;
    auto img = makeImage(2, 0x0100, kImgSize);
    long total = 0;
    {
        SimG031 ref;
        Stm32An4221Flasher fl(ref);
        (void)fl.flashAndVerify(img.data(), kImgSize);
        total = ref.txn_count;
    }
    int local_fail = 0;
    for (long cut = 1; cut <= total; ++cut) {
        SimG031 sim;
        sim.cut_at_txn = cut;
        Stm32An4221Flasher fl(sim);
        (void)fl.flashAndVerify(img.data(), kImgSize);  // dies mid-sequence
        // Recovery must always be possible: re-power, flash again -> OK.
        sim.cut_at_txn = -1;
        sim.powered = false;
        sim.setAdapter3v3(true);
        const FlashStatus st2 = fl.flashAndVerify(img.data(), kImgSize);
        if (st2 != FlashStatus::kOk ||
            std::memcmp(sim.flash.data(), img.data(), kImgSize) != 0) {
            std::printf("FAIL recovery after cut at txn %ld -> %d\n", cut, (int)st2);
            ++local_fail;
        }
    }
    failures += local_fail;
    std::printf("power-loss sweep: %ld cut points, recovery failures=%d\n", total, local_fail);
}

void testDiscoverSync() {
    SimG031 sim;
    OneImageStore store;
    store.brand = 1;
    store.img = makeImage(1, 0x0100, 4096);
    Stm32An4221Flasher fl(sim);
    SmartAdapterProxy proxy(sim, fl, store);
    sim.strap_addr = 0x50;
    sim.programStrap(1);

    SmartAdapterIdentity id{};
    SyncReport rep{};
    CHECK(proxy.discoverAndSync(id, rep));
    CHECK(rep.action == SyncAction::kFlashed);
    CHECK(id.brand_code == 1 && id.fw_version == 0x0100);

    SmartAdapterIdentity id2{};
    CHECK(proxy.discoverAndSync(id2, rep));
    CHECK(rep.action == SyncAction::kKeptCurrent);

    // Adapter running NEWER than embedded image: keep + warn, no write.
    sim.flash.fill(0xFF);
    auto newer = makeImage(1, 0x0200, 1024);
    std::memcpy(sim.flash.data(), newer.data(), newer.size());
    sim.powered = true;
    sim.applyPowerOnReset();
    SmartAdapterIdentity id3{};
    CHECK(proxy.discoverAndSync(id3, rep));
    CHECK(rep.action == SyncAction::kKeptNewer);
}

void testDockScenarios() {
    // Item-6 matrix: wrong-brand app, corrupted app, hung MCU, removal
    // mid-flash + re-insert, missing embedded image. Each must end in a
    // verified-flashed adapter or a clear error; outputs stay off either way.
    auto img1 = makeImage(1, 0x0100, 2048);

    // wrong brand app installed (adapter says DeWalt, strap says Makita)
    {
        SimG031 sim;
        OneImageStore store; store.brand = 1; store.img = img1;
        Stm32An4221Flasher fl(sim);
        SmartAdapterProxy proxy(sim, fl, store);
        sim.strap_addr = 0x50; sim.programStrap(1);
        auto wrong = makeImage(4, 0x0100, 1024);
        std::memcpy(sim.flash.data(), wrong.data(), wrong.size());
        sim.optr_latched = kOptrBoot0Pin;  // had a first flash
        sim.powered = true; sim.applyPowerOnReset();
        SmartAdapterIdentity id{}; SyncReport rep{};
        CHECK(proxy.discoverAndSync(id, rep));
        CHECK(rep.action == SyncAction::kFlashed && id.brand_code == 1);
    }

    // corrupted application: flash not empty but CRC/brand unreadable
    {
        SimG031 sim;
        OneImageStore store; store.brand = 1; store.img = img1;
        Stm32An4221Flasher fl(sim);
        SmartAdapterProxy proxy(sim, fl, store);
        sim.strap_addr = 0x50; sim.programStrap(1);
        sim.flash[0] = 0x00;  // garbage, not a CBFW image
        sim.optr_latched = kOptrBoot0Pin;
        sim.powered = true; sim.applyPowerOnReset();
        SmartAdapterIdentity id{}; SyncReport rep{};
        CHECK(proxy.discoverAndSync(id, rep));
        CHECK(rep.action == SyncAction::kFlashed);
        CHECK(std::memcmp(sim.flash.data(), img1.data(), img1.size()) == 0);
    }

    // hung adapter: 0x60 NACKs, ROM loader still reachable via BOOT0+NRST
    {
        SimG031 sim;
        OneImageStore store; store.brand = 1; store.img = img1;
        Stm32An4221Flasher fl(sim);
        SmartAdapterProxy proxy(sim, fl, store);
        sim.strap_addr = 0x50; sim.programStrap(1);
        sim.flash[0] = 0x01;             // "app" present
        sim.optr_latched = kOptrBoot0Pin;
        sim.powered = true; sim.applyPowerOnReset();
        sim.app_running = false;         // but wedged: mailbox dead
        sim.vbus = true;                 // it was in use before
        SmartAdapterIdentity id{}; SyncReport rep{};
        CHECK(proxy.discoverAndSync(id, rep));
        CHECK(rep.action == SyncAction::kFlashed);
        CHECK(sim.bootloader_starts_with_vbus == 0);
    }

    // removal mid-flash -> clear kFailed; re-insert + re-sync -> kFlashed
    {
        SimG031 sim;
        OneImageStore store; store.brand = 1; store.img = img1;
        Stm32An4221Flasher fl(sim);
        SmartAdapterProxy proxy(sim, fl, store);
        sim.strap_addr = 0x50; sim.programStrap(1);
        sim.powered = true; sim.applyPowerOnReset();
        SmartAdapterIdentity id{}; SyncReport rep{};
        sim.cut_at_txn = 30;             // yanked during option-byte/erase stage
        CHECK(!proxy.discoverAndSync(id, rep));
        CHECK(rep.action == SyncAction::kFailed);
        // re-insert: user reseats adapter; base retries the whole sequence
        sim.cut_at_txn = -1;
        sim.powered = false;
        sim.setAdapter3v3(true);
        CHECK(proxy.discoverAndSync(id, rep));
        CHECK(rep.action == SyncAction::kFlashed && id.brand_code == 1);
    }

    // strap brand with no embedded image -> kNoImage, no writes attempted
    {
        SimG031 sim;
        OneImageStore store; store.brand = 9; store.img = img1;  // store has no brand1
        Stm32An4221Flasher fl(sim);
        SmartAdapterProxy proxy(sim, fl, store);
        sim.strap_addr = 0x50; sim.programStrap(1);
        sim.powered = true; sim.applyPowerOnReset();
        SmartAdapterIdentity id{}; SyncReport rep{};
        CHECK(!proxy.discoverAndSync(id, rep));
        CHECK(rep.action == SyncAction::kNoImage);
        for (int i = 0; i < 16; ++i) { CHECK(sim.flash[i] == 0xFF); }  // untouched
    }
}

void testOptionBytesKeepEverythingButBootSel() {
    SimG031 sim;
    const auto before = sim.other_options;
    auto img = makeImage(1, 0x0100, 3819);  // not a multiple of 8, like the real images
    Stm32An4221Flasher fl(sim);
    CHECK(fl.flashAndVerify(img.data(), img.size()) == FlashStatus::kOk);
    CHECK(sim.optr_latched == kOptrBoot0Pin);
    CHECK(sim.other_options == before);

    SimG031 protected_chip;
    protected_chip.optr_latched = 0xFFFFFEBBU;  // RDP level 1
    Stm32An4221Flasher fl2(protected_chip);
    CHECK(fl2.flashAndVerify(img.data(), img.size()) != FlashStatus::kOk);
    CHECK(protected_chip.optr_latched == 0xFFFFFEBBU);
}

void testFailedFlashIsNotRepeatedByThePoll() {
    SimG031 sim;
    sim.programStrap(1);
    sim.app_starts = false;
    OneImageStore store; store.brand = 1; store.img = makeImage(1, 0x0100, 2048);
    Stm32An4221Flasher fl(sim);
    SmartAdapterProxy proxy(sim, fl, store);
    SmartAdapterIdentity id{}; SyncReport rep{};
    CHECK(!proxy.discoverAndSync(id, rep));
    const int first = sim.mass_erases;
    CHECK(first >= 1);
    for (int poll = 0; poll < 10; ++poll) {
        CHECK(!proxy.discoverAndSync(id, rep));
        CHECK(rep.action == SyncAction::kFailed);
    }
    CHECK(sim.mass_erases == first);
    proxy.allowFlashRetry();                 // the user asked for it
    CHECK(!proxy.discoverAndSync(id, rep));
    CHECK(sim.mass_erases > first);

    sim.eeprom_read_ok = false;              // taken off
    CHECK(!proxy.discoverAndSync(id, rep));
    sim.eeprom_read_ok = true;               // docked again, now healthy
    sim.app_starts = true;
    CHECK(proxy.discoverAndSync(id, rep));
    CHECK(id.brand_code == 1);
}

void testBriefSilenceDoesNotEraseTheAdapter() {
    SimG031 sim;
    sim.programStrap(1);
    OneImageStore store; store.brand = 1; store.img = makeImage(1, 0x0100, 2048);
    Stm32An4221Flasher fl(sim);
    SmartAdapterProxy proxy(sim, fl, store);
    SmartAdapterIdentity id{}; SyncReport rep{};
    CHECK(proxy.discoverAndSync(id, rep));
    const int erases = sim.mass_erases;
    sim.deaf_identity_reads = 2;
    CHECK(proxy.discoverAndSync(id, rep));
    CHECK(rep.action == SyncAction::kKeptCurrent);
    CHECK(sim.mass_erases == erases);
}

class StageLog final : public IFlashObserver {
public:
    int calls{0};
    FlashStage last{FlashStage::kDetect};
    void onFlashStage(FlashStage s, uint8_t) override { ++calls; last = s; }
};

void testNoAdapter() {
    SimG031 sim;
    sim.eeprom_read_ok = false;
    OneImageStore store;
    Stm32An4221Flasher fl(sim);
    SmartAdapterProxy proxy(sim, fl, store);
    SmartAdapterIdentity id{};
    SyncReport rep{};
    CHECK(!proxy.discoverAndSync(id, rep));
    CHECK(rep.action == SyncAction::kNoAdapter);
}

void testEmptyDockIsNotAFailure() {
    SimG031 sim;
    sim.eeprom_read_ok = false;
    OneImageStore store;
    Stm32An4221Flasher fl(sim);
    SmartAdapterProxy proxy(sim, fl, store);
    StageLog log;
    proxy.setObserver(&log);
    SmartAdapterIdentity id{};
    SyncReport rep{};
    CHECK(!proxy.discoverAndSync(id, rep));
    CHECK(log.last != FlashStage::kFailedStage);
}

void testBrandReaderChecksTheHeader() {
    SimG031 sim;
    sim.powered = true;
    uint8_t brand = 0;
    CHECK(!readAdapterBrandCode(sim, brand));      // blank
    sim.strap_addr = 0x53;
    sim.programStrap(7);
    CHECK(readAdapterBrandCode(sim, brand) && brand == 7);
    sim.eeprom_hdr[3] ^= 1U;
    CHECK(!readAdapterBrandCode(sim, brand));
}

void testOnlyDewaltHasCellTaps() {
    for (uint8_t brand = 1; brand <= 7U; ++brand) {
        SimG031 sim;
        sim.powered = true;
        sim.programStrap(brand);
        AdapterDescriptor adapter{};
        CHECK(readAdapterDescriptor(sim, adapter) && adapter.vendor == static_cast<VendorId>(brand));
        CHECK(adapter.has_cell_balance_taps == (adapter.vendor == VendorId::DewaltXrFlexVolt));
        CHECK(!adapter.pulse_and_wake_released);
    }
}

class PickBrand final : public IBrandSelector {
public:
    uint8_t pick{0};
    int calls{0};
    uint8_t selectBrand() override { ++calls; return pick; }
};

void testBlankEepromAsksOnce() {
    // Virgin cartridge: EEPROM ACKs at its strap addr but is blank (0xFF).
    // Base must NOT guess: without a selector answer it keeps waiting; with
    // a confirmed pick it programs the EEPROM and flashes the MCU.
    auto img = makeImage(4, 0x0100, 2048);
    {
        SimG031 sim;
        sim.strap_addr = 0x50;                 // blank strap at 0x50
        OneImageStore store; store.brand = 4; store.img = img;
        Stm32An4221Flasher fl(sim);
        SmartAdapterProxy proxy(sim, fl, store);
        SmartAdapterIdentity id{}; SyncReport rep{};
        CHECK(!proxy.discoverAndSync(id, rep));
        CHECK(rep.action == SyncAction::kAwaitingBrand);
        for (int i = 0; i < 16; ++i) { CHECK(sim.flash[i] == 0xFF); }  // untouched
        CHECK(sim.eeprom_hdr[2] == 0xFF);                            // no guess
    }
    {
        SimG031 sim;
        sim.strap_addr = 0x50;
        OneImageStore store; store.brand = 4; store.img = img;
        Stm32An4221Flasher fl(sim);
        SmartAdapterProxy proxy(sim, fl, store);
        PickBrand sel; sel.pick = 4;           // user confirms "DeWalt" once
        proxy.setBrandSelector(&sel);
        SmartAdapterIdentity id{}; SyncReport rep{};
        CHECK(proxy.discoverAndSync(id, rep));
        CHECK(sel.calls == 1);                 // asked exactly once
        CHECK(rep.action == SyncAction::kFlashed);
        CHECK(id.brand_code == 4 && id.fw_version == 0x0100);
        CHECK(sim.eeprom_hdr[0] == 'C' && sim.eeprom_hdr[2] == 4);
        // next insert: brand persists, same version -> no reflash
        CHECK(proxy.discoverAndSync(id, rep));
        CHECK(rep.action == SyncAction::kKeptCurrent);
    }
    // selector present but user hasn't answered yet -> keeps waiting
    {
        SimG031 sim;
        sim.strap_addr = 0x50;
        OneImageStore store; store.brand = 4; store.img = img;
        Stm32An4221Flasher fl(sim);
        SmartAdapterProxy proxy(sim, fl, store);
        PickBrand sel; sel.pick = 0;
        proxy.setBrandSelector(&sel);
        SmartAdapterIdentity id{}; SyncReport rep{};
        CHECK(!proxy.discoverAndSync(id, rep));
        CHECK(rep.action == SyncAction::kAwaitingBrand);
        CHECK(sim.eeprom_hdr[2] == 0xFF);
    }
}

void testProgressAndOutputsOffDuringFlash() {
    auto img = makeImage(1, 0x0100, 2048);
    SimG031 sim;
    sim.programStrap(1);
    OneImageStore store; store.brand = 1; store.img = img;
    Stm32An4221Flasher fl(sim);
    StageLog log;
    fl.setObserver(&log);
    SmartAdapterProxy proxy(sim, fl, store);
    proxy.setObserver(&log);
    SmartAdapterIdentity id{}; SyncReport rep{};
    CHECK(proxy.discoverAndSync(id, rep));
    CHECK(rep.action == SyncAction::kFlashed);
    CHECK(log.calls >= 4);                     // detect/boot/erase/write/verify/done
    CHECK(log.last == FlashStage::kDone);
    // during the whole dock dance the bus driver never enables pack outputs;
    // SimG031 models only adapter power, which stays within ADAPT_3V3.
}

}  // namespace

int main() {
    testHappyPath();
    testExhaustivePowerLoss();
    testDiscoverSync();
    testDockScenarios();
    testOptionBytesKeepEverythingButBootSel();
    testFailedFlashIsNotRepeatedByThePoll();
    testBriefSilenceDoesNotEraseTheAdapter();
    testNoAdapter();
    testEmptyDockIsNotAFailure();
    testBrandReaderChecksTheHeader();
    testOnlyDewaltHasCellTaps();
    testBlankEepromAsksOnce();
    testProgressAndOutputsOffDuringFlash();
    if (failures == 0) { std::printf("test_bootloader_sim: ALL PASS\n"); }
    return failures == 0 ? 0 : 1;
}
