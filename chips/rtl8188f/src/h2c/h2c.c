#include "mcs51_access.h"
#include "regs.h"
#include "xram.h"

#include "h2c.h"
#include "rom.h"

#define H2C_READ_INDEX 0x851d
#define H2C_WRITE_INDEX 0x851e
#define H2C_QUEUE_BASE 0x84cd
#define H2C_QUEUE_ENTRIES 10
#define H2C_MAILBOX_BYTES 4

#define H2C_PENDING_SNAPSHOT 0x93bd
#define H2C_COPY_INDEX 0x93be
#define H2C_MAILBOX_INDEX 0x9511
#define HOST_OPTION_BITS 0x92c8
#define HOST_PARAMETER_49 0x9497

static unsigned char mailbox_bit(unsigned char slot)
{
    return slot < 8 ? (unsigned char)(1u << slot) : 0;
}

/* 0xb162, reached via the ROM's 0x80c8 callback. Each queue record holds
 * four bytes from the main mailbox and four from the extended mailbox.
 * The caller consumes the queue separately. Writes to HMTFR acknowledge
 * the consumed slot on the device.
 */
void collect_host_mailboxes(void) __reentrant
{
    XDATA(H2C_PENDING_SNAPSHOT) = XDATA(REG_HMTFR) & 0x0f;
    while (XDATA(H2C_PENDING_SNAPSHOT) != 0) {
        unsigned char read_index = XDATA(H2C_READ_INDEX);
        unsigned char slot;

        if ((read_index == 0 && XDATA(H2C_WRITE_INDEX) == H2C_QUEUE_ENTRIES - 1) ||
            XDATA(H2C_WRITE_INDEX) == (unsigned char)(read_index - 1)) {
            XDATA(REG_MCUTST2) |= 0x01;
            return;
        }

        slot = XDATA(H2C_MAILBOX_INDEX);
        if (!(mailbox_bit(slot) & XDATA(H2C_PENDING_SNAPSHOT))) {
            XDATA(REG_MCUTST1) |= 0x02;
            XDATA(REG_MAILBOX_ERROR_SLOT) = XDATA(H2C_MAILBOX_INDEX) | 0x80;
            slot = XDATA(H2C_MAILBOX_INDEX);
            XDATA(REG_MCUTST4) = XDATA(REG_HMBOX0 + (unsigned int)slot * H2C_MAILBOX_BYTES);
            return;
        }

        XDATA(H2C_COPY_INDEX) = 0;
        while (XDATA(H2C_COPY_INDEX) < H2C_MAILBOX_BYTES) {
            unsigned char i = XDATA(H2C_COPY_INDEX);
            unsigned char value;
            unsigned int row;

            slot = XDATA(H2C_MAILBOX_INDEX);
            value = XDATA(REG_HMBOX0 + (unsigned int)slot * H2C_MAILBOX_BYTES + i);
            row = (unsigned int)XDATA(H2C_WRITE_INDEX) * (2 * H2C_MAILBOX_BYTES);
            XDATA(H2C_QUEUE_BASE + row + i) = value;

            slot = XDATA(H2C_MAILBOX_INDEX);
            value = XDATA(REG_HMBOX_EXT0 + (unsigned int)slot * H2C_MAILBOX_BYTES + i);
            row = (unsigned int)XDATA(H2C_WRITE_INDEX) * (2 * H2C_MAILBOX_BYTES);
            XDATA(H2C_QUEUE_BASE + row + H2C_MAILBOX_BYTES + i) = value;
            ++XDATA(H2C_COPY_INDEX);
        }

        XDATA(H2C_PENDING_SNAPSHOT) &= (unsigned char)~mailbox_bit(XDATA(H2C_MAILBOX_INDEX));
        XDATA(REG_HMTFR) = mailbox_bit(XDATA(H2C_MAILBOX_INDEX));
        ++XDATA(H2C_MAILBOX_INDEX);
        XDATA(H2C_MAILBOX_INDEX) &= 0x03;
        ++XDATA(H2C_WRITE_INDEX);
        if (XDATA(H2C_WRITE_INDEX) == H2C_QUEUE_ENTRIES)
            XDATA(H2C_WRITE_INDEX) = 0;
    }
}

/* Stock dispatch table at 0x8ae7. The target is the start of the case
 * bridge, which reloads the generic pointer for the individual handler.
 */
#ifdef RTL8188F_STOCK_ROUTES
unsigned int h2c_route(unsigned char command)
{
    switch (command) {
    case 0x00: return 0x8b33;  /* Reserved page */
    case 0x01: return 0x8b37;  /* Media status report */
    case 0x06: return 0x8b3c;
    case 0x10: return 0x8b4d;
    case 0x11: return 0x8b52;
    case 0x12: return 0x8b57;
    case 0x14: return 0x8b5c;
    case 0x15: return 0x8ba9;  /* Return without a handler */
    case 0x16: return 0x8b61;
    case 0x18: return 0x8b65;
    case 0x19: return 0x8b6a;
    case 0x1c: return 0x8b6f;
    case 0x20: return 0x8b73;  /* Set power mode */
    case 0x24: return 0x8b78;
    case 0x25: return 0x8b7d;
    case 0x27: return 0x8b82;
    case 0x40: return 0x8b87;  /* MAC ID configuration */
    case 0x42: return 0x8b8c;  /* RSSI setting */
    case 0x47: return 0x8ba9;  /* Return without a handler */
    case 0x49: return 0x8b91;
    case 0xc3: return 0x8b96;
    case 0xc6:
    case 0xc7:
    case 0xc8: return 0x8b41;
    default:   return 0x8b9a;  /* Report an unknown command */
    }
}
#endif

/* 0xb37c. The entry bridge masks interrupts and restores their prior state. */
void service_h2c_queue(void)
{
    unsigned char write_index = XDATA(H2C_WRITE_INDEX);

    if (XDATA(H2C_READ_INDEX) == write_index)
        return;

    dispatch_xdata_command_record(H2C_QUEUE_BASE + (unsigned int)XDATA(H2C_READ_INDEX) * 8);
    ++XDATA(H2C_READ_INDEX);
    if (XDATA(H2C_READ_INDEX) == H2C_QUEUE_ENTRIES)
        XDATA(H2C_READ_INDEX) = 0;
    signal_h2c_queue_progress();
    rom_collect_host_mailboxes();
    XDATA(HOST_WORK_FLAGS) |= 0x02;
}

/* 0xb10c. Command 0x14 updates just the low bit of this option byte. */
void h2c_update_option_bit0(unsigned char value)
{
    XDATA(HOST_OPTION_BITS) = (XDATA(HOST_OPTION_BITS) & 0xfe) | (value & 1);
}

/* 0xb11b. The byte is consumed later by the firmware. */
void h2c_store_parameter_25(unsigned char value)
{
    XDATA(HOST_PARAMETER_25) = value;
}

/* 0xcae1. Command 0x49 stores its first byte at XDATA 0x9497. */
void h2c_store_parameter_49(unsigned char value)
{
    XDATA(HOST_PARAMETER_49) = value;
}
