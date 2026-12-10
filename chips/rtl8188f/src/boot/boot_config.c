#include "mcs51_access.h"
#include "regs.h"
#include "xram.h"

#include "boot.h"

#define STARTUP_CONFIG_SECONDARY 0x84a7

/* Stock 0xc7e8. Preserve byte order in each startup configuration record. */
void seed_startup_config_records(void)
{
    XDATA(STARTUP_CONFIG_PRIMARY) = 0x02;
    XDATA(STARTUP_CONFIG_PRIMARY + 1) = 0x9a;
    XDATA(STARTUP_CONFIG_PRIMARY + 2) = 0x26;
    XDATA(STARTUP_CONFIG_SECONDARY) = 0x80;
    XDATA(STARTUP_CONFIG_SECONDARY + 1) = 0x03;
}

/* Stock 0xcc75, called at 0xbb2f before interrupt/timer reset. */
void enable_32k_clear_debug_status(void)
{
    XDATA(REG_32K_CTRL) |= 0x01;
    XDATA(REG_FIRMWARE_DEBUG_STATUS) = 0;
}
