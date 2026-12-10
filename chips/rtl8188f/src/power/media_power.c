#include "mcs51_access.h"
#include "regs.h"
#include "xram.h"

#include "power.h"
#include "station.h"

#define SAVED_MEDIA_POWER_STATE 0x951a

static void transition_to_active(unsigned char current)
{
    switch (current) {
    case 2:
        reset_media_controller();
        /* Fall through to the shared TX restore. */
    case 3:
        set_tx_pause_state(0);
        break;
    case 4:
        set_tx_pause_state(0);
        XDATA(TX_CONTROL) |= 0x40;
        break;
    }
    XDATA(MEDIA_POWER_STATE) = 1;
}

static void transition_to_quiet(unsigned char current)
{
    switch (current) {
    case 0:
        XDATA(MEDIA_POWER_STATE) = 1;
        /* Use the same pause reason as the active state. */
    case 1:
        set_tx_pause_state(0xff20);
        break;
    case 4:
        XDATA(TX_CONTROL) |= 0x40;
        set_tx_pause_state(0xff23);
        break;
    }
    quiesce_mac_for_power_save();
    XDATA(MEDIA_POWER_STATE) = 2;
}

static void transition_to_tx_paused(unsigned char current)
{
    switch (current) {
    case 0:
        XDATA(MEDIA_POWER_STATE) = 1;
        /* Use the same pause reason as the active state. */
    case 1:
        set_tx_pause_state(0xff21);
        break;
    case 2:
        reset_media_controller();
        break;
    case 4:
        set_tx_pause_state(0xff22);
        XDATA(TX_CONTROL) |= 0x40;
        break;
    }
    XDATA(MEDIA_POWER_STATE) = 3;
}

static void transition_to_partial_tx_pause(unsigned char current)
{
    switch (current) {
    case 0:
        XDATA(MEDIA_POWER_STATE) = 1;
        /* Use the same pause reason as the active state. */
    case 1:
        set_tx_pause_state(0x6f1f);
        break;
    case 2:
        reset_media_controller();
        set_tx_pause_state(0x6f24);
        break;
    case 3:
        set_tx_pause_state(0x6f25);
        break;
    }
    XDATA(TX_CONTROL) &= 0xbf;
    XDATA(MEDIA_POWER_STATE) = 4;
}

/* Stock 0xc95e. The previous media state selects which MAC setup and
 * transmit controls must be applied before publishing the new state.
 */
void update_media_power_state(unsigned char requested)
{
    unsigned char interrupts_enabled = EA;
    unsigned char current;

    EA = 0;
    current = XDATA(MEDIA_POWER_STATE);
    XDATA(SAVED_MEDIA_POWER_STATE) = current;
    if (current != requested && current <= 4) {
        switch (requested) {
        case 0:
            if (current > 1)
                transition_to_active(current);
            XDATA(TX_CONTROL) &= 0xbf;
            XDATA(MEDIA_POWER_STATE) = 0;
            break;
        case 1:
            transition_to_active(current);
            break;
        case 2:
            transition_to_quiet(current);
            break;
        case 3:
            transition_to_tx_paused(current);
            break;
        case 4:
            transition_to_partial_tx_pause(current);
            break;
        }
    }
    EA = interrupts_enabled;
}
