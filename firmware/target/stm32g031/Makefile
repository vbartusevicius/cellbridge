# Per-brand adapter images. Produces build/firmware/adapters/<brand>.bin.
# Needs arm-none-eabi-g++ (docker fw service or local toolchain).
CROSS   ?= arm-none-eabi-
CXX     := $(CROSS)g++
OBJCOPY := $(CROSS)objcopy

CXXFLAGS := -mcpu=cortex-m0plus -mthumb -Os -std=c++17 \
    -ffunction-sections -fdata-sections -fno-exceptions -fno-rtti \
    -fno-use-cxa-atexit -fno-threadsafe-statics \
    -Wall -Wextra -Wpedantic -Werror \
    -I../.. -I.
LDFLAGS  := -mcpu=cortex-m0plus -mthumb -nostdlib \
    -T stm32g031.ld -Wl,--gc-sections -Wl,-Map=$(OUT)/$*.map -lgcc

OUT  := ../../../build/firmware/adapters
BRANDS := makita milwaukee hikoki dewalt dyson

# Source-hash staleness guard: every .bin ships a <brand>.srchash sidecar with
# the sha256 of ALL adapter inputs. scripts/gen_adapter_manifest.py recomputes
# it and refuses a manifest built from stale images.
SRC_DEPS := $(sort $(wildcard ../../adapter/*.cpp ../../adapter/*.hpp) \
             $(wildcard *.cpp *.h *.ld) Makefile)
SRC_HASH := $(shell cat $(SRC_DEPS) | sha256sum | cut -c1-64)
SRCHASH_DEPS := $(OUT)/.srchash.$(SRC_HASH)

all: $(addprefix $(OUT)/,$(addsuffix .bin,$(BRANDS))) $(SRCHASH_DEPS)

 $(OUT)/%.elf: main.cpp hal_stm32.cpp startup.cpp runtime.cpp ../../adapter/AdapterCore.cpp | $(OUT)
	$(CXX) $(CXXFLAGS) -DADAPTER_BRAND=$(IDX_$*) -DADAPTER_BRAND_CODE=$(CODE_$*) \
	    -DADAPTER_FW_VERSION=$(VER_$*) $^ -o $@ $(LDFLAGS)

$(OUT)/%.bin: $(OUT)/%.elf
	$(OBJCOPY) -O binary $< $@
	@echo $(SRC_HASH) > $(OUT)/$*.srchash

$(OUT)/.srchash.$(SRC_HASH): $(SRC_DEPS) | $(OUT)
	@rm -f $(OUT)/.srchash.*
	@echo $(SRC_HASH) > $@

$(OUT):
	mkdir -p $(OUT)

IDX_makita=0
CODE_makita=1
VER_makita=0x0100
IDX_milwaukee=1
CODE_milwaukee=2
VER_milwaukee=0x0101
IDX_hikoki=2
CODE_hikoki=3
VER_hikoki=0x0100
IDX_dewalt=3
CODE_dewalt=4
VER_dewalt=0x0101
IDX_dyson=4
CODE_dyson=7
VER_dyson=0x0101

clean:
	rm -rf $(OUT)
.PRECIOUS: $(OUT)/%.elf
.PHONY: all clean
