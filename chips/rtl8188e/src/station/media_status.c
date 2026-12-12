#include "mcs51_access.h"
#include "regs.h"
#include "station.h"

DATA_AT(MEDIA_PARAM_SPACE, 0x54);
DATA_AT(MEDIA_PARAM_HIGH, 0x55);
DATA_AT(MEDIA_PARAM_LOW, 0x56);
DATA_AT(MEDIA_CURRENT_MACID, 0x57);
DATA_AT(MEDIA_FIRST_MACID, 0x58);
DATA_AT(MEDIA_LAST_MACID, 0x59);

#define STATION_MODE_FLAGS 0x8146u
#define MACID_BITMAP 0x8138u
#define MACID_BITMAP_LAST 63

/* Stock 0x73ad, H2C 0x01. A report can address one MACID or an inclusive range. */
void apply_media_status(const volatile __xdata unsigned char *parameters)
{
    unsigned int parameter_address = (unsigned int)parameters;
    unsigned char mode;

    MEDIA_PARAM_SPACE = 1;
    MEDIA_PARAM_HIGH = (unsigned char)(parameter_address >> 8);
    MEDIA_PARAM_LOW = (unsigned char)parameter_address;
    MEDIA_FIRST_MACID = parameters[1];
    MEDIA_LAST_MACID = (parameters[0] & 2) ? parameters[2] : MEDIA_FIRST_MACID;

    MEDIA_CURRENT_MACID = MEDIA_FIRST_MACID;
    while (MEDIA_CURRENT_MACID <= MEDIA_LAST_MACID && MEDIA_CURRENT_MACID <= MACID_BITMAP_LAST) {
        update_active_macid(MEDIA_CURRENT_MACID, parameters[0] & 1);
        ++MEDIA_CURRENT_MACID;
    }
    if (MEDIA_FIRST_MACID != 0 || (XDATA(MACID_BITMAP) & 1))
        return;

    reset_station_mac();
    XDATA(REG_TCR) &= 0x7f;
    set_transmit_pause(0);
    set_station_timing(1, 0x0c);
    mode = XDATA(STATION_MODE_FLAGS) & 0xf7;
    XDATA(STATION_MODE_FLAGS) = mode;
    XDATA(STATION_MODE_FLAGS) = mode & 0xbf;
    XDATA(STATION_MODE_FLAGS) = mode & 0x3f;
}
