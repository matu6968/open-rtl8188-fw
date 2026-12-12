/* Beacon watchdog, missed-beacon and template event interrupts. */
#include "mcs51_access.h"
#include "regs.h"
#include "xram.h"

#include "beacon.h"
#include "kernel.h"
#include "power.h"
#include "rom.h"
#include "beacon_irq.h"
#include "wowlan.h"

/* Stock 0xc4c0. Return whether the retry budget remains. */
unsigned char count_beacon_retry(void)
{
    ++XDATA(0x85ce);
    XDATA(POWER_INHIBIT) &= 0xef;
    if (XDATA(0x85ce) <= XDATA(0x866d))
        return 1;
    return 0;
}

/* Stock 0xcfe8. The factory watchdog at 0x70db selects this callback
 * when firmware owns the beacon timing settings.
 */
void adjust_firmware_beacon_watchdog(void)
{
    if (XDATA(0x85ce) > XDATA(0x866d)) {
        ++XDATA(0x85df);
        if (XDATA(0x85df) <= XDATA(0x9308)) {
            ++XDATA(0x85d7);
            XDATA(0x85de) = beacon_retry_interval();
            rom_update_beacon_timing();
        }
    }
}

/* Stock 0xc2ec. A timeout either releases its inhibitor or consumes
 * a retry, with the ROM maintaining the beacon reception window.
 */
static void service_beacon_watchdog(void)
{
    if ((XDATA(POWER_CONTROL) & 0x48) == 0x48)
        rom_disable_fw_interrupt_bits(0x0202);
    if (XDATA(POWER_FLAGS) & 4) {
        clear_beacon_power_inhibitors();
        if (!(XDATA(POWER_INHIBIT) & 7))
            service_deferred_power_change();
    } else if (count_beacon_retry()) {
        service_deferred_power_change();
    } else if (rom_macid_is_enabled(0) == 1) {
        if (!(XDATA(0x85c3) & 0x0f)) {
            rom_adjust_beacon_watchdog();
            XDATA(POWER_CONTROL) &= 0xfb;
        } else {
            rom_adjust_beacon_watchdog();
            if (++XDATA(0x85cf) > 2) {
                XDATA(POWER_CONTROL) &= 0xfb;
                XDATA(0x85cf) = 0;
            } else {
                rom_recover_beacon_power_mode();
            }
            XDATA(0x85ce) = 0;
        }
    }
}

/* Stock 0xc2de and 0xc1a7. Ordinary station power events share the
 * reserved beacon template scheduler when that feature is enabled.
 */
void handle_beacon_watchdog_interrupt(void)
{
    if (XDATA(POWER_MODE))
        service_beacon_watchdog();
#ifndef FW_PROFILE_WOWLAN
    if (XDATA(TEMPLATE_TX_MODE) & 1)
        start_beacon_template_watchdog();
    service_beacon_templates();
#endif
}

void handle_beacon_notification_interrupt(void)
{
    if (XDATA(POWER_MODE)) {
        if (XDATA(REG_PS_RX_INFO) & 2) {
            rom_rearm_beacon_window();
        } else {
            XDATA(POWER_FLAGS) &= 0xf7;
            service_deferred_power_change();
        }
    }
#ifndef FW_PROFILE_WOWLAN
    if (XDATA(TEMPLATE_STATE) == 1)
        service_beacon_templates();
#endif
}

/* Stock 0xc79e. Only a station using one of the power modes needs to
 * enter missed-beacon recovery, and state two is handled elsewhere.
 */
void handle_beacon_missed_interrupt(void)
{
    unsigned char media_controlled = XDATA(MEDIA_CONTROL) & 1;

#ifdef FW_PROFILE_WOWLAN
    ++XDATA(LINK_CHECK_BEACONS);
#endif
    if (media_controlled && XDATA(0x85c0) == 2)
        return;
    if ((XDATA(POWER_MODE) || media_controlled) && XDATA(POWER_CURRENT) != 2)
        service_missed_beacon();
}

#ifndef FW_PROFILE_WOWLAN
/* Stock 0xaaf7 and 0xc78b. Report the captured template beacon time. */
void report_beacon_template_event(unsigned char reason) __reentrant
{
    unsigned char interrupts_enabled = EA;
    unsigned int timer_low;
    unsigned char slot;

    EA = 0;
    XDATA(0x9490) = XDATA(BEACON_TSF_TIMER + 3);
    XDATA(0x9491) = XDATA(BEACON_TSF_TIMER + 2);
    timer_low = (unsigned int)XDATA(BEACON_TSF_TIMER + 1) << 8;
    timer_low |= XDATA(BEACON_TSF_TIMER);
    if (reason == 8)
        timer_low += XDATA(REG_DRVERLYINT);
    XDATA(0x9481) = 0x17;
    XDATA(0x948f) = 6;
    XDATA(0x9483) = reason;
    slot = (XDATA(TEMPLATE_RX_MODE) >> 1) & 7;
    XDATA(0x9484) = XDATA(0x9237u + (slot << 4) + (slot << 3) + (slot << 1) + slot);
    XDATA(0x9485) = timer_low;
    XDATA(0x9486) = timer_low >> 8;
    XDATA(0x9487) = XDATA(0x9491);
    XDATA(0x9488) = XDATA(0x9490);
    rom_enqueue_firmware_event(0x9481);
    signal_secondary_work(4);
    EA = interrupts_enabled;
}

void handle_beacon_template_event_interrupt(void)
{
    if ((XDATA(TEMPLATE_RX_MODE) & 1) && XDATA(0x92b4))
        report_beacon_template_event(7);
}
#endif
