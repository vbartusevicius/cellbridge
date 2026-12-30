// Tests for the shared adapter-cartridge core (same code runs on STM32G031).
// Covers: register protocol CRC-8, ADC scaling (DeWalt and Dyson 227/27),
// bleed limits, length of a vendor exchange, I2C-silence failsafe, CRC-error
// safe state, and an exhaustive random fuzz of malformed write frames.
#include "../adapter/AdapterCore.hpp"
#include "../adapter/Brands.hpp"

#include <cstdio>
#include <cstring>
#include <random>
#include <vector>

namespace {

using namespace cellbridge::adapter;

class FakeHal final : public IAdapterHal {
public:
    uint16_t tap_mv[8]{};
    Temperature temp{TempState::kOk, 250};
    bool line_driven{false};
    uint8_t bleed{0};
    bool fault_irq{false};
    uint8_t all_off_calls{0};
    uint32_t now{0};

    uint16_t readCellTapMv(uint8_t tap) override { return tap < 8 ? tap_mv[tap] : 0; }
    Temperature readTemperature() override { return temp; }
    void setVendorLineDrive(uint8_t, bool on) override { line_driven = on; }
    void setBleedMask(uint8_t mask) override { bleed = mask; }
    void raiseFaultIrq() override { fault_irq = true; }
    void allOutputsOff() override { ++all_off_calls; line_driven = false; bleed = 0; }
    uint32_t millis() const override { return now; }
};

int failures = 0;
#define CHECK(cond) do { if (!(cond)) { std::printf("FAIL %s:%d %s\n", __FILE__, __LINE__, #cond); ++failures; } } while (0)

std::vector<uint8_t> frame(uint8_t reg, std::vector<uint8_t> payload) {
    std::vector<uint8_t> f{reg};
    f.insert(f.end(), payload.begin(), payload.end());
    f.push_back(crc8(f.data(), f.size()));
    return f;
}

void testIdentityAllBrands() {
    for (const auto& cfg : kBrands) {
        FakeHal hal;
        AdapterCore core(cfg, hal);
        uint8_t out[16]{};
        CHECK(core.onRead(reg::kIdentity, out, sizeof(out)) == 11);
        CHECK(out[0] == cfg.brand_code);
        CHECK(crc8(out, 10) == out[10]);
        CHECK(findBrand(cfg.brand_code) == &cfg);
    }
    CHECK(strapBrandCode(0x50) == brand::kMakitaLxt);
    CHECK(strapBrandCode(0x51) == brand::kMilwaukeeM18);
    CHECK(strapBrandCode(0x52) == brand::kHikokiMultiVolt);
    CHECK(strapBrandCode(0x53) == brand::kDewaltFlexVolt);
    CHECK(strapBrandCode(0x54) == brand::kDysonV6V8);
    CHECK(strapBrandCode(0x56) == 0);  // 0x56 is ROM bootloader, never a strap
}

void testAdcScaling() {
    // Dyson: 200k/27k divider -> cell_mv = pin_mv * 227/27 (~2.50 V @ 21 V)
    {
        const BrandConfig* cfg = findBrand(brand::kDysonV6V8);
        FakeHal hal; hal.tap_mv[0] = 2500;
        AdapterCore core(*cfg, hal);
        uint8_t out[24]{};
        CHECK(core.onRead(reg::kTelemetry, out, sizeof(out)) == 20);
        const uint16_t cell = static_cast<uint16_t>(out[1] | (out[2] << 8));
        CHECK(cell == 2500U * 227U / 27U);  // ~21018 mV
    }
    // DeWalt: the same divider
    {
        const BrandConfig* cfg = findBrand(brand::kDewaltFlexVolt);
        FakeHal hal; hal.tap_mv[2] = 1000;
        AdapterCore core(*cfg, hal);
        uint8_t out[24]{};
        CHECK(core.onRead(reg::kTelemetry, out, sizeof(out)) == 20);
        const uint16_t cell = static_cast<uint16_t>(out[1 + 4] | (out[2 + 4] << 8));
        CHECK(cell == 1000U * 227U / 27U);
    }
}

void testBleedMaxOnTime() {
    const BrandConfig* cfg = findBrand(brand::kDewaltFlexVolt);
    FakeHal hal;
    AdapterCore core(*cfg, hal);
    auto f = frame(reg::kBalanceMask, {0x0F});
    CHECK(core.onWrite(f.data(), f.size()));
    CHECK(hal.bleed == 0x0F);
    uint8_t scratch[24]{};
    for (uint32_t t = 0; t < kBleedMaxOnMs + 1000; t += 400) {
        hal.now += 400;
        (void)core.onRead(reg::kTelemetry, scratch, sizeof(scratch));  // host poll
        (void)core.tick();
    }
    CHECK(hal.bleed == 0 && core.bleedMask() == 0);
    // mask limited to tap count (4 taps -> bits 4..7 ignored)
    auto f2 = frame(reg::kBalanceMask, {0xFF});
    CHECK(core.onWrite(f2.data(), f2.size()));
    CHECK(hal.bleed == 0x0F);
}

void testSilenceAndCrcFailsafe() {
    const BrandConfig* cfg = findBrand(brand::kDewaltFlexVolt);
    FakeHal hal;
    AdapterCore core(*cfg, hal);
    auto f = frame(reg::kBalanceMask, {0x03});
    CHECK(core.onWrite(f.data(), f.size()));
    hal.now += kI2cSilenceFailsafeMs + 1;   // >500 ms silence
    CHECK(!core.tick());
    CHECK(hal.bleed == 0 && hal.fault_irq && !core.outputsAreSafe());

    // CRC error drops all outputs
    FakeHal hal2;
    AdapterCore core2(*cfg, hal2);
    auto bad = frame(reg::kBalanceMask, {0x03});
    bad.back() ^= 0x5A;
    CHECK(!core2.onWrite(bad.data(), bad.size()));
    CHECK(core2.crcErrors() == 1 && !core2.outputsAreSafe());
}

void testExperimentalWritesBlocked() {
    const BrandConfig* cfg = findBrand(brand::kMakitaLxt);
    FakeHal hal;
    AdapterCore core(*cfg, hal);
    auto f = frame(reg::kServiceOp, {svc::kExperimentalWrite, 0x01});
    CHECK(!core.onWrite(f.data(), f.size()));  // LEG rules: unproven write blocked
    auto rd = frame(reg::kServiceOp, {svc::kVendorTelemetry, 0x00});
    CHECK(core.onWrite(rd.data(), rd.size()));  // read-side vendor poll allowed
}

void testFuzz() {
    const BrandConfig* cfg = findBrand(brand::kDewaltFlexVolt);
    FakeHal hal;
    AdapterCore core(*cfg, hal);
    std::mt19937 rng(0xC0FFEE);
    uint8_t buf[64];
    for (int i = 0; i < 20000; ++i) {
        const std::size_t len = static_cast<std::size_t>(rng() % 65);
        for (std::size_t b = 0; b < len; ++b) { buf[b] = static_cast<uint8_t>(rng()); }
        (void)core.onWrite(buf, len);
        (void)core.tick();
        hal.now += 7;
        CHECK(hal.bleed <= 0x0F);  // never more than the taps
        if (!core.outputsAreSafe()) { CHECK(hal.bleed == 0); }
    }
    std::printf("fuzz: 20000 malformed frames, crc_errors=%u\n", core.crcErrors());
}

// Hardware revision 2 has no boost converter: its register must do nothing on any brand.
void testOldBoostRegisterIsRefused() {
    for (const auto& cfg : kBrands) {
        FakeHal hal;
        AdapterCore core(cfg, hal);
        auto f = frame(0x20U, {1, 0x18, 0xC4, 0x50, 0x46});
        CHECK(!core.onWrite(f.data(), f.size()));
    }
}

void testTelemetryFlags() {
    const BrandConfig* cfg = findBrand(brand::kDewaltFlexVolt);
    FakeHal hal;
    AdapterCore core(*cfg, hal);
    auto off = frame(reg::kBalanceMask, {0});
    CHECK(core.onWrite(off.data(), off.size()));
    for (const TempState state : {TempState::kAbsent, TempState::kOk, TempState::kOpen, TempState::kShort}) {
        hal.temp = {state, 250};
        uint8_t out[24]{};
        CHECK(core.onRead(reg::kTelemetry, out, sizeof(out)) == 20);
        CHECK(out[18] == static_cast<uint8_t>(static_cast<uint8_t>(state) << 2U));  // bit 0 reserved, no fault
    }
}

constexpr uint16_t kPinMvAt4994 = 594U, kPinMvAt5002 = 595U;  // divider 227:27

void testBleedLockoutOnHighFirstTap() {
    const BrandConfig* cfg = findBrand(brand::kDewaltFlexVolt);
    FakeHal hal;
    AdapterCore core(*cfg, hal);
    auto on = frame(reg::kBalanceMask, {0x0F});

    hal.tap_mv[0] = kPinMvAt5002;
    CHECK(!core.onWrite(on.data(), on.size()));
    CHECK(hal.bleed == 0 && core.bleedMask() == 0);

    hal.tap_mv[0] = kPinMvAt4994;
    CHECK(core.onWrite(on.data(), on.size()));
    CHECK(core.tick() && hal.bleed == 0x0F);

    hal.fault_irq = false;
    hal.tap_mv[0] = kPinMvAt5002;                 // rises while the bleed runs
    (void)core.tick();
    CHECK(hal.bleed == 0 && core.bleedMask() == 0 && hal.fault_irq);

    hal.tap_mv[0] = kPinMvAt4994;
    CHECK(core.onWrite(on.data(), on.size()));
    hal.tap_mv[0] = kPinMvAt5002;                 // a refused command also stops a running bleed
    CHECK(!core.onWrite(on.data(), on.size()));
    CHECK(hal.bleed == 0 && core.bleedMask() == 0);
    auto off = frame(reg::kBalanceMask, {0});
    CHECK(core.onWrite(off.data(), off.size()));  // switching off is always allowed
}

void testBleedLockoutOnAnyTapAboveItsCells() {
    const BrandConfig* cfg = findBrand(brand::kDewaltFlexVolt);
    auto on = frame(reg::kBalanceMask, {0x0F});
    for (uint8_t tap = 0; tap < cfg->bleed_count; ++tap) {
        FakeHal hal;
        AdapterCore core(*cfg, hal);
        for (uint8_t i = 0; i < cfg->bleed_count; ++i) { hal.tap_mv[i] = static_cast<uint16_t>(499U * (i + 1U)); }  // 4.2 V per cell
        CHECK(core.onWrite(on.data(), on.size()));
        hal.tap_mv[tap] = 2498U;  // 21 V: a wire of B+ on the wrong hole
        CHECK(core.onWrite(on.data(), on.size()) == false);
        CHECK(hal.bleed == 0);
    }
}

void testOnlyDewaltAcceptsABleed() {
    for (const auto& cfg : kBrands) {
        FakeHal hal;
        AdapterCore core(cfg, hal);
        auto on = frame(reg::kBalanceMask, {0x01});
        CHECK(core.onWrite(on.data(), on.size()) == (cfg.brand_code == brand::kDewaltFlexVolt));
    }
}

void testVendorExchangeEnds() {
    const BrandConfig* cfg = findBrand(brand::kMilwaukeeM18);
    const auto poll = frame(reg::kServiceOp, {svc::kVendorTelemetry, 0x00});
    {
        FakeHal hal;
        AdapterCore core(*cfg, hal);
        CHECK(core.onWrite(poll.data(), poll.size()) && hal.line_driven);
        CHECK(!core.onWrite(poll.data(), poll.size()));     // one at a time
        hal.now += kVendorExchangeMaxMs;
        CHECK(core.tick() && hal.line_driven);
        hal.now += 1U;
        CHECK(core.tick() && !hal.line_driven);
        CHECK(core.onWrite(poll.data(), poll.size()));      // the next one may start
    }
    {
        FakeHal hal;
        AdapterCore core(*cfg, hal);
        CHECK(core.onWrite(poll.data(), poll.size()));
        auto bad = poll;
        bad.back() ^= 0x5AU;
        CHECK(!core.onWrite(bad.data(), bad.size()) && !hal.line_driven);
    }
}

void testOnlyWrittenLinesAcceptAPoll() {
    const auto poll = frame(reg::kServiceOp, {svc::kVendorTelemetry, 0x00});
    for (const uint8_t code : {brand::kHikokiMultiVolt, brand::kDewaltFlexVolt, brand::kDysonV6V8}) {
        FakeHal hal;
        AdapterCore core(*findBrand(code), hal);
        CHECK(!core.onWrite(poll.data(), poll.size()) && !hal.line_driven);
    }
}

}  // namespace

int main() {
    testIdentityAllBrands();
    testAdcScaling();
    testBleedMaxOnTime();
    testSilenceAndCrcFailsafe();
    testExperimentalWritesBlocked();
    testFuzz();
    testOldBoostRegisterIsRefused();
    testTelemetryFlags();
    testBleedLockoutOnHighFirstTap();
    testBleedLockoutOnAnyTapAboveItsCells();
    testOnlyDewaltAcceptsABleed();
    testVendorExchangeEnds();
    testOnlyWrittenLinesAcceptAPoll();
    if (failures == 0) { std::printf("test_adapter_core: ALL PASS\n"); }
    return failures == 0 ? 0 : 1;
}
