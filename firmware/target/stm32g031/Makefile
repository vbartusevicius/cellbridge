# Per-brand adapter images. Produces build/firmware/adapters/<brand>.bin.
# Needs arm-none-eabi-g++ (docker fw service or local toolchain).
#
# Single source of truth for fw_version: scripts/adapter_versions.py parses
# firmware/adapter/Brands.hpp and emits VER_<brand>=0xNNNN. Never hand-edit a
# second version table here — bump the version in Brands.hpp and re-run.
CROSS   ?= arm-none-eabi-
CXX     := $(CROSS)g++
OBJCOPY := $(CROSS)objcopy
PYTHON3 ?= python3

CXXFLAGS := -mcpu=cortex-m0plus -mthumb -Os -std=c++17 \
    -ffunction-sections -fdata-sections -fno-exceptions -fno-rtti \
    -fno-use-cxa-atexit -fno-threadsafe-statics \
    -Wall -Wextra -Wpedantic -Werror \
    -DSTM32G031xx -I../.. -I. -isystem ../../third_party/cmsis
LDFLAGS  := -mcpu=cortex-m0plus -mthumb -nostdlib \
    -T stm32g031.ld -Wl,--gc-sections -Wl,-Map=$(OUT)/$*.map -lgcc

OUT  := ../../../build/firmware/adapters
BRANDS := makita milwaukee hikoki dewalt xgt

# Source-hash staleness guard: every .bin ships a <brand>.srchash sidecar with
# the sha256 of ALL adapter inputs. scripts/gen_adapter_manifest.py recomputes
# it and refuses a manifest built from stale images.
SRC_DEPS := $(sort $(wildcard ../../adapter/*.cpp ../../adapter/*.hpp) \
             $(wildcard *.cpp *.h *.ld) Makefile)
SRC_HASH := $(shell cat $(SRC_DEPS) | sha256sum | cut -c1-64)
SRCHASH_DEPS := $(OUT)/.srchash.$(SRC_HASH)

# fw_version per brand, derived from Brands.hpp (single source of truth).
# adapter_versions.py prints "VER_<brand>=0xNNNN" lines; $(eval) makes them
# make variables. Never hand-maintain a second version table here.
ADAPTER_VERSIONS := $(shell $(PYTHON3) ../../../scripts/adapter_versions.py)
$(foreach line,$(ADAPTER_VERSIONS),$(eval $(line)))

all: $(addprefix $(OUT)/,$(addsuffix .bin,$(BRANDS))) $(SRCHASH_DEPS)

 $(OUT)/%.elf: main.cpp hal_stm32.cpp startup.cpp runtime.cpp ../../adapter/AdapterCore.cpp ../../adapter/I2cMailbox.cpp ../../adapter/OneWire.cpp ../../adapter/SoftUart.cpp ../../adapter/SerialLink.cpp ../../adapter/SerialBrands.cpp | $(OUT)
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

# Brand index/code are positional and stable (strap table order in Brands.hpp).
IDX_makita=0
CODE_makita=1
IDX_milwaukee=1
CODE_milwaukee=2
IDX_hikoki=2
CODE_hikoki=3
IDX_dewalt=3
CODE_dewalt=4
IDX_xgt=4
CODE_xgt=6

clean:
	rm -rf $(OUT)
.PRECIOUS: $(OUT)/%.elf
.PHONY: all clean
