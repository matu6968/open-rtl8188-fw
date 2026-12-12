#include "mcs51_access.h"
#include "boot.h"
#include "regs.h"
#include "runtime.h"
#include "station.h"

static void clear_station_bytes(unsigned int start, unsigned char count) __reentrant
{
    do {
        XDATA(start++) = 0;
    } while (--count);
}

/* Stock 0x4af8 returns with DPTR advanced to the second destination. */
static void set_station_window(unsigned int address, unsigned char size) __reentrant
{
    XDATA(address) = size;
    XDATA(0x8163) = XDATA(0x8168) + 4;
    XDATA(0x8164) = 0x10;
}

/* Stock 0x5164, including the register and XDATA defaults at 0x4a36. */
void initialize_station_defaults(void)
{
    unsigned char chip;
    unsigned char saved_enable;

    update_active_macid(0, 0);
    clear_station_bytes(0x8133, 2);
    clear_station_bytes(0x809b, 2);
    reset_p2p_offload();

    clear_station_bytes(0x8146, 0x62);
    clear_station_bytes(0x81b7, 4);
    XDATA(0x814a) = 2;
    XDATA(0x8151) = 1;
    XDATA(0x8152) = 1;
    XDATA(0x8153) = 0x10;
    XDATA(0x8157) = 0;
    set_station_window(0x8158, 2);
    XDATA(0x81a2) = 4;
    XDATA(0x81a3) = 3;
    XDATA(0x81a4) = 0;
    XDATA(0x81a5) = 0x64;
    XDATA(0x81a6) = 1;
    XDATA(0x81a7) = 5;
    set_station_timing(0, 0);
    set_station_timing(2, 12);
    set_station_timing(1, 12);

    chip = XDATA(0x8042);
    if (chip == 1) {
        XDATA(0x8156) = 0x99;
    } else if (chip == 3) {
        XDATA(0x8156) = 0x90;
    } else {
        XDATA(0x8156) = 0x40;
        XDATA(0x8168) = ((XDATA(0x002c) & 0x0f) == 5) ? 2 : 0;
    }

    XDATA(0x81a8) = 2;
    XDATA(0x81a9) = 0x0f;
    XDATA(0x81aa) = (XDATA(0x81aa) & 1) | 0x28;
    set_station_window(0x81ab, 7);
    saved_enable = IE & 0x80;
    EA = 0;
    XDATA(0x82af) = 1;
    clear_station_bytes(0x8169, 0x2d);
    XDATA(0x8162) = 0;
    XDATA(0x8161) = 0;
    XDATA(0x8165) = 0;
    XDATA(0x8166) = 0x2d;
    XDATA(0x8167) = 0;
    IE |= saved_enable;

    XDATA(REG_DRVERLYINT) = 2;
    clear_station_bytes(0x81ac, 2);
    XDATA(REG_TCR) &= 0x7f;
    XDATA(0x060a) &= 0xf8;
    saved_enable = IE & 0x80;
    EA = 0;
    XDATA(REG_TXPAUSE) = 0;
    XDATA(0x8040) = 0x56;
    IE |= saved_enable;
    XDATA(0x81ae) = 0;

    XDATA(0x81af) = (XDATA(0x81af) & 0xec) | 8;
    clear_station_bytes(0x81b7, 4);
}
