#include "mcs51_access.h"
#include "boot.h"
#include "regs.h"
#include "rom.h"

#define REG_BOOT_CONTROL 0xfd00u
#define REG_BOOT_STRAP 0x00f5u
#define REG_FW_DEBUG 0x01c7u
#define REG_FW_BOOT_STATUS 0x01c8u
#define EFUSE_BOOT_MARKER 0x81c8u
#define EFUSE_BOOT_OPTION 0x81c9u
#define EFUSE_BOOT_FORMAT 0x81cau
#define EFUSE_BOOT_FIELD_HIGH 0x81cbu
#define EFUSE_BOOT_FIELD_LOW 0x81ccu
#define EFUSE_BOOT_RETRIES 0x81cdu
#define EFUSE_BOOT_STRAP 0x81ceu
#define EFUSE_BOOT_FAILURE 0x81cfu

__sfr __at (0xe8) EXTENDED_IE;
DATA_AT(FIRMWARE_IRQ_GATE, 0x20);

static void report_efuse_boot_failure(void)
{
    /* Stock 0x50ca keeps the diagnostic available until the host resets. */
    for (;;) {
        XDATA(REG_FW_TRACE) = 0xf8;
        XDATA(REG_FW_TRACE + 1) = 0x4f;
        XDATA(REG_FW_BOOT_STATUS) = XDATA(EFUSE_BOOT_FAILURE);
        XDATA(REG_FW_BOOT_STATUS + 1) = XDATA(EFUSE_BOOT_OPTION);
        XDATA(REG_FW_BOOT_STATUS + 2) = XDATA(EFUSE_BOOT_FORMAT);
        rom_write_xdata_page_zero(REG_RF_CTRL << 8);
    }
}

/* Stock 0x4ff8. A marker of 3 enables the optional two-byte fuse check. */
static void check_boot_efuse(void)
{
    unsigned char option;

    XDATA(REG_FW_BOOT_STATUS) = 0;
    XDATA(REG_FW_BOOT_STATUS + 1) = 0;
    XDATA(REG_FW_BOOT_STATUS + 2) = 0;

    if (rom_read_efuse_byte((unsigned long)EFUSE_BOOT_MARKER << 16 | 0xff) != 1) {
        XDATA(EFUSE_BOOT_FAILURE) = 1;
        report_efuse_boot_failure();
    }
    if (XDATA(EFUSE_BOOT_MARKER) != 3)
        return;

    XDATA(EFUSE_BOOT_RETRIES) = 0;
    while (XDATA(EFUSE_BOOT_RETRIES) < 2) {
        unsigned int offset = 0xfe - XDATA(EFUSE_BOOT_RETRIES);

        if (rom_read_efuse_byte((unsigned long)EFUSE_BOOT_OPTION << 16 | offset) != 1) {
            XDATA(EFUSE_BOOT_FAILURE) = 1;
            report_efuse_boot_failure();
        }

        option = XDATA(EFUSE_BOOT_OPTION);
        if ((option & 0xc0) && (option & 0x0c)) {
            XDATA(EFUSE_BOOT_FORMAT) = 0;
        } else if ((option & 0x30) && (option & 0x03)) {
            XDATA(EFUSE_BOOT_FORMAT) = 1;
        } else {
            ++XDATA(EFUSE_BOOT_RETRIES);
            continue;
        }

        option = XDATA(EFUSE_BOOT_OPTION);
        if (XDATA(EFUSE_BOOT_FORMAT) == 0) {
            XDATA(EFUSE_BOOT_FIELD_HIGH) = (option & 0xc0) >> 2;
            XDATA(EFUSE_BOOT_FIELD_LOW) = (option & 0x0c) >> 2;
        } else {
            XDATA(EFUSE_BOOT_FIELD_HIGH) = option & 0x30;
            XDATA(EFUSE_BOOT_FIELD_LOW) = option & 0x03;
        }
        if (XDATA(EFUSE_BOOT_FIELD_HIGH) == 0x30 && XDATA(EFUSE_BOOT_FIELD_LOW) == 2) {
            XDATA(EFUSE_BOOT_STRAP) = XDATA(REG_BOOT_STRAP) & 0x40;
            if (XDATA(EFUSE_BOOT_STRAP) == 0) {
                XDATA(EFUSE_BOOT_FAILURE) = 2;
                report_efuse_boot_failure();
            }
        }
        return;
    }
}

/* Stock 0x50f6–0x5116, before scheduler registration. */
void prepare_firmware_boot(void)
{
    unsigned int address;

    rom_write_xdata_page_zero(REG_MCU_FW_DL << 8 |
                             (XDATA(REG_MCU_FW_DL) | MCU_FW_RAM_SEL));
    XDATA(REG_BOOT_CONTROL) &= 0xbf;

    check_boot_efuse();
    XDATA(REG_32K_CTRL) |= 1;
    XDATA(REG_FW_DEBUG) = 0;
    rom_reset_mcu_peripheral_sfrs();

    XDATA(0x0101) |= 4;
    XDATA(0x019c) = 0x7e;
    XDATA(0x019d) = 0x92;
    XDATA(0x019e) = 0xa0;
    XDATA(0x019f) = 0x24;
    XDATA(0x019b) = 0x49;
    XDATA(0x019a) = 0xe0;
    XDATA(0x0199) = 0;
    XDATA(0x0198) = 1;

    for (address = 0x803c; address <= 0x8040; ++address)
        XDATA(address) = 0;
}

/* Stock 0x5131. Publish only after the workers and MAC state are set up. */
void publish_firmware_ready(void)
{
    XDATA(REG_HMETFR) = 0x0f;
    rom_write_xdata_page_zero(REG_MCU_FW_DL << 8 |
                             (XDATA(REG_MCU_FW_DL) | MCU_WINT_INIT_READY));
}

/* Stock 0x7485. The counter occupies the same two bytes used earlier by the
 * eFuse check. Keep its writes visible to the other firmware contexts.
 */
static void await_analog_startup(void)
{
    XDATA(0x81c8) = 0;
    XDATA(0x81c9) = 0;
    while ((XDATA(0x0198) & 0x10) == 0) {
        unsigned int count = XDATA(0x81c9);
        count |= (unsigned int)XDATA(0x81c8) << 8;
        if (count >= 5000) {
            XDATA(0x01c1) |= 0x10;
            XDATA(REG_FW_DEBUG) = 0xfd;
            break;
        }

        ++count;
        XDATA(0x81c9) = (unsigned char)count;
        XDATA(0x81c8) = (unsigned char)(count >> 8);
        rom_delay(20);
        if (count >= 51 && (XDATA(0x01c6) & 8))
            break;
    }
    XDATA(REG_FW_DEBUG) = 0xfe;
}

/* Stock 0x5143. Assembly handles the final task exit so it can switch SP. */
void finish_firmware_startup(void)
{
    FIRMWARE_IRQ_GATE = 0xff;
    EXTENDED_IE = 3;
    IE = 0x84;
    await_analog_startup();
    XDATA(0x01e4) = 0x1c;
    XDATA(0x01e5) = 0;
}
