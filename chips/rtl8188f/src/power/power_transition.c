#include "mcs51_access.h"
#include "regs.h"
#include "xram.h"

#include "power.h"
#include "rom.h"
#include "station.h"

DATA_AT(iram_0f, 0x0f);
DATA_AT(iram_10, 0x10);

#define TRANSITION_OPTION 0x951b

/* Stock 0xc92d, called by factory ROM via the fixed entry at 0x8137. */
void quiesce_mac_for_power_save(void)
{
    unsigned char interrupts_enabled = EA;

    EA = 0;
    drain_tx_queues();
    rom_write_xdata_page_zero(0x0200u | (rom_read_xdata_page_zero(2) & 0xfe));
    XDATA(REG_CR) = 0x3f;
    XDATA(REG_CR_HIGH) &= 0xfd;
    XDATA(REG_DUAL_TSF_RST) |= 0x20;
    EA = interrupts_enabled;
}

unsigned char tx_reports_are_idle(void)
{
    if (XDATA(REG_TXPKT_EMPTY) == 0xff && (XDATA(REG_TXPKT_EMPTY + 1) & 7) == 7)
        return 1;
    return 0;
}

/* Stock 0xa46b. The caller has interrupts masked since it sampled the
 * current power state. The reason is also retained in bank-one scratch.
 */
static unsigned char can_change_deep_power_state(void)
{
    unsigned char reason;

    if (!tx_reports_are_idle())
        reason = 1;
    else if (XDATA(POWER_FLAGS) & 8)
        reason = 2;
    else if (XDATA(POWER_REQUESTED) >= 5)
        reason = 8;
    else {
        XDATA(TRANSITION_REASON) = 0;
        return 1;
    }

    iram_0f = reason;
    XDATA(TRANSITION_GROUP) = 2;
    XDATA(TRANSITION_REASON) = reason;
    return 0;
}

/* Stock 0xcdf1. The checks are ordered so the host sees the first reason
 * that prevented the MAC from going idle.
 */
static unsigned char can_stop_mac(void)
{
    unsigned char reason;

    if (!tx_reports_are_idle())
        reason = 1;
    else if (XDATA(POWER_INHIBIT) & 3)
        reason = 2;
    else if (XDATA(POWER_REQUESTED))
        reason = 4;
    else if (XDATA(POWER_INHIBIT) & 4)
        reason = 8;
    else if (XDATA(POWER_INHIBIT) & 0x10)
        reason = 0x10;
    else if (!(XDATA(POWER_CONTROL) & 4))
        reason = 0x20;
    else if (XDATA(HOST_PARAMETER_25))
        reason = 0x80;
    else if (XDATA(0x0662) & 2)
        reason = 0x11;
    else if ((XDATA(0x0662) & 0xfd) == 0x81)
        reason = 0x12;
    else {
        XDATA(TRANSITION_REASON) = 0;
        return 1;
    }

    iram_10 = reason;
    XDATA(TRANSITION_GROUP) = 4;
    XDATA(TRANSITION_REASON) = reason;
    return 0;
}

static void transition_to_state_12(void)
{
    if (XDATA(POWER_CURRENT) == 14)
        rom_resume_state_14();
    if (XDATA(POWER_CURRENT) == 0)
        rom_resume_state_0(1);
    if (XDATA(POWER_CURRENT) == 6)
        rom_resume_state_6();
    if (XDATA(POWER_CURRENT) == 4) {
        if (XDATA(TRANSITION_OPTION))
            rom_prepare_state_6(XDATA(TRANSITION_OPTION));
        else
            rom_reset_macid_zero_radio();
    }
    if (XDATA(POWER_CURRENT) == 8)
        rom_resume_state_8();
}

static void transition_to_state_4(void)
{
    if (XDATA(POWER_CURRENT) == 0)
        rom_resume_state_0(1);
    if (XDATA(POWER_CURRENT) == 6)
        rom_resume_state_6();
    if (XDATA(POWER_CURRENT) == 14 && can_change_deep_power_state())
        rom_resume_state_14();
    if (XDATA(POWER_CURRENT) == 12 && can_change_deep_power_state())
        rom_prepare_state_14();
}

static void leave_deep_power_state(void)
{
    if (XDATA(POWER_CURRENT) == 14 && can_change_deep_power_state())
        rom_resume_state_14();
    if (XDATA(POWER_CURRENT) == 6)
        rom_resume_state_6();
    if (XDATA(POWER_CURRENT) == 12 && can_change_deep_power_state())
        rom_prepare_state_14();
}

/* Stock 0xa30c. Factory ROM implements the individual radio operations.
 * The RAM dispatcher sequences them and publishes the resulting states.
 */
void request_radio_power_transition(unsigned int state_and_option) __reentrant
{
    unsigned char requested = state_and_option >> 8;
    unsigned char interrupts_enabled = EA;

    EA = 0;
    XDATA(TRANSITION_OPTION) = state_and_option;
    if ((XDATA(POWER_FLAGS) & 0xc0) || XDATA(POWER_CURRENT) == requested) {
        EA = interrupts_enabled;
        return;
    }

    switch (requested) {
    case 0:
        leave_deep_power_state();
        if (XDATA(POWER_CURRENT) == 4 && can_stop_mac())
            rom_prepare_state_0();
        break;
    case 2:
        leave_deep_power_state();
        if (XDATA(POWER_CURRENT) == 0)
            rom_resume_state_0(1);
        if (XDATA(POWER_CURRENT) == 4)
            rom_prepare_state_2();
        break;
    case 4:
        transition_to_state_4();
        break;
    case 8:
        if (XDATA(POWER_CURRENT) == 12 && (XDATA(POWER_CONTROL) & 4))
            rom_prepare_state_8();
        break;
    case 12:
        transition_to_state_12();
        break;
    }
    XDATA(0x01ba) = XDATA(POWER_CURRENT);
    XDATA(0x01bb) = XDATA(POWER_REQUESTED);
    EA = interrupts_enabled;
}

/* Stock 0xc17b. A station in media-controlled mode waits for the beacon
 * timing window and an idle controller before accepting the change.
 */
void service_deferred_power_change(void)
{
    if (XDATA(MEDIA_CONTROL) & 1) {
        if (!(XDATA(REG_TBTT_PROHIBIT + 3) & 0x80) || (XDATA(MEDIA_CONTROL) & 0x40))
            return;
    }
    request_radio_power_transition(((unsigned int)XDATA(POWER_REQUESTED) << 8) | 1);
}
