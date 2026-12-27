// INA228 driver against a register model written from TI SLYS021A section 7.6.1, independent of the driver's constants.
#include "ina228.hpp"

#include <cstdio>
#include <cstdlib>
#include <map>

#define CHECK(c) do { if (!(c)) { std::printf("FAIL line %d: %s\n", __LINE__, #c); std::exit(1); } } while (0)

namespace {

class Chip final : public II2cRaw {
public:
    std::map<uint8_t, uint16_t> r{{0x00, 0x0000}, {0x01, 0xFB68}, {0x0B, 0x0001}, {0x0C, 0x7FFF}, {0x0D, 0x8000},
                                  {0x3E, 0x5449}, {0x3F, 0x2281}};
    double shunt_v{0}, bus_v{0};
    int stuck{-1};
    bool alert_low{false};

    bool writeReg16(uint8_t a, uint8_t reg, uint16_t v) override {
        if (a != 0x40 || r.count(reg) == 0U || reg >= 0x3E) { return false; }
        if (reg != stuck) { r[reg] = reg == 0x0B ? static_cast<uint16_t>((v & 0xF000U) | 1U) : v; }
        return true;
    }
    bool readReg16(uint8_t a, uint8_t reg, uint16_t& v) override {
        if (a != 0x40 || r.count(reg) == 0U) { return false; }
        v = r[reg];
        if (reg == 0x0B) { r[reg] &= 0xF001U; alert_low = false; }
        return true;
    }
    bool readReg24(uint8_t a, uint8_t reg, int32_t& v) override {
        if (a != 0x40 || (reg != 0x04 && reg != 0x05)) { return false; }
        v = static_cast<int32_t>(reg == 0x04 ? shunt_v / 312.5e-9 : bus_v / 195.3125e-6);
        return true;
    }
    void convert() {
        const unsigned mode = r[0x01] >> 12;
        CHECK(mode == 0xB || mode == 0xF);                       // continuous, shunt and bus
        const double lsb = (r[0x00] & 0x10U) != 0U ? 1.25e-6 : 5e-6;
        if (shunt_v > static_cast<int16_t>(r[0x0C]) * lsb) { r[0x0B] |= 0x40U; alert_low = true; }
        else if ((r[0x0B] & 0x8000U) == 0U) { alert_low = false; }
    }
};

}  // namespace

int main() {
    Chip c;
    Ina228 ina(c);
    CHECK(ina.initAndVerifyAlert());
    CHECK(((c.r[0x01] >> 9) & 7U) == 4U && ((c.r[0x01] >> 6) & 7U) == 4U && (c.r[0x01] & 7U) == 0U);

    c.shunt_v = 2.45 * 0.010; c.convert();
    CHECK(!c.alert_low && !ina.alertLatched());
    c.shunt_v = 2.55 * 0.010; c.convert();
    CHECK(c.alert_low);
    c.shunt_v = 0; c.convert();
    CHECK(c.alert_low && ina.alertLatched() && !ina.alertLatched());

    int32_t uv = 0;
    c.shunt_v = 4.770e-3;
    CHECK(ina.readShuntMicrovolts(uv) && uv >= 4768 && uv <= 4770 && ina.shuntCurrentMa() == 476);
    c.shunt_v = -4.770e-3;
    CHECK(ina.readShuntMicrovolts(uv) && uv <= -4768 && uv >= -4770);
    c.bus_v = 75.0 * 0.50826;
    CHECK(ina.readBusMicrovolts(uv) && uv > 38119000 && uv <= 38119500);
    CHECK(ina.readPackVoltageMv() >= 74998 && ina.readPackVoltageMv() <= 75000);

    for (const int reg : {0x01, 0x0B, 0x0C}) {
        Chip bad; bad.stuck = reg;
        Ina228 d(bad);
        CHECK(!d.initAndVerifyAlert());
    }
    Chip old; old.r[0x3F] = 0x2260;                              // an INA226 fitted by mistake
    Ina228 d(old);
    CHECK(!d.initAndVerifyAlert());
    std::printf("test_ina228: ALL PASS\n");
}
