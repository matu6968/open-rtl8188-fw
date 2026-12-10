#include "mcs51_access.h"
#include "regs.h"
#include "xram.h"

#include "rate.h"
#include "rom.h"

/* Stock's cells for the station being scanned and the one being reported. */
DATA_AT(FEEDBACK_MACID, 0x75);
DATA_AT(REPORT_MACID, 0x76);
#define FEEDBACK_RETRIES 0x90bc
#define PENDING_RATE 0x94a9

static unsigned int feedback_registers(void)
{
    return 0x8100u + ((REPORT_MACID & 0x0f) << 4);
}

static void apply_feedback_rate(unsigned int rate_and_mode)
{
    XDATA(0x910b) = XDATA(feedback_registers() + 5) & 3;
    rom_apply_sample_rate(((unsigned long)REPORT_MACID << 16) | rate_and_mode);
}

/* Stock 0x9ac9. A completed report accepts the current rate. Repeated
 * incomplete reports retry the pending rate, then restore the saved rate.
 */
static void process_macid_rate_feedback(unsigned char completed)
{
    unsigned char status;

    REPORT_MACID = FEEDBACK_MACID;
    if (completed) {
        apply_feedback_rate((unsigned int)XDATA(feedback_registers()) << 8);
        XDATA(FEEDBACK_RETRIES + REPORT_MACID) = 0;
        status = 1;
    } else {
        status = ++XDATA(FEEDBACK_RETRIES + REPORT_MACID);
        if (status >= 4) {
            rom_restore_macid_rate(REPORT_MACID);
            XDATA(FEEDBACK_RETRIES + REPORT_MACID) = 0;
            status = 3;
        } else {
            unsigned char rate = XDATA(feedback_registers());
            if (status == 2 && XDATA(PENDING_RATE + REPORT_MACID) != 0xff)
                rate = XDATA(PENDING_RATE + REPORT_MACID);
            apply_feedback_rate(((unsigned int)rate << 8) | 1);
            status = 2;
        }
    }

    XDATA(REPORT_RATE) = XDATA(feedback_registers());
    XDATA(REPORT_STATUS) = status;
    rom_queue_macid_rate_report(REPORT_MACID);
}

/* Stock 0xb30f via 0xb29b. Each pending station must have both feedback
 * register validity bits before the rate result can be consumed.
 */
void handle_rate_feedback_interrupt(void)
{
    for (FEEDBACK_MACID = 0; FEEDBACK_MACID < XDATA(MACID_COUNT); ++FEEDBACK_MACID) {
        unsigned char macid = FEEDBACK_MACID;
        unsigned int bitmap = 0x8f75u + (macid >> 3);
        unsigned int registers = 0x8100u + ((macid & 0x0f) << 4);
        unsigned char report;

        if (!rom_macid_is_enabled(macid) || !(XDATA(bitmap) & (1u << (macid & 7))))
            continue;
        if (XDATA(registers + 1) & 0x80) {
            report = XDATA(registers + 2);
            if (report & 0x80) {
                process_macid_rate_feedback(report & 0x40);
                continue;
            }
        }
        XDATA(REG_MCUTST2) |= 0x20;
    }
}
