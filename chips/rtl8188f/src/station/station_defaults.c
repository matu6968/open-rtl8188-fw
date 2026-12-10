#include "mcs51_access.h"
#include "regs.h"
#include "xram.h"

#include "rom.h"
#include "station.h"

/* These are 8051 generic CODE pointer values consumed by firmware rate
 * routines. The pointer table lives in XDATA and retains the native
 * type/high/low byte order. The CODE table locations are part of the ABI.
 */
static const __code struct {
    unsigned int slot;
    unsigned int address;
} rate_table_pointers[] = {
    {0x891e, 0x8200},
    {0x8921, 0x823f},
    {0x8927, 0x82e1},
    {0x892a, 0x82f5},
    {0x892d, 0x831d},
    {0x8933, 0x8331},
    {0x8936, 0x8359},
    {0x8939, 0x8381},
};

static void clear_xdata(unsigned int start, unsigned char length) __reentrant
{
    unsigned int end = start + length;

    while (start != end)
        XDATA(start++) = 0;
}

/* Stock 0xcae9. The slots at 0x8924 and 0x8930 are left alone. */
static void initialize_rate_table_pointers(void)
{
    unsigned char index;

    clear_xdata(0x891b, 3);
    for (index = 0; index < sizeof(rate_table_pointers) / sizeof(rate_table_pointers[0]); ++index) {
        unsigned int slot = rate_table_pointers[index].slot;
        unsigned int address = rate_table_pointers[index].address;

        XDATA(slot) = 0xff;
        XDATA(slot + 1) = address >> 8;
        XDATA(slot + 2) = address;
    }

    XDATA(0x94a8) = 0;
    XDATA(0x9497) = 0;
    for (XDATA(0x93fb) = 0; XDATA(0x93fb) < 5; ++XDATA(0x93fb))
        XDATA(0x94b9u + XDATA(0x93fb)) = 0;
}

/* Stock 0xd01d. Firmware callback from the factory ROM at 0x6933. */
void reset_beacon_tracking(unsigned char reset_limit)
{
    clear_xdata(0x92d6, 0x2d);
    XDATA(0x85dc) = 0;
    XDATA(HISTOGRAM_COUNT) = 0;
    XDATA(0x85df) = 0;
    if (reset_limit == 1) {
        XDATA(0x85e0) = 0x2d;
        XDATA(0x85e1) = 0;
    }
}

/* Stock 0xcd91. */
static void initialize_media_defaults(void)
{
    XDATA(MEDIA_CONTROL) = 0;
    clear_xdata(0x85bd, 3);
    XDATA(0x85c0) = 0x0c;
}

/* Stock 0xbd1e. Establish the initial power state and beacon parameters. */
static void initialize_power_defaults(void)
{
    clear_xdata(0x85c1, 0xac);
    clear_xdata(0x9204, 4);
    XDATA(0x85c4) = 2;
    XDATA(0x85cb) = 1;
    XDATA(0x85cc) = 1;
    XDATA(0x85cd) = 10;
    XDATA(0x85d1) = 0;
    XDATA(0x85d2) = 2;
    XDATA(0x85dd) = XDATA(0x85fb) + 4;
    XDATA(0x85de) = 10;

    XDATA(0x9303) = 4;
    XDATA(0x9303) = 3;
    XDATA(0x9304) = 3;
    XDATA(0x9305) = 0;
    XDATA(0x9306) = 0x64;
    XDATA(0x9307) = 5;
    XDATA(0x9308) = 5;

    rom_set_power_parameter(0x0000);
    rom_set_power_parameter(0x020c);
    rom_set_power_parameter(0x010c);

    switch (XDATA(0x84c5)) {
    case 1:
        XDATA(0x85d0) = 0xdd;
        break;
    case 3:
        XDATA(0x85d0) = 0xd4;
        break;
    default:
        XDATA(0x85d0) = 0x40;
        break;
    }

    XDATA(0x85fb) = ((rom_read_xdata_page_zero(0x2c) & 0x0f) == 5) ? 2 : 0;
    XDATA(0x866d) = 2;
    XDATA(0x866e) = 0x0f;
    XDATA(0x866f) = (XDATA(0x866f) & 1) | 0x28;
    XDATA(0x8670) = 7;
    XDATA(0x85dd) = XDATA(0x85fb) + 4;
    XDATA(0x85de) = 10;
    XDATA(0x85d7) = 0;
    XDATA(0x85d8) = 0;
    rom_reset_beacon_tracking(1);

    XDATA(REG_DRVERLYINT) = 2;
    XDATA(REG_TCR) &= 0x7f;
    XDATA(REG_RCR + 2) &= 0xf8;
    XDATA(REG_TXPAUSE) = 0;
    XDATA(HOST_PARAMETER_25) = 0;
}

/* Stock 0xbc1d. Called after installing the scheduler workers and
 * before signalling host readiness.
 */
void initialize_station_defaults(void)
{
    rom_set_macid_media(0x0000);
    rom_reset_work_queues();
    rom_initialize_macid_rate_state();
    initialize_rate_table_pointers();
    initialize_media_defaults();
    initialize_power_defaults();
    clear_xdata(0x9204, 4);
    clear_xdata(0x9209, 0xb3);
}

/* Stock 0xbb8e. Copy the factory options used after analog startup. */
void load_station_efuse_options(void)
{
    unsigned char options;

    clear_xdata(0x92bd, 11);
    if (read_efuse_into(0x93fb, 0xf9) == 1) {
        options = XDATA(0x93fb);
        XDATA(MEDIA_FEATURE_CONFIG) = options & 1;
        XDATA(0x92be) = options & 8;
        XDATA(MEDIA_ROLE_CONFIG) = options & 4;
    }

    if (read_efuse_into(0x93fb, 0xfb) == 1) {
        options = XDATA(0x93fb);
        if (options & 7)
            XDATA(0x92c1) = options & 7;
        else if (read_efuse_into(0x93fc, 0xfa) == 1)
            XDATA(0x92c1) = XDATA(0x93fc) & 7;
        XDATA(0x92c0) = options >> 5;
    }

    if (read_efuse_into(0x93fb, 0xfd) == 1)
        XDATA(0x92c2) = (XDATA(0x93fb) & 0x0c) >> 2;
}
