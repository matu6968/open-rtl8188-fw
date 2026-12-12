#include "mcs51_access.h"
#include "regs.h"
#include "rom.h"
#include "runtime.h"
#include "station.h"

#define IOL_LLT 1
#define IOL_READ_EFUSE 2
#define IOL_PATCH_EFUSE 4
#define IOL_CONFIGURE_IO 8
#define IOL_LLT_ERROR 0x10
#define IOL_READ_EFUSE_ERROR 0x20
#define IOL_PATCH_EFUSE_ERROR 0x40
#define IOL_CONFIGURE_IO_ERROR 0x80

#define IOREG_CMD_LLT 0x01
#define IOREG_CMD_READ_EFUSE 0x02
#define IOREG_CMD_PATCH_EFUSE 0x03
#define IOREG_CMD_WRITE_BYTE 0x04
#define IOREG_CMD_WRITE_WORD 0x05
#define IOREG_CMD_WRITE_DWORD 0x06
#define IOREG_CMD_WRITE_RF 0x07
#define IOREG_CMD_DELAY_US 0x10
#define IOREG_CMD_DELAY_MS 0x11
#define IOREG_CMD_END 0xff

#define IOL_PACKET_PAGE 0x00
#define IOL_PACKET_OFFSET 0x01
#define IOL_RECORD_INDEX 0x02
#define IOL_RECORD_LENGTH 0x03
#define IOL_RECORD 0x04
#define IOL_RECORD_CONTINUE 0x10
#define IOL_COMMAND 0x11
#define IOL_COMMAND_LENGTH 0x12
#define IOL_COMMAND_ADDR_LOW 0x13
#define IOL_COMMAND_ADDR_HIGH 0x14
#define IOL_COMMAND_MASKED 0x15
#define IOL_COMMAND_DELAY_HIGH 0x16
#define IOL_COMMAND_DELAY_LOW 0x17
#define IOL_RADIO_VALUE 0x18
#define IOL_RADIO_OLD 0x1c
#define IOL_RADIO_MASK 0x20
#define IOL_COMMAND_DATA 0x33
#define IOL_COMMAND_MASK (IOL_COMMAND_DATA + 4)
#define IOL_COPY_OFFSET 0x81d3u
#define IOL_MASKED_WRITE 0x8235u
#define IOL_REGISTER_ADDR_HIGH 0x24
#define IOL_REGISTER_ADDR_LOW 0x25
#define IOL_REGISTER_INDEX 0x26
#define IOL_REGISTER_WIDTH 0x27
#define IOL_REGISTER_VALUE 0x28
#define IOL_REGISTER_OLD 0x29
#define IOL_INDIRECT_REGISTER_VALUE 0x2a
#define IOL_INDIRECT_REGISTER_OLD 0x2e
#define IOL_REGISTER_MASK 0x32
#define TX_PAGE_WINDOW 0xfc00u
#define TX_PAGE_SELECT 0xfd10u
#define EFUSE_RAW_BYTES 0x86dfu
#define EFUSE_RAW_LENGTH 0x875fu
#define EFUSE_RECORD 0x81d4u
#define EFUSE_RECORD_WORDS 0x81deu
#define EFUSE_RAW_OFFSET 0x81dfu
#define EFUSE_RECORD_SLOT 0x81e0u
#define EFUSE_PATCH_WIDTH 0x81e1u
#define EFUSE_PATCH_LENGTH 0x81e2u
#define EFUSE_PATCH_OFFSET 0x81e3u
#define EFUSE_PATCH_OPCODE 0x81e4u
#define EFUSE_PATCH_ADDR_HIGH 0x81e5u
#define EFUSE_PATCH_ADDR_LOW 0x81e6u
#define EFUSE_PATCH_VALUE 0x81e7u
#define EFUSE_PATCH_ADDRESS 0x81ebu
#define EFUSE_RECORD_LENGTH 0x81efu
#define EFUSE_RECORD_MASK 0x81f0u
#define EFUSE_SECTION_OFFSET 0x81f1u
#define EFUSE_PATCH_BYTES 0x81f2u
#define EFUSE_PATCH_BYTES_SIZE 64

DATA_AT(IOL_REQUEST, 0x51);
DATA_AT(IOL_ACK, 0x52);
DATA_AT(IOL_TRACE_TOGGLE, 0x53);

/* Stock 0x5a00 for byte, word and dword host register records. */
static void apply_io_register_record(unsigned int address, unsigned char length)
{
    unsigned char i;
    PDATA(IOL_REGISTER_ADDR_HIGH) = address >> 8;
    PDATA(IOL_REGISTER_ADDR_LOW) = (unsigned char)address;
    PDATA(IOL_REGISTER_WIDTH) = length;
    if (PDATA(IOL_REGISTER_ADDR_HIGH) >= 7 && XDATA(IOL_MASKED_WRITE)) {
        rom_read_indirect_register(address);
        for (i = 0; i < 4; ++i)
            PDATA(IOL_INDIRECT_REGISTER_OLD + i) = XDATA(0x85b9u + i);
    }

    for (i = 0; i < length; ++i) {
        unsigned char value = PDATA(IOL_COMMAND_DATA + i);
        unsigned int target = address + i;

        PDATA(IOL_REGISTER_INDEX) = i;
        if (XDATA(IOL_MASKED_WRITE)) {
            unsigned char mask = PDATA(IOL_COMMAND_MASK + i);
            unsigned char old;

            if (PDATA(IOL_REGISTER_ADDR_HIGH) < 7)
                old = XDATA(target);
            else
                old = PDATA(IOL_INDIRECT_REGISTER_OLD + 3 - i);
            PDATA(IOL_REGISTER_OLD) = old;
            PDATA(IOL_REGISTER_MASK) = mask;
            value = (value & mask) | (old & ~mask);
        }
        PDATA(IOL_REGISTER_VALUE) = value;
        if (!PDATA(IOL_REGISTER_ADDR_HIGH))
            rom_write_xdata_page_zero(((unsigned int)(unsigned char)target << 8) | value);
        else if (PDATA(IOL_REGISTER_ADDR_HIGH) < 7)
            XDATA(target) = value;
        else
            PDATA(IOL_INDIRECT_REGISTER_VALUE + 3 - i) = value;
    }
    PDATA(IOL_REGISTER_INDEX) = length;
    if (PDATA(IOL_REGISTER_ADDR_HIGH) >= 7) {
        for (i = 0; i < 4; ++i)
            XDATA(0x85bbu + i) = PDATA(IOL_INDIRECT_REGISTER_VALUE + i);
        rom_write_indirect_register(address);
    }
}

/* Stock 0x5de3 and the masked RF record at 0x5c8d. The ROM read sequence
 * uses the same indirect registers and exposes an equivalent scratch block.
 */
static void mask_io_radio_value(unsigned int address)
{
    unsigned char i;

    rom_read_radio_register(address);
    rom_copy_xdata(0x82558532ul, 15);
    for (i = 0; i < 4; ++i) {
        unsigned char mask = PDATA(IOL_COMMAND_MASK + 3 - i);
        unsigned char old = XDATA(0x8257u + i);

        PDATA(IOL_RADIO_OLD + i) = old;
        PDATA(IOL_RADIO_MASK + i) = mask;
        PDATA(IOL_RADIO_VALUE + i) = (PDATA(IOL_RADIO_VALUE + i) & mask) | (old & ~mask);
    }
}

static void apply_io_radio_record(unsigned int address)
{
    unsigned char i;

    for (i = 0; i < 4; ++i)
        PDATA(IOL_RADIO_VALUE + i) = PDATA(IOL_COMMAND_DATA + 3 - i);
    if (PDATA(IOL_COMMAND_MASKED))
        mask_io_radio_value(address);
    for (i = 0; i < 4; ++i)
        XDATA(0x827fu + i) = PDATA(IOL_RADIO_VALUE + i);
    program_radio_register(address);
}

/* Stock 0x6f9d. Expand the programmed words into the logical patch section.
 * The ROM determines the section from the ordinary or extended header.
 */
static void unpack_efuse_patch(void)
{
    volatile __xdata unsigned char *destination =
        (volatile __xdata unsigned char *)EFUSE_PATCH_BYTES;
    unsigned char remaining = EFUSE_PATCH_BYTES_SIZE;
    unsigned char raw;
    unsigned char mask;

    XDATA(EFUSE_PATCH_OFFSET) = 0;
    XDATA(EFUSE_PATCH_LENGTH) = XDATA(EFUSE_RAW_LENGTH);
    XDATA(EFUSE_RECORD_LENGTH) = 0;
    do {
        *destination++ = 0xff;
    } while (--remaining);

    XDATA(EFUSE_RAW_OFFSET) = 0;
    while ((raw = XDATA(EFUSE_RAW_OFFSET)) < XDATA(EFUSE_PATCH_LENGTH)) {
        rom_copy_xdata(((unsigned long)EFUSE_RECORD << 16) | (EFUSE_RAW_BYTES + raw), 10);
        XDATA(EFUSE_SECTION_OFFSET) = (rom_efuse_patch_section() + 0xc8) << 3;
        mask = XDATA(EFUSE_RECORD + 1) & 0x0f;
        XDATA(EFUSE_RECORD_MASK) = mask;
        XDATA(EFUSE_RECORD_WORDS) = 0;
        XDATA(EFUSE_RECORD_SLOT) = 0;
        do {
            if (!(mask & 1)) {
                unsigned char offset = XDATA(EFUSE_SECTION_OFFSET) + XDATA(EFUSE_RECORD_SLOT) * 2;
                unsigned int word = EFUSE_RECORD + 2 + XDATA(EFUSE_RECORD_WORDS) * 2;

                rom_copy_xdata(((unsigned long)(EFUSE_PATCH_BYTES + offset) << 16) | word, 2);
                ++XDATA(EFUSE_RECORD_WORDS);
            }
            mask >>= 1;
        } while (++XDATA(EFUSE_RECORD_SLOT) != 4);
        XDATA(EFUSE_RECORD_LENGTH) = 2 + XDATA(EFUSE_RECORD_WORDS) * 2;
        XDATA(EFUSE_RAW_OFFSET) += XDATA(EFUSE_RECORD_LENGTH);
    }
}

static unsigned int efuse_patch_address(void)
{
    unsigned int address;

    address = (unsigned int)XDATA(EFUSE_PATCH_ADDR_HIGH) << 8;
    return address + XDATA(EFUSE_PATCH_ADDR_LOW);
}

static unsigned char apply_efuse_patch_record(unsigned int value)
{
    unsigned char operation = XDATA(EFUSE_PATCH_OPCODE);
    unsigned int address;
    unsigned char size;

    switch (operation) {
    case 0:
        rom_apply_patch_16bit_phy_value(value);
        return 2;
    case 1:
        rom_apply_patch_32bit_phy_value(value);
        return 4;
    case 2:
        address = (unsigned int)XDATA(value) << 8;
        rom_apply_patch_legacy_phy_value(address + XDATA(EFUSE_PATCH_ADDR_LOW));
        return 1;
    case 3:
        /* The v28 switch advances past this opcode with the previous width. */
        return XDATA(EFUSE_PATCH_WIDTH);
    case 4:
        address = (unsigned int)XDATA(value) << 8;
        rom_apply_patch_phy_value(address + XDATA(EFUSE_PATCH_ADDR_LOW));
        return 1;
    case 5:
    case 6:
    case 7:
    case 8:
        XDATA(EFUSE_PATCH_VALUE) = 0;
        XDATA(EFUSE_PATCH_VALUE + 1) = XDATA(EFUSE_PATCH_ADDR_HIGH);
        XDATA(EFUSE_PATCH_VALUE + 2) = XDATA(value + 1);
        XDATA(EFUSE_PATCH_VALUE + 3) = XDATA(value);
        rom_copy_xdata(0x827f0000ul | EFUSE_PATCH_VALUE, 4);
        address = (unsigned int)(XDATA(EFUSE_PATCH_OPCODE) - 5) << 8;
        program_radio_register(address + XDATA(EFUSE_PATCH_ADDR_LOW));
        return 2;
    case 9:
    case 10:
        size = operation == 9 ? 1 : 4;
        rom_copy_patch_io_bytes(value, size);
        XDATA(IOL_MASKED_WRITE) = 0;
        apply_io_register_record(efuse_patch_address(), size);
        return size;
    default:
        return 0;
    }
}

/* Stock 0x70a1. The logical eFuse records describe PHY initialization
 * changes applied to volatile device registers.
 */
static void apply_efuse_io_patch(void)
{
    unsigned int record;
    unsigned char command;
    unsigned char size;

    unpack_efuse_patch();
    XDATA(EFUSE_PATCH_OFFSET) = 0;
    while (XDATA(EFUSE_PATCH_OFFSET) < EFUSE_PATCH_BYTES_SIZE) {
        record = EFUSE_PATCH_BYTES + XDATA(EFUSE_PATCH_OFFSET);
        command = XDATA(record++);
        XDATA(EFUSE_PATCH_OPCODE) = command >> 4;
        XDATA(EFUSE_PATCH_ADDR_HIGH) = command & 0x0f;
        XDATA(EFUSE_PATCH_ADDRESS) = command & 0x0f;
        command = XDATA(record++);
        XDATA(EFUSE_PATCH_ADDR_LOW) = command;
        XDATA(EFUSE_PATCH_ADDRESS + 1) = command;
        if (XDATA(EFUSE_PATCH_OPCODE) >= 11)
            return;
        size = apply_efuse_patch_record(record);
        XDATA(EFUSE_PATCH_WIDTH) = size;
        XDATA(EFUSE_PATCH_OFFSET) += size + 2;
    }
}

static void copy_io_record(void)
{
    unsigned char i;

    for (i = 0; i < PDATA(IOL_RECORD_LENGTH); ++i) {
        unsigned char offset = PDATA(IOL_PACKET_OFFSET) + i;

        PDATA(IOL_RECORD_INDEX) = i;
        XDATA(IOL_COPY_OFFSET) = offset;
        PDATA(IOL_RECORD + i) = XDATA(TX_PAGE_WINDOW + offset);
        if (offset == 0xff)
            ++XDATA(TX_PAGE_SELECT);
    }
    PDATA(IOL_RECORD_INDEX) = i;
    PDATA(IOL_COMMAND_LENGTH) = PDATA(IOL_RECORD);
    PDATA(IOL_COMMAND) = PDATA(IOL_RECORD + 1);
    PDATA(IOL_COMMAND_ADDR_LOW) = PDATA(IOL_RECORD + 2);
    PDATA(IOL_COMMAND_ADDR_HIGH) = PDATA(IOL_RECORD + 3);
    for (i = 0; i < 8; ++i)
        PDATA(IOL_COMMAND_DATA + i) = PDATA(IOL_RECORD + 4 + i);
}

static void execute_io_control(void)
{
    unsigned char command = PDATA(IOL_COMMAND);

    switch (command) {
    case IOREG_CMD_LLT:
        rom_init_llt();
        break;
    case IOREG_CMD_READ_EFUSE:
        rom_read_efuse_to_tx_packet();
        break;
    case IOREG_CMD_PATCH_EFUSE:
        apply_efuse_io_patch();
        break;
    case IOREG_CMD_DELAY_US:
    case IOREG_CMD_DELAY_MS: {
        unsigned int delay = (unsigned int)PDATA(IOL_COMMAND_ADDR_HIGH) << 8;
        delay |= PDATA(IOL_COMMAND_ADDR_LOW);
        PDATA(IOL_COMMAND_DELAY_HIGH) = delay >> 8;
        PDATA(IOL_COMMAND_DELAY_LOW) = (unsigned char)delay;
        if (command == IOREG_CMD_DELAY_US)
            rom_delay(delay);
        else
            rom_delay_ms(delay);
        break;
    }
    case IOREG_CMD_END:
        PDATA(IOL_RECORD_CONTINUE) = 0;
        break;
    }
}

/* Stock 0x5b31. The host puts initialization records after the 32-byte
 * management frame descriptor in the TX packet buffer.
 */
static unsigned char execute_io_packet(void)
{
    unsigned char page = XDATA(REG_TDECTRL + 1);
    unsigned char length;
    unsigned char command;
    unsigned int address;

    PDATA(IOL_RECORD_CONTINUE) = 1;
    PDATA(IOL_PACKET_PAGE) = page;
    PDATA(IOL_PACKET_OFFSET) = 0x20 + ((page & 1) << 7);
    XDATA(TX_PAGE_SELECT) = page >> 1;

    for (;;) {
        length = XDATA(TX_PAGE_WINDOW + PDATA(IOL_PACKET_OFFSET));
        PDATA(IOL_RECORD_LENGTH) = length;
        if (length != 4 && length != 8 && length != 12)
            return 0;
        copy_io_record();
        PDATA(IOL_COMMAND_MASKED) = 0;

        if (PDATA(IOL_COMMAND_LENGTH) == 4) {
            execute_io_control();
        } else if (PDATA(IOL_COMMAND_LENGTH) == 8 || PDATA(IOL_COMMAND_LENGTH) == 12) {
            if (PDATA(IOL_COMMAND_LENGTH) == 12)
                PDATA(IOL_COMMAND_MASKED) = 1;
            command = PDATA(IOL_COMMAND);
            address = (unsigned int)PDATA(IOL_COMMAND_ADDR_HIGH) << 8;
            address |= PDATA(IOL_COMMAND_ADDR_LOW);
            if (command == IOREG_CMD_WRITE_RF) {
                apply_io_radio_record(address);
            } else {
                XDATA(IOL_MASKED_WRITE) = PDATA(IOL_COMMAND_MASKED);
                length = 4;
                if (command == IOREG_CMD_WRITE_BYTE)
                    length = 1;
                else if (command == IOREG_CMD_WRITE_WORD)
                    length = 2;
                apply_io_register_record(address, length);
            }
        } else {
            PDATA(IOL_RECORD_CONTINUE) = 2;
        }
        if (PDATA(IOL_RECORD_CONTINUE) >= 2)
            return 0;
        if (!PDATA(IOL_RECORD_CONTINUE))
            return 1;
        PDATA(IOL_PACKET_OFFSET) += PDATA(IOL_RECORD_INDEX);
    }
}

/* Stock 0x72ca. The host owns the mode bit and may queue multiple
 * commands before clearing it. Service the lowest pending one first.
 */
void run_init_offload(void) __critical
{
    rom_initialize_controller_tables();
    IOL_TRACE_TOGGLE = 0;
    while (XDATA(REG_SYS_CFG) & SW_OFFLOAD_EN) {
        IOL_TRACE_TOGGLE ^= 1;
        XDATA(REG_FW_TRACE) = 0xca + IOL_TRACE_TOGGLE;
        XDATA(REG_FW_TRACE + 1) = 0x72;
        IOL_REQUEST = XDATA(REG_HMEBOX_E0);
        IOL_ACK = IOL_REQUEST;
        if (IOL_REQUEST & IOL_LLT) {
            if (!(IOL_REQUEST & IOL_LLT_ERROR))
                rom_init_llt();
            IOL_ACK &= 0xee;
        } else if (IOL_REQUEST & IOL_READ_EFUSE) {
            if (!(IOL_REQUEST & IOL_READ_EFUSE_ERROR)) {
                if (!rom_read_efuse_to_tx_packet())
                    IOL_ACK |= IOL_READ_EFUSE_ERROR;
                XDATA(REG_PKT_BUFF_ACCESS_CTRL) = 0;
            }
            IOL_ACK &= 0xfd;
        } else if (IOL_REQUEST & IOL_PATCH_EFUSE) {
            if (!(IOL_REQUEST & IOL_PATCH_EFUSE_ERROR))
                apply_efuse_io_patch();
            IOL_ACK &= 0xfb;
        } else if (IOL_REQUEST & IOL_CONFIGURE_IO) {
            if (!(IOL_REQUEST & IOL_CONFIGURE_IO_ERROR) && !execute_io_packet())
                IOL_ACK |= IOL_CONFIGURE_IO_ERROR;
            IOL_ACK &= 0xf7;
        } else {
            continue;
        }
        rom_write_xdata_page_zero((REG_HMEBOX_E0 << 8) | IOL_ACK);
    }
}
