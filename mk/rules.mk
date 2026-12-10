# Toolchain and settings shared by every chip. Included before chip.mk.
SDAS := sdas8051
SDLD := sdld
SDCC := sdcc
PY := python3

export CHIP
BUILD := build/$(CHIP)
OBJ := $(BUILD)/obj
DIAG := $(BUILD)/diagnostics

# $(call objs,name ...) maps module names to object files.
objs = $(addprefix $(OBJ)/,$(addsuffix .rel,$(1)))

# Link the object prerequisites, in order. $(1) is the output, $(2) the flags.
link = $(SDCC) -mmcs51 $(2) -o $(1) $(filter %.rel,$^)

# A change to any of these relinks.
BUILD_FILES := Makefile mk/rules.mk mk/compile.mk $(CHIP_DIR)/chip.mk

.DEFAULT_GOAL := all
