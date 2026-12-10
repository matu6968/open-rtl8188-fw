/* RF and baseband settings for a beacon template. */
#include "mcs51_access.h"
#include "regs.h"

#include "rom.h"
#include "template.h"

DATA_AT(iram_0e, 0x0e);

void store_template_word(unsigned int address, unsigned long value) __reentrant
{
    XDATA(address) = value >> 24;
    XDATA(address + 1) = value >> 16;
    XDATA(address + 2) = value >> 8;
    XDATA(address + 3) = value;
}

/* Stock 0xa9d2. Apply a mask to radio register 0x18 using the factory ROM
 * read and write routines.
 */
static void update_template_radio(unsigned char radio, unsigned int mask,
                                  unsigned int value) __reentrant
{
    unsigned long previous;

    XDATA(0x94be) = radio;
    XDATA(0x94bf) = 0;
    XDATA(0x94c0) = 0x18;
    store_template_word(0x94c1, mask);
    store_template_word(0x94c5, value);
    previous = rom_read_template_radio();
    store_template_word(0x94c9, previous);
    previous = (previous & ~(unsigned long)mask) | (value & mask);
    store_template_word(0x94cd, previous);
    store_template_word(0x8d9d, previous);
    rom_write_template_radio();
}

/* Stock 0xa959. Apply the channel to radio paths zero and one. The first
 * path uses an offset for secondary-channel templates.
 */
void set_template_radio_channel(unsigned char channel, unsigned char config) __reentrant
{
    unsigned char interrupts_enabled = EA;
    unsigned char primary = channel;

    EA = 0;
    XDATA(0x9501) = channel;
    if ((config & 3) == 1) {
        primary += ((config >> 2) & 7) == 1 ? 2 : -2;
        iram_0e = primary;
    }
    update_template_radio(0, 0xff, primary);
    update_template_radio(1, 0xff, primary);
    EA = interrupts_enabled;
}

/* Stock 0x8d1c. The ROM consumes a big-endian value at 0x9166. */
static void update_template_baseband(unsigned int address, unsigned long mask,
                                     unsigned long value) __reentrant
{
    unsigned long previous;

    XDATA(0x94d1) = address >> 8;
    XDATA(0x94d2) = address;
    store_template_word(0x94d3, mask);
    store_template_word(0x94d7, value);
    previous = rom_read_indirect_register(address);
    store_template_word(0x94db, previous);
    value = (previous & ~mask) | (value & mask);
    store_template_word(0x94df, value);
    store_template_word(0x9166, value);
    rom_write_indirect_register(address);
}

/* Stock 0x8bbe. Select the radio bandwidth and receive sideband. */
void set_template_bandwidth(unsigned char config) __reentrant
{
    unsigned char interrupts_enabled = EA;
    unsigned char sideband = (config >> 2) & 7;
    unsigned char wide = (config & 3) == 1;
    unsigned char channel_sideband = 0;

    EA = 0;
    XDATA(0x9515) = sideband;
    XDATA(0x9516) = 0;
    if (wide) {
        XDATA(REG_BWOPMODE) &= 0xfb;
        XDATA(REG_RRSR + 2) = (XDATA(REG_RRSR + 2) & 0x9f) | (sideband << 5);
        if (sideband == 1)
            channel_sideband = 2;
        else if (sideband == 2)
            channel_sideband = 1;
        XDATA(0x9516) = channel_sideband;
        XDATA(0x0483) = channel_sideband;
    } else {
        XDATA(REG_BWOPMODE) |= 4;
    }

    update_template_baseband(0x0800, 1, wide);
    update_template_baseband(0x0900, 1, wide);
    if (wide) {
        update_template_baseband(0x0a00, 0x10, (sideband & 2) << 3);
        update_template_baseband(0x0d00, 0xc00, (unsigned int)(sideband & 3) << 10);
        update_template_baseband(0x0818, 0x0c000000UL, (unsigned long)channel_sideband << 26);
    }
    update_template_baseband(0x0884, 0xc00, wide ? 0 : 0xc00);
    update_template_radio(0, 0xc00, wide ? 0x400 : 0xc00);
    EA = interrupts_enabled;
}
