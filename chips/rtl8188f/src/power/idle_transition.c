#include "mcs51_access.h"
#include "regs.h"
#include "xram.h"

#include "power.h"
#include "rom.h"
#include "wowlan.h"

DATA_AT(iram_62, 0x62);

#define POWER_REQUEST 0x90
#define POWER_POLL_COUNT 0x950c
#define POWER_POLL_LIMIT 5000

/* Stock 0xbe06. The host interface acknowledges a power request by
 * changing bit 7 of the link control register.
 */
static void await_link_power_state(unsigned char state)
{
    unsigned int polls = 0;

    XDATA(0x950b) = state;
    XDATA(POWER_POLL_COUNT) = 0;
    XDATA(POWER_POLL_COUNT + 1) = 0;
    while ((XDATA(HOST_LINK_CONTROL) >> 7) != state) {
        if (polls >= POWER_POLL_LIMIT) {
            XDATA(REG_MCUTST1) |= 0x10;
            return;
        }

        ++polls;
        XDATA(POWER_POLL_COUNT) = polls >> 8;
        XDATA(POWER_POLL_COUNT + 1) = polls;
        rom_delay_loop(20);
        if (polls > 50 && (XDATA(DEBUG_INTERRUPT_STATUS) & 1))
            return;
    }
}

/* Stock 0xcd72. The controller clears the power request bit. */
void await_idle_power_request(void)
{
    XDATA(TRACE_LOW) = 0x72;
    XDATA(TRACE_HIGH) = 0xcd;
    while (rom_read_xdata_page_zero(POWER_REQUEST) & 1)
        ;
    XDATA(TRACE_LOW) = 0x73;
    XDATA(TRACE_HIGH) = 0xcd;
}

/* Stock 0xbe82 through 0xbee3. */
static void enter_and_leave_idle(void)
{
    unsigned char interrupts_enabled = EA;

    EA = 0;
    XDATA(POWER_CONTROL) |= 0x10;
    rom_write_xdata_page_zero(0x9300 | XDATA(0x85d0));
    if (XDATA(0x85c6))
        XDATA(REG_CPWM) = (XDATA(REG_CPWM) & 0x80) ? 0x10 : 0x90;
    rom_write_xdata_page_zero(0x0800 | (rom_read_xdata_page_zero(0x08) | 0x10));
    await_link_power_state(1);
    rom_write_xdata_page_zero(0x2734);
    rom_write_xdata_page_zero(0x9000 | (rom_read_xdata_page_zero(POWER_REQUEST) | 1));
    rom_delay_loop(20);

    await_idle_power_request();
    rom_write_xdata_page_zero(0x0800 | (rom_read_xdata_page_zero(0x08) & 0xef));
    await_link_power_state(0);
    rom_write_xdata_page_zero(0x2735);
    XDATA(POWER_CONTROL) &= 0xef;
    EA = interrupts_enabled;
}

/* Stock 0xbf1d. Publish the hardware readiness reason when rejected. */
static unsigned char can_enter_idle_power(void)
{
    unsigned char status = 0;

    if (!(XDATA(0x9204) & 2)) {
        if (XDATA(REG_RXDMA_CONTROL + 1) || XDATA(REG_CR) != 0x3f) {
            status = 1;
        } else if (XDATA(0x0296)) {
            status = 0x10;
        } else if (!(XDATA(REG_RXDMA_CONTROL) & 2) || (XDATA(REG_RXDMA_CONTROL) & 8)) {
            status = 4;
        }
    }
#ifdef FW_PROFILE_WOWLAN
    /* USB WoWLAN 15.2, 0xd3df: stay up to wake the host, or to transmit. */
    if (!status && (XDATA(WOW_WAKE_PENDING) & 1))
        status = 8;
    if (!status && XDATA(REG_TXPKT_EMPTY + 3))
        status = 0x40;
#endif
    if (status) {
        iram_62 = status;
        XDATA(TRANSITION_GROUP) = 8;
    }
    XDATA(TRANSITION_REASON) = status;
    return status == 0;
}

/* Stock 0xbefc. Run the idle transition only when firmware enabled it,
 * the requested mode permits it, and the hardware is ready.
 */
void service_idle_transition(void)
{
    if (!(XDATA(POWER_FLAGS) & 1))
        return;
    if ((XDATA(MEDIA_CONTROL) & 3) == 3 && XDATA(MEDIA_POWER_STATE) != 2)
        return;
    if (XDATA(POWER_CURRENT) != 0 && XDATA(POWER_CURRENT) != 8)
        return;
    if (!can_enter_idle_power())
        return;

    enter_and_leave_idle();
    ++XDATA(0x01e5);
}
