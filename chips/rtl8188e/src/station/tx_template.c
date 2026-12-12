#include "mcs51_access.h"
#include "regs.h"
#include "station.h"

#define RESERVED_PSPOLL_PAGE 0x8045u
#define RESERVED_NULL_PAGE 0x8046u
#define RESERVED_QOS_NULL_PAGE 0x8047u
#define TEMPLATE_RETRY_COUNT 0x803eu
#define TEMPLATE_POWER_MODE 0x8289u
#define TEMPLATE_QUEUE 0x828au
#define TEMPLATE_OFFSET 0x828bu
#define TEMPLATE_SAVED_PAUSE 0x828du
#define TEMPLATE_PAGE 0x8292u
#define TEMPLATE_MARK_LAST 0x8293u
#define TEMPLATE_QUEUE_SELECT 0x8294u
#define TEMPLATE_RATE_FLAGS 0x8295u
#define TEMPLATE_CANCEL_MODE 0x82b1u
#define TX_PAGE_WINDOW 0xfc00u
#define TX_PAGE_SELECT 0xfd10u

/* Stock 0x5ee7. Each 256-byte window exposes two reserved TX pages. */
static unsigned char prepare_template_descriptor(unsigned int page_control) __critical
{
    unsigned char page = (unsigned char)(page_control >> 8);
    unsigned char queue = (unsigned char)page_control & 0x7f;
    unsigned char mark_last = (unsigned char)page_control >> 7;
    unsigned char offset = (page & 1) << 7;
    unsigned int base = TX_PAGE_WINDOW + offset;

    XDATA(TEMPLATE_MARK_LAST) = mark_last;
    XDATA(TEMPLATE_QUEUE_SELECT) = queue;
    XDATA(TEMPLATE_PAGE) = page;
    XDATA(TX_PAGE_SELECT) = page >> 1;
    XDATA(REG_MGQ_BDNY) = page;
    if (mark_last)
        XDATA(base + 0x0f) |= 0x80;
    XDATA(base + 0x08) = 0;
    XDATA(base + 0x09) &= 0xf0;
    if (!(XDATA(base + 0x16) & 2))
        XDATA(base + 0x16) = (XDATA(base + 0x16) & 1) | 2 | (queue << 2);
    XDATA(base + 0x1e) = XDATA(TEMPLATE_RATE_FLAGS);
    XDATA(base + 0x21) &= 0xf7;
    return offset;
}

/* Stock 0x5ebd and 0x7a58. Update the PM bit in the reserved null frame,
 * mark the descriptor for the requested transition and apply its TX rate.
 */
static void set_template_power_bit(unsigned int base, unsigned char mode)
{
    XDATA(base + 0x1f) &= 0x3f;
    if (mode == 1 || (mode && (XDATA(0x814e) & 8))) {
        XDATA(base + 0x21) |= 0x10;
        XDATA(base + 0x1f) |= 0x80;
    } else {
        XDATA(base + 0x21) &= 0xef;
        XDATA(base + 0x1f) |= 0x40;
    }
}

static void program_power_template(void)
{
    unsigned char offset;
    unsigned char rate;
    unsigned int base;

    XDATA(TEMPLATE_RATE_FLAGS) = 0x0a;
    offset = prepare_template_descriptor(((unsigned int)XDATA(RESERVED_NULL_PAGE) << 8) |
                                         (XDATA(TEMPLATE_QUEUE) | 0x80));
    XDATA(TEMPLATE_OFFSET) = 0;
    XDATA(TEMPLATE_OFFSET + 1) = offset;
    base = TX_PAGE_WINDOW + offset;
    set_template_power_bit(base, XDATA(TEMPLATE_POWER_MODE));

    rate = XDATA(REG_INIRTS_RATE_SEL) & 0x0f;
    XDATA(base + 0x11) |= 1;
    XDATA(base + 0x11) &= 0xfb;
    XDATA(base + 0x16) |= 0xfa;
    XDATA(base + 0x15) |= 0x1f;
    XDATA(base + 6) |= 0x0f;
    XDATA(REG_ARFR3 + 3) = 0;
    XDATA(REG_ARFR3 + 2) = 0;
    XDATA(REG_ARFR3 + 1) = 0xff;
    XDATA(REG_ARFR3) = 0xfd;
    XDATA(base + 0x14) = (XDATA(base + 0x14) & 0xc0) | rate;
}

/* Stock 0x4f22. Retire a matching queued transition before programming
 * the opposite PM bit. The management queue reports its active page.
 */
static void cancel_queued_power_template(unsigned char mode)
{
    XDATA(TEMPLATE_CANCEL_MODE) = mode;
    if (mode >= 2 || XDATA(REG_CPU_MGQ_INFORMATION) != XDATA(RESERVED_NULL_PAGE))
        return;
    if (XDATA(0x814e) == 14 && !mode) {
        XDATA(0x8146) &= 0x7f;
        XDATA(REG_TCR) &= 0x7f;
        set_transmit_pause(0);
    } else if (XDATA(0x814e) == 6 && mode) {
        XDATA(0x8146) &= 0xbf;
        XDATA(REG_TCR) |= 0x40;
        XDATA(REG_TCR) |= 0x80;
        XDATA(0x814e) = 4;
        set_transmit_pause(0);
    }
}

/* Stock 0x4ec7, with queue 8 as used by station power transitions.
 * The firmware wakes the management queue even when a busy queue could
 * not drain in time to update the descriptor.
 */
void send_station_power_template(unsigned char mode) __critical
{
    XDATA(TEMPLATE_POWER_MODE) = mode;
    XDATA(TEMPLATE_QUEUE) = 8;
    ++XDATA(TEMPLATE_RETRY_COUNT);
    if (XDATA(REG_CPU_MGQ_INFORMATION + 1)) {
        XDATA(TEMPLATE_SAVED_PAUSE) = XDATA(REG_TXPAUSE);
        set_transmit_pause(0x26ff);
        if (drain_station_tx_queues())
            program_power_template();
        set_transmit_pause(0x2700u | XDATA(TEMPLATE_SAVED_PAUSE));
        cancel_queued_power_template(XDATA(TEMPLATE_POWER_MODE));
    } else {
        cancel_queued_power_template(XDATA(TEMPLATE_POWER_MODE));
        program_power_template();
    }
    XDATA(REG_CPU_MGQ_INFORMATION + 3) = 0x20;
}

/* Stock 0x5fa9. A busy management queue already has a frame pending. */
void send_station_pspoll(void)
{
    unsigned char offset;

    if (XDATA(REG_CPU_MGQ_INFORMATION + 1))
        return;
    XDATA(TEMPLATE_RATE_FLAGS) = 9;
    offset = prepare_template_descriptor(((unsigned int)XDATA(RESERVED_PSPOLL_PAGE) << 8) | 0x18);
    XDATA(0x81c2) = 0;
    XDATA(0x81c3) = offset;
    XDATA(REG_CPU_MGQ_INFORMATION + 3) = 0x20;
}

/* Stock 0x5e9d. Queue the QoS null frame with its PM bit set. */
static void program_qos_null_template(void)
{
    unsigned char offset;

    XDATA(TEMPLATE_RATE_FLAGS) = 0x0b;
    offset = prepare_template_descriptor(((unsigned int)XDATA(RESERVED_QOS_NULL_PAGE) << 8) | 0x88);
    XDATA(0x829f) = 0;
    XDATA(0x82a0) = offset;
    set_template_power_bit(TX_PAGE_WINDOW + offset, XDATA(0x829e));
}

/* Stock 0x5e61 in the receive-window path. */
void send_station_qos_null(void) __critical
{
    XDATA(0x829e) = 1;
    if (XDATA(REG_CPU_MGQ_INFORMATION + 1)) {
        XDATA(0x82a1) = XDATA(REG_TXPAUSE);
        set_transmit_pause(0x29ff);
        if (drain_station_tx_queues())
            program_qos_null_template();
        set_transmit_pause(0x2a00u | XDATA(0x82a1));
    } else {
        program_qos_null_template();
    }
    XDATA(REG_CPU_MGQ_INFORMATION + 3) = 0x20;
}
