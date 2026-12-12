#include "mcs51_access.h"
#include "regs.h"
#include "rom.h"
#include "station.h"

#define INDIRECT_READ_DATA 0x85b9u
#define INDIRECT_WRITE_DATA 0x85bbu
#define TX_DRAIN_COUNT 0x82a2u
#define TX_DRAIN_SAVED_PAUSE 0x82a4u
#define MAC_IDLE_COUNT 0x8283u

static void stage_indirect_value(unsigned long value)
{
    XDATA(INDIRECT_WRITE_DATA) = (unsigned char)(value >> 24);
    XDATA(INDIRECT_WRITE_DATA + 1) = (unsigned char)(value >> 16);
    XDATA(INDIRECT_WRITE_DATA + 2) = (unsigned char)(value >> 8);
    XDATA(INDIRECT_WRITE_DATA + 3) = (unsigned char)value;
}

static void copy_mac_word(unsigned int source, unsigned int destination) __reentrant
{
    unsigned char remaining = 4;

    do {
        XDATA(destination++) = XDATA(source++);
    } while (--remaining);
}

/* Stock 0x5db7 and 0x59a6. The ROM supplies the live address through its
 * indirect register table. The value in 0x827f is in big-endian order.
 * The initialization and power callers already hold EA clear.
 */
void program_radio_register(unsigned int path_register)
{
    unsigned char radio_path = (unsigned char)(path_register >> 8);
    unsigned char radio_register = (unsigned char)path_register;
    unsigned int address;

    copy_mac_word(0x827f, 0x8275);
    XDATA(0x8273) = radio_path;
    XDATA(0x8279) = radio_register >> 4;
    XDATA(0x827a) = (radio_register << 4) | (XDATA(0x8276) & 0x0f);
    XDATA(0x827b) = XDATA(0x8277);
    XDATA(0x827c) = XDATA(0x8278);
    address = 0x8760u + radio_path * 8u;
    address = ((unsigned int)XDATA(address) << 8) | XDATA(address + 1);
    copy_mac_word(0x8279, INDIRECT_WRITE_DATA);
    rom_write_indirect_register(address);
}

/* Stock 0x4d77. Reinitialize the MAC and the indirect register settings
 * when station zero leaves. The factory ROM drives the register gateway.
 */
void reset_station_mac(void) __critical
{
    XDATA(REG_CR + 1) |= 2;
    XDATA(REG_CR) = 0xff;
    XDATA(0x06b7) = 9;
    XDATA(0x06b4) = 0x86;
    rom_read_indirect_register(0x087c);
    XDATA(0x8296) = XDATA(INDIRECT_READ_DATA) & 0x7f;
    XDATA(0x8297) = XDATA(INDIRECT_READ_DATA + 1);
    XDATA(0x8298) = XDATA(INDIRECT_READ_DATA + 2);
    XDATA(0x8299) = XDATA(INDIRECT_READ_DATA + 3);
    copy_mac_word(0x8296, INDIRECT_WRITE_DATA);
    rom_write_indirect_register(0x087c);
    stage_indirect_value(0xccc000c0ul);
    rom_write_indirect_register(0x088c);
    stage_indirect_value(0x00c00014ul);
    rom_write_indirect_register(0x0e70);

    XDATA(0x827f) = 0;
    XDATA(0x8280) = 3;
    XDATA(0x8281) = 0x3e;
    XDATA(0x8282) = 0x60;
    program_radio_register(0);
}

static unsigned int read_poll_count(unsigned int address)
{
    unsigned int count = XDATA(address + 1);
    return count | ((unsigned int)XDATA(address) << 8);
}

/* Stock 0x5e53. Advance the big-endian counter after the ROM delay. */
static void advance_poll_count(unsigned int address)
{
    unsigned int low = XDATA(address + 1) + 1u;

    XDATA(address + 1) = (unsigned char)low;
    XDATA(address) += low >> 8;
}

/* Stock 0x5df1. Restore the original pause mask on success or timeout. */
unsigned char drain_station_tx_queues(void)
{
    XDATA(TX_DRAIN_COUNT) = 0;
    XDATA(TX_DRAIN_COUNT + 1) = 0;
    XDATA(TX_DRAIN_SAVED_PAUSE) = XDATA(REG_TXPAUSE);
    set_transmit_pause(0x47ff);

    while (XDATA(REG_TX_QUEUE_STATE) || XDATA(REG_TX_QUEUE_STATE + 1) ||
           XDATA(REG_TX_QUEUE_STATE + 2) || XDATA(REG_TX_QUEUE_STATE + 3)) {
        if (read_poll_count(TX_DRAIN_COUNT) > 1000) {
            XDATA(0x01c0) |= 0x20;
            set_transmit_pause(0x5b00u | XDATA(TX_DRAIN_SAVED_PAUSE));
            return 0;
        }

        rom_delay(50);
        advance_poll_count(TX_DRAIN_COUNT);
    }

    set_transmit_pause(0x4800u | XDATA(TX_DRAIN_SAVED_PAUSE));
    return 1;
}

/* Stock 0x57e3. Drain TX and program the indirect registers before
 * disabling the MAC's TX/RX operation.
 */
void quiesce_station_mac(void) __critical
{
    unsigned char i;

    XDATA(MAC_IDLE_COUNT) = 0;
    XDATA(MAC_IDLE_COUNT + 1) = 0;
    drain_station_tx_queues();

    stage_indirect_value(0xccf000c0ul);
    rom_write_indirect_register(0x088c);
    stage_indirect_value(0x00000014ul);
    rom_write_indirect_register(0x0e70);
    for (i = 0; i < 4; ++i)
        XDATA(0x827fu + i) = 0;
    program_radio_register(0);

    for (;;) {
        rom_read_indirect_register(0x08e8);
        if (!((XDATA(INDIRECT_READ_DATA) & 3) ||
              (XDATA(INDIRECT_READ_DATA + 1) & 0xf4) ||
              (XDATA(INDIRECT_READ_DATA + 3) & 0x0e)))
            break;
        if (read_poll_count(MAC_IDLE_COUNT) > 1000) {
            XDATA(0x01c3) |= 2;
            break;
        }
        rom_delay(50);
        advance_poll_count(MAC_IDLE_COUNT);
    }

    if (read_poll_count(MAC_IDLE_COUNT) < 1000) {
        rom_read_indirect_register(0x087c);
        XDATA(0x8285) = XDATA(INDIRECT_READ_DATA) | 0x80;
        XDATA(0x8286) = XDATA(INDIRECT_READ_DATA + 1);
        XDATA(0x8287) = XDATA(INDIRECT_READ_DATA + 2);
        XDATA(0x8288) = XDATA(INDIRECT_READ_DATA + 3);
        copy_mac_word(0x8285, INDIRECT_WRITE_DATA);
        rom_write_indirect_register(0x087c);
    }
    XDATA(REG_CR) = 0x3f;
    XDATA(REG_CR + 1) &= 0xfd;
    XDATA(REG_DUAL_TSF_RST) |= 0x20;
}

