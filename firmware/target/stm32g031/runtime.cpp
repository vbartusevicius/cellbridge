// Minimal freestanding C/C++ runtime for the adapter image (nostdlib):
// memcpy/memset/memcmp, atexit no-op (no exit path), operator delete no-op.
#include <cstddef>
#include <cstdint>

extern "C" void* memcpy(void* d, const void* s, std::size_t n) {
    auto* dd = static_cast<uint8_t*>(d);
    const auto* ss = static_cast<const uint8_t*>(s);
    for (std::size_t i = 0; i < n; ++i) { dd[i] = ss[i]; }
    return d;
}
extern "C" void* memset(void* d, int c, std::size_t n) {
    auto* dd = static_cast<uint8_t*>(d);
    for (std::size_t i = 0; i < n; ++i) { dd[i] = static_cast<uint8_t>(c); }
    return d;
}
extern "C" int memcmp(const void* a, const void* b, std::size_t n) {
    const auto* aa = static_cast<const uint8_t*>(a);
    const auto* bb = static_cast<const uint8_t*>(b);
    for (std::size_t i = 0; i < n; ++i) {
        if (aa[i] != bb[i]) { return aa[i] < bb[i] ? -1 : 1; }
    }
    return 0;
}
extern "C" int atexit(void (*)(void*), void*, void*) { return 0; }
extern "C" int __cxa_atexit(void (*)(void*), void*, void*) { return 0; }
extern "C" void __cxa_pure_virtual() { for (;;) { } }

void operator delete(void*) noexcept {}
void operator delete(void*, unsigned int) noexcept {}
