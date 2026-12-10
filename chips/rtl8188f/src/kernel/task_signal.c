#include "mcs51_access.h"
#include "xram.h"

#include "kernel.h"

#define TASK_COUNT 3

/* Stock 0x8627. Task flags live in upper IDATA, separate from SP and DPTR.
 * The old bit 2 is reported to the caller. A valid task re-enables EA.
 */
unsigned char signal_scheduler_task(unsigned char task)
{
    unsigned char address;
    unsigned char previous;
    unsigned char pending;

    if (task >= TASK_COUNT)
        return 0xff;

    address = TASK_STATUS_BASE + task * 2;
    EA = 0;
    previous = IDATA(address);
    pending = previous | 0x04;
    if ((previous & 0x21) == 0x21)
        pending |= 0x10;
    IDATA(address) = pending;
    EA = 1;
    return (previous >> 2) & 1;
}
