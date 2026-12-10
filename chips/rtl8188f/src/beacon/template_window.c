/* Beacon template window and extended beacon timing. */
#include "mcs51_access.h"
#include "regs.h"
#include "xram.h"

#include "beacon.h"
#include "power.h"
#include "rom.h"
#include "station.h"
#include "template.h"

static void write_template_timer_word(unsigned int address, unsigned long value) __reentrant
{
    XDATA(address + 3) = value >> 24;
    XDATA(address + 2) = value >> 16;
    XDATA(address + 1) = value >> 8;
    XDATA(address) = value;
}

/* Stock 0x8ed1 through 0x8f46. Schedule the next receive window at the
 * current TSF plus the new template's interval in time units.
 */
static void schedule_next_template_window(void) __reentrant
{
    unsigned long tsf = read_template_tsf(0x0560);
    unsigned long upper;
    unsigned long next;

    store_template_word(0x9470, tsf);
    upper = read_template_tsf(0x0564);
    store_template_word(0x9474, upper);
    next = tsf + ((unsigned long)XDATA(TEMPLATE_RX_INTERVAL + rx_template_offset(XDATA(0x946f))) << 10);
    store_template_word(0x9478, next);
    if (next <= tsf)
        store_template_word(0x9474, ++upper);
    write_template_timer_word(0x0588, upper);
    write_template_timer_word(0x0584, next);
    rom_enable_extended_interrupt_bits(0x0020);
}

/* Stock 0x8f8b / 0x8dac. A template-window interrupt cancels a stale TX
 * watchdog, advances RX scheduling and rearms the timer if windows remain.
 */
void handle_beacon_template_window(void)
{
    unsigned char slot;
    unsigned char mode;

    if (XDATA(TEMPLATE_TX_MODE) & 1) {
        rom_disable_extended_interrupt_bits(0x0020);
        XDATA(TEMPLATE_STATE) = 0;
        reload_tx_template_timeout();
    }
    if (!(XDATA(TEMPLATE_RX_MODE) & 1))
        return;

    ++XDATA(0x92b6);
    slot = selected_template() + 1;
    if (slot == XDATA(0x920b))
        slot = 0;
    XDATA(0x946f) = slot;
    if (XDATA(0x92b4)) {
        XDATA(0x916f) = XDATA(TEMPLATE_RX_INTERVAL + rx_template_offset(slot)) - XDATA(0x92b4);
        XDATA(0x916e) = 0;
        rom_reload_template_timer(0x50);
    }
    mode = XDATA(TEMPLATE_RX_MODE_RECORD + rx_template_offset(slot)) & 7;
    if (mode == 0 || mode == 2) {
        XDATA(0x916e) = 0;
        XDATA(0x916f) = XDATA(TEMPLATE_RX_INTERVAL + rx_template_offset(slot)) - 4;
        rom_reload_beacon_timeout();
    }

    slot = selected_template();
    mode = XDATA(TEMPLATE_RX_MODE_RECORD + rx_template_offset(slot)) & 7;
    if (mode == 0 || mode == 2) {
        unsigned int flags = TEMPLATE_RX_FLAGS + rx_template_offset(slot);

        if (XDATA(flags) & 1)
            XDATA(flags) |= 4;
        else if (XDATA(flags) & 2)
            XDATA(TEMPLATE_STATE) = 5;
        service_beacon_templates();
    } else if (mode == 1 || mode == 3) {
        XDATA(TEMPLATE_STATE) = 5;
        service_beacon_templates();
    }
    if (XDATA(0x92b6) <= XDATA(0x92b3))
        schedule_next_template_window();
}

/* Extended beacon period complete. Schedule the next extended timer
 * window, keeping the upper word of the TSF consistent across rollover.
 */
static void rearm_extended_beacon_window(void) __reentrant
{
    unsigned long tsf;
    unsigned long upper;
    unsigned long next;
    unsigned char mode;

    XDATA(0x945d) = XDATA(REG_DRVERLYINT);
    mode = XDATA(TEMPLATE_RX_MODE_RECORD + rx_template_offset(selected_template())) & 7;
    if ((mode == 0 || mode == 2) && !(XDATA(0x92b5) & 0x40)) {
        XDATA(0x92b5) |= 0x40;
        XDATA(0x916e) = 0;
        XDATA(0x916f) = XDATA(0x945d) + XDATA(0x92b2) - 3;
        rom_reload_beacon_timeout();
    }

    tsf = read_template_tsf(0x0560);
    store_template_word(0x9451, tsf);
    upper = read_template_tsf(0x0564);
    store_template_word(0x9455, upper);
    next = tsf + ((unsigned long)(XDATA(0x92b2) + XDATA(0x945d)) << 10);
    store_template_word(0x9459, next);
    if (next <= tsf)
        store_template_word(0x9455, ++upper);
    write_template_timer_word(0x0588, upper);
    write_template_timer_word(0x0584, next);
    rom_enable_extended_interrupt_bits(0x0020);
    XDATA(0x92b6) = 0;
}

/* The TSF update waits for a retry countdown, then briefly pauses TX
 * while applying the reference timestamp and publishing the event.
 */
static void adjust_extended_beacon_tsf(void) __reentrant
{
    unsigned long reference;
    unsigned long upper;
    unsigned long next;

    set_tx_pause_state(((unsigned int)(XDATA(REG_TXPAUSE) | 0x40) << 8) | 0x58);
    XDATA(REG_BCN_CTRL) &= 0xf7;
    reference = read_template_tsf(0x0568);
    store_template_word(0x9451, reference);
    store_template_word(0x9459, reference);
    upper = read_template_tsf(0x056c);
    store_template_word(0x9455, upper);
    next = reference + ((unsigned long)(XDATA(0x92b1) >> 1) << 10);
    store_template_word(0x9451, next);
    if (next < reference)
        store_template_word(0x9455, ++upper);
    write_template_timer_word(0x0564, upper);
    write_template_timer_word(0x0560, next);
    XDATA(REG_BCN_CTRL) |= 0x08;
    set_tx_pause_state(((unsigned int)(XDATA(REG_TXPAUSE) & 0xbf) << 8) | 0x59);
    report_beacon_template_event(8);
    XDATA(0x92b5) = (XDATA(0x92b5) & 0xc1) | 0x28;
    XDATA(0x92b5) |= 1;
}

/* Stock 0xab77. Process extended beacon timing and reference TSF updates. */
void service_extended_beacon(void)
{
    unsigned char flags;
    unsigned char countdown;

    if (!(XDATA(TEMPLATE_RX_MODE) & 1))
        return;
    if ((XDATA(0x92b5) & 1) && XDATA(0x92b6) > XDATA(0x92b3))
        rearm_extended_beacon_window();
    if (!(XDATA(0x92b1) & 1))
        return;
    flags = XDATA(0x92b5);
    countdown = (flags >> 1) & 0x1f;
    if (!countdown)
        return;
    XDATA(0x92b5) = (flags & 0xc1) | ((countdown - 1) << 1);
    if (!(XDATA(0x92b5) & 0x3e))
        adjust_extended_beacon_tsf();
}
