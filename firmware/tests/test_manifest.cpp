// Manifest/brand-table integrity tests. Validates the single source of truth
// (Brands.hpp + AdapterManifest) that both the STM32 images and the embedded
// base-image table are generated from.
#include "../adapter/AdapterManifest.hpp"
#include "../adapter/Brands.hpp"

#include <cstdio>
#include <cstring>

namespace {

using namespace cellbridge::adapter;

int failures = 0;
#define CHECK(cond) do { if (!(cond)) { std::printf("FAIL %s:%d %s\n", __FILE__, __LINE__, #cond); ++failures; } } while (0)

uint32_t crc32_ieee(const uint8_t* d, std::size_t n) {
    uint32_t c = 0xFFFFFFFFU;
    for (std::size_t i = 0; i < n; ++i) {
        c ^= d[i];
        for (int b = 0; b < 8; ++b) { c = (c >> 1U) ^ (0xEDB88320U & (0U - (c & 1U))); }
    }
    return ~c;
}

void testBrandCoverage() {
    CHECK(kBrandCount == kExpectedImageCount);
    // Every strap maps to a real brand; brand codes unique.
    for (const auto& s : kStrapTable) {
        const BrandConfig* b = findBrand(s.brand_code);
        CHECK(b != nullptr);
        CHECK(b->fw_version != 0U);
        CHECK(b->adc_den != 0U);
    }
    for (std::size_t i = 0; i < kBrandCount; ++i) {
        for (std::size_t j = i + 1; j < kBrandCount; ++j) {
            CHECK(kBrands[i].brand_code != kBrands[j].brand_code);
        }
    }
    // Boost-only-if-capable consistency.
    for (const auto& b : kBrands) {
        if (b.boost_target_mv == 0U) { CHECK((b.capabilities & cap::kLocalHvBoost) == 0U); }
        if (b.cell_tap_count == 0U) { CHECK((b.capabilities & cap::kExternalCellTap) == 0U); }
        CHECK(b.cell_tap_count <= 6U);
        CHECK(b.max_pack_mv <= 62000U || b.brand_code != brand::kDewaltFlexVolt);
    }
}

void testEmbeddedTable() {
    // Runs against the generated table when linked; placeholder link uses the
    // test stub in generated_test_stub.cpp (same contract as the real one).
    CHECK(kEmbeddedImageCount == kExpectedImageCount);
    for (std::size_t i = 0; i < kEmbeddedImageCount; ++i) {
        const EmbeddedImage& e = kEmbeddedImages[i];
        const BrandConfig* b = findBrand(e.brand_code);
        CHECK(b != nullptr);
        CHECK(e.fw_version == b->fw_version);   // manifest version == brand table
        CHECK(e.size > 0U && e.size < kMaxAdapterImageBytes);
        CHECK(e.bytes != nullptr);
        CHECK(crc32_ieee(e.bytes, e.size) == e.crc32);
        CHECK(strapBrandCode(e.strap_addr) == e.brand_code);
    }
}

}  // namespace

int main() {
    testBrandCoverage();
    testEmbeddedTable();
    if (failures == 0) { std::printf("test_manifest: ALL PASS\n"); }
    return failures == 0 ? 0 : 1;
}
