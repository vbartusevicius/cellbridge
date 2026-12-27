// Tests for the shared adapter-cartridge core (same code runs on STM32G031).
// Covers: register protocol CRC-8, ADC scaling (Dyson 227/27, DeWalt 21/1),
// interlock/boost gating, bleed max on-time, I2C-silence failsafe, CRC-error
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
    int16_t temp_deci{250};
    bool interlock{true};
    bool boost{false};
    uint8_t bleed{0};
    bool fault_irq{false};
    uint8_t all_off_calls{0};
    uint32_t now{0};

    uint16_t readCellTapMv(uint8_t tap) override { return tap < 8 ? tap_mv[tap] : 0; }
    int16_t readTempDeciC() override { return temp_deci; }
    bool interlockClosed() override { return interlock; }
    void setBoostEnable(bool on) override { boost = on; }
    void setBleedMask(uint8_t mask) override { bleed = mask; }
    void raiseFaultIrq() override { fault_irq = true; }
    void allOutputsOff() override { ++all_off_calls; boost = false; bleed = 0; }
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
    CHECK(strapBrandCode(0x54) == brand::kDysonV6V15);
    CHECK(strapBrandCode(0x56) == 0);  // 0x56 is ROM bootloader, never a strap
}

void testAdcScaling() {
    // Dyson: 200k/27k divider -> cell_mv = pin_mv * 227/27 (~2.50 V @ 21 V)
    {
        const BrandConfig* cfg = findBrand(brand::kDysonV6V15);
        FakeHal hal; hal.tap_mv[0] = 2500;
        AdapterCore core(*cfg, hal);
        uint8_t out[24]{};
        CHECK(core.onRead(reg::kTelemetry, out, sizeof(out)) == 20);
        const uint16_t cell = static_cast<uint16_t>(out[1] | (out[2] << 8));
        CHECK(cell == 2500U * 227U / 27U);  // ~21018 mV
    }
    // DeWalt: 200k/10k -> cell_mv = pin_mv * 21
    {
        const BrandConfig* cfg = findBrand(brand::kDewaltFlexVolt);
        FakeHal hal; hal.tap_mv[2] = 1000;
        AdapterCore core(*cfg, hal);
        uint8_t out[24]{};
        CHECK(core.onRead(reg::kTelemetry, out, sizeof(out)) == 20);
        const uint16_t cell = static_cast<uint16_t>(out[1 + 4] | (out[2 + 4] << 8));
        CHECK(cell == 21000U);
    }
}

void testBoostGating() {
    const BrandConfig* cfg = findBrand(brand::kDewaltFlexVolt);
    FakeHal hal;
    AdapterCore core(*cfg, hal);
    (void)core.tick();
    hal.fault_irq = false;

    // valid boost-on: en=1, target=50.2V, base-reported VIN=18V
    auto f = frame(reg::kHvBoost, {1, 0x18, 0xC4, 0x50, 0x46});  // tgt 0xC418=50200, vin 0x4650=18000
    CHECK(core.onWrite(f.data(), f.size()));
    CHECK(core.boostActive() && hal.boost);

    // boost refuses when base-reported VIN < 10 V or > 26.4 V (LM51581 margin)
    auto f_uv = frame(reg::kHvBoost, {1, 0x18, 0xC4, 0x28, 0x23});  // 9000
    auto f_ov = frame(reg::kHvBoost, {1, 0x18, 0xC4, 0x84, 0x67});  // 26500 = 0x6784
    auto off = frame(reg::kHvBoost, {0, 0, 0, 0, 0});
    CHECK(core.onWrite(off.data(), off.size()));
    CHECK(!core.boostActive());
    CHECK(!core.onWrite(f_uv.data(), f_uv.size()));  // UV refused
    CHECK(!core.onWrite(f_ov.data(), f_ov.size()));  // OV refused

    // interlock open refuses boost (DeWalt requires SW1)
    hal.interlock = false;
    CHECK(!core.onWrite(f.data(), f.size()));
    hal.interlock = true;
    CHECK(core.onWrite(f.data(), f.size()));
    // interlock lost while boosting -> boost killed + fault IRQ
    hal.interlock = false;
    hal.fault_irq = false;
    (void)core.tick();
    CHECK(!core.boostActive() && !hal.boost && hal.fault_irq);

    // target above hardware max refused
    auto too_big = frame(reg::kHvBoost, {1, 0xFF, 0xFF, 0x50, 0x46});
    CHECK(!core.onWrite(too_big.data(), too_big.size()));

    // brand without boost (Milwaukee) refuses the register entirely
    const BrandConfig* mk = findBrand(brand::kMilwaukeeM18);
    FakeHal hal2;
    AdapterCore core2(*mk, hal2);
    (void)core2.onWrite(off.data(), off.size());  // any write to arm activity
    CHECK(!core2.onWrite(f.data(), f.size()));

    // boost timeout kills output even while the host keeps polling
    hal.interlock = true;
    uint8_t scratch[24]{};
    CHECK(core.onWrite(f.data(), f.size()));
    for (uint32_t t = 0; t < kBoostRefreshTimeoutMs + 500; t += 400) {
        hal.now += 400;
        (void)core.onRead(reg::kTelemetry, scratch, sizeof(scratch));  // host poll
        (void)core.tick();
    }
    CHECK(!core.boostActive() && !hal.boost);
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
        // invariants: boost requires valid gated write; bleed never exceeds taps
        CHECK(hal.bleed <= 0x0F);
        if (hal.boost) { CHECK(core.boostActive()); }
        if (!core.outputsAreSafe()) { CHECK(!hal.boost && hal.bleed == 0); }
    }
    std::printf("fuzz: 20000 malformed frames, crc_errors=%u\n", core.crcErrors());
}

// LM51581 boost input window: 26.4 V accepted, 26.5 V refused.
void testBoostInputWindow26400() {
    const BrandConfig* cfg = findBrand(brand::kDewaltFlexVolt);
    FakeHal hal;
    AdapterCore core(*cfg, hal);
    (void)core.tick();
    hal.fault_irq = false;

    // 26.4 V input: accepted (kBoostMaxInputMv = 26400).
    // target 50200 = 0xC418 (LE: 0x18, 0xC4), vin 26400 = 0x6720 (LE: 0x20, 0x67)
    auto f264 = frame(reg::kHvBoost, {1, 0x18, 0xC4, 0x20, 0x67});
    CHECK(core.onWrite(f264.data(), f264.size()));
    CHECK(core.boostActive() && hal.boost);

    // Turn off, then 26.5 V: refused.
    auto off = frame(reg::kHvBoost, {0, 0, 0, 0, 0});
    CHECK(core.onWrite(off.data(), off.size()));
    CHECK(!core.boostActive());
    // vin 26500 = 0x6784 (LE: 0x84, 0x67)
    auto f265 = frame(reg::kHvBoost, {1, 0x18, 0xC4, 0x84, 0x67});
    CHECK(!core.onWrite(f265.data(), f265.size()));
    CHECK(!core.boostActive());
}

}  // namespace

int main() {
    testIdentityAllBrands();
    testAdcScaling();
    testBoostGating();
    testBleedMaxOnTime();
    testSilenceAndCrcFailsafe();
    testExperimentalWritesBlocked();
    testFuzz();
    testBoostInputWindow26400();
    if (failures == 0) { std::printf("test_adapter_core: ALL PASS\n"); }
    return failures == 0 ? 0 : 1;
}
