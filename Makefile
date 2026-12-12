# Firmware build entry point. Select a chip with CHIP=<name>; each chip is a
# directory under chips/ that provides a chip.mk.
CHIP ?= rtl8188f
VERSION := 1.0.0
CHIP_DIR := chips/$(CHIP)

ifeq ($(wildcard $(CHIP_DIR)/chip.mk),)
$(error Unknown CHIP '$(CHIP)'. Available: $(patsubst chips/%/chip.mk,%,$(wildcard chips/*/chip.mk)))
endif

include mk/rules.mk
include $(CHIP_DIR)/chip.mk
include mk/compile.mk

# build/qual holds hardware qualification results, which take hours to produce.
clean:
	if [ -d build ]; then find build -mindepth 1 -maxdepth 1 ! -name qual -exec rm -rf {} +; fi

.PHONY: clean
.DELETE_ON_ERROR:
