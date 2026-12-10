#include "mcs51_access.h"
#include "regs.h"

#include "boot.h"
#include "rom.h"

DATA_AT(iram_40, 0x40);
DATA_AT(iram_41, 0x41);
DATA_AT(iram_42, 0x42);
DATA_AT(iram_43, 0x43);
DATA_AT(iram_48, 0x48);
DATA_AT(iram_49, 0x49);
DATA_AT(iram_4a, 0x4a);
DATA_AT(iram_4b, 0x4b);
DATA_AT(iram_50, 0x50);
DATA_AT(iram_52, 0x52);
DATA_AT(iram_53, 0x53);
DATA_AT(iram_54, 0x54);
DATA_AT(iram_55, 0x55);

#define MCU_WINT_INIT_READY 0x40

/* Stock 0xbc9c. The software masks are consumed by the factory ROM's
 * interrupt snapshot routines and must agree with the controller masks.
 */
void initialize_interrupt_masks(void)
{
    rom_clear_interrupt_masks();
    rom_acknowledge_interrupt_status();

    iram_48 = 0x12;
    iram_49 = 0;
    iram_4a = 0x07;
    iram_4b = 0x32;
    iram_50 = 0;
    XDATA(REG_FWIMR) = iram_48;
    XDATA(REG_FWIMR + 1) = iram_49;
    XDATA(REG_FWIMR + 2) = iram_4a;
    XDATA(REG_FWIMR + 3) = iram_4b;
    XDATA(REG_HIMR) = iram_50;

    iram_52 = 0x06;
    iram_53 = 0x01;
    iram_54 = 0x03;
    iram_55 = 0x62;
    XDATA(REG_FTIMR) = iram_52;
    XDATA(REG_FTIMR + 1) = iram_53;
    XDATA(REG_FTIMR + 2) = iram_54;
    XDATA(REG_FTIMR + 3) = iram_55;

    iram_40 = 0;
    iram_41 = 0;
    iram_42 = 0;
    iram_43 = 0x80;
    rom_write_xdata_page_zero(0x5000u | iram_40);
    rom_write_xdata_page_zero(0x5100u | iram_41);
    rom_write_xdata_page_zero(0x5200u | iram_42);
    rom_write_xdata_page_zero(0x5300u | iram_43);
}

/* Stock 0xbc68, called immediately after both worker frames are installed. */
void initialize_controller(void)
{
    XDATA(0x84c5) = (XDATA(REG_SYS_CFG + 3) & 0x04) ? 1 : 2;
    initialize_interrupt_masks();
    XDATA(REG_TCUNIT_BASE) = 1;
    XDATA(REG_HWSEQ_CTRL) |= 0x80;
    rom_write_xdata_page_zero(0x1700u | ((XDATA(0x0017) & 0xfc) | 4));
    rom_write_xdata_page_zero((REG_PWR_DATA << 8) | (XDATA(REG_PWR_DATA) | 0x40));
    rom_initialize_register_table();
}

/* Stock 0xbb52. The driver polls readiness after the mailbox reset. */
void publish_firmware_ready(void)
{
    XDATA(REG_HMTFR) = 0x0f;
    rom_write_xdata_page_zero((REG_MCU_FW_DL << 8) |
                             (XDATA(REG_MCU_FW_DL) | MCU_WINT_INIT_READY));
}
