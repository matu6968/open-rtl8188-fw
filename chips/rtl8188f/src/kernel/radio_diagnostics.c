#include "mcs51_access.h"
#include "regs.h"

#include "kernel.h"
#include "rom.h"

#define DIAGNOSTIC_ENABLED 0x40
#define DIAGNOSTIC_ACKNOWLEDGE 0x01

#define QUERY_MACID 0x9508
#define QUERY_COMMAND 0x9509
#define QUERY_ARGUMENT 0x950a
#define QUERY_REGISTER_MACID 0x9513
#define QUERY_REGISTER_INDEX 0x9514

/* Stock 0xa61b. Copy the MAC ID's sixteen hardware station bytes. */
static void report_macid_registers(unsigned char macid)
{
    unsigned char interrupts_enabled = EA;

    EA = 0;
    XDATA(QUERY_REGISTER_MACID) = macid;
    if ((rom_read_xdata_page_zero(DIAGNOSTIC_FLAGS) & DIAGNOSTIC_ENABLED) &&
        rom_read_xdata_page_zero(DIAGNOSTIC_COMMAND) == 1) {
        unsigned int registers = 0x8100u + ((macid & 0x0f) << 4);

        XDATA(QUERY_REGISTER_INDEX) = 0;
        do {
            unsigned char index = XDATA(QUERY_REGISTER_INDEX);
            XDATA(DIAGNOSTIC_RESULT + index) = XDATA(registers + index);
        } while (++XDATA(QUERY_REGISTER_INDEX) < 16);
        if (rom_read_xdata_page_zero(DIAGNOSTIC_FLAGS) & DIAGNOSTIC_ACKNOWLEDGE)
            rom_write_xdata_page_zero(DIAGNOSTIC_COMMAND << 8);
    }
    EA = interrupts_enabled;
}

/* Stock 0xa1d6. The first eight bytes report rate metadata, followed by
 * the eight bytes of the MAC ID rate mask.
 */
static void report_macid_rate_state(unsigned char macid)
{
    unsigned int descriptor = 0x893eu + ((unsigned int)macid << 4) + ((unsigned int)macid << 1);
    unsigned int mask = 0x8200u + (unsigned char)(macid << 3);
    unsigned char i;

    XDATA(DIAGNOSTIC_RESULT) = XDATA(0x8fdcu + macid);
    XDATA(DIAGNOSTIC_RESULT + 1) = (XDATA(descriptor + 1) >> 2) & 3;
    XDATA(DIAGNOSTIC_RESULT + 2) = XDATA(descriptor + 1) >> 7;
    XDATA(DIAGNOSTIC_RESULT + 3) = (XDATA(descriptor + 1) >> 4) & 3;
    XDATA(DIAGNOSTIC_RESULT + 4) = XDATA(descriptor - 2);
    XDATA(DIAGNOSTIC_RESULT + 5) = XDATA(descriptor - 1);
    XDATA(DIAGNOSTIC_RESULT + 6) = (XDATA(descriptor) >> 5) & 1;
    XDATA(DIAGNOSTIC_RESULT + 7) = XDATA(descriptor) & 0x1f;
    for (i = 0; i < 8; ++i)
        XDATA(DIAGNOSTIC_RESULT + 8 + i) = XDATA(mask + i);
}

/* Stock 0xa197, entered from the maintenance loop through 0xa7ec. */
void service_periodic_radio(void)
{
    unsigned char interrupts_enabled = EA;

    EA = 0;
    if (rom_read_xdata_page_zero(DIAGNOSTIC_FLAGS) & DIAGNOSTIC_ENABLED) {
        XDATA(QUERY_MACID) = XDATA(DIAGNOSTIC_MACID);
        XDATA(QUERY_COMMAND) = rom_read_xdata_page_zero(DIAGNOSTIC_COMMAND);
        XDATA(QUERY_ARGUMENT) = XDATA(DIAGNOSTIC_ARGUMENT);

        if (XDATA(QUERY_COMMAND) == 1)
            report_macid_registers(XDATA(QUERY_MACID));
        else if (XDATA(QUERY_COMMAND) == 4)
            report_macid_rate_state(XDATA(QUERY_MACID));

        if (rom_read_xdata_page_zero(DIAGNOSTIC_FLAGS) & DIAGNOSTIC_ACKNOWLEDGE)
            rom_write_xdata_page_zero(DIAGNOSTIC_COMMAND << 8);
    }
    EA = interrupts_enabled;
}
