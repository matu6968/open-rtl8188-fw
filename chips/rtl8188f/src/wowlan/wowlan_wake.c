/* Waking the host, and detecting the loss of the access point. */
#include "mcs51_access.h"
#include "regs.h"

#include "power.h"
#include "rom.h"
#include "station.h"
#include "wowlan.h"

void set_wake_reason(unsigned char reason)
{
    XDATA(WOW_WAKE_PENDING) |= 1;
    XDATA(REG_WOW_WAKE_REASON) = reason;
}

static void stop_link_check(void)
{
    XDATA(LINK_CHECK) &= 0xfe;
}

/* 15.2, 0xca20. The boot ROM's wake request at 0x5fe9 comes here through the
 * callback at 0x80e9.
 */
void signal_host_wake(unsigned char request)
{
    XDATA(0x9294) = request;
    if (XDATA(HOST_INTERFACE) == INTERFACE_SDIO) {
        if (request == 1) {
            XDATA(WOW_WAKE_PENDING) |= 1;
            if (XDATA(WOW_GPIO) & 0x80)
                XDATA(0x014d) ^= 0x80;
            else
                rom_trigger_wowlan_gpio(1);
        }
    } else {
        XDATA(REG_WOW_CTRL) |= 0x20;
        XDATA(REG_CR) = 0xff;
        rom_delay_loop(100);
        XDATA(REG_WOW_CTRL) |= 0x01;
        rom_trigger_wowlan_gpio(XDATA(0x9294));
    }
    stop_link_check();
}

/* 15.2, 0xc80e. The access point is gone and the host wants to sleep on: turn
 * the radio off, and leave the reason for the driver to find on resume.
 */
void lose_link(unsigned char reason)
{
    XDATA(REG_WOW_WAKE_REASON) = reason;
    stop_link_check();
    rom_set_macid_media(0);
    set_macid_tx_option(0x0001);
    request_radio_power_transition(0x0c00);
    rom_prepare_state_8();
}

/* 15.2, 0xaec6, at each beacon interval. */
void service_wowlan_beacon(void)
{
    rom_check_link();
    rom_run_keep_alive();
    XDATA(BEACON_WAIT_FLAG) = 0;
}

/* 15.2, 0xc7cd, when a null frame that probed the access point has been sent.
 * The access point is lost after several without an acknowledgement.
 */
void confirm_link_check(unsigned char transmit_slot)
{
    if (!(XDATA(LINK_CHECK) & 1) || XDATA(LINK_CHECK_TRIES) == 0)
        return;
    if (XDATA(POWER_STATE_STATUS) & transmit_slot) {
        XDATA(LINK_CHECK_TRIES) = 0;
        XDATA(LINK_CHECK_ANSWERED) = 1;
        return;
    }
    if (XDATA(LINK_CHECK_TRIES) < XDATA(LINK_CHECK_LIMIT)) {
        rom_send_null_frame();
        ++XDATA(LINK_CHECK_TRIES);
        return;
    }
    if (XDATA(LINK_CHECK) & LINK_CHECK_STAY_ASLEEP) {
        lose_link(ASLEEP_LINK_LOST);
    } else {
        XDATA(REG_WOW_WAKE_REASON) = WAKE_LINK_LOST;
        rom_request_wowlan_wake();
    }
}
