#include "mcs51_access.h"
#include "mailboxes.h"
#include "regs.h"

#define H2C_NEXT_MAILBOX 0x82a5u
#define H2C_PENDING_MASK 0x82a7u
#define H2C_COPY_OFFSET 0x82a8u
#define H2C_MAILBOX_WIDTH 4

DATA_AT(QUEUED_WORK_MASK, 0x0f);

/* Stock 0x687d. Copy a complete mailbox before acknowledging it or publishing
 * the ring entry. The stock queue reserves one slot to distinguish full from
 * empty, and expects the host to fill the four hardware mailboxes in order.
 */
void collect_host_mailboxes(void)
{
    unsigned char read;
    unsigned char write;
    unsigned char slot;
    unsigned char mailbox_bit;
    unsigned char offset;
    unsigned int destination;
    unsigned int primary;
    unsigned int extension;

    XDATA(H2C_PENDING_MASK) = XDATA(REG_HMETFR) & 0x0f;
    while (XDATA(H2C_PENDING_MASK) != 0) {
        read = XDATA(H2C_QUEUE_READ);
        write = XDATA(H2C_QUEUE_WRITE);
        if ((read == 0 && write == HOST_QUEUE_LENGTH - 1) || write == (unsigned char)(read - 1)) {
            XDATA(0x01c1) |= 1;
            return;
        }

        slot = XDATA(H2C_NEXT_MAILBOX);
        mailbox_bit = slot < 8 ? (unsigned char)(1u << slot) : 0;
        if ((XDATA(H2C_PENDING_MASK) & mailbox_bit) == 0) {
            XDATA(0x01c0) |= 2;
            XDATA(0x008a) = slot | 0x80;
            XDATA(0x01c3) = XDATA(REG_HMEBOX0 + slot * H2C_MAILBOX_WIDTH);
            return;
        }

        XDATA(H2C_COPY_OFFSET) = 0;
        while (XDATA(H2C_COPY_OFFSET) < H2C_MAILBOX_WIDTH) {
            offset = XDATA(H2C_COPY_OFFSET);
            primary = REG_HMEBOX0 + XDATA(H2C_NEXT_MAILBOX) * H2C_MAILBOX_WIDTH;
            extension = REG_HMEBOX_EXT0 + XDATA(H2C_NEXT_MAILBOX) * H2C_MAILBOX_WIDTH;
            destination = H2C_QUEUE + XDATA(H2C_QUEUE_WRITE) * H2C_ENTRY_WIDTH;
            XDATA(destination + offset) = XDATA(primary + offset);
            XDATA(destination + H2C_MAILBOX_WIDTH + offset) = XDATA(extension + offset);
            ++XDATA(H2C_COPY_OFFSET);
        }

        XDATA(H2C_PENDING_MASK) &= (unsigned char)~mailbox_bit;
        XDATA(REG_HMETFR) = mailbox_bit;
        XDATA(H2C_NEXT_MAILBOX) = (slot + 1) & 3;
        if (++XDATA(H2C_QUEUE_WRITE) == HOST_QUEUE_LENGTH)
            XDATA(H2C_QUEUE_WRITE) = 0;
    }
}

/* Stock 0x475f, also reached from the extended interrupt. */
void queue_host_work(unsigned char flags)
{
    QUEUED_WORK_MASK = flags;
    signal_scheduler_task(2);
    XDATA(HOST_WORK_FLAGS) |= QUEUED_WORK_MASK;
}

/* Stock 0x475a. Flag task two even if the mailbox is empty or the ring full. */
void handle_host_mailbox_interrupt(void)
{
    collect_host_mailboxes();
    queue_host_work(HOST_WORK_H2C);
}
