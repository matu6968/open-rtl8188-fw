/* Beacon timing, timer and timeout interrupts. */
#include "mcs51_access.h"
#include "regs.h"
#include "xram.h"

#include "kernel.h"
#include "power.h"
#include "rom.h"
#include "beacon_irq.h"
#include "wowlan.h"

#define BEACON_INTERRUPT_MASK 0x10

static void disable_beacon_interrupts(void)
{
    rom_disable_fw_interrupt_bits(0x0202);
    rom_disable_fw_interrupt_bits(0x0201);
}

/* Stock 0xc6b7. Factory ROM selects the callback at 0x8167 when
 * the firmware-managed beacon timing bit is set.
 */
void update_firmware_beacon_timing(unsigned long intervals)
{
    unsigned char elapsed = intervals;
    unsigned char remain = intervals >> 8;
    unsigned char next_timeout = intervals >> 16;
    unsigned char flags = XDATA(BEACON_TIMING_FLAGS);
    unsigned int maximum;

    if (flags & 1) {
        XDATA(BEACON_TIMING_FLAGS) = flags | 2;
        return;
    }

    if (XDATA(POWER_FLAGS) & 1) {
        XDATA(0x85da) = XDATA(0x85fb) + 4;
        XDATA(0x85d9) = XDATA(0x85fb) + 3;
    } else {
        XDATA(0x85da) = 2;
        XDATA(0x85d9) = 1;
        next_timeout += 2;
    }

    if (XDATA(0x85d8) <= XDATA(0x85d9)) {
        XDATA(0x85cd) = next_timeout;
        XDATA(0x85dd) = XDATA(0x85da) - remain + elapsed;
    } else {
        XDATA(0x85cd) = remain - XDATA(0x85d9) + next_timeout;
        XDATA(0x85dd) = XDATA(0x85da) - XDATA(0x85d9);
    }

    maximum = XDATA(0x85da) + 10u;
    if (XDATA(0x85dd) > maximum)
        XDATA(0x85dd) = maximum;
    maximum = XDATA(0x85dd) + 35u;
    if (XDATA(0x85cd) > maximum)
        XDATA(0x85cd) = maximum;
    XDATA(0x85d1) = 0;
    XDATA(0x85d2) = XDATA(0x85dd);
    if (XDATA(REG_DRVERLYINT) != XDATA(0x85d2))
        XDATA(REG_DRVERLYINT) = XDATA(0x85d2);
    XDATA(BEACON_TIMING_FLAGS) = flags & 0xfd;
}

/* Stock 0xb671. Snapshot the beacon timer and wake the primary worker. */
void handle_beacon_timer_interrupt(void)
{
    if (XDATA(MEDIA_CONTROL) & 1)
        XDATA(IRQ_STATE_PENDING_NEXT) = 1;
    if (XDATA(POWER_MODE)) {
        unsigned char high;
        unsigned char low;

        ++XDATA(0x85dc);
        high = XDATA(BEACON_TSF_TIMER + 1);
        low = XDATA(BEACON_TSF_TIMER);
        (void)XDATA(BEACON_TSF_TIMER + 2);
        (void)XDATA(BEACON_TSF_TIMER + 3);
        XDATA(0x85fc) = high;
        XDATA(0x85fd) = low;
        XDATA(BEACON_TIMING_FLAGS) &= 0xfe;
        if (XDATA(BEACON_TIMING_FLAGS) & 2) {
            rom_update_beacon_timing();
            XDATA(BEACON_TIMING_FLAGS) &= 0xfd;
        }
        if ((XDATA(POWER_CONTROL) & 8) &&
            (XDATA(BEACON_INTERRUPT_STATUS) & BEACON_INTERRUPT_MASK)) {
            disable_beacon_interrupts();
        }

        ++XDATA(0x9518);
        if (XDATA(0x9518) >= 0x80) {
            XDATA(ANALOG_CONTROL) &= 0xfe;
            XDATA(ANALOG_CONTROL) |= 1;
        }
    }

#ifdef FW_PROFILE_WOWLAN
    service_wowlan_beacon();
#else
    queue_firmware_work(1);
#endif
    if ((XDATA(0x9204) & 1) &&
        (XDATA(BEACON_INTERRUPT_STATUS) & BEACON_INTERRUPT_MASK)) {
        disable_beacon_interrupts();
    }
}

void acknowledge_beacon_timeout(void)
{
    XDATA(0x0157) = 0;
    XDATA(REG_FTISR) = 2;
}

void clear_beacon_power_inhibitors(void)
{
    XDATA(POWER_FLAGS) &= 0xfb;
    XDATA(POWER_INHIBIT) &= 0xfd;
}

/* Stock 0xb73d. Reprogram the beacon timeout for active station power save. */
void handle_beacon_timeout_interrupt(void)
{
    if (rom_macid_is_enabled(0) == 1 && XDATA(POWER_MODE)) {
        acknowledge_beacon_timeout();
        XDATA(0x916e) = 0;
        XDATA(0x916f) = XDATA(0x866e);
        rom_reload_beacon_timeout();
    }
}

/* Stock 0xc18d. Clear the power inhibitors which were tied to the timeout. */
void handle_beacon_timeout_clear_interrupt(void)
{
    if (rom_macid_is_enabled(0) == 1 && XDATA(POWER_MODE)) {
        acknowledge_beacon_timeout();
        clear_beacon_power_inhibitors();
        if (!(XDATA(POWER_INHIBIT) & 7))
            service_deferred_power_change();
    }
}

/* Stock 0xb751 and 0xb771. */
void handle_beacon_power_release_interrupt(void)
{
    if (rom_macid_is_enabled(0) == 1 && XDATA(POWER_MODE)) {
        XDATA(POWER_INHIBIT) &= 0xfe;
        if (!(XDATA(POWER_INHIBIT) & 7))
            service_deferred_power_change();
    }
}

void handle_beacon_power_service_interrupt(void)
{
    if (rom_macid_is_enabled(0) == 1 && XDATA(POWER_MODE)) {
        if ((XDATA(0x85c3) & 0x0f) == 2)
            rom_recover_beacon_power_mode();
        else
            rom_service_beacon_power_mode();
    }
}
