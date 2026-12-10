#include "mcs51_access.h"
#include "regs.h"
#include "xram.h"

#include "kernel.h"
#include "rom.h"

#define REGISTER_SNAPSHOT 0x942c
#define REGISTER_WRITE_BUFFER 0x9166
#define FW_EVENT_BUFFER 0x9430

static void store_register_value(unsigned long value)
{
    XDATA(REGISTER_SNAPSHOT) = value >> 24;
    XDATA(REGISTER_SNAPSHOT + 1) = value >> 16;
    XDATA(REGISTER_SNAPSHOT + 2) = value >> 8;
    XDATA(REGISTER_SNAPSHOT + 3) = value;
    XDATA(REGISTER_WRITE_BUFFER) = value >> 24;
    XDATA(REGISTER_WRITE_BUFFER + 1) = value >> 16;
    XDATA(REGISTER_WRITE_BUFFER + 2) = value >> 8;
    XDATA(REGISTER_WRITE_BUFFER + 3) = value;
}

/* Stock 0x8818. Wake the secondary worker for queued firmware events. */
void signal_secondary_work(unsigned char flags)
{
    XDATA(0x9517) = flags;
    signal_scheduler_task(2);
    XDATA(HOST_WORK_FLAGS) |= XDATA(0x9517);
}

/* Stock 0xc0c7 through 0xc16e. The entry bridge owns the saved EA state. */
void update_periodic_diagnostics(void)
{
    unsigned char status;

    if (XDATA(MEDIA_FEATURE_STATUS) != 0) {
        store_register_value(rom_read_indirect_register(0x0954) | 0x000403feUL);
        rom_write_indirect_register(0x0954);
    }

    if (XDATA(0x92be) == 0 && (XDATA(0x07cc) & 1)) {
        XDATA(0x07cc) = 0;
        XDATA(FW_EVENT_BUFFER) = 0x22;
        XDATA(0x943e) = 1;
        XDATA(FW_EVENT_BUFFER + 2) = 3;
        rom_enqueue_firmware_event(FW_EVENT_BUFFER);
        signal_secondary_work(4);
    }

    status = XDATA(0x92c6);
    if (status || XDATA(MEDIA_FEATURE_STATUS) || XDATA(MEDIA_ROLE_STATUS)) {
        XDATA(REG_RF_CTRL) &= 0xf0;
        XDATA(TRACE_HIGH) = 0xea;
        XDATA(DEBUG_INTERRUPT_STATUS) = 0xef;
        XDATA(REG_FIRMWARE_DEBUG_STATUS) = 0xfd;
    }
    if (status)
        XDATA(TRACE_LOW) = 7;
    if (XDATA(MEDIA_FEATURE_STATUS))
        XDATA(TRACE_LOW) = 1;
    if (XDATA(MEDIA_ROLE_STATUS))
        XDATA(TRACE_LOW) = 2;
}
