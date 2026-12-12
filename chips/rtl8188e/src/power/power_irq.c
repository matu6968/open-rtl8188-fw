#include "mcs51_access.h"
#include "regs.h"
#include "runtime.h"
#include "station.h"

#define HOST_POWER_REQUEST 0x0083u
#define POWER_REQUEST_CURRENT 0x81c4u
#define POWER_REQUEST_SAMPLE 0x81c5u
#define POWER_REQUEST_RETRIES 0x81c7u

/* Stock 0x6e1f. Use a matching pair of hardware reads if the host updates
 * the request while the MCU is taking its snapshot.
 */
static unsigned char read_host_power_request(void)
{
    unsigned char next;

    XDATA(0x81c6) = 0;
    XDATA(POWER_REQUEST_RETRIES) = 0;
    for (;;) {
        XDATA(POWER_REQUEST_SAMPLE) = XDATA(HOST_POWER_REQUEST);
        next = XDATA(HOST_POWER_REQUEST);
        if (next == XDATA(POWER_REQUEST_SAMPLE))
            break;
        if (XDATA(POWER_REQUEST_RETRIES) >= 100) {
            XDATA(0x01c0) |= 0x40;
            break;
        }
        ++XDATA(POWER_REQUEST_RETRIES);
    }
    return XDATA(POWER_REQUEST_SAMPLE);
}

/* Stock 0x6cf1. Update the early-interrupt interval and keep the lead and
 * window within the limits derived from the new host power mode.
 */
void update_station_interrupt_window(void) __critical
{
    unsigned char lead;
    unsigned char base;
    unsigned char span;
    unsigned char first;
    unsigned char end;
    unsigned char window;
    unsigned int maximum;

    base = XDATA(0x815d);
    span = XDATA(0x815e);
    lead = XDATA(0x8164);
    if (XDATA(0x8147) & 0x80) {
        XDATA(0x8148) |= 1;
    } else {
        if (XDATA(0x8146) & 1) {
            XDATA(0x8160) = XDATA(0x8168) + 4;
            XDATA(0x815f) = XDATA(0x8168) + 3;
        } else {
            XDATA(0x8160) = 2;
            XDATA(0x815f) = 1;
            lead += 2;
        }

        first = XDATA(0x815f);
        if (XDATA(0x815e) <= first) {
            XDATA(0x8153) = lead;
            window = XDATA(0x8160) - span + base;
        } else {
            XDATA(0x8153) = span - first + lead;
            window = XDATA(0x8160) - XDATA(0x815f);
        }
        XDATA(0x8163) = window;

        end = XDATA(0x8160);
        maximum = (unsigned int)end + 10;
        if (XDATA(0x8163) > maximum)
            XDATA(0x8163) = (unsigned char)maximum;
        window = XDATA(0x8163);
        maximum = (unsigned int)window + 0x23;
        if (XDATA(0x8153) > maximum)
            XDATA(0x8153) = (unsigned char)maximum;

        XDATA(0x8157) = 0;
        XDATA(0x8158) = window;
        if (XDATA(REG_DRVERLYINT) != window)
            XDATA(REG_DRVERLYINT) = XDATA(0x8158);
        XDATA(0x8148) &= 0xfe;
    }
}

/* Stock 0x6dc3, reached from the extended interrupt's host-power bit. */
void handle_host_power_interrupt(void)
{
    XDATA(POWER_REQUEST_CURRENT) = read_host_power_request();
    set_station_timing(0, XDATA(POWER_REQUEST_CURRENT) & 1);
    if (XDATA(POWER_REQUEST_CURRENT) & 0x40)
        XDATA(REG_CPWM) = (XDATA(REG_CPWM) & 0x80) ? 0 : 0x80;
    if (XDATA(0x8146) & 1)
        XDATA(REG_TX_REPORT_CTRL) &= 0xdd;
    else
        XDATA(REG_TX_REPORT_CTRL) |= 0x22;
    XDATA(0x829d) = 2;
    update_station_interrupt_window();
}
