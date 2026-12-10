#include "mcs51_access.h"
#include "regs.h"

#include "stubs.h"

/* 0x9FF8. One store. Called from 0x99F8 and from the thunk at 0x815E. */
void write_xdata_041f_20(void)
{
    XDATA(REG_CPU_MGQ_INFORMATION + 3) = 0x20;
}

/* 0x9A86. Reads external RAM 0x9492 into R7 and jumps to ROM 0x5CA3.
 * The jump does not come back to 0x9A8E. Callers are 0x99F8 and 0x815E.
 */
void fw_9a86(void)
{
    rom_5ca3(XDATA(0x9492));
}

/* 0x9AA1. R6 is external RAM 0x9494 and R7 is 0x9495, then LJMP ROM 0x50D7.
 * The jump does not come back to 0x9AAC. 0x50D7 stores that pair at 0x91BC.
 */
void fw_9aa1(void)
{
    rom_50d7(XDATA(0x9494), XDATA(0x9495));
}

/* 0x9AAC. A at RET is external RAM at 0xFC21 plus R7.
 * The high byte is 0xFC, plus the carry from R7 + 0x21.
 * Called from 0x9936.
 */
unsigned char read_xdata_fc21_indexed(unsigned char index)
{
    return XDATA(0xfc21u + index);
}

/* 0x9AB8. Reads external RAM at the caller's DPTR into R5.
 * Then sets DPTR to 0x8105 plus (internal RAM 0x76 & 0x0F) << 4.
 * The high byte stays 0x81: the low nibble cannot carry out of 0xF5.
 * A at RET is that high byte. Called from 0x9AC9; R5 and DPTR are for it.
 */
static volatile unsigned int fw_dptr;

/* 0x9ABA is 0x9AB8 without the first MOVX. 0x9AC9 calls it that way. */
static void fw_9aba(void)
{
    fw_dptr = 0x8105u + (unsigned int)((IDATA(0x76) & 0x0f) << 4);
}

unsigned char fw_9ab8(unsigned int dptr)
{
    unsigned char r5 = XDATA(dptr);
    fw_9aba();
    return r5;
}

/* 0x9AC9. R5 is stored at internal RAM 0x76. Bit 6 of R7 selects the path.
 * The common exit writes 1, 2, or 3 through DPTR and jumps to ROM 0x52C3.
 * That jump does not return to 0x9B3B. Callees other than 0x9AB8 and 0x9ABA
 * are still stubs.
 */
void fw_9ac9(unsigned char r5, unsigned char r7)
{
    unsigned char a;

    IDATA(0x76) = r5;
    if (r7 & 0x40) {
        fw_9b48();
        fw_9ab8(fw_dptr);
        XDATA(0x910b) = XDATA(fw_dptr) & 0x03;
        rom_273d(0, IDATA(0x76));
        fw_9b3b();
        fw_9e5d();
        a = 1;
    } else {
        a = (unsigned char)(fw_9e64() + 1);
        XDATA(fw_dptr) = a;
        if (fw_9e64() == 2) {
            fw_9f41((unsigned char)(0xa9 + IDATA(0x76)));
            a = XDATA(fw_dptr);
            if (a == 0xff) {
                fw_9b48();
                a = XDATA(fw_dptr);
            }
            fw_9aba();
            fw_d13b();
            fw_9b48();
            fw_9e5d();
            a = 2;
        } else if (fw_9e64() < 4) {
            fw_9b48();
            fw_9ab8(fw_dptr);
            fw_d13b();
            fw_9b48();
            fw_9e5d();
            a = 2;
        } else {
            rom_6d94(IDATA(0x76));
            fw_9b3b();
            fw_9e5d();
            a = 3;
        }
    }
    XDATA(fw_dptr) = a;
    rom_52c3(IDATA(0x76), 0, 0);
}

/* 0x9A97. A at RET is external RAM 0x9493.
 * R7 is also set to external RAM 0x84C8; no translated caller uses R7 yet.
 */
unsigned char fw_9a97(void)
{
    volatile unsigned char also_in_r7 = XDATA(0x84c8);
    (void)also_in_r7;
    return XDATA(0x9493);
}
