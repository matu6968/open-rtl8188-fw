#include "mcs51_access.h"
#include "boot.h"
#include "regs.h"
#include "rom.h"

DATA_AT(PAGE_ZERO_IMR0, 0x35);
DATA_AT(PAGE_ZERO_IMR1, 0x36);
DATA_AT(PAGE_ZERO_IMR2, 0x37);
DATA_AT(PAGE_ZERO_IMR3, 0x38);
DATA_AT(FWIMR0, 0x3d);
DATA_AT(FWIMR1, 0x3e);
DATA_AT(FWIMR2, 0x3f);
DATA_AT(FWIMR3, 0x40);
DATA_AT(FTIMR0, 0x45);
DATA_AT(FTIMR1, 0x46);
DATA_AT(FTIMR2, 0x47);
DATA_AT(FTIMR3, 0x48);

/* Stock 0x5ffa–0x60e2. Mask the interrupt sources before clearing the pending
 * bits, then publish the default masks to both IDATA and the controller.
 */
void initialize_controller(void)
{
    unsigned char chip = 0;
    unsigned char i;

    if (XDATA(0x00f7) & 0x80) {
        if (XDATA(0x00f7) & 0x40)
            chip = 3;
    } else {
        chip = (XDATA(0x00f7) & 0x40) ? 1 : 2;
    }
    XDATA(0x8042) = chip;

    XDATA(0x0008) &= 0xef;
    for (i = 0; i < 4; ++i)
        XDATA(REG_FWIMR + i) = 0;
    for (i = 0; i < 4; ++i)
        XDATA(REG_FTIMR + i) = 0;
    for (i = 0; i < 4; ++i)
        rom_write_xdata_page_zero((0x50u + i) << 8);
    for (i = 0; i < 4; ++i)
        XDATA(REG_FWISR + i) = 0xff;
    for (i = 0; i < 4; ++i)
        XDATA(REG_FTISR + i) = 0xff;
    for (i = 0; i < 4; ++i)
        rom_write_xdata_page_zero((0x54u + i) << 8 | 0xff);

    FWIMR0 = 0x10;
    FWIMR1 = 0;
    FWIMR2 = 7;
    FWIMR3 = 2;
    XDATA(REG_FWIMR) = FWIMR0;
    XDATA(REG_FWIMR + 1) = FWIMR1;
    XDATA(REG_FWIMR + 2) = FWIMR2;
    XDATA(REG_FWIMR + 3) = FWIMR3;

    FTIMR0 = 7;
    FTIMR1 = 1;
    FTIMR1 |= 0x10;
    FTIMR2 = 3;
    FTIMR3 = 0x62;
    XDATA(REG_FTIMR) = FTIMR0;
    XDATA(REG_FTIMR + 1) = FTIMR1;
    XDATA(REG_FTIMR + 2) = FTIMR2;
    XDATA(REG_FTIMR + 3) = FTIMR3;

    PAGE_ZERO_IMR0 = 0;
    PAGE_ZERO_IMR2 = 0;
    PAGE_ZERO_IMR1 = 0;
    PAGE_ZERO_IMR2 = 0;
    PAGE_ZERO_IMR3 = 0x80;
    rom_write_xdata_page_zero(0x5000u | PAGE_ZERO_IMR0);
    rom_write_xdata_page_zero(0x5100u | PAGE_ZERO_IMR1);
    rom_write_xdata_page_zero(0x5200u | PAGE_ZERO_IMR2);
    rom_write_xdata_page_zero(0x5300u | PAGE_ZERO_IMR3);

    XDATA(REG_TCUNIT_BASE) = 1;
    rom_write_xdata_page_zero(0x1200u | ((XDATA(0x0012) & 0xc7) | 0x20));
    rom_initialize_controller_tables();
}
