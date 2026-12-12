#include "mcs51_access.h"
#include "regs.h"
#include "xram.h"

#include "kernel.h"
#include "power.h"
#include "rom.h"

#define REGISTERED_TASK_COUNT 0x9208
#define TASK_RUNNABLE 0x10
#define SECONDARY_WORKER 2

/* Stock 0xc035. The caller has interrupts masked while checking for work. */
unsigned char can_service_idle_transition(void)
{
    unsigned char task;

    XDATA(TRACE_LOW) = 0x35;
    XDATA(TRACE_HIGH) = 0xc0;
    for (task = SECONDARY_WORKER; task < XDATA(REGISTERED_TASK_COUNT); ++task) {
        if (IDATA(TASK_STATUS_BASE + 2 * task) & TASK_RUNNABLE) {
            XDATA(TRANSITION_REASON) = 8;
            XDATA(TRANSITION_GROUP) = 8;
            return 0;
        }
    }
    return 1;
}

/* Stock 0xc066. No C locals are live across the explicit scheduler yield. */
void run_maintenance_worker(void)
{
    XDATA(0x9429) = 0;
    XDATA(0x942a) = 0;
    XDATA(0x942b) = 0;

    for (;;) {
        XDATA(0x9429) ^= 1;
        if (XDATA(0x92c6) == 0 && XDATA(MEDIA_FEATURE_STATUS) == 0 && XDATA(MEDIA_ROLE_STATUS) == 0) {
            XDATA(TRACE_LOW) = 0x66 + XDATA(0x9429);
            XDATA(TRACE_HIGH) = 0xc0;
        }
        if (XDATA(REG_SYS_CFG) & 0x80)
            rom_service_special_boot();
        if (XDATA(POWER_MODE) != 0 && XDATA(POWER_CURRENT) != XDATA(POWER_REQUESTED))
            service_deferred_power_change();

        EA = 0;
        if (can_service_idle_transition())
            service_idle_transition();
        EA = 1;

        service_periodic_diagnostics();
#ifndef FW_PROFILE_WOWLAN
        service_periodic_radio();
#endif
        schedule_next_task();
        __asm
_maintenance_resumed = .
        .globl _maintenance_resumed
        __endasm;
    }
}
