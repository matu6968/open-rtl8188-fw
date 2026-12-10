#include "mcs51_access.h"
#include "regs.h"
#include "xram.h"

#include "rate.h"
#include "rom.h"

DATA_AT(iram_64, 0x64);
DATA_AT(iram_6b, 0x6b);
DATA_AT(iram_6d, 0x6d);

DATA_AT(MACID_INDEX, 0x63);
#define LAST_REPORTED_RATE 0x8fbc
#define PAUSED_RATE_BITMAP 0x8f75
#define RATE_REPORT_COUNT 0x94a8
#define OVERRIDE_FLAGS 0x9445

static void publish_rate_report(unsigned char signal)
{
    XDATA(REPORT_RATE) = iram_6d;
    XDATA(REPORT_SIGNAL) = signal;
    rom_queue_macid_rate_report(MACID_INDEX);
}

static void apply_host_rate_override(unsigned int rate_register)
{
    iram_64 = XDATA(HOST_OVERRIDE + 2);
    XDATA(OVERRIDE_FLAGS) = XDATA(HOST_OVERRIDE + 3);
    if (XDATA(rate_register) == iram_64)
        return;

    XDATA(rate_register) = iram_64;
    XDATA(rate_register + 5) = (XDATA(rate_register + 5) & 0xfc) | (XDATA(OVERRIDE_FLAGS) & 3);
    XDATA(REPORT_RATE) = iram_64;
    XDATA(REPORT_SIGNAL) = 0xff;
    rom_queue_macid_rate_report(MACID_INDEX);
}

/* The hardware rate report is eligible only for enabled stations using
 * firmware rate control and with at least one sampled TX counter.
 */
static unsigned char has_macid_rate_sample(unsigned char macid)
{
    unsigned int descriptor = 0x893eu + ((unsigned int)macid << 4) + ((unsigned int)macid << 1);

    if (!rom_macid_is_enabled(macid) || (XDATA(descriptor + 1) & 0x80))
        return 0;
    if (XDATA(PAUSED_RATE_BITMAP + (macid >> 3)) & (1u << (macid & 7)))
        return 0;
    if (XDATA(descriptor + 2) != 0 || XDATA(descriptor + 3) != 0 || XDATA(descriptor + 4) != 0)
        return 1;
    return 0;
}

/* Stock 0x9b57. Publish rate changes and apply host overrides before
 * the optional per-station rate adaptation that starts at 0x9c3d.
 */
void service_primary_work_followup(void)
{
    iram_6b = XDATA(0x0485);
    ++XDATA(RATE_REPORT_COUNT);

    for (MACID_INDEX = 0; MACID_INDEX < XDATA(MACID_COUNT); ++MACID_INDEX) {
        unsigned char macid = MACID_INDEX;
        unsigned int rate_register = 0x8100u + ((macid & 0x0f) << 4);

        iram_6d = XDATA(rate_register);
        if (XDATA(LAST_REPORTED_RATE + macid) != iram_6d) {
            publish_rate_report(0);
            XDATA(LAST_REPORTED_RATE + MACID_INDEX) = iram_6d;
        }

        if (XDATA(HOST_OVERRIDE) == 1 && XDATA(HOST_OVERRIDE + 1) == MACID_INDEX) {
            apply_host_rate_override(rate_register);
        } else if (has_macid_rate_sample(MACID_INDEX)) {
            adapt_macid_rate_from_samples();
        }
    }
}
