#include "mcs51_access.h"
#include "regs.h"

#include "boot.h"
#include "rom.h"

#define ANALOG_RETRY_HIGH 0x93fb
#define ANALOG_RETRY_LOW 0x93fc

/* Stock 0xcca0. The peripheral supplies either ready status after the
 * firmware writes its request and waits through the ROM delay loop.
 */
unsigned char request_analog_startup(void)
{
    unsigned char status;

    XDATA(ANALOG_CONTROL) = 0;
    XDATA(ANALOG_STATUS) = 0;
    XDATA(ANALOG_REQUEST) = 0x11;
    XDATA(ANALOG_ARGUMENT) = 0;
    rom_delay_loop(10);
    status = XDATA(ANALOG_STATUS) & 0x30;
    if (status == 0x10 || status == 0x20)
        return 1;
    return 0;
}

static unsigned int read_analog_retries(void)
{
    unsigned char low = XDATA(ANALOG_RETRY_LOW);
    return ((unsigned int)XDATA(ANALOG_RETRY_HIGH) << 8) | low;
}

/* Stock 0xbccd. A timeout latches a debug flag. The final checkpoint is
 * published on all exits, including the debug-interrupt exit.
 */
void await_analog_startup(void)
{
    XDATA(ANALOG_RETRY_HIGH) = 0;
    XDATA(ANALOG_RETRY_LOW) = 0;

    while (!request_analog_startup()) {
        unsigned int retries = read_analog_retries();
        if (retries >= 5000) {
            XDATA(REG_MCUTST2) |= 0x10;
            XDATA(REG_FIRMWARE_DEBUG_STATUS) = 0xfd;
            break;
        }

        ++retries;
        XDATA(ANALOG_RETRY_LOW) = (unsigned char)retries;
        XDATA(ANALOG_RETRY_HIGH) = retries >> 8;
        rom_delay_loop(20);
        if (read_analog_retries() >= 51 && (XDATA(DEBUG_INTERRUPT_STATUS) & 0x08))
            break;
    }
    XDATA(REG_FIRMWARE_DEBUG_STATUS) = 0xfe;
}
