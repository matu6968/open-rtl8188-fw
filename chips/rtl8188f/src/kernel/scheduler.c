#include "mcs51_access.h"
#include "xram.h"

#include "h2c.h"
#include "kernel.h"
#include "rom.h"

DATA_AT(HOST_WORK_MASK, 0x0d);
#define ROM_MAILBOX_FLAGS 0x84a0

/* Stock 0xb662, also entered after the 0xb65d mailbox IRQ prologue. */
void queue_firmware_work(unsigned char flags)
{
    HOST_WORK_MASK = flags;
    signal_scheduler_task(2);
    XDATA(HOST_WORK_FLAGS) |= HOST_WORK_MASK;
}

/* Stock 0xb65d delegates mailbox selection to ROM at 0x40b9. */
void handle_host_mailbox_interrupt(void)
{
    if (XDATA(ROM_MAILBOX_FLAGS) & 0x10)
        collect_host_mailboxes();
    else
        rom_collect_legacy_host_mailboxes();
    queue_firmware_work(0x02);
}
