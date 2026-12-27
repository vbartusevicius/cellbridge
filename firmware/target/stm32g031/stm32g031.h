#pragma once
// Minimal STM32G031F8P6 (TSSOP-20) register definitions — Cortex-M0+, no HAL.
// Addresses per RM0444; pin functions per DS12992 Table 12 (TSSOP20 column).
#include <cstdint>

#define REG32(addr) (*reinterpret_cast<volatile uint32_t*>(addr))
#define REG16(addr) (*reinterpret_cast<volatile uint16_t*>(addr))

// RCC (0x40021000)
#define RCC_BASE      0x40021000UL
#define RCC_CR        REG32(RCC_BASE + 0x00)
#define RCC_ICSCR     REG32(RCC_BASE + 0x04)
#define RCC_CFGR      REG32(RCC_BASE + 0x08)
#define RCC_IOPENR    REG32(RCC_BASE + 0x34)
#define RCC_APBENR1   REG32(RCC_BASE + 0x3C)
#define RCC_APBENR2   REG32(RCC_BASE + 0x40)
#define RCC_APBENR1_I2C1EN (1U << 21)
#define RCC_APBENR1_TIM2EN (1U << 0)
#define RCC_APBENR1_USART2EN (1U << 17)
#define RCC_APBENR2_ADCEN  (1U << 20)
#define RCC_APBENR2_SYSCFGEN (1U << 0)
#define RCC_IOPENR_PA (1U << 0)
#define RCC_IOPENR_PB (1U << 1)
#define RCC_IOPENR_PC (1U << 2)
#define RCC_IOPENR_PF (1U << 5)

// GPIOx (base + 0x400 per port): MODER OTYPER OSPEEDR PUPDR IDR ODR BSRR BRR AFR[2]
struct Gpio {
    volatile uint32_t MODER, OTYPER, OSPEEDR, PUPDR, IDR, ODR, BSRR, BRR, LCKR, AFR[2], ASCR;
};
#define GPIOA (reinterpret_cast<Gpio*>(0x50000000UL))
#define GPIOB (reinterpret_cast<Gpio*>(0x50000400UL))
#define GPIOC (reinterpret_cast<Gpio*>(0x50000800UL))

// I2C1 (0x40005400): CR1 CR2 OAR1 OAR2 TIMINGR TIMEOUTR ISR ICR PECR RXDR TXDR
struct I2c {
    volatile uint32_t CR1, CR2, OAR1, OAR2, TIMINGR, TIMEOUTR, ISR, ICR, PECR, RXDR, TXDR;
};
#define I2C1 (reinterpret_cast<I2c*>(0x40005400UL))
#define I2C_ISR_ADDR   (1U << 3)
#define I2C_ISR_RXNE   (1U << 2)
#define I2C_ISR_TXIS   (1U << 1)
#define I2C_ISR_STOPF  (1U << 4)
#define I2C_ISR_NACKF  (1U << 4)  // shared bit pos for TX underrun? (use DIR)
#define I2C_ISR_DIR    (1U << 16)
#define I2C_ISR_ADDCODE (0x7FU << 17)
#define I2C_ICR_ADDRCF (1U << 3)
#define I2C_ICR_STOPCF (1U << 5)
#define I2C_CR1_PE     (1U << 0)
#define I2C_CR1_TXIE   (1U << 1)
#define I2C_CR1_RXIE   (1U << 2)
#define I2C_CR1_ADDRIE (1U << 3)
#define I2C_CR1_STOPIE (1U << 5)
#define I2C_CR1_ERRIE  (1U << 7)

// ADC1 (0x40012400)
struct Adc {
    volatile uint32_t ISR, IER, CR, CFGR1, CFGR2, SMPR, TR, rsvd, CHSELR, DR, rsvd2[4], CCR;
};
#define ADC1 (reinterpret_cast<Adc*>(0x40012400UL))
#define ADC_CR_ADEN    (1U << 0)
#define ADC_CR_ADSTART (1U << 2)
#define ADC_CR_ADCAL   (1U << 31)
#define ADC_ISR_EOC    (1U << 2)
#define ADC_ISR_EOS    (1U << 3)
#define ADC_ISR_CCRDY  (1U << 13)
#define ADC_ISR_ADRDY  (1U << 0)
#define ADC_CCR_TSEN   (1U << 23)
#define ADC_CCR_VREFEN (1U << 22)

// USART2 (0x40004400): CR1 CR2 CR3 BRR GTPR RTOR RQR ISR ICR RDR TDR PRESC
struct Usart {
    volatile uint32_t CR1, CR2, CR3, BRR, GTPR, RTOR, RQR, ISR, ICR, RDR, TDR, PRESC;
};
#define USART2 (reinterpret_cast<Usart*>(0x40004400UL))
#define USART_CR1_UE   (1U << 0)
#define USART_CR1_RE   (1U << 2)
#define USART_CR1_TE   (1U << 3)
#define USART_CR1_RXNEIE (1U << 5)
#define USART_ISR_RXNE (1U << 5)
#define USART_ISR_TXE  (1U << 7)
#define USART_ISR_TC   (1U << 6)

// TIM2 (0x40000000) — 1 ms tick
struct Tim {
    volatile uint32_t CR1, CR2, SMCR, DIER, SR, EGR, CCMR1, CCMR2, CCER,
                    CNT, PSC, ARR, RCR, CCR1, CCR2, CCR3, CCR4;
};
#define TIM2 (reinterpret_cast<Tim*>(0x40000000UL))

// IWDG (0x40003000)
#define IWDG_KR  REG32(0x40003000UL)
#define IWDG_PR  REG32(0x40003004UL)
#define IWDG_RLR REG32(0x40003008UL)
#define IWDG_SR  REG32(0x4000300CUL)

// SysTick
#define SYST_CSR REG32(0xE000E010UL)
#define SYST_RVR REG32(0xE000E014UL)
#define SYST_CVR REG32(0xE000E018UL)

// NVIC
#define NVIC_ISER REG32(0xE000E100UL)
#define NVIC_ICPR REG32(0xE000E280UL)
#define I2C1_IRQn   23U
#define TIM2_IRQn   15U
#define USART2_IRQn 28U

static inline void irq_enable(uint32_t n) { NVIC_ISER = 1U << n; }
static inline void dsb() { __asm volatile("dsb" ::: "memory"); }
static inline void wfi() { __asm volatile("wfi"); }
