#include "mcs51_access.h"
#include "regs.h"
#include "wowlan.h"

/* Wake control parameters used by USB. GPIO direction, report generation
 * and remote-wake enable/disable are performed by the wake session code.
 */
void wowlan_set_trigger_fields(const unsigned char *parameters)
{
    unsigned char flags = parameters[0];

    if (!(flags & 1u)) {
        XDATA(WOW_CONTROL) &= 0xfeu;
        return;
    }

    XDATA(WOW_CONTROL) = flags;
    XDATA(WOW_GPIO_PIN) = parameters[1];
    XDATA(WOW_GPIO_DURATION) = parameters[2];
    XDATA(WOW_GPIO_PULSES) = parameters[3];
    XDATA(WOW_GPIO_OPTIONS) = (XDATA(WOW_GPIO_OPTIONS) & 0xe1u) | (parameters[4] & 0x1eu);
    XDATA(WOW_GPIO_EXTRA) = parameters[5];
    XDATA(REG_WOW_CONTROL) |= flags & (WOW_MAGIC_ENABLE | WOW_UNICAST_ENABLE);
}

/* Remote control parameter writes before the RX/TX transition in H2C 0x81. */
void wowlan_set_offload_fields(const unsigned char *parameters)
{
    unsigned char flags = parameters[0];
    unsigned char options = parameters[1];
    unsigned char action = parameters[2];

    XDATA(WOW_REMOTE_FLAGS) = flags;
    XDATA(WOW_REMOTE_OPTIONS) = (XDATA(WOW_REMOTE_OPTIONS) & 0xe0u) | (options & 0x1fu);
    XDATA(WOW_REMOTE_ACTION) = (XDATA(WOW_REMOTE_ACTION) & 0xceu) | (action & 0x31u);
    XDATA(WOW_RX_RING_LIMIT) = XDATA(REG_RXFF_BOUNDARY + 1);
    XDATA(WOW_RX_RING_LIMIT + 1) = XDATA(REG_RXFF_BOUNDARY);
}

/* H2C 0x03, stock 0x7c15. Bit 1 gates the interval update. */
void wowlan_configure_keepalive(const unsigned char *parameters)
{
    unsigned char flags = parameters[0];

    XDATA(WOW_KEEPALIVE_FLAGS) = (XDATA(WOW_KEEPALIVE_FLAGS) & 0xfau) | (flags & 0x05u);
    if (flags & 0x02u)
        XDATA(WOW_KEEPALIVE_INTERVAL) = parameters[1];
}

/* H2C 0x82, stock 0x7e66. */
void wowlan_set_ciphers(const unsigned char *parameters)
{
    XDATA(WOW_PAIRWISE_CIPHER) = parameters[0];
    XDATA(WOW_GROUP_CIPHER) = parameters[1];
}

static void set_reserved_pages(unsigned int destination, const unsigned char *parameters)
{
    unsigned char boundary = XDATA(REG_TDECTRL + 1);
    unsigned char page;

    for (page = 0; page < 7; ++page)
        XDATA(destination + page) = boundary + parameters[page];
}

/* H2C 0x00, stock 0x7019. Station templates use their own reserved pages. */
void wowlan_set_station_pages(const unsigned char *parameters)
{
    set_reserved_pages(0x8009u, parameters);
}

/* H2C 0x83 and 0x84, stock 0x5783 and 0x7e74. These images add the TX
 * boundary to each offset, including offset zero.
 */
void wowlan_set_aoac_pages(const unsigned char *parameters)
{
    set_reserved_pages(WOW_AOAC_PAGES, parameters);
}

void wowlan_set_aoac_extra_pages(const unsigned char *parameters)
{
    set_reserved_pages(WOW_AOAC_EXTRA_PAGES, parameters);
}

/* H2C 0x88, stock 0x7ec8. The report follows the same page numbering. */
void wowlan_set_report_pages(const unsigned char *parameters)
{
    unsigned char boundary = XDATA(REG_TDECTRL + 1);

    XDATA(WOW_NLO_PAGE) = boundary + parameters[0];
    XDATA(WOW_REPORT_PAGE) = boundary + parameters[1];
}
