#include "mcs51_access.h"
#include "regs.h"

#include "h2c.h"
#include "rom.h"
#include "wowlan.h"

#define WOW_ENABLE 0x01
#define WOW_MAGIC 0x04
#define WOW_UNICAST 0x08

/* USB WoWLAN 15.2, 0x9cc4 through 0x9d2d. The following stock stage
 * consumes these flags and applies the offload and sleep configuration.
 */
void decode_wowlan_remote_wake(void)
{
    unsigned char options = read_saved_h2c_byte(1);

    XDATA(0x8672) = read_saved_h2c_byte(0);
    XDATA(0x8673) = (XDATA(0x8673) & 0xf2) | (options & 0x0d);
    XDATA(0x8674) = (XDATA(0x8674) & 0xfe) | (read_saved_h2c_byte(2) & 1);
    XDATA(0x94e8) = options & 0x40;
    XDATA(0x94e9) = read_saved_h2c_byte(3) & 3;
}

/* USB WoWLAN 15.2, 0x87aa. These remote-wake offload records use
 * page numbers relative to the TX boundary, like the NIC templates.
 */
void configure_wowlan_offload_pages(void)
{
    unsigned char boundary = XDATA(REG_TDECTRL + 1);

    XDATA(0x88dc) = boundary + read_saved_h2c_byte(0);
    XDATA(0x95ca) = boundary + read_saved_h2c_byte(1);
    XDATA(0x95cb) = boundary + read_saved_h2c_byte(2);
}

/* USB WoWLAN 15.2, 0x9da5 through 0x9dfd. The interface wake setup and
 * reserved-page handoff follow this stage in the stock arm command.
 */
void configure_wowlan_rx_filter(void)
{
    unsigned char flags = read_saved_h2c_byte(0);

    XDATA(0x8675) = flags;
    XDATA(0x8676) = (XDATA(0x8676) & 0x7f) | (read_saved_h2c_byte(1) & 0x80);
    if (flags & WOW_MAGIC)
        XDATA(REG_WOW_CTRL) |= WOW_MAGIC;
    if (flags & WOW_UNICAST)
        XDATA(REG_WOW_CTRL) |= WOW_UNICAST;
}

/* USB WoWLAN 15.2, 0xa503 through 0xa529. The caller supplies the
 * classified receive status read from the packet descriptor.
 */
void report_wowlan_rx_match(unsigned char status)
{
    if (status & 0x40) {
        XDATA(0x867a) |= WOW_ENABLE;
        XDATA(REG_WOW_WAKE_REASON) = 0x22;
    }
    if (status & 0x80) {
        XDATA(0x867a) |= WOW_ENABLE;
        XDATA(REG_WOW_WAKE_REASON) = 0x21;
    }
    if (status & 0x20) {
        XDATA(0x867a) |= WOW_ENABLE;
        XDATA(REG_WOW_WAKE_REASON) = 0x23;
    }
}

/* USB branch of the WoWLAN 15.2 callback at 0xca20. The ROM wake request
 * selects this callback after the firmware configures its USB wake state.
 */
void configure_usb_wake_signal(unsigned char request)
{
    XDATA(0x9294) = request;
    XDATA(REG_WOW_CTRL) |= 0x20;
    XDATA(REG_CR) = 0xff;
    rom_delay_loop(100);
    XDATA(REG_WOW_CTRL) |= WOW_ENABLE;
    rom_trigger_wowlan_gpio(XDATA(0x9294));
    XDATA(0x88e1) &= 0xfe;
}

/* WoWLAN 15.2, 0xa66b through 0xa6a4 with the GTK check disabled. When
 * GTK validation is requested, the caller must complete it before waking.
 */
void signal_wowlan_rx_wake(void)
{
    if (rom_get_wowlan_wake_pending() != 1)
        return;
    if (XDATA(0x8674) & 0x20)
        XDATA(REG_FTISR + 3) = 4;
    rom_request_wowlan_wake();
}
