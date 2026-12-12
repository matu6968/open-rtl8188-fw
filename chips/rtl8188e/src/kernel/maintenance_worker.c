#include "mcs51_access.h"
#include "regs.h"
#include "runtime.h"
#include "station.h"

/* Stock 0x74e0. Keep the MAC awake while a host task is runnable. */
static unsigned char can_service_idle_transition(void)
{
    unsigned char task;

    for (task = 2; task < XDATA(0x81bb); ++task) {
        if (IDATA(0x81 + 2 * task) & 0x10) {
            XDATA(0x01b8) = 8;
            XDATA(0x01b9) = 8;
            return 0;
        }
    }
    return 1;
}

/* Stock 0x611e. Service deferred timing before checking whether to idle. */
void run_maintenance_worker(void)
{
    XDATA(0x81d0) = 0;
    XDATA(0x81d1) = 0;
    XDATA(0x81d2) = 0;

    for (;;) {
        XDATA(0x81d0) ^= 1;
        XDATA(REG_FW_TRACE) = 0x1e + XDATA(0x81d0);
        XDATA(REG_FW_TRACE + 1) = 0x61;

        if (XDATA(STATION_POWER_MODE) && XDATA(0x814d) != XDATA(0x814e))
            service_deferred_transition();

        EA = 0;
        if (can_service_idle_transition())
            service_idle_transition();
        EA = 1;

        if (XDATA(REG_SYS_CFG) & SW_OFFLOAD_EN)
            run_init_offload();
        schedule_next_task();
        __asm
_maintenance_resumed = .
        .globl _maintenance_resumed
        __endasm;
    }
}
