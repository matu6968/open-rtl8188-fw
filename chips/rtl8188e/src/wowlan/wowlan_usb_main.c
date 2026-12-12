#include "mcs51_access.h"
#include "regs.h"
#include "rom.h"
#include "wowlan.h"

#define H2C_MAILBOX_WIDTH 4u
#define H2C_PARAMETERS 0x8011u
#define STATION_MAP 0x80fcu
#define WOW_STATE_FIRST 0x816eu
#define WOW_STATE_LAST 0x83c5u

static void set_station_media(const unsigned char *parameters)
{
    unsigned char first = parameters[1];
    unsigned char last = (parameters[0] & 2u) ? parameters[2] : first;
    unsigned char set = parameters[0] & 1u;

    for (; first <= last && first < 64; ++first) {
        unsigned int address = STATION_MAP + (first >> 3);
        unsigned char mask = 1u << (first & 7u);

        if (set)
            XDATA(address) |= mask;
        else
            XDATA(address) &= (unsigned char)~mask;
    }
}

static void dispatch_wake_command(unsigned char command)
{
    const unsigned char *parameters = (const unsigned char __xdata *)H2C_PARAMETERS;

    switch (command) {
    case 0x00:
        wowlan_set_station_pages(parameters);
        break;
    case 0x01:
        set_station_media(parameters);
        break;
    case 0x03:
        wowlan_configure_keepalive(parameters);
        break;
    case 0x80:
        wowlan_usb_set_control(parameters);
        break;
    case 0x81:
        wowlan_usb_set_remote(parameters);
        break;
    case 0x82:
        wowlan_set_ciphers(parameters);
        break;
    case 0x83:
        wowlan_set_aoac_pages(parameters);
        break;
    case 0x84:
        wowlan_set_aoac_extra_pages(parameters);
        break;
    case 0x88:
        wowlan_set_report_pages(parameters);
        break;
    }
}

static void service_mailbox(unsigned char slot)
{
    unsigned char i;
    unsigned char offset = slot * H2C_MAILBOX_WIDTH;
    unsigned char command = XDATA(REG_HMEBOX0 + offset);

    for (i = 0; i < 3; ++i)
        XDATA(H2C_PARAMETERS + i) = XDATA(REG_HMEBOX0 + offset + i + 1);
    for (i = 0; i < 4; ++i)
        XDATA(H2C_PARAMETERS + 3 + i) = XDATA(REG_HMEBOX_EXT0 + offset + i);
    XDATA(REG_HMETFR) = 1u << slot;
    dispatch_wake_command(command);
}

/* USB magic-packet bring-up begins with the MAC and association state left
 * by the NIC image. Polling keeps the wake path independent of the station
 * scheduler while the autonomous wake tasks are reconstructed.
 */
void wowlan_usb_main(void)
{
    unsigned int address;
    unsigned char slot = 0;

    rom_write_xdata_page_zero(REG_MCU_FW_DL << 8 |
                             (XDATA(REG_MCU_FW_DL) | MCU_FW_RAM_SEL));
    XDATA(0xfd00) &= 0xbfu;
    XDATA(REG_32K_CTRL) |= 1;
    XDATA(REG_WOW_REASON) = 0;
    rom_reset_mcu_peripheral_sfrs();
    XDATA(0x0008) &= 0xefu;
    XDATA(REG_TCUNIT_BASE) = 1;
    rom_write_xdata_page_zero(0x1200u | ((XDATA(0x0012) & 0xc7u) | 0x20u));
    rom_initialize_controller_tables();

    for (address = STATION_MAP; address < STATION_MAP + 8; ++address)
        XDATA(address) = 0;
    for (address = WOW_STATE_FIRST; address <= WOW_STATE_LAST; ++address)
        XDATA(address) = 0;
    XDATA(WOW_KEEPALIVE_INTERVAL) = 10;
    XDATA(REG_WOW_CONTROL) = (XDATA(REG_WOW_CONTROL) & 0xf0u) | 0x20u;
    XDATA(REG_WOW_REASON) = 0xfeu;
    XDATA(0x01e4) = 28;
    XDATA(0x01e5) = 2;
    XDATA(REG_HMETFR) = 0x0fu;
    rom_write_xdata_page_zero(REG_MCU_FW_DL << 8 |
                             (XDATA(REG_MCU_FW_DL) | MCU_WINT_INIT_READY));

    for (;;) {
        if (XDATA(REG_HMETFR) & (1u << slot)) {
            service_mailbox(slot);
            slot = (slot + 1) & 3u;
        }
        wowlan_usb_poll_rx();
    }
}
