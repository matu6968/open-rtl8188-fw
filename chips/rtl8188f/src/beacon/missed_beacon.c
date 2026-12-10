#include "mcs51_access.h"
#include "regs.h"
#include "xram.h"

#include "beacon.h"
#include "power.h"
#include "rom.h"

DATA_AT(iram_75, 0x75);

#define BEACON_HISTOGRAM 0x92d6
#define BEACON_HISTOGRAM_SIZE 45

static void rearm_missed_beacon_timeout(void)
{
    XDATA(POWER_INHIBIT) |= 2;
    XDATA(0x916e) = 0;
    XDATA(0x916f) = XDATA(0x866e);
    rom_reload_beacon_timeout();
    XDATA(POWER_FLAGS) |= 4;
}

static void dispatch_beacon_power_mode(void)
{
    XDATA(POWER_INHIBIT) |= 1;
    if ((XDATA(0x85c3) & 0x0f) == 2)
        rom_recover_beacon_power_mode();
    else
        rom_service_beacon_power_mode();
}

/* Stock 0xb78c. The station follows the controller's buffered beacon
 * status when the media-specific timing mode is disabled.
 */
static void handle_station_beacon_flags(void)
{
    unsigned char flags = XDATA(0x06a9);

    iram_75 = flags;
    if (!(flags & 0xc0)) {
        XDATA(POWER_INHIBIT) &= 0xfc;
        service_deferred_power_change();
        return;
    }

    if (flags & 0x40) {
        if (XDATA(POWER_MODE) == 1)
            dispatch_beacon_power_mode();
    } else {
        XDATA(POWER_INHIBIT) &= 0xfe;
    }
    if (iram_75 & 0x80)
        rearm_missed_beacon_timeout();
    else
        XDATA(POWER_INHIBIT) &= 0xfd;
}

/* Stock 0xc62b. Media mode two has an independent buffered-frame gate. */
static void handle_media_beacon_flags(void)
{
    unsigned char flags = XDATA(0x06a9);

    XDATA(0x9451) = flags;
    if (!(flags & 0xc0)) {
        XDATA(POWER_INHIBIT) &= 0xfc;
        return;
    }

    if (flags & 0x40) {
        if (XDATA(POWER_MODE) != 2) {
            dispatch_beacon_power_mode();
        } else if (!(XDATA(POWER_FLAGS) & 2)) {
            XDATA(POWER_INHIBIT) |= 1;
            rom_service_beacon_power_mode();
        } else if ((XDATA(0x85c3) & 0x0f) == 1) {
            XDATA(POWER_INHIBIT) |= 4;
            rom_handle_buffered_beacon(1);
        }
    } else {
        XDATA(POWER_INHIBIT) &= 0xfe;
    }
    if (XDATA(0x9451) & 0x80)
        rearm_missed_beacon_timeout();
    else
        XDATA(POWER_INHIBIT) &= 0xfd;
}

static unsigned long read_tsf_snapshot(unsigned int address) __reentrant
{
    unsigned long tsf = XDATA(address++);
    tsf = (tsf << 8) | XDATA(address++);
    tsf = (tsf << 8) | XDATA(address++);
    return (tsf << 8) | XDATA(address);
}

static unsigned char find_histogram_boundary(unsigned int threshold)
{
    XDATA(0x9453) = 0;
    for (XDATA(0x9451) = 0; XDATA(0x9451) < BEACON_HISTOGRAM_SIZE; ++XDATA(0x9451)) {
        XDATA(0x9453) += XDATA(BEACON_HISTOGRAM + XDATA(0x9451));
        if (XDATA(0x9453) > threshold)
            return 1;
    }
    return 0;
}

/* Stock 0xcea1. Keep a histogram of measured beacon window offsets.
 * The low and high cumulative boundaries set the next listening window.
 */
static void update_beacon_tracking(void)
{
    unsigned long last_received;
    unsigned long missed;
    unsigned int samples;
    unsigned char offset;
    unsigned char early_threshold;

    XDATA(0x9451) = 0;
    XDATA(0x9452) = 0;
    XDATA(0x9453) = 0;
    last_received = read_tsf_snapshot(0x92d2);
    missed = read_tsf_snapshot(0x92ce);
    if (missed >= last_received) {
        offset = (unsigned char)((missed - last_received) >> 10);
        offset += 10 - XDATA(0x85dd);
        if (XDATA(POWER_FLAGS) & 1)
            offset += XDATA(0x85fb) + 4 - XDATA(0x9303);
        else
            offset -= XDATA(0x9304);
        XDATA(0x9452) = offset;
        if (offset < BEACON_HISTOGRAM_SIZE) {
            ++XDATA(BEACON_HISTOGRAM + offset);
            ++XDATA(HISTOGRAM_COUNT);
            rom_write_xdata_page_zero(0xfe00u | XDATA(HISTOGRAM_COUNT));
        }
    }

    samples = (unsigned int)XDATA(0x9305) << 8;
    samples |= XDATA(0x9306);
    if (XDATA(HISTOGRAM_COUNT) <= samples)
        return;

    early_threshold = XDATA(0x9307);
    if (find_histogram_boundary(early_threshold))
        XDATA(0x9454) = XDATA(0x9451);
    if (find_histogram_boundary(samples - early_threshold))
        XDATA(0x9455) = XDATA(0x9451);
    XDATA(0x85e0) = XDATA(0x9454);
    XDATA(0x85e1) = XDATA(0x9455);
    if (XDATA(0x85e0) >= 10) {
        XDATA(0x85d8) = XDATA(0x85e0) - 10;
        XDATA(0x85d7) = 0;
    } else {
        XDATA(0x85d8) = 0;
        XDATA(0x85d7) = 10 - XDATA(0x85e0);
    }
    XDATA(0x85de) = XDATA(0x85e1) - XDATA(0x85e0);
    if (XDATA(POWER_FLAGS) & 1)
        XDATA(0x85de) += XDATA(0x9303) + 1;
    else
        XDATA(0x85de) += XDATA(0x9304) + 1;
    if (XDATA(0x85de) < 10)
        XDATA(0x85de) = 10;
    XDATA(0x85de) += 2;
    rom_update_beacon_timing();
    rom_reset_beacon_tracking(0);
}

/* Stock 0xc356. Capture the timer, update the beacon tracking window and
 * switch the interrupt masks around the controller's countdown state.
 */
void service_missed_beacon(void)
{
    if (rom_macid_is_enabled(0) == 1 && XDATA(POWER_MODE)) {
        XDATA(0x92ce) = XDATA(BEACON_TSF_TIMER + 3);
        XDATA(0x92cf) = XDATA(BEACON_TSF_TIMER + 2);
        XDATA(0x92d0) = XDATA(BEACON_TSF_TIMER + 1);
        XDATA(0x92d1) = XDATA(BEACON_TSF_TIMER);
        XDATA(0x0157) = 0;
        XDATA(REG_FTISR) = 2;
        XDATA(POWER_INHIBIT) &= 0xec;
        if ((XDATA(0x85c3) >> 4) < 3) {
            if (XDATA(MEDIA_CONTROL) & 1)
                handle_media_beacon_flags();
            else
                handle_station_beacon_flags();
        }

        if ((XDATA(0x85c3) >> 4) == 1) {
            XDATA(0x85cc) = XDATA(0x06ab);
            if (XDATA(0x06a9) & 0x20)
                XDATA(0x85cb) = XDATA(0x06aa);
            if (!XDATA(0x85cc))
                XDATA(0x85cc) = XDATA(0x85cb);
        }
        update_beacon_tracking();
        XDATA(0x85ce) = 0;
        XDATA(REG_DRVERLYINT) = XDATA(0x85d2);

        if (XDATA(POWER_CONTROL) & 8) {
            if (!(XDATA(POWER_CONTROL) & 0x40)) {
                if (XDATA(0x85cb) == XDATA(0x85cc) && XDATA(0x85cb)) {
                    XDATA(POWER_CONTROL) |= 0x40;
                    XDATA(0x0573) = XDATA(0x85cb);
                    XDATA(REG_FTISR + 3) = 0x10;
                    rom_enable_extended_interrupt_bits(0x0310);
                    rom_disable_fw_interrupt_bits(0x0201);
                    rom_disable_fw_interrupt_bits(0x0202);
                    --XDATA(0x85cc);
                }
            } else if ((XDATA(0x85c3) >> 4) == 1 && XDATA(0x85cb) != XDATA(0x85cc) &&
                       XDATA(0x0573) != XDATA(0x85cc) && (XDATA(POWER_CONTROL) & 4)) {
                XDATA(POWER_CONTROL) &= 0xbf;
                XDATA(REG_FTISR + 3) = 0x10;
                rom_disable_extended_interrupt_bits(0x0310);
                rom_enable_fw_interrupt_bits(0x0201);
                rom_enable_fw_interrupt_bits(0x0202);
            }
        }
        XDATA(POWER_CONTROL) |= 4;
    }
    if (!(XDATA(MEDIA_CONTROL) & 2))
        XDATA(POWER_CONTROL) |= 4;
}
