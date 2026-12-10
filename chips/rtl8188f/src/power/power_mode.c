#include "mcs51_access.h"
#include "regs.h"
#include "xram.h"

#include "h2c.h"
#include "power.h"
#include "rom.h"

/* Stock 0x903f through 0x9090. Decode timing and option fields. */
void apply_power_mode_parameters(void)
{
    unsigned char mode = read_saved_h2c_byte(0);
    unsigned char timing;
    unsigned char flags;

    XDATA(POWER_MODE) = mode & 0x7f;
    XDATA(0x85c6) = mode >> 7;

    timing = read_saved_h2c_byte(1);
    XDATA(0x85c3) = (XDATA(0x85c3) & 0xf0) | (timing >> 4);

    flags = read_saved_h2c_byte(3);
    XDATA(POWER_FLAGS) = (XDATA(POWER_FLAGS) & 0xfd) | ((flags & 1) << 1);
    XDATA(BEACON_TIMING_FLAGS) = (XDATA(BEACON_TIMING_FLAGS) & 0xfb) | (flags & 0x04);

    XDATA(0x85c3) = (XDATA(0x85c3) & 0x0f) | (timing << 4);
    XDATA(0x85c4) = read_saved_h2c_byte(2);
}

/* Stock 0x9091 through 0x9108. With extended options present, cap the
 * requested index and apply the minimum timing value used by the ROM.
 */
void handle_power_mode(void)
{
    unsigned char extended;

    apply_power_mode_parameters();
    extended = read_saved_h2c_byte(6);
    if (extended & 1) {
        unsigned char index = (extended >> 1) & 7;
        if (index >= 4) {
            XDATA(0x85d8) = 3;
            write_saved_h2c_byte(((unsigned int)extended << 8) | 6);
        } else {
            XDATA(0x85d8) = index;
        }

        extended = read_saved_h2c_byte(6) >> 4;
        if (extended >= 4)
            XDATA(0x85cd) = extended;
        else
            XDATA(0x85cd) = 4;
    }

    rom_set_power_parameter(0x0200u | read_saved_h2c_byte(4));
    rom_apply_saved_power_mode();
    XDATA(TRANSITION_GROUP) = 1;
    XDATA(TRANSITION_REASON) = 1;
    XDATA(0x01ba) = XDATA(POWER_MODE);
    XDATA(0x01bb) = XDATA(POWER_REQUESTED);
    XDATA(0x01be) = XDATA(0x85c3) & 0x0f;
}
