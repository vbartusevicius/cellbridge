#pragma once

// Single source of truth for adapter brand configs + firmware versions.
// scripts/gen_adapter_manifest.py parses this table to build manifest.json;
// the target build picks one row via -DADAPTER_BRAND=brand::*.

#include "AdapterCore.hpp"

namespace cellbridge::adapter {

// EEPROM address-strap -> brand code (dock I2C: M24C02 at 0x50..0x54; 0x56 is
// reserved for the ST ROM bootloader and must never be used by an EEPROM).
struct StrapEntry {
    uint8_t eeprom_addr7;
    uint8_t brand_code;
};
constexpr StrapEntry kStrapTable[] = {
    {0x50U, brand::kMakitaLxt},
    {0x51U, brand::kMilwaukeeM18},
    {0x52U, brand::kHikokiMultiVolt},
    {0x53U, brand::kDewaltFlexVolt},
    {0x54U, brand::kDysonV6V15},
};
constexpr uint8_t kRomBootloaderAddr = 0x56U;  // AN2606 §47.1 (PB6/PB7, 0b1010110x)

// fw_version: single source of truth — scripts/gen_adapter_manifest.py parses
// this table for the manifest, and firmware/target/stm32g031/Makefile derives
// its VER_<brand> macros from here (see scripts/adapter_versions.py). Never
// hand-maintain a second version table in the Makefile.
// vendor_line: 1 = 1-Wire (Makita/Dyson/DeWalt), 2 = UART (Milwaukee/HiKOKI).
constexpr BrandConfig kBrands[] = {
    // Makita LXT 18V: DC18RC 6-pin block, 5V/470R strong pull-up, 1-Wire DATA
    {brand::kMakitaLxt,    1U, 0x0100U, cap::kOneWire,                                     21000U, 0U,   1U,  1U,     0U, false, false, 1U},
    // Milwaukee M18: TJA1027 12V J2 UART (ADAPT_VBUS <= 18 V), no boost/balance
    {brand::kMilwaukeeM18, 1U, 0x0101U, cap::kHvUart,                                      21000U, 0U,   1U,  1U,     0U, false, false, 2U},
    // HiKOKI MultiVolt: LM51581 42.5 V C+ wake boost + LD UART + T thermistor
    {brand::kHikokiMultiVolt,1U,0x0101U, cap::kHvUart | cap::kLocalHvBoost,                43000U, 0U,   1U,  1U, 42500U, false, false, 2U},
    // DeWalt 20V/60V: SW1 FlexVolt interlock, C1-C4 taps 200k/10k, LM51581 50.2V
    {brand::kDewaltFlexVolt,1U,0x0101U, cap::kLocalHvBoost | cap::kExternalCellTap
                                       | cap::kFlexVoltSwitch | cap::kOneWire,           62000U, 4U,  21U,  1U, 50200U, true,  true, 1U},
    // Dyson V6-V15: 6S probe, taps 200k/27k (cell_mv = pin_mv * 227/27), 1-Wire
    {brand::kDysonV6V15,   1U, 0x0101U, cap::kOneWire | cap::kExternalCellTap,             30000U, 5U, 227U, 27U,     0U, false, false, 1U},
};
constexpr std::size_t kBrandCount = sizeof(kBrands) / sizeof(kBrands[0]);

[[nodiscard]] inline const BrandConfig* findBrand(uint8_t brand_code) noexcept {
    for (const auto& b : kBrands) {
        if (b.brand_code == brand_code) {
            return &b;
        }
    }
    return nullptr;
}

[[nodiscard]] inline uint8_t strapBrandCode(uint8_t eeprom_addr7) noexcept {
    for (const auto& s : kStrapTable) {
        if (s.eeprom_addr7 == eeprom_addr7) {
            return s.brand_code;
        }
    }
    return 0U;
}

}  // namespace cellbridge::adapter
