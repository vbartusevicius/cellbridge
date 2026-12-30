#pragma once

// Single source of truth for adapter brand configs + firmware versions.
// scripts/gen_adapter_manifest.py parses this table to build manifest.json;
// the target build picks one row via -DADAPTER_BRAND=brand::*.

#include "AdapterCore.hpp"

namespace cellbridge::adapter {

// EEPROM address-strap -> brand code (dock I2C: M24C02 at 0x50..0x55; 0x56 is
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
    {0x55U, brand::kXgt40V},
};
constexpr uint8_t kRomBootloaderAddr = 0x56U;  // AN2606 §47.1 (PB6/PB7, 0b1010110x)

// fw_version: single source of truth — scripts/gen_adapter_manifest.py parses
// this table for the manifest, and firmware/target/stm32g031/Makefile derives
// its VER_<brand> macros from here (see scripts/adapter_versions.py). Never
// hand-maintain a second version table in the Makefile.
// vendor_line: 0 = none, 1 = 1-Wire, 2 = UART.
constexpr BrandConfig kBrands[] = {
    // Makita LXT 18V: 1-Wire data through 4.7k to 3.3 V, enable contact high during an exchange
    {brand::kMakitaLxt,      1U, 0x0101U, cap::kOneWire,         21000U, 0U, 0U,   1U,  1U, 1U},
    // Milwaukee M18: serial data at pack voltage, into the pack on J2, out of it on J1
    {brand::kMilwaukeeM18,   2U, 0x0102U, cap::kHvUart,          21000U, 0U, 0U,   1U,  1U, 2U},
    // HiKOKI 18 V / MultiVolt: pack voltage only. The board has a serial line, but no code uses it yet
    {brand::kHikokiMultiVolt,2U, 0x0102U, 0U,                    43000U, 0U, 0U,   1U,  1U, 0U},
    // DeWalt 20 V MAX: C1-C4 taps 200k/27k with bleed. A FlexVolt pack stays in its 20 V state on this adapter
    {brand::kDewaltFlexVolt, 2U, 0x0102U, cap::kExternalCellTap, 21000U, 4U, 4U, 227U, 27U, 0U},
    // Makita XGT 40 V max: pack voltage only. The board has the serial line TR, but no code uses it yet
    {brand::kXgt40V,         1U, 0x0100U, 0U,                    43000U, 0U, 0U,   1U,  1U, 0U},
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
