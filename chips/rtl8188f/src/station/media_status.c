#include "mcs51_access.h"
#include "regs.h"
#include "xram.h"

#include "rom.h"
#include "station.h"

DATA_AT(MEDIA_FIRST_MACID, 0x5f);
DATA_AT(MEDIA_LAST_MACID, 0x60);
DATA_AT(MEDIA_CURRENT_MACID, 0x5e);
#define TX_DRAIN_COUNT_HIGH 0x9505
#define TX_DRAIN_COUNT_LOW 0x9506
#define TX_DRAIN_SAVED_PAUSE 0x9507

/* Stock 0x98e3. DPH and DPL carry the TX pause and bookkeeping values. */
void set_tx_pause_state(unsigned int pause_and_state)
{
    XDATA(REG_TXPAUSE) = pause_and_state >> 8;
    XDATA(0x9201) = pause_and_state;
}

/* Stock 0x96ee. Drain outstanding hardware TX commands before changing
 * per-MACID state. Report a timeout and restore the old pause in both cases.
 */
unsigned char drain_tx_queues(void)
{
    unsigned char drained;

    XDATA(TX_DRAIN_COUNT_HIGH) = 0;
    XDATA(TX_DRAIN_COUNT_LOW) = 0;
    XDATA(TX_DRAIN_SAVED_PAUSE) = XDATA(REG_TXPAUSE);
    set_tx_pause_state(0xff47);

    for (;;) {
        unsigned int retries;
        drained = 0;
        if (XDATA(REG_TX_QUEUE_STATE) == 0 && XDATA(REG_TX_QUEUE_STATE + 1) == 0 &&
            XDATA(REG_TX_QUEUE_STATE + 2) == 0 && XDATA(REG_TX_QUEUE_STATE + 3) == 0) {
            drained = 1;
            break;
        }

        retries = XDATA(TX_DRAIN_COUNT_LOW);
        retries |= (unsigned int)XDATA(TX_DRAIN_COUNT_HIGH) << 8;
        if (retries > 1000) {
            XDATA(REG_MCUTST1) |= 0x20;
            break;
        }
        rom_delay_loop(50);
        /* Read the counter again after the delay, as the ROM increment does. */
        retries = XDATA(TX_DRAIN_COUNT_LOW) + 1u;
        XDATA(TX_DRAIN_COUNT_LOW) = retries;
        XDATA(TX_DRAIN_COUNT_HIGH) += retries >> 8;
    }
    set_tx_pause_state(((unsigned int)XDATA(TX_DRAIN_SAVED_PAUSE) << 8) | 0x48);
    return drained;
}

/* Stock 0x98a1. The entry bridge owns interrupt masking. */
void update_macid_tx_option(unsigned int macid_and_value)
{
    unsigned int address;

    XDATA(0x93c3) = macid_and_value >> 8;
    XDATA(0x93c4) = macid_and_value;
    set_tx_pause_state(0x6f44);
    drain_tx_queues();
    address = 0x8105u + ((XDATA(0x93c3) & 0x0f) << 4);
    if (XDATA(0x93c4) == 1)
        XDATA(address) |= 0x04;
    else
        XDATA(address) &= 0xfb;
    set_tx_pause_state(0);
}

/* Stock 0xbf8b. Called with interrupts saved and masked by the bridge. */
void reset_media_controller(void)
{
    unsigned char sys_func = rom_read_xdata_page_zero(0x02);

    rom_write_xdata_page_zero(0x0200u | (sys_func | 1));
    XDATA(REG_CR + 1) |= 0x02;
    XDATA(REG_CR) = 0xff;
    XDATA(0x06b7) = 0x09;
    XDATA(0x06b4) = 0x86;
}

/* Stock 0x9809, H2C command 0x01. The entry bridge saves the native
 * generic pointer. Keep the range and the current index in stock IDATA.
 */
void handle_media_status(void)
{
    if (XDATA(MEDIA_FEATURE_CONFIG) == 0 && (read_media_parameter(0) & 0x04))
        XDATA(MEDIA_FEATURE_STATUS) = 1;
    if (XDATA(MEDIA_ROLE_CONFIG) == 0 && (read_media_parameter(0) >> 4) == 5)
        XDATA(MEDIA_ROLE_STATUS) = 1;

    MEDIA_FIRST_MACID = read_media_parameter(1);
    if (read_media_parameter(0) & 0x02)
        MEDIA_LAST_MACID = read_media_parameter(2);
    else
        MEDIA_LAST_MACID = MEDIA_FIRST_MACID;

    for (MEDIA_CURRENT_MACID = MEDIA_FIRST_MACID;
         MEDIA_CURRENT_MACID <= MEDIA_LAST_MACID;
         ++MEDIA_CURRENT_MACID) {
        unsigned char connected = read_media_parameter(0) & 1;
        rom_set_macid_media(((unsigned int)MEDIA_CURRENT_MACID << 8) | connected);
        if (rom_macid_is_enabled(MEDIA_CURRENT_MACID))
            set_macid_tx_option((unsigned int)MEDIA_CURRENT_MACID << 8);
        else
            set_macid_tx_option(((unsigned int)MEDIA_CURRENT_MACID << 8) | 1);
        if (XDATA(MEDIA_ROLE_STATUS))
            set_macid_tx_option(((unsigned int)MEDIA_CURRENT_MACID << 8) | 1);
        if (MEDIA_CURRENT_MACID == 0xff)
            break;
    }

    if (MEDIA_FIRST_MACID == 0 && !rom_macid_is_enabled(0)) {
        unsigned char flags;
        restore_macid_zero_controller();
        rom_reset_macid_zero_radio();
        flags = XDATA(POWER_FLAGS) & 0xf7;
        XDATA(POWER_FLAGS) = flags;
        flags &= 0xbf;
        XDATA(POWER_FLAGS) = flags;
        XDATA(POWER_FLAGS) = flags & 0x7f;
    }
}
