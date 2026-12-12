# RTL8188F family: RTL8188FU (USB) and RTL8189FS (SDIO) load the same image.

CODE_BASE := 0x8000
SRC_CFLAGS := -mmcs51 --std-sdcc11 --model-small --code-loc 0x8060
# The ROM's fixed rate tables occupy CODE through 0x8386.
STATION_CODE_LOC := 0x8390

SRC_DIRS := $(addprefix $(CHIP_DIR)/src/,boot kernel rom irq h2c power beacon rate station wowlan) \
	$(CHIP_DIR)/diag common/src
INCLUDE_DIRS := $(CHIP_DIR)/include common/include
HEADERS := $(wildcard $(addsuffix /*.h,$(INCLUDE_DIRS) $(SRC_DIRS)))
SRC_CFLAGS += $(addprefix -I,$(INCLUDE_DIRS))
ASFLAGS := -I$(CHIP_DIR)/include -Icommon/include
ASM_INCLUDES := $(wildcard $(CHIP_DIR)/include/*.inc common/include/*.inc)
CHIP_TOOLS := $(CHIP_DIR)/tools

RTL8188F_FIXTURES ?= $(CURDIR)/fixtures/local
export RTL8188F_FIXTURES
empty :=
space := $(empty) $(empty)
STOCK := $(subst $(space),\$(space),$(RTL8188F_FIXTURES)/rtl8188fufw.bin)

# Outputs
STATION_IMAGE := $(BUILD)/rtlwifi/rtl8188fufw.bin
STATION_POWER_IMAGE := $(BUILD)/usb-power/rtlwifi/rtl8188fufw.bin
STATION_WOWLAN_IMAGE := $(BUILD)/wowlan/rtlwifi/rtl8188fufw_wowlan.bin
STATION_LINK := $(BUILD)/station_firmware.ihx
STATION_POWER_LINK := $(BUILD)/usb-power/station_firmware.ihx
STATION_WOWLAN_LINK := $(BUILD)/wowlan/station_firmware.ihx
SOURCE_BOOT := $(BUILD)/rtl8188f-source-boot.bin
SOURCE_BOOT_LINK := $(BUILD)/source_boot.ihx
SLICE := $(DIAG)/emulator_slice.bin
PROBE := $(DIAG)/irq_pair_probe.bin
HYBRID := $(DIAG)/irq_pair_hybrid.bin
RESET_HYBRID := $(DIAG)/reset_hybrid.bin
MAILBOX_HYBRID := $(DIAG)/mailbox_hybrid.bin
MEDIA_QUALIFICATION := $(BUILD)/stock-backed/media-qualification.bin
DRIVER_IMAGE := $(BUILD)/stock-backed/rtlwifi/rtl8188fufw.bin
STANDALONE := romdump heartbeat
STANDALONE_BINS := $(STANDALONE:%=$(DIAG)/%.bin)

# Module lists. Link order determines code layout, so append with care.
POWER_MODULES := \
	power_transition \
	power_transition_entry \
	power_callbacks \
	power_mode \
	power_mode_entry

MAILBOX_MODULES := \
	h2c_source \
	h2c_source_routes \
	h2c_entry \
	mailbox_callbacks \
	media_status \
	media_entry \
	rate_config \
	rate_entry \
	h2c_parameters \
	rom_calls \
	runtime_rom_calls \
	$(POWER_MODULES)

IRQ_MODULES := \
	vectors \
	isr \
	isr_entry \
	irq_state \
	tx_report_irq \
	rate_feedback_irq \
	rate_adaptation_entry \
	rate_reports_entry \
	beacon_timer_irq \
	beacon_window_irq \
	beacon_event_irq \
	power_state_irq \
	station_power_irq_entry \
	media_power \
	missed_beacon \
	template_program \
	template_radio \
	template_service \
	template_window \
	station_defaults \
	station_defaults_entry \
	station_callbacks

STATION_MODULES := \
	init_table \
	reset_entry \
	station_boot \
	startup \
	boot_config \
	task_context \
	task_signal \
	scheduler \
	adapter_startup \
	station_rate_tables \
	efuse_report \
	efuse_report_entry \
	analog_startup \
	host_worker \
	maintenance_worker \
	idle_transition \
	periodic_diagnostics \
	periodic_entry \
	radio_diagnostics \
	rate_reports \
	rate_adaptation \
	$(IRQ_MODULES) \
	$(MAILBOX_MODULES)

# The WoWLAN image. It sends too little to adapt its rate, and the driver
# never enables beacon templates. Modules in the second list are compiled with
# FW_PROFILE_WOWLAN.
WOWLAN_MODULES := \
	init_table \
	reset_entry \
	station_boot \
	startup \
	task_context \
	task_signal \
	scheduler \
	adapter_startup \
	station_rate_tables \
	efuse_report \
	efuse_report_entry \
	analog_startup \
	periodic_diagnostics \
	periodic_entry \
	rate_reports_entry \
	vectors \
	isr_entry \
	irq_state \
	station_power_irq_entry \
	media_power \
	missed_beacon \
	station_defaults \
	station_defaults_entry \
	station_callbacks \
	h2c_source \
	h2c_entry \
	mailbox_callbacks \
	media_status \
	media_entry \
	h2c_parameters \
	rom_calls \
	runtime_rom_calls \
	$(POWER_MODULES) \
	power_host_entry \
	wowlan_entry

WOWLAN_PROFILE_MODULES := \
	boot_config \
	host_worker \
	maintenance_worker \
	isr \
	beacon_timer_irq \
	beacon_event_irq \
	beacon_window_irq \
	idle_transition \
	power_state_irq \
	h2c_source_routes \
	wowlan_command \
	wowlan_arm \
	wowlan_wake \
	wowlan_receive \
	wowlan_key

# SDCC optimizer passes that make these files larger with SDCC 4.5.0. Switching
# them off changes code size only. Re-measure after editing one of these files.
$(call objs,rate_config efuse_report rate_reports): SRC_CFLAGS += --nogcse
$(call objs,init_table): SRC_CFLAGS += --noinduction
$(call objs,rate_adaptation): SRC_CFLAGS += --nogcse --noinvariant
$(call objs,template_program): SRC_CFLAGS += --nogcse --noinvariant --noinduction

all: $(STANDALONE_BINS) source-boot station-image
source-boot: $(SOURCE_BOOT)
station-image: $(STATION_IMAGE)
station-power-image: $(STATION_POWER_IMAGE)
station-wowlan-image: $(STATION_WOWLAN_IMAGE)
driver-image: $(DRIVER_IMAGE)
slice: $(SLICE)
probe: $(PROBE)
hybrid: $(HYBRID)
reset-hybrid: $(RESET_HYBRID)
mailbox-hybrid: $(MAILBOX_HYBRID)
media-qualification: $(MEDIA_QUALIFICATION)

# --- Station firmware -------------------------------------------------------

IMAGE_DEPS := tools/firmware_image.py tools/ihxbin.py tools/chip_config.py tools/paths.py $(CHIP_DIR)/chip.py
PACK_DEPS := tools/pack_station_image.py $(IMAGE_DEPS)

$(STATION_LINK) $(STATION_LINK:.ihx=.map) &: $(call objs,$(STATION_MODULES)) $(BUILD_FILES)
	@mkdir -p "$(@D)"
	$(call link,$(STATION_LINK),--code-loc $(STATION_CODE_LOC) --xram-loc 0x0000)

$(STATION_IMAGE): $(STATION_LINK) $(PACK_DEPS)
	@mkdir -p "$(@D)"
	$(PY) tools/pack_station_image.py $< $@

# The power-save profile (version 5.2) swaps in its own mailbox routes.
POWER_PROFILE_OBJS := $(subst $(OBJ)/h2c_source_routes.rel,$(BUILD)/usb-power/h2c_source_routes.rel,$(call objs,$(STATION_MODULES))) $(call objs,power_host_entry)

$(BUILD)/usb-power/h2c_source_routes.rel: h2c_source_routes.c $(HEADERS) $(BUILD_FILES)
	@mkdir -p "$(@D)"
	$(SDCC) $(SRC_CFLAGS) --opt-code-size -DFW_PROFILE_POWER_SAVE -c -o $@ $<

$(STATION_POWER_LINK) $(STATION_POWER_LINK:.ihx=.map) &: $(POWER_PROFILE_OBJS) $(BUILD_FILES)
	@mkdir -p "$(@D)"
	$(call link,$(STATION_POWER_LINK),--code-loc $(STATION_CODE_LOC) --xram-loc 0x0000)

$(STATION_POWER_IMAGE): $(STATION_POWER_LINK) $(PACK_DEPS)
	@mkdir -p "$(@D)"
	$(PY) tools/pack_station_image.py $< $@ --subversion 2

# The Wake on WLAN image (version 5.3), which the driver loads to suspend.
WOWLAN_OBJS := $(call objs,$(WOWLAN_MODULES)) $(WOWLAN_PROFILE_MODULES:%=$(BUILD)/wowlan/obj/%.rel)

$(BUILD)/wowlan/obj/%.rel: %.c $(HEADERS) $(BUILD_FILES)
	@mkdir -p "$(@D)"
	$(SDCC) $(SRC_CFLAGS) -DFW_PROFILE_WOWLAN -c -o $@ $<

$(STATION_WOWLAN_LINK) $(STATION_WOWLAN_LINK:.ihx=.map) &: $(WOWLAN_OBJS) $(BUILD_FILES)
	@mkdir -p "$(@D)"
	$(call link,$(STATION_WOWLAN_LINK),--code-loc $(STATION_CODE_LOC) --xram-loc 0x0000)

$(STATION_WOWLAN_IMAGE): $(STATION_WOWLAN_LINK) $(PACK_DEPS)
	@mkdir -p "$(@D)"
	$(PY) tools/pack_station_image.py $< $@ --subversion 3 --wowlan

# h2c.c builds twice: calling the source handlers, or the stock ones.
$(OBJ)/h2c_source.rel: h2c.c $(HEADERS)
	@mkdir -p "$(@D)"
	$(SDCC) $(SRC_CFLAGS) -c -o $@ $<

$(OBJ)/h2c.rel: h2c.c $(HEADERS)
	@mkdir -p "$(@D)"
	$(SDCC) $(SRC_CFLAGS) -DRTL8188F_STOCK_ROUTES -c -o $@ $<

# --- Source boot and standalone diagnostics --------------------------------

SOURCE_BOOT_MODULES := init_table startup_vectors reset_entry startup_entry startup boot_config rom_calls task_context task_signal

$(SOURCE_BOOT_LINK) $(SOURCE_BOOT_LINK:.ihx=.map) &: $(call objs,$(SOURCE_BOOT_MODULES)) $(BUILD_FILES)
	@mkdir -p "$(@D)"
	$(call link,$(SOURCE_BOOT_LINK),--code-loc 0x8060 --xram-loc 0x0000)

$(SOURCE_BOOT): $(SOURCE_BOOT_LINK) $(SOURCE_BOOT_LINK:.ihx=.map) tools/ihxbin.py
	$(PY) tools/ihxbin.py $< $@ $(CODE_BASE)

$(STANDALONE:%=$(DIAG)/%.ihx): $(DIAG)/%.ihx: $(OBJ)/%.rel
	@mkdir -p "$(@D)"
	$(SDLD) -i "$@" "$<"

.SECONDARY: $(STANDALONE:%=$(DIAG)/%.ihx) $(call objs,$(STANDALONE))

# --- Test links and stock-backed hybrids -----------------------------------

SLICE_MODULES := init_table reset_entry startup_entry startup boot_config leaves rom_calls scheduler task_context task_signal h2c h2c_entry stubs periodic_diagnostics runtime_rom_calls h2c_parameters media_status media_entry $(POWER_MODULES) $(IRQ_MODULES)

$(DIAG)/firmware.ihx: $(call objs,$(SLICE_MODULES)) $(BUILD_FILES)
	@mkdir -p "$(@D)"
	$(call link,$@,--code-loc 0x8500 --xram-loc 0x0000)

$(SLICE): $(DIAG)/firmware.ihx
	$(PY) tools/ihxbin.py $< $@ $(CODE_BASE)

$(DIAG)/irq_pair.ihx: $(call objs,irq_state)
	@mkdir -p "$(@D)"
	$(call link,$@,--code-loc 0xd200)

$(DIAG)/irq_pair_probe.ihx: $(call objs,irq_pair_probe irq_state)
	@mkdir -p "$(@D)"
	$(call link,$@,--code-loc 0xd200)

$(DIAG)/reset_overlay.ihx $(DIAG)/reset_overlay.map &: $(call objs,init_table reset_entry boot_config reset_overlay_target)
	@mkdir -p "$(@D)"
	$(call link,$(DIAG)/reset_overlay.ihx,--code-loc 0xd220)

$(DIAG)/h2c_overlay.ihx $(DIAG)/h2c_overlay.map &: $(call objs,h2c h2c_entry)
	@mkdir -p "$(@D)"
	$(call link,$(DIAG)/h2c_overlay.ihx,--code-loc 0xd500)

$(BUILD)/media_status.ihx $(BUILD)/media_status.map &: $(call objs,media_status media_entry rom_calls runtime_rom_calls)
	@mkdir -p "$(@D)"
	$(call link,$(BUILD)/media_status.ihx,--code-loc 0xe800)

$(BUILD)/rate_config.ihx $(BUILD)/rate_config.map &: $(call objs,rate_config rate_entry h2c_parameters)
	@mkdir -p "$(@D)"
	$(call link,$(BUILD)/rate_config.ihx,--code-loc 0xed00)

TASK_CONTEXT_MODULES := host_worker maintenance_worker idle_transition analog_startup adapter_startup station_defaults station_defaults_entry periodic_diagnostics power_mode periodic_entry power_mode_entry h2c_parameters task_signal task_context rom_calls runtime_rom_calls task_context_fixture

$(BUILD)/task_context.ihx $(BUILD)/task_context.map &: $(call objs,$(TASK_CONTEXT_MODULES))
	@mkdir -p "$(@D)"
	$(call link,$(BUILD)/task_context.ihx,--code-loc 0xe000)

$(BUILD)/mailbox_source.ihx: $(call objs,$(MAILBOX_MODULES))
	@mkdir -p "$(@D)"
	$(call link,$@,--code-loc 0x8180)

$(BUILD)/station_boot.ihx $(BUILD)/station_boot.map &: $(STATION_LINK) $(STATION_LINK:.ihx=.map)
	cp $(STATION_LINK) $(BUILD)/station_boot.ihx
	cp $(STATION_LINK:.ihx=.map) $(BUILD)/station_boot.map

$(STOCK):
	@echo "Missing $@. See docs/rtl8188f/power-qualification.md for reference inputs." >&2
	@false

HYBRID_TOOL = $(PY) $(CHIP_TOOLS)/stock_hybrid.py "$${RTL8188F_FIXTURES}/rtl8188fufw.bin" $(DIAG)/irq_pair.ihx $@
HYBRID_DEPS := $(STOCK) $(DIAG)/irq_pair.ihx $(CHIP_TOOLS)/stock_hybrid.py $(IMAGE_DEPS)
RESET_ARGS := --reset $(DIAG)/reset_overlay.ihx
RESET_DEPS := $(DIAG)/reset_overlay.ihx $(DIAG)/reset_overlay.map
H2C_ARGS := --h2c $(DIAG)/h2c_overlay.ihx
H2C_DEPS := $(DIAG)/h2c_overlay.ihx $(DIAG)/h2c_overlay.map

$(HYBRID): $(HYBRID_DEPS)
	$(HYBRID_TOOL)

$(RESET_HYBRID): $(HYBRID_DEPS) $(RESET_DEPS)
	$(HYBRID_TOOL) $(RESET_ARGS)

$(MAILBOX_HYBRID): $(HYBRID_DEPS) $(RESET_DEPS) $(H2C_DEPS)
	$(HYBRID_TOOL) $(RESET_ARGS) $(H2C_ARGS)

$(MEDIA_QUALIFICATION): $(HYBRID_DEPS) $(RESET_DEPS) $(H2C_DEPS) $(BUILD)/media_status.ihx $(BUILD)/media_status.map
	@mkdir -p "$(@D)"
	$(HYBRID_TOOL) $(RESET_ARGS) $(H2C_ARGS) --media $(BUILD)/media_status.ihx

$(DRIVER_IMAGE): $(MAILBOX_HYBRID)
	@mkdir -p "$(@D)"
	cp "$<" "$@"

# --- Checks -----------------------------------------------------------------

# REF=<commit> builds that commit in a worktree for size and behaviour comparisons.
REFERENCE_TREE := build/reference/$(CHIP)
REFERENCE_BUILD := $(REFERENCE_TREE)/build/$(CHIP)

reference-build:
	@test -n "$(REF)" || { echo "Set REF=<commit>" >&2; false; }
	-git worktree remove --force $(REFERENCE_TREE) 2>/dev/null
	git worktree prune
	git worktree add --quiet --detach $(REFERENCE_TREE) $(REF)
	$(MAKE) -C $(REFERENCE_TREE) CHIP=$(CHIP) station-image station-power-image >/dev/null

check-equivalence: station-image station-power-image reference-build $(BUILD)/station_boot.ihx $(BUILD)/station_boot.map $(BUILD)/rate_config.ihx $(BUILD)/rate_config.map $(BUILD)/media_status.ihx $(BUILD)/media_status.map $(BUILD)/mailbox_source.ihx mailbox-hybrid
	$(PY) $(CHIP_TOOLS)/check_equivalence.py --reference $(REFERENCE_BUILD) $(EQUIVALENCE_ARGS)

size: all station-power-image station-wowlan-image $(if $(REF),reference-build)
	$(PY) tools/size_report.py $(if $(REF),--reference $(REFERENCE_BUILD))

check-source: all station-power-image station-wowlan-image
	$(PY) tools/size_report.py --modules 0
	$(PY) tools/test_sim8051.py
	$(PY) $(CHIP_TOOLS)/check_images.py

CHECKS := reset_vector slice irq_pair h2c source_boot task_context power_transition power_mailboxes radio_diagnostics efuse_report rate_reports station_interrupts

check: check-source check-wowlan slice hybrid reset-hybrid mailbox-hybrid probe \
	$(addprefix $(BUILD)/,task_context.ihx task_context.map media_status.ihx media_status.map rate_config.ihx rate_config.map mailbox_source.ihx station_boot.ihx station_boot.map)
	set -e; for name in $(CHECKS); do echo "check_$$name"; $(PY) $(CHIP_TOOLS)/check_$$name.py; done

check-wowlan: station-wowlan-image
	$(PY) $(CHIP_TOOLS)/check_wowlan.py

# Fails if a change to the source or build altered a shipped image. The hashes
# are specific to the SDCC version named in golden.sha256.
check-hashes: all station-power-image station-wowlan-image
	cd $(BUILD) && sha256sum --check $(CURDIR)/$(CHIP_DIR)/golden.sha256

# The images to publish, once check-hashes has shown that they are the tested ones.
RELEASE_NAME := open-rtl8188-fw-$(VERSION)
RELEASE_DIR := build/release/$(RELEASE_NAME)
RELEASE_DATE ?= $(shell git log -1 --format=%ct 2>/dev/null || echo 0)

release: check-hashes check-source
	rm -rf $(RELEASE_DIR) $(RELEASE_DIR).tar.gz
	mkdir -p $(RELEASE_DIR)/rtl8xxxu $(RELEASE_DIR)/vendor-driver
	install -m 0644 $(STATION_IMAGE) $(RELEASE_DIR)/rtl8xxxu/
	install -m 0644 $(STATION_POWER_IMAGE) $(STATION_WOWLAN_IMAGE) $(RELEASE_DIR)/vendor-driver/
	install -m 0644 docs/install.md $(RELEASE_DIR)/INSTALL.md
	install -m 0644 CHANGELOG.md COPYING COPYING.exceptions NOTICES.TXT $(RELEASE_DIR)/
	cd $(RELEASE_DIR) && find . -type f ! -name SHA256SUMS -printf '%P\n' | LC_ALL=C sort \
		| xargs sha256sum > SHA256SUMS
	cd build/release && tar --sort=name --mtime=@$(RELEASE_DATE) --owner=0 --group=0 \
		--numeric-owner --mode=u=rwX,go=rX -cf - $(RELEASE_NAME) | gzip -9n > $(RELEASE_NAME).tar.gz
	cd build/release && sha256sum $(RELEASE_NAME).tar.gz

.PHONY: all release size reference-build check-equivalence check check-source check-wowlan check-hashes driver-image hybrid \
	mailbox-hybrid media-qualification probe reset-hybrid slice source-boot \
	station-image station-power-image station-wowlan-image
