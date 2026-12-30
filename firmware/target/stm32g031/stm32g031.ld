/* STM32G031F8P6: 64 KB flash @0x08000000, 8 KB SRAM @0x20000000 */
MEMORY {
    FLASH (rx)  : ORIGIN = 0x08000000, LENGTH = 64K
    RAM   (rwx) : ORIGIN = 0x20000000, LENGTH = 8K
}
_estack = ORIGIN(RAM) + LENGTH(RAM);

SECTIONS {
    .isr_vector : {
        KEEP(*(.isr_vector))
        KEEP(*(.image_header))
    } > FLASH
    .text : {
        *(.text*) *(.rodata*)
        KEEP(*(.init)) KEEP(*(.fini))
        . = ALIGN(4);  /* the start-up code copies .data in words */
        _etext = .;
    } > FLASH
    .data : AT(_etext) {
        _sdata = .;
        *(.data*)
        _edata = .;
    } > RAM
    _sidata = LOADADDR(.data);
    .bss : {
        _sbss = .;
        *(.bss*) *(COMMON)
        _ebss = .;
    } > RAM
    /DISCARD/ : { *(.note*) *(.comment*) *(.ARM.exidx*) *(.eh_frame*) }
}
