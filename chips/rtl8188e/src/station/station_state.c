#include "mcs51_access.h"
#include "regs.h"
#include "rom.h"
#include "station.h"

#define MACID_BITMAP 0x8138u
#define MACID_SCAN_BIT 0x82aau
#define ACTIVE_MACID 0x8140u

/* Stock 0x51c1. The published MACID is one-based. Zero means no active ID. */
static unsigned char highest_active_macid(void) __critical
{
    unsigned char byte = 8;
    unsigned char bit;
    unsigned char bitmap;
    unsigned char mask;
    unsigned char result = 0;

    while (byte-- && result == 0) {
        bitmap = XDATA(MACID_BITMAP + byte);
        if (!bitmap)
            continue;
        bit = 8;
        mask = 0x80;
        while (bit--) {
            XDATA(MACID_SCAN_BIT) = bit;
            if (bitmap & mask) {
                result = byte * 8 + bit + 1;
                break;
            }
            mask >>= 1;
        }
    }
    return result;
}

/* Stock 0x517a. The same bitmap is updated at startup and on H2C 0x01. */
void update_active_macid(unsigned char macid, unsigned char active) __reentrant
{
    unsigned int address = MACID_BITMAP + (macid >> 3);
    unsigned char mask = 1u << (macid & 7);

    if (active)
        XDATA(address) |= mask;
    else
        XDATA(address) &= (unsigned char)~mask;
    XDATA(ACTIVE_MACID) = highest_active_macid();
}

/* Stock 0x49ce. The optional register mirror is selected by bit 4 of 0x008f. */
void set_station_timing_value(unsigned int index_value) __critical
{
    unsigned char index = (unsigned char)(index_value >> 8);
    unsigned char value = (unsigned char)index_value;

    switch (index) {
    case 0:
        XDATA(0x8146) = (XDATA(0x8146) & 0xfe) | (value & 1);
        break;
    case 1:
        XDATA(0x814e) = value;
        break;
    case 2:
        XDATA(0x814d) = value;
        break;
    }
    if (XDATA(0x008f) & 0x10) {
        if (index < 2)
            rom_write_xdata_page_zero(0x8800u | (XDATA(0x814e) & 0x7f) |
                                     ((unsigned int)(XDATA(0x8146) & 1) << 7));
        if (index == 2)
            rom_write_xdata_page_zero(0x8900u | XDATA(0x814d));
    }
}

/* Stock 0x4d1c. Update TXPAUSE together with the firmware's caller tag. */
void set_transmit_pause(unsigned int phase_mask) __critical
{
    XDATA(REG_TXPAUSE) = (unsigned char)phase_mask;
    XDATA(0x8040) = (unsigned char)(phase_mask >> 8);
}

/* Stock 0x4fc3. Update the software mask before exposing it to the MAC. */
void enable_fw_irq_mask(unsigned int index_mask)
{
    unsigned char index = (unsigned char)(index_mask >> 8);
    unsigned char mask = (unsigned char)index_mask;

    IDATA(0x3d + index) |= mask;
    XDATA(REG_FWIMR + index) = IDATA(0x3d + index);
}
