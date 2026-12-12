#include "mcs51_access.h"
#include "mailboxes.h"
#include "regs.h"
#include "rom.h"

#define C2H_QUEUE 0x809du
#define C2H_QUEUE_READ 0x8133u
#define C2H_QUEUE_WRITE 0x8134u
#define C2H_SEQUENCE 0x82a6u
#define C2H_EVENT_SIZE 15
#define C2H_LENGTH_OFFSET 14
#define C2H_HEADER_SIZE 2
#define C2H_WAIT_LIMIT 1000

static unsigned int event_address(unsigned char index)
{
    /* A 15-byte stride avoids the SDCC multiplication routine's static RAM. */
    return C2H_QUEUE + ((unsigned int)index << 4) - index;
}

/* Stock 0x6a16. Queue the fixed-size event record with interrupts masked. */
void queue_controller_event(const volatile __xdata unsigned char *event) __critical
{
    unsigned char read;
    unsigned char write;
    unsigned int destination;

    read = XDATA(C2H_QUEUE_READ);
    write = XDATA(C2H_QUEUE_WRITE);
    if ((read == 0 && write == HOST_QUEUE_LENGTH - 1) || write == (unsigned char)(read - 1)) {
        XDATA(0x01c1) |= 2;
    } else {
        destination = event_address(write);
        rom_copy_xdata(((unsigned long)destination << 16) | (unsigned int)event, C2H_EVENT_SIZE);
        if (++XDATA(C2H_QUEUE_WRITE) == HOST_QUEUE_LENGTH)
            XDATA(C2H_QUEUE_WRITE) = 0;
    }
}

/* Stock 0x6ea7, for the C2H host-owned flag at 0x01af. */
static unsigned char await_host_event_slot(void)
{
    unsigned int count = 0;

    XDATA(0x828e) = REG_C2HEVT_CLEAR >> 8;
    XDATA(0x828f) = REG_C2HEVT_CLEAR & 0xff;
    XDATA(0x8290) = 0;
    XDATA(0x8291) = 0;
    while (XDATA(REG_C2HEVT_CLEAR) != 0) {
        if (count == C2H_WAIT_LIMIT) {
            XDATA(0x01c0) |= 0x80;
            return 0;
        }
        ++count;
        XDATA(0x8291) = (unsigned char)count;
        XDATA(0x8290) = (unsigned char)(count >> 8);
        rom_delay(10);
    }
    return 1;
}

/* Stock 0x69af and 0x6acb. The host can own one event at a time. */
void flush_controller_event(void) __critical
{
    unsigned char read;
    unsigned char length;
    unsigned int event;

    read = XDATA(C2H_QUEUE_READ);
    if (read != XDATA(C2H_QUEUE_WRITE) && XDATA(REG_C2HEVT_CLEAR) == 0) {
        event = event_address(read);
        XDATA(0x8237) = 1;
        XDATA(0x8238) = (unsigned char)(event >> 8);
        XDATA(0x8239) = (unsigned char)event;
        XDATA(event + 1) = XDATA(C2H_SEQUENCE)++;
        if (await_host_event_slot()) {
            length = XDATA(event + C2H_LENGTH_OFFSET);
            /* A damaged ring record must not write past the event mailbox. */
            if (length > C2H_LENGTH_OFFSET - C2H_HEADER_SIZE)
                length = C2H_LENGTH_OFFSET - C2H_HEADER_SIZE;
            rom_copy_xdata(((unsigned long)REG_C2HEVT_MSG_NORMAL << 16) | event,
                           length + C2H_HEADER_SIZE);
            XDATA(REG_C2HEVT_MSG_NORMAL + C2H_LENGTH_OFFSET) = length;
            XDATA(REG_C2HEVT_CLEAR) = 0xff;
            XDATA(0x01cb) ^= 0x80;
        }
        if (++XDATA(C2H_QUEUE_READ) == HOST_QUEUE_LENGTH)
            XDATA(C2H_QUEUE_READ) = 0;
        if (XDATA(C2H_QUEUE_READ) != XDATA(C2H_QUEUE_WRITE))
            XDATA(HOST_WORK_FLAGS) |= HOST_WORK_C2H;
    }
}
