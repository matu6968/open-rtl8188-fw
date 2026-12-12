#include "mcs51_access.h"
#include "mailboxes.h"
#include "runtime.h"

#define HOST_WORK_AUXILIARY 0x803du
#define HOST_WORK_WAIT_RESULT 0x8236u

/* Stock 0x681d. Advance only after dispatch and retry collecting hardware
 * mailboxes after making room in the software ring.
 */
static void service_next_host_command(void)
{
    unsigned char read = XDATA(H2C_QUEUE_READ);
    unsigned int address;

    if (read == XDATA(H2C_QUEUE_WRITE))
        return;

    address = H2C_QUEUE + (unsigned int)read * H2C_ENTRY_WIDTH;
    dispatch_host_command((const volatile __xdata unsigned char *)address);

    if (++XDATA(H2C_QUEUE_READ) == HOST_QUEUE_LENGTH)
        XDATA(H2C_QUEUE_READ) = 0;
    collect_host_mailboxes();
    XDATA(HOST_WORK_FLAGS) |= HOST_WORK_H2C;
}

/* Stock 0x67de. Allow an interrupt between the two work queues. */
void run_host_worker(void)
{
    unsigned char pending;

    for (;;) {
        XDATA(HOST_WORK_WAIT_RESULT) = wait_for_host_work();
        if (XDATA(HOST_WORK_WAIT_RESULT) == 0)
            continue;

        for (;;) {
            pending = XDATA(HOST_WORK_FLAGS);
            if (pending == 0 && XDATA(HOST_WORK_AUXILIARY) == 0)
                break;

            EA = 0;
            if (pending & HOST_WORK_H2C) {
                XDATA(HOST_WORK_FLAGS) &= (unsigned char)~HOST_WORK_H2C;
                service_next_host_command();
            }
            EA = 1;

            EA = 0;
            pending = XDATA(HOST_WORK_FLAGS);
            if (pending & HOST_WORK_C2H) {
                XDATA(HOST_WORK_FLAGS) = pending & (unsigned char)~HOST_WORK_C2H;
                flush_controller_event();
            }
            EA = 1;
        }
    }
}
