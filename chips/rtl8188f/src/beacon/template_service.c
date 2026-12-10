/* Beacon template rotation, watchdog and completion. */
#include "mcs51_access.h"
#include "regs.h"
#include "xram.h"

#include "beacon.h"
#include "power.h"
#include "rom.h"
#include "station.h"
#include "template.h"

DATA_AT(iram_77, 0x77);

#define TEMPLATE_TX_DESCRIPTOR 0x9219
#define TEMPLATE_RX_DESCRIPTOR 0x9240

/* Stock 0xd0a7. Advance the packed slot number and wrap at the configured
 * template count.
 */
static void select_next_template(void)
{
    unsigned char mode = XDATA(TEMPLATE_RX_MODE);
    unsigned char slot = ((mode >> 1) + 1) & 7;

    XDATA(TEMPLATE_RX_MODE) = (mode & 0xf1) | (slot << 1);
    if (slot == XDATA(0x920b))
        XDATA(TEMPLATE_RX_MODE) &= 0xf1;
}

/* Stock 0xc5f1. Arm the timeout stored in the TX template record. */
void reload_tx_template_timeout(void)
{
    unsigned char offset = tx_template_offset(selected_template());

    XDATA(0x916f) = XDATA(0x9216 + offset);
    XDATA(0x916e) = XDATA(0x9217 + offset);
    rom_reload_beacon_timeout();
}

/* Stock 0x93ae. Switch to the next TX template and clear its register bits
 * until that template completes.
 */
static void rotate_tx_beacon_template(void)
{
    unsigned char offset;

    select_next_template();
    reload_tx_template_timeout();
    XDATA(TEMPLATE_STATE) = 0;
    drain_tx_queues();

    offset = tx_template_offset(selected_template());
    XDATA(0x9504) = XDATA(TEMPLATE_RX_MODE) >> 4;
    set_template_radio_channel(XDATA(0x920d + offset), XDATA(0x920e + offset));
    set_template_bandwidth(XDATA(0x920e + tx_template_offset(selected_template())));
    offset = tx_template_offset(selected_template());
    ++XDATA(0x9218 + offset);
    program_tx_template(XDATA(TEMPLATE_TX_DESCRIPTOR + offset), 0, 0);
    set_tx_pause_state(0);
    set_tx_template_register_bits(TEMPLATE_AND(selected_template(), 1));
}

/* Stock 0x9637. A received template can change both the frequency and
 * bandwidth before the firmware arms the next receive filter.
 */
static unsigned char rotate_rx_beacon_template(void) __reentrant
{
    unsigned char offset;
    unsigned char slot;
    unsigned char channel;

    if (!drain_tx_queues())
        return 0;
    XDATA(0x9288) = selected_template();
    select_next_template();
    slot = selected_template();
    iram_77 = slot;
    offset = rx_template_offset(slot);
    XDATA(TEMPLATE_STATE) = 0;
    if (XDATA(0x923b + offset) & 1) {
        XDATA(0x9237 + offset) = XDATA(0x928b + XDATA(0x92ae + slot));
        if (++XDATA(0x92ae + slot) == XDATA(0x928a))
            XDATA(0x92ae + slot) = 0;
    }

    channel = XDATA(0x9237 + offset);
    if (channel != XDATA(0x9237 + rx_template_offset(XDATA(0x9288)))) {
        XDATA(0x9504) = XDATA(TEMPLATE_RX_MODE) >> 4;
        set_template_radio_channel(channel, XDATA(0x9238 + offset));
        set_template_bandwidth(XDATA(0x9238 + offset));
    }
    if ((XDATA(TEMPLATE_RX_MODE_RECORD + offset) & 7) == 0 ||
        (XDATA(TEMPLATE_RX_MODE_RECORD + offset) & 7) == 2)
        program_tx_template(XDATA(TEMPLATE_RX_DESCRIPTOR + offset), 0, 4);
    set_rx_template_filter(TEMPLATE_AND(slot, 1));
    if (((XDATA(0x9289) >> 1) & 3) == 2)
        report_beacon_template_event(0);
    return 1;
}

/* Stock 0x95dc. Arm the current TX template or advance an expired one. */
void start_beacon_template_watchdog(void)
{
    unsigned char offset;

    if (!(XDATA(TEMPLATE_TX_MODE) & 1))
        return;
    if (XDATA(TEMPLATE_STATE) == 0) {
        set_tx_pause_state(0x6f16);
        drain_tx_queues();
        offset = tx_template_offset(selected_template());
        program_tx_template(XDATA(TEMPLATE_TX_DESCRIPTOR + offset), 1, 0);
        XDATA(TEMPLATE_TX_FLAGS + tx_template_offset(selected_template())) |= 1;
        start_template_timeout(0x54);
        XDATA(TEMPLATE_STATE) = 1;
        return;
    }
    offset = tx_template_offset(selected_template());
    if (XDATA(TEMPLATE_STATE) == 1 && (XDATA(TEMPLATE_TX_FLAGS + offset) & 1)) {
        program_tx_template(XDATA(TEMPLATE_TX_DESCRIPTOR + offset), 1, 0);
        start_template_timeout(0x54);
    } else {
        rotate_tx_beacon_template();
    }
}

/* Stock 0x9417. Start the selected RX template, retry an incomplete receive,
 * or rotate to the next template when it completes.
 */
void service_beacon_templates(void)
{
    unsigned char offset;
    unsigned char mode;

    XDATA(0x947f) = 0;
    if (!(XDATA(TEMPLATE_RX_MODE) & 1))
        return;
    offset = rx_template_offset(selected_template());
    mode = XDATA(TEMPLATE_RX_MODE_RECORD + offset) & 7;
    XDATA(0x947c) = mode;
    if (mode == 0 || mode == 2) {
        if (XDATA(TEMPLATE_STATE) == 0) {
            XDATA(0x947d) = XDATA(REG_TXPAUSE);
            set_tx_pause_state(0x6f4e);
            if (program_tx_template(XDATA(TEMPLATE_RX_DESCRIPTOR + offset), 1, 4)) {
                XDATA(TEMPLATE_RX_FLAGS + rx_template_offset(selected_template())) |= 1;
                XDATA(TEMPLATE_STATE) = 1;
            } else {
                set_tx_pause_state(((unsigned int)XDATA(0x947d) << 8) | 0x4f);
            }
            return;
        }
        if (XDATA(TEMPLATE_STATE) == 1) {
            if (XDATA(TEMPLATE_RX_MODE_RECORD + offset) & 0x10) {
                XDATA(TEMPLATE_STATE) = 5;
            } else {
                unsigned char flags = XDATA(TEMPLATE_RX_FLAGS + offset);
                if (flags & 1) {
                    XDATA(0x947f) = 1;
                } else if (!(flags & 2)) {
                    XDATA(0x947f) = 1;
                    XDATA(0x947d) = XDATA(REG_TXPAUSE);
                    set_tx_pause_state(0x6f50);
                }
                if (XDATA(0x947f)) {
                    if (XDATA(0x92ba) != XDATA(0x92bb)) {
                        ++XDATA(0x92ba);
                        if (XDATA(0x92ba) >= 2)
                            XDATA(0x9480) = 4;
                        else
                            XDATA(0x9480) = 0;
                        if (program_tx_template(XDATA(TEMPLATE_RX_DESCRIPTOR + offset), 1, XDATA(0x9480)))
                            start_template_timeout(0x58);
                        else
                            set_tx_pause_state(((unsigned int)XDATA(0x947d) << 8) | 0x51);
                        return;
                    }
                    XDATA(0x92ba) = 0;
                    XDATA(TEMPLATE_STATE) = 5;
                    XDATA(TEMPLATE_RX_FLAGS + rx_template_offset(selected_template())) &= 0xfb;
                }
            }
        }
    } else if (mode == 1 || mode == 3) {
        if (XDATA(TEMPLATE_STATE) != 5)
            return;
        if (mode == 1) {
            unsigned char length = XDATA(TEMPLATE_RX_INTERVAL + rx_template_offset(XDATA(0x947e)));
            if (length >= 31)
                length = 124;
            else
                length <<= 2;
            program_rx_template(XDATA(TEMPLATE_RX_DESCRIPTOR + offset), length);
        }
        set_rx_template_filter(TEMPLATE_AND(selected_template(), 2));
    } else {
        return;
    }
    if (XDATA(TEMPLATE_STATE) == 5 && !rotate_rx_beacon_template())
        report_beacon_template_event(6);
}

/* Stock 0x9770. A completed RX template can advance the receive
 * sequencer after the associated hardware state has been confirmed.
 */
void complete_beacon_template_rx(void)
{
    XDATA(0x946f) = 0;
    if (XDATA(TEMPLATE_RX_MODE) & 1) {
        unsigned int flags = TEMPLATE_RX_FLAGS + rx_template_offset(selected_template());
        unsigned char initial = XDATA(flags);

        if (!(initial & 1))
            return;
        XDATA(flags) = initial & 0xfe;
        if (XDATA(flags) & 4) {
            XDATA(TEMPLATE_RX_FLAGS + rx_template_offset(selected_template())) = XDATA(flags) & 0xfb;
            XDATA(0x946f) = 1;
        }
        if (XDATA(POWER_STATE_STATUS) & 2) {
            XDATA(TEMPLATE_STATE) = 5;
            XDATA(TEMPLATE_RX_FLAGS + rx_template_offset(selected_template())) |= 2;
            XDATA(0x92ba) = 0;
            set_rx_template_filter(TEMPLATE_AND(selected_template(), 2));
            if (XDATA(0x946f))
                service_beacon_templates();
        } else {
            XDATA(TEMPLATE_RX_FLAGS + rx_template_offset(selected_template())) &= 0xfd;
            set_tx_pause_state(0);
        }
    }
}
