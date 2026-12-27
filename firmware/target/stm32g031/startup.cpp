// Minimal Cortex-M0+ startup for STM32G031F8P6: vector table, .data copy,
// .bss zero, image identity header at a fixed flash offset (read by the
// base's flash-verify + by the app for self-report).
#include <cstdint>

extern "C" {
extern uint32_t _sidata, _sdata, _edata, _sbss, _ebss, _estack;
void Reset_Handler();
void Default_Handler();
void Tim2_Irq();
void I2c1_Irq();
void Usart2_Irq();
void app_main();
}

// Image header the base can locate inside the .bin (magic 'CBFW').
struct ImageHeader {
    uint32_t magic;       // 'CBFW'
    uint32_t brand;
    uint32_t fw_version;
    uint32_t image_size;  // patched post-link is unnecessary: base only needs magic+brand+ver
};
#ifndef ADAPTER_BRAND_CODE
#define ADAPTER_BRAND_CODE 0
#endif
#ifndef ADAPTER_FW_VERSION
#define ADAPTER_FW_VERSION 0x0100
#endif

#ifdef __arm__
__attribute__((used, section(".image_header")))
#else
__attribute__((used))
#endif
const ImageHeader kImageHeader = {
    0x57464243U,  // 'CBFW' little-endian ('C','B','F','W')
    ADAPTER_BRAND_CODE,
    ADAPTER_FW_VERSION,
    0U,
};

#ifdef __arm__
__attribute__((used, section(".isr_vector")))
#else
__attribute__((used))
#endif
const void* kVectors[] = {
    &_estack,
    reinterpret_cast<void*>(Reset_Handler),
    reinterpret_cast<void*>(Default_Handler),  // NMI
    reinterpret_cast<void*>(Default_Handler),  // HardFault
    nullptr, nullptr, nullptr, nullptr, nullptr, nullptr, nullptr,
    reinterpret_cast<void*>(Default_Handler),  // SVC
    nullptr, nullptr,
    reinterpret_cast<void*>(Default_Handler),  // PendSV
    reinterpret_cast<void*>(Default_Handler),  // SysTick (unused)
    // IRQ0.. : only the ones we use need real handlers
    reinterpret_cast<void*>(Default_Handler),  // 0 WWDG
    reinterpret_cast<void*>(Default_Handler),  // 1 PVD
    reinterpret_cast<void*>(Default_Handler),  // 2 RTC
    reinterpret_cast<void*>(Default_Handler),  // 3 FLASH
    reinterpret_cast<void*>(Default_Handler),  // 4 RCC
    reinterpret_cast<void*>(Default_Handler),  // 5 EXTI0_1
    reinterpret_cast<void*>(Default_Handler),  // 6 EXTI2_3
    reinterpret_cast<void*>(Default_Handler),  // 7 EXTI4_15
    reinterpret_cast<void*>(Default_Handler),  // 8
    reinterpret_cast<void*>(Default_Handler),  // 9 DMA1_CH1
    reinterpret_cast<void*>(Default_Handler),  // 10 DMA1_CH2_3
    reinterpret_cast<void*>(Default_Handler),  // 11 DMA1_CH4_7
    reinterpret_cast<void*>(Default_Handler),  // 12 ADC_COMP
    reinterpret_cast<void*>(Default_Handler),  // 13 TIM1_BRK_UP_TRG
    reinterpret_cast<void*>(Default_Handler),  // 14 TIM1_CC
    reinterpret_cast<void*>(Tim2_Irq),         // 15 TIM2
    reinterpret_cast<void*>(Default_Handler),  // 16 TIM3
    reinterpret_cast<void*>(Default_Handler),  // 17 TIM6
    reinterpret_cast<void*>(Default_Handler),  // 18 TIM7
    reinterpret_cast<void*>(Default_Handler),  // 19 TIM14
    reinterpret_cast<void*>(Default_Handler),  // 20 TIM15
    reinterpret_cast<void*>(Default_Handler),  // 21 TIM16
    reinterpret_cast<void*>(Default_Handler),  // 22 TIM17
    reinterpret_cast<void*>(I2c1_Irq),         // 23 I2C1
    reinterpret_cast<void*>(Default_Handler),  // 24 I2C2
    reinterpret_cast<void*>(Default_Handler),  // 25 SPI1
    reinterpret_cast<void*>(Default_Handler),  // 26 SPI2
    reinterpret_cast<void*>(Default_Handler),  // 27 USART1
    reinterpret_cast<void*>(Usart2_Irq),       // 28 USART2
    reinterpret_cast<void*>(Default_Handler),  // 29 USART3_4_LP
    reinterpret_cast<void*>(Default_Handler),  // 30
    reinterpret_cast<void*>(Default_Handler),  // 31
};

extern "C" __attribute__((noreturn)) void Reset_Handler() {
    uint32_t* dst = &_sdata;
    const uint32_t* src = &_sidata;
    while (dst < &_edata) { *dst++ = *src++; }
    for (dst = &_sbss; dst < &_ebss;) { *dst++ = 0; }
    app_main();
    for (;;) { }
}

extern "C" void Default_Handler() {
    // Unknown IRQ/fault: disable outputs by resetting via IWDG timeout —
    // never spin silently with power stages armed. Force immediate reset.
    *reinterpret_cast<volatile uint32_t*>(0xE000ED0CUL) = 0x05FA0004U;  // SYSRESETREQ
    for (;;) { }
}
