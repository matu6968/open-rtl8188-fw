#include "mcs51_access.h"
#include "regs.h"
#include "runtime.h"
#include "station.h"

#define STATION_MODE_FLAGS 0x8146u
#define STATION_TIMING_FLAGS 0x8147u
#define BEACON_TIMER_FLAGS 0x8148u
#define BEACON_TIMING_OPTION 0x8149u
#define BEACON_TIMEOUT 0x0157u

static void reset_beacon_timing_options(void)
{
    XDATA(STATION_MODE_FLAGS) &= 0xfb;
    XDATA(0x8154) = 0;
    XDATA(0x8155) = 0;
    XDATA(0x814f) = 0;
    XDATA(STATION_TIMING_FLAGS) &= 0xf7;
    XDATA(STATION_TIMING_FLAGS) &= 0xbf;

    enable_fw_irq_bits(2, 1);
    enable_fw_irq_bits(2, 2);
    IDATA(0x48) &= 0xef;
    XDATA(REG_FTIMR + 3) = IDATA(0x48);
}

/* Stock 0x4e46. Apply the beacon and receive interrupt configuration
 * appropriate for the newly selected station power mode.
 */
static void configure_power_mode(void)
{
    if (!XDATA(STATION_POWER_MODE)) {
        IDATA(0x3f) &= 0x87;
        XDATA(REG_FWIMR + 2) = IDATA(0x3f);
        IDATA(0x40) &= 0xfd;
        XDATA(REG_FWIMR + 3) = IDATA(0x40);
        IDATA(0x47) &= 0x37;
        XDATA(REG_FTIMR + 2) = IDATA(0x47);
        XDATA(BEACON_TIMEOUT) = 0;
        XDATA(REG_FTISR) = 2;
        if (XDATA(0x8138) & 1) {
            request_station_transition(0x0c01);
        } else {
            reset_station_mac();
            XDATA(REG_TCR) &= 0x7f;
            set_transmit_pause(0);
            set_station_timing(1, 0x0c);
            XDATA(STATION_MODE_FLAGS) &= 0xbf;
            XDATA(STATION_MODE_FLAGS) &= 0x7f;
        }
        XDATA(STATION_MODE_FLAGS) &= 0xf7;
        XDATA(REG_RCR + 2) &= 0xf8;
        return;
    }

    XDATA(REG_FWISR + 2) = 0x78;
    XDATA(REG_FWISR + 3) = 2;
    enable_fw_irq_bits(2, 0x78);
    enable_fw_irq_bits(3, 2);
    XDATA(REG_RCR + 2) |= 7;
    XDATA(REG_DRVERLYINT) = XDATA(0x8158);
    if (XDATA(0x8138) & 1) {
        XDATA(STATION_TIMING_FLAGS) &= 0xfb;
        if (!(XDATA(0x814e) & 4))
            request_station_transition(0x0401);
    } else {
        XDATA(STATION_TIMING_FLAGS) |= 4;
    }
}

/* Stock 0x7799. Modes 1 and 2 update the initial beacon retry interval. */
static void apply_beacon_retry_option(unsigned char selector, unsigned char period) __reentrant
{
    if (selector == 1) {
        XDATA(0x8151) = 2;
    } else if (selector == 2) {
        XDATA(0x8151) = period ? period - 1 : XDATA(0x81ab);
    } else {
        return;
    }

    XDATA(0x8152) = XDATA(0x8151);
    XDATA(STATION_TIMING_FLAGS) |= 8;
}

/* H2C 0x20, stock 0x6452. Preserve the parameter pointer scratch used by
 * the stock command and station power helpers.
 */
void apply_power_mode(const volatile __xdata unsigned char *parameters)
{
    unsigned int address = (unsigned int)parameters;
    unsigned char mode = parameters[0];
    unsigned char timing = parameters[1];
    unsigned char flags = parameters[3];

    XDATA(0x823b) = 1;
    XDATA(0x823c) = (unsigned char)(address >> 8);
    XDATA(0x823d) = (unsigned char)address;
    XDATA(STATION_POWER_MODE) = mode & 0x7f;
    XDATA(0x814c) = mode >> 7;
    XDATA(BEACON_TIMING_OPTION) = (XDATA(BEACON_TIMING_OPTION) & 0xf0) | (timing >> 4);
    XDATA(STATION_MODE_FLAGS) = (XDATA(STATION_MODE_FLAGS) & 0xfd) | ((flags & 1) << 1);
    XDATA(BEACON_TIMER_FLAGS) = (XDATA(BEACON_TIMER_FLAGS) & 0xfd) | ((flags & 4) >> 1);
    XDATA(BEACON_TIMING_OPTION) = (XDATA(BEACON_TIMING_OPTION) & 0x0f) | (timing << 4);
    XDATA(0x814a) = parameters[2];
    set_station_timing(2, parameters[4]);

    XDATA(0x823e) = 1;
    XDATA(0x823f) = (unsigned char)(address >> 8);
    XDATA(0x8240) = (unsigned char)address;
    reset_beacon_timing_options();
    configure_power_mode();
    if (XDATA(STATION_POWER_MODE)) {
        apply_beacon_retry_option(parameters[1] & 0x0f, parameters[2]);
        XDATA(0x829d) = 1;
        update_station_interrupt_window();
    }

    XDATA(0x01b9) = 1;
    XDATA(0x01b8) = 1;
    XDATA(0x01ba) = XDATA(STATION_POWER_MODE);
    XDATA(0x01bb) = XDATA(0x814d);
    XDATA(0x01be) = XDATA(BEACON_TIMING_OPTION) & 0x0f;
}
