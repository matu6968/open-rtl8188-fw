# RTL8188E / RTL8188EUS source reconstruction and diagnostics.

CODE_BASE := 0x4000
SRC_DIRS := $(addprefix $(CHIP_DIR)/src/,boot rom irq h2c station kernel power wowlan) $(CHIP_DIR)/diag common/src
INCLUDE_DIRS := $(CHIP_DIR)/include common/include
HEADERS := $(wildcard $(addsuffix /*.h,$(INCLUDE_DIRS)))
SRC_CFLAGS := -mmcs51 --std-sdcc11 --model-small --fomit-frame-pointer $(addprefix -I,$(INCLUDE_DIRS))
ASFLAGS := -Icommon/include
ASM_INCLUDES := $(wildcard common/include/*.inc)
CHIP_TOOLS := $(CHIP_DIR)/tools

RTL8188E_FIXTURES ?= $(CURDIR)/fixtures/local
export RTL8188E_FIXTURES

STANDALONE := romdump heartbeat
STANDALONE_BINS := $(STANDALONE:%=$(DIAG)/%.bin)
SOURCE_BOOT := $(DIAG)/source-boot
STATION_TEST_IMAGE := $(BUILD)/qualification/rtlwifi/rtl8188eufw.bin
WAKE_MODULES := wowlan_command wowlan_receive wowlan_rx_dma wowlan_usb_session
WAKE_USB := $(DIAG)/wake-usb
WAKE_USB_IMAGE := $(BUILD)/wowlan/wake-usb.bin
WAKE_USB_MODULES := $(WAKE_MODULES) wowlan_usb_main wowlan_usb_entry rom_calls
WAKE_RX := $(DIAG)/wake-rx-overlay
BOOT_MODULES := init_table boot_probe reset_entry boot_handoff startup controller_init \
	station_defaults init_offload rom_calls task_context irq_entry irq_status h2c_mailboxes task_signal \
	c2h_events h2c_commands station_state media_status host_worker maintenance_worker idle_power \
	power_irq station_transition beacon_timing beacon_tracking mac_power power_mode p2p_power tx_template
$(call objs,station_defaults init_offload h2c_mailboxes c2h_events h2c_commands station_state media_status \
	power_irq station_transition beacon_timing beacon_tracking mac_power power_mode p2p_power tx_template \
	$(WAKE_MODULES) wowlan_usb_main): SRC_CFLAGS += --stack-auto

all: $(STANDALONE_BINS) source-boot station-qualification-image
source-boot: $(SOURCE_BOOT).bin

$(SOURCE_BOOT).ihx $(SOURCE_BOOT).map &: $(call objs,$(BOOT_MODULES)) $(BUILD_FILES)
	@mkdir -p "$(@D)"
	$(call link,$(SOURCE_BOOT).ihx,--code-loc 0x4050 --xram-loc 0x0000)

$(STATION_TEST_IMAGE): $(SOURCE_BOOT).ihx tools/pack_station_image.py tools/firmware_image.py $(CHIP_DIR)/chip.py
	@mkdir -p "$(@D)"
	$(PY) tools/pack_station_image.py "$<" "$@"

station-qualification-image: $(STATION_TEST_IMAGE)

check-source: all $(SOURCE_BOOT).map
	$(PY) $(CHIP_TOOLS)/check_boot.py --source-only

check: check-source
	$(PY) $(CHIP_TOOLS)/check_boot.py
	$(PY) $(CHIP_TOOLS)/image_map.py

check-wowlan: $(WAKE_USB_IMAGE) $(WAKE_USB).map
	$(PY) $(CHIP_TOOLS)/image_map.py --wowlan
	$(PY) $(CHIP_TOOLS)/check_wowlan.py

# The images tested on hardware. The hashes are specific to SDCC 4.5.0.
check-hashes: $(STATION_TEST_IMAGE) $(WAKE_USB_IMAGE)
	cd $(BUILD) && sha256sum --check $(CURDIR)/$(CHIP_DIR)/golden.sha256

$(WAKE_USB).ihx $(WAKE_USB).map &: $(call objs,$(WAKE_USB_MODULES)) $(BUILD_FILES)
	@mkdir -p "$(@D)"
	$(call link,$(WAKE_USB).ihx,--code-loc 0x4050)

$(WAKE_USB_IMAGE): $(WAKE_USB).ihx tools/pack_station_image.py tools/firmware_image.py $(CHIP_DIR)/chip.py
	@mkdir -p "$(@D)"
	$(PY) tools/pack_station_image.py "$<" "$@" --wowlan --subversion 2

wake-usb-image: $(WAKE_USB_IMAGE)

$(WAKE_RX).ihx $(WAKE_RX).map &: $(OBJ)/wowlan_receive.rel $(BUILD_FILES)
	@mkdir -p "$(@D)"
	$(call link,$(WAKE_RX).ihx,--code-loc 0x4050)

wake-rx-diagnostic: $(WAKE_RX).ihx $(WAKE_RX).map
	$(PY) $(CHIP_TOOLS)/wake_rx_diagnostic.py

$(STANDALONE:%=$(DIAG)/%.ihx): $(DIAG)/%.ihx: $(OBJ)/%.rel
	@mkdir -p "$(@D)"
	$(SDLD) -i "$@" "$<"

.PHONY: all source-boot station-qualification-image check-source check check-wowlan check-hashes \
	wake-rx-diagnostic wake-usb-image
.SECONDARY: $(SOURCE_BOOT).ihx $(WAKE_USB).ihx $(STANDALONE:%=$(DIAG)/%.ihx) \
	$(call objs,$(BOOT_MODULES) $(WAKE_USB_MODULES) $(STANDALONE))
