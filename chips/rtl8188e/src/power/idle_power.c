#include "mcs51_access.h"
#include "regs.h"
#include "rom.h"
#include "runtime.h"

DATA_AT(IDLE_REJECTED_REASON, 0x51);

#define HOST_LINK_CONTROL 0x0109u
#define POWER_REQUEST 0x0090u
#define POWER_STATUS 0x01b8u
#define POWER_STATUS_GROUP 0x01b9u
#define LINK_WAIT_TARGET 0x81d3u
#define LINK_WAIT_COUNT 0x81d4u
#define LINK_WAIT_LIMIT 5000

/* Stock 0x7698. Check the receive and transmit sides before requesting idle. */
static unsigned char idle_power_allowed(void)
{
    unsigned char reason = 0;

    if (!(XDATA(0x81b7) & 2)) {
        if (XDATA(0x0287) || XDATA(REG_CR) != 0x3f)
            reason = 1;
        else if (XDATA(0x0296))
            reason = 0x10;
        else if (!(XDATA(0x0286) & 2) || (XDATA(0x0286) & 8))
            reason = 4;
    }

    if (reason) {
        IDLE_REJECTED_REASON = reason;
        XDATA(POWER_STATUS_GROUP) = 8;
    }
    XDATA(POWER_STATUS) = reason;
    return reason == 0;
}

/* Stock 0x621c. A debug interrupt can cut the wait short after 51 polls. */
static void await_link_power_state(unsigned char target) __reentrant
{
    unsigned int polls = 0;

    XDATA(LINK_WAIT_TARGET) = target;
    XDATA(LINK_WAIT_COUNT) = 0;
    XDATA(LINK_WAIT_COUNT + 1) = 0;
    while ((XDATA(HOST_LINK_CONTROL) >> 7) != target) {
        if (polls >= LINK_WAIT_LIMIT) {
            XDATA(0x01c0) |= 0x10;
            return;
        }
        ++polls;
        XDATA(LINK_WAIT_COUNT + 1) = (unsigned char)polls;
        XDATA(LINK_WAIT_COUNT) = (unsigned char)(polls >> 8);
        rom_delay(20);
        if (polls > 50 && (XDATA(0x01c6) & 1))
            return;
    }
}

/* Stock 0x76fd. The controller clears the power request when it wakes. */
void await_idle_power_request(void)
{
    XDATA(REG_FW_TRACE) = 0xfd;
    XDATA(REG_FW_TRACE + 1) = 0x76;
    while (XDATA(POWER_REQUEST) & 1)
        ;
    XDATA(REG_FW_TRACE) = 0xfe;
    XDATA(REG_FW_TRACE + 1) = 0x76;
}

/* Stock 0x61e7, with the sleep request at 0x771a and wake at 0x61f8. */
static void enter_and_leave_idle(void) __critical
{
    rom_write_xdata_page_zero(0x9300u | XDATA(0x8156));
    if (XDATA(0x814c))
        XDATA(REG_CPWM) = (XDATA(REG_CPWM) & 0x80) ? 0x10 : 0x90;
    rom_write_xdata_page_zero(0x0800u | (XDATA(0x0008) | 0x10));
    await_link_power_state(1);
    if (!(XDATA(0x8156) & 1))
        rom_write_xdata_page_zero(0x2600u | (XDATA(0x0026) | 0x80));
    rom_write_xdata_page_zero(0x9000u | (XDATA(POWER_REQUEST) | 1));
    rom_delay(20);

    await_idle_power_request();
    if (!(XDATA(0x8156) & 1))
        rom_write_xdata_page_zero(0x2600u | (XDATA(0x0026) & 0x7f));
    rom_write_xdata_page_zero(0x0800u | (XDATA(0x0008) & 0xef));
    await_link_power_state(0);
}

/* Stock 0x61ad. A station in the wrong timing or power state stays awake. */
void service_idle_transition(void)
{
    unsigned char mode;

    if (!(XDATA(0x8146) & 1))
        return;
    if ((XDATA(0x8141) & 3) == 3 && XDATA(0x8144) != 2)
        return;
    mode = XDATA(0x814e);
    if (mode != 0 && mode != 8)
        return;
    if (!idle_power_allowed())
        return;

    enter_and_leave_idle();
    ++XDATA(0x01e5);
}
