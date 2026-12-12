/* Wake on WLAN host commands. */
#include "mcs51_access.h"
#include "regs.h"

#include "h2c.h"
#include "wowlan.h"

#define GPIO_USE_DATA_PIN 0x80

/* H2C 0x80. USB WoWLAN 15.2, 0x9d91: choose what wakes the host, and how. The
 * driver sends this before H2C 0x81, which starts and stops reception.
 */
void handle_wowlan_control(void)
{
    unsigned char i;

    XDATA(WOW_CONTROL) = read_saved_h2c_byte(0);
    if (!(XDATA(WOW_CONTROL) & WOW_ENABLE)) {
        end_wowlan_session();
        return;
    }
    XDATA(WOW_GPIO) = read_saved_h2c_byte(1);
    XDATA(REG_WOW_CTRL) |= XDATA(WOW_CONTROL) & (WOW_MAGIC | WOW_UNICAST);

    if (XDATA(HOST_INTERFACE) != INTERFACE_SDIO || !(XDATA(WOW_GPIO) & GPIO_USE_DATA_PIN)) {
        unsigned char gpio;

        XDATA(WOW_GPIO_DURATION) = read_saved_h2c_byte(2);
        XDATA(WOW_GPIO_PULSES) = read_saved_h2c_byte(3);
        /* Start at the inactive level. */
        gpio = XDATA(WOW_GPIO) & 0x7f;
        if (XDATA(WOW_CONTROL) & WOW_GPIO_ACTIVE)
            rom_set_gpio_level((unsigned int)gpio << 8);
        else
            rom_set_gpio_level(((unsigned int)gpio << 8) | 1);
    }
    if (XDATA(HOST_INTERFACE) == INTERFACE_USB)
        XDATA(0xfe10) |= 0x04;

    for (i = 0; i < WAKE_REPORT_SIZE; ++i)
        XDATA(WAKE_REPORT + i) = 0;
    XDATA(REPORT_KEY_INDEX) = 5;
    for (i = 0; i < 8; ++i)
        XDATA(EAPOL_REPLAY_COUNTER + i) = 0;
}

/* H2C 0x81. USB WoWLAN 15.2, 0x9cba. Neighbour discovery and network list
 * offloads are not implemented, and the driver does not enable them.
 */
void handle_remote_wake(void)
{
    XDATA(WOW_OFFLOADS) = read_saved_h2c_byte(0);
    XDATA(WOW_OFFLOAD_OPTIONS) = read_saved_h2c_byte(1) & 0x0d;
    XDATA(WOW_ARP_ACTION) = read_saved_h2c_byte(2) & 1;

    if (!(XDATA(WOW_OFFLOADS) & OFFLOAD_ENABLE)) {
        stop_wowlan();
        return;
    }
    if (XDATA(WOW_OFFLOADS) & OFFLOAD_ARP)
        rom_load_arp_template();
    if (XDATA(WOW_OFFLOADS) & OFFLOAD_REKEY)
        rom_load_rekey_material();
    start_wowlan();
}

/* H2C 0x88. USB WoWLAN 15.2, 0x87aa. The pages are numbered from the TX
 * boundary. Page zero there holds the beacon, so an offset of zero means that
 * the driver has not reserved a page for the report.
 */
void handle_wowlan_pages(void)
{
    unsigned char offset;

    XDATA(NLO_PAGE) = read_saved_h2c_byte(0) + XDATA(REG_TDECTRL + 1);
    offset = read_saved_h2c_byte(1);
    if (offset)
        offset += XDATA(REG_TDECTRL + 1);
    XDATA(WAKE_REPORT_PAGE) = offset;
}

/* H2C 0x04, after the boot ROM's handler. With this option set, losing the
 * access point does not wake the host.
 */
void configure_link_check(void)
{
    if (read_saved_h2c_byte(0) & LINK_CHECK_STAY_ASLEEP)
        XDATA(LINK_CHECK) |= LINK_CHECK_STAY_ASLEEP;
    else
        XDATA(LINK_CHECK) &= (unsigned char)~LINK_CHECK_STAY_ASLEEP;
}
