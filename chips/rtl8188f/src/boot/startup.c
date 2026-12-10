#include "mcs51_access.h"
#include "regs.h"
#include "xram.h"

#include "boot.h"
#include "rom.h"

#define MCU_FW_RAM_SEL 0x80

#define STARTUP_WORK_FLAGS_END 0x84c4

/* Stock 0xbc43. Registers on XDATA page zero go through the factory ROM
 * helper, which preserves the previous interrupt-enable state.
 */
void setup_startup_interface(void)
{
    rom_write_xdata_page_zero(REG_SYS_ISO_CTRL << 8 |
                             (XDATA(REG_SYS_ISO_CTRL) & 0xfb));
    rom_write_xdata_page_zero(REG_SYS_ISO_CTRL_HIGH << 8 |
                             (XDATA(REG_CR_HIGH) | 0x04));

    XDATA(ANALOG_CONTROL) = 0x80;
    XDATA(ANALOG_STATUS) = 0x88;
    XDATA(ANALOG_REQUEST) = 0;
    XDATA(ANALOG_ARGUMENT) = 0x80;
}

/* Stock 0xbb10. Start with an empty set of pending firmware work. */
void clear_startup_work_state(void)
{
    unsigned int address;

    for (address = HOST_WORK_FLAGS; address <= STARTUP_WORK_FLAGS_END; ++address)
        XDATA(address) = 0;
    XDATA(0x9201) = 0;
}

/* Firmware entry at 0xbb20 through the first scheduler call at 0xbb39. */
void initialize_adapter_prefix(void)
{
    rom_write_xdata_page_zero(REG_MCU_FW_DL << 8 |
                             (XDATA(REG_MCU_FW_DL) | MCU_FW_RAM_SEL));
    seed_startup_config_records();
    enable_32k_clear_debug_status();
    rom_reset_mcu_peripheral_sfrs();
    setup_startup_interface();
    clear_startup_work_state();
}

/* The boot image publishes evidence that the C initialization ran. The
 * production firmware-ready handshake belongs to the scheduler stage.
 */
void publish_source_boot_checkpoint(void)
{
    XDATA(REG_HMBOX_EXT0 + 1) = 0x18;
    XDATA(REG_HMBOX_EXT0 + 2) = XDATA(STARTUP_CONFIG_PRIMARY);
    XDATA(REG_HMBOX_EXT0 + 3) = XDATA(0x84a2);
    XDATA(REG_HMBOX_EXT1) = XDATA(0x84a3);
    XDATA(REG_HMBOX_EXT1 + 1) = XDATA(0x84a8);
    XDATA(REG_HMBOX_EXT0) = 0xa5;
}
