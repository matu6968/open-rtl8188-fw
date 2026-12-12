#include "mcs51_access.h"
#include "xram.h"

#include "kernel.h"
#include "rate.h"
#include "rom.h"
#include "wowlan.h"

#define HOST_WORK_AUXILIARY 0x84c2
#define HOST_WORK_WAIT_RESULT 0x943f
#define WORK_PRIMARY 0x01
#define WORK_HOST_MAILBOX 0x02
#define WORK_SECONDARY_QUEUE 0x04
#define WORK_WOWLAN_RECEIVE 0x10

/* Stock 0xc801. The worker samples the primary flag once on entry to the
 * inner loop. The other flags are sampled after an interrupt opportunity
 * between handlers. The scheduler wait can suspend this worker.
 */
void dispatch_host_work(void)
{
    for (;;) {
        unsigned char reason = wait_for_host_work();
        XDATA(HOST_WORK_WAIT_RESULT) = reason;
        if (reason == 0)
            continue;

        for (;;) {
            unsigned char pending = XDATA(HOST_WORK_FLAGS);
            if (pending == 0 && XDATA(HOST_WORK_AUXILIARY) == 0)
                break;

#ifndef FW_PROFILE_WOWLAN
            EA = 0;
            if (pending & WORK_PRIMARY) {
                XDATA(HOST_WORK_FLAGS) &= (unsigned char)~WORK_PRIMARY;
                rom_process_primary_work();
                service_primary_work_followup();
            }
            EA = 1;
#endif

            EA = 0;
            pending = XDATA(HOST_WORK_FLAGS);
            if (pending & WORK_HOST_MAILBOX) {
                XDATA(HOST_WORK_FLAGS) = pending & (unsigned char)~WORK_HOST_MAILBOX;
                rom_service_host_command_queue();
            }
            EA = 1;

            EA = 0;
            pending = XDATA(HOST_WORK_FLAGS);
            if (pending & WORK_SECONDARY_QUEUE) {
                XDATA(HOST_WORK_FLAGS) = pending & (unsigned char)~WORK_SECONDARY_QUEUE;
                rom_service_secondary_queue();
            }
            EA = 1;

#ifdef FW_PROFILE_WOWLAN
            EA = 0;
            pending = XDATA(HOST_WORK_FLAGS);
            if (pending & WORK_WOWLAN_RECEIVE) {
                XDATA(HOST_WORK_FLAGS) = pending & (unsigned char)~WORK_WOWLAN_RECEIVE;
                if (rom_wait_receive_idle() == 1)
                    service_wowlan_receive();
            }
            EA = 1;
#endif
        }
    }
}
