#include "mcs51_access.h"
#include "regs.h"

#include "irq.h"
#include "kernel.h"
#include "rom.h"

#define REPORT_RING 0x8000
#define REPORT_CONSUMER_SHADOW 0x9461
#define REPORT_EVENT 0x9452
#define REPORT_LENGTH 0x9460
#define REPORT_WORK 0x04

/* Stock 0xb5df. The hardware ring reserves index 15 on the acknowledgement
 * side. The report payload is read before that index is wrapped.
 */
void handle_tx_report_interrupt(void)
{
    unsigned char producer;
    unsigned char consumer;
    unsigned int report_address;
    unsigned char i;

    XDATA(0x9451) = 0;
    producer = XDATA(REPORT_PRODUCER);
    consumer = XDATA(REPORT_CONSUMER);
    XDATA(REPORT_CONSUMER_SHADOW) = consumer;
    if (consumer == producer)
        return;

    XDATA(REPORT_EVENT) = 3;
    XDATA(REPORT_LENGTH) = 8;
    report_address = REPORT_RING + (((consumer + 1) & 0x0f) << 3);
    for (i = 0; i < 8; ++i)
        XDATA(REPORT_EVENT + 2 + i) = XDATA(report_address + i);
    rom_enqueue_firmware_event(REPORT_EVENT);

    XDATA(REPORT_CONSUMER_SHADOW) = (XDATA(REPORT_CONSUMER_SHADOW) + 1) & 0x0f;
    if (XDATA(REPORT_CONSUMER_SHADOW) == 15)
        XDATA(REPORT_CONSUMER_SHADOW) = 0;
    XDATA(REPORT_CONSUMER) = XDATA(REPORT_CONSUMER_SHADOW);
    if (XDATA(0x9451))
        signal_secondary_work(REPORT_WORK);
    else
        queue_firmware_work(REPORT_WORK);
}
