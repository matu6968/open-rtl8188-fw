/* Power state change requests and completions. */
#include "mcs51_access.h"
#include "regs.h"
#include "xram.h"

#include "beacon.h"
#include "power.h"
#include "rom.h"
#include "beacon_irq.h"
#include "wowlan.h"

/* Stock 0xc48b. Acknowledge a nonempty timeout and consume its power gate. */
static void acknowledge_pending_beacon_timeout(void)
{
    if (XDATA(0x0157)) {
        acknowledge_beacon_timeout();
        if (XDATA(POWER_FLAGS) & 4)
            clear_beacon_power_inhibitors();
        else if (!count_beacon_retry() && rom_macid_is_enabled(0) == 1)
            XDATA(POWER_CONTROL) &= 0xfb;
    }
}

static unsigned char beacon_power_change_allowed(void)
{
    if ((XDATA(MEDIA_CONTROL) & 1) && XDATA(MEDIA_POWER_STATE) != 4 && XDATA(0x85c0) != 2)
        return 1;
    return 0;
}

/* Stock 0xc542. The power-outside-window interrupt requests an idle state. */
void handle_beacon_power_enter_interrupt(void)
{
    if (!beacon_power_change_allowed())
        return;
    if (XDATA(MEDIA_CONTROL) & 2) {
        update_media_beacon_state();
        return;
    }
    acknowledge_pending_beacon_timeout();
    if (XDATA(0x85c0) == 12)
        request_radio_power_transition(0x0800);
    else if (XDATA(0x85c0) == 4)
        request_radio_power_transition(0);
}

/* Stock 0xc8e5. The reverse transition restores processing in the window. */
void handle_beacon_power_exit_interrupt(void)
{
    if (!beacon_power_change_allowed())
        return;
    if (XDATA(MEDIA_CONTROL) & 2) {
        update_media_beacon_state();
        return;
    }

    if ((XDATA(MEDIA_CONTROL) & 0x40) && XDATA(0x85c0) != 2)
        request_radio_power_transition(0x0201);
    if (XDATA(0x85c0) != 2)
        check_media_beacon_window();
    if (XDATA(0x85c0) == 8)
        request_radio_power_transition(0x0c00);
    else if (XDATA(0x85c0) == 0)
        request_radio_power_transition(0x0400);
}

/* Stock 0xcd2d. The interface presents a new power request asynchronously. */
static unsigned char read_stable_power_request(void)
{
    XDATA(0x9471) = 0;
    XDATA(0x9472) = 0;
    for (;;) {
        unsigned char request;
        XDATA(0x9470) = rom_read_xdata_page_zero(0x83);
        request = rom_read_xdata_page_zero(0x83);
        if (XDATA(0x9470) == request)
            return request;
        if (XDATA(0x9471) || XDATA(0x9472) >= 100) {
            XDATA(REG_MCUTST1) |= 0x40;
            return XDATA(0x9470);
        }
        if (++XDATA(0x9472) == 0)
            ++XDATA(0x9471);
    }
}

/* Stock 0xc50f. Apply the interface request and update beacon timing. */
void handle_host_power_request_interrupt(void)
{
    XDATA(0x946f) = read_stable_power_request();
    rom_set_power_parameter(XDATA(0x946f) & 1);
    if (XDATA(0x946f) & 0x40)
        XDATA(REG_CPWM) = (XDATA(REG_CPWM) & 0x80) ? 0 : 0x80;
    rom_update_beacon_timing();
}

/* Stock 0xc1c8. Complete a pending state-6 transition. */
#ifdef FW_PROFILE_WOWLAN
static void complete_state_6_transition(void)
#else
void handle_state_6_completion_interrupt(void)
#endif
{
    unsigned char flags = XDATA(POWER_FLAGS);

    if (!(flags & 0x40))
        return;
    XDATA(POWER_FLAGS) = flags & 0xbf;
    if (XDATA(POWER_STATE_STATUS) & 1) {
        XDATA(POWER_CONTROL) |= 1;
    } else {
        XDATA(POWER_CONTROL) &= 0xfe;
        XDATA(TRANSITION_GROUP) = 1;
        XDATA(TRANSITION_REASON) = 4;
    }
    service_deferred_power_change();
}

#ifdef FW_PROFILE_WOWLAN
/* The interrupt also reports null frames that probe the access point. */
void handle_state_6_completion_interrupt(void)
{
    complete_state_6_transition();
    confirm_link_check(1);
}
#endif

/* Stock 0xc1eb. A pending state-14 change and template notifications
 * share an interrupt. The two template slot layouts are independent.
 */
void handle_state_14_completion_interrupt(void)
{
    unsigned char flags = XDATA(POWER_FLAGS);

    if (flags & 0x80) {
        XDATA(POWER_FLAGS) = flags & 0x7f;
        if (XDATA(POWER_STATE_STATUS) & 2) {
            XDATA(POWER_CONTROL) |= 2;
        } else {
            XDATA(POWER_CONTROL) &= 0xfd;
            XDATA(TRANSITION_GROUP) = 1;
            XDATA(TRANSITION_REASON) = 2;
        }
        if (XDATA(POWER_MODE))
            service_deferred_power_change();
    }
#ifdef FW_PROFILE_WOWLAN
    confirm_link_check(2);
#else
    if (XDATA(POWER_STATE_STATUS) & 2) {
        complete_beacon_template_tx();
        complete_beacon_template_rx();
    }
#endif
}
