#include "mcs51_access.h"

#include "kernel.h"
#include "rom.h"
#include "station.h"

#define EFUSE_READ_LO 0x941a
#define EFUSE_READ_FALLBACK 0x941b
#define EFUSE_SETTINGS 0x941c
#define EFUSE_REPORT_PATH 0x93fb
#define EFUSE_REPORT_OPTIONS 0x93fc
#define EFUSE_REPORT_RADIO 0x940b

static void read_efuse_options(void)
{
    unsigned char primary;
    unsigned char fallback;

    if (read_efuse_into(EFUSE_READ_LO, 0xfb) == 1) {
        primary = XDATA(EFUSE_READ_LO);
        XDATA(0x9422) = primary;
        if (((primary & 7) == 0 || (primary & 0xe0) == 0) &&
            read_efuse_into(EFUSE_READ_FALLBACK, 0xfa) == 1) {
            fallback = XDATA(EFUSE_READ_FALLBACK);
            if ((primary & 7) == 0)
                XDATA(0x9422) |= fallback & 7;
            if ((primary & 0xe0) == 0)
                XDATA(0x9422) |= fallback & 0xe0;
        }
    }

    if (read_efuse_into(EFUSE_READ_LO, 0xfd) == 1) {
        primary = XDATA(EFUSE_READ_LO);
        XDATA(0x9423) = primary & 0xcc;
        if (!(primary & 0x0c))
            XDATA(0x9423) |= (primary & 3) << 2;
        if (!(primary & 0xc0))
            XDATA(0x9423) |= (primary & 0x30) << 2;
    }
}

/* Stock 0x8833. The startup diagnostic at XDATA 0x01a0 requests this
 * report through the debug register window. The same records can be
 * sent through the ordinary firmware event queue.
 */
void report_station_efuse(unsigned char use_queue)
{
    unsigned char i;

    XDATA(EFUSE_REPORT_PATH) = use_queue;
    for (i = 0; i < 6; ++i) {
        if (read_efuse_into(EFUSE_READ_LO, 0xf4u + i) == 1)
            XDATA(EFUSE_SETTINGS + i) = XDATA(EFUSE_READ_LO);
    }
    read_efuse_options();
    for (i = 0; i < 5; ++i) {
        unsigned char offset = i == 4 ? 0xfc : 0xf0 + i;
        if (read_efuse_into(EFUSE_READ_LO, offset) == 1)
            XDATA(0x9424u + i) = XDATA(EFUSE_READ_LO);
    }

    XDATA(EFUSE_REPORT_OPTIONS) = 0x19;
    XDATA(0x940a) = 8;
    for (i = 0; i < 8; ++i)
        XDATA(0x93feu + i) = XDATA(EFUSE_SETTINGS + i);
    XDATA(EFUSE_REPORT_RADIO) = 0x1a;
    XDATA(0x9419) = 5;
    for (i = 0; i < 5; ++i)
        XDATA(0x940du + i) = XDATA(0x9424u + i);
    if (XDATA(EFUSE_REPORT_PATH) == 1) {
        rom_enqueue_firmware_event(EFUSE_REPORT_OPTIONS);
        rom_enqueue_firmware_event(EFUSE_REPORT_RADIO);
        signal_secondary_work(4);
    } else {
        rom_publish_efuse_debug_report();
    }
}
