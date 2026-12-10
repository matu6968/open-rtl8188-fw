#include "mcs51_access.h"
#include "xram.h"

#include "h2c.h"
#include "rate.h"
#include "rom.h"

#define RATE_DESCRIPTOR_BASE 0x893e
#define RATE_MASK_BASE 0x8200
#define RATE_MASK_STRIDE 8u
#define RATE_MASK_BYTES 4
#define RATE_FLAGS_BASE 0x8fcc

/* Stock 0xa03d. Command 0x40 sets the station's rate ID, width, SGI and
 * supported-rate bitmap, then invokes the ROM's rate selection routine.
 */
void configure_macid_rate(void) __reentrant
{
    unsigned char macid = read_saved_h2c_byte(0) & 0x7f;
    unsigned char rate = read_saved_h2c_byte(1);
    unsigned char control;
    unsigned char flags;
    unsigned char width;
    /* A descriptor is 18 bytes. Keep the arithmetic in registers so SDCC's
     * multiply helper cannot allocate parameters in scheduler-owned IDATA.
     */
    unsigned int descriptor = RATE_DESCRIPTOR_BASE
                            + ((unsigned int)macid << 4) + ((unsigned int)macid << 1);

    XDATA(0x93c7) = rate & 0x1f;
    XDATA(0x93c6) = rate >> 7;

    control = read_saved_h2c_byte(2);
    width = control & 3;
    XDATA(0x93c9) = (control >> 4) & 3;
    XDATA(0x93c8) = (control >> 6) & 1;

    flags = read_saved_h2c_byte(2);
    XDATA(0x93cb) = (flags >> 3) & 1;
    XDATA(0x93cc) = (flags >> 2) & 1;

    XDATA(descriptor + 1) = (XDATA(descriptor + 1) & 0x7f) | (control & 0x80);
    XDATA(descriptor + 1) = (XDATA(descriptor + 1) & 0xbf) | (XDATA(0x93c8) << 6);
    if (flags & 0x08)
        return;

    XDATA(descriptor) = (XDATA(descriptor) & 0xe0) | (XDATA(0x93c7) & 0x1f);
    XDATA(descriptor + 1) = (XDATA(descriptor + 1) & 0xfc) | width;
    XDATA(descriptor + 1) = (XDATA(descriptor + 1) & 0xf3) | (width << 2);
    XDATA(descriptor) = (XDATA(descriptor) & 0xdf) | ((XDATA(0x93c6) & 1) << 5);
    XDATA(descriptor + 1) = (XDATA(descriptor + 1) & 0xcf) | ((XDATA(0x93c9) & 3) << 4);
    XDATA(RATE_FLAGS_BASE + macid) &= 0xfb;
    XDATA(RATE_FLAGS_BASE + macid) |= XDATA(0x93cc) << 2;

    if (XDATA(MEDIA_FEATURE_STATUS)) {
        unsigned char mask = read_saved_h2c_byte(3) & 0x1f;
        write_saved_h2c_byte(((unsigned int)mask << 8) | 3);
        for (XDATA(0x93ca) = 1; XDATA(0x93ca) < RATE_MASK_BYTES; ++XDATA(0x93ca))
            write_saved_h2c_byte(3 + XDATA(0x93ca));
    }
    if ((XDATA(0x92c1) & 7) == 5 && width == 1)
        XDATA(0x92c6) = 1;

    for (XDATA(0x93ca) = 0; XDATA(0x93ca) < RATE_MASK_BYTES; ++XDATA(0x93ca)) {
        unsigned char i = XDATA(0x93ca);
        unsigned char mask = read_saved_h2c_byte(3 + i);
        XDATA(RATE_MASK_BASE + RATE_MASK_STRIDE * macid + i) = mask;
    }
    rom_apply_macid_rate(macid);
}
