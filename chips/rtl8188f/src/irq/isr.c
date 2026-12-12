#include "mcs51_access.h"
#include "regs.h"

#include "beacon.h"
#include "irq.h"
#include "kernel.h"
#include "power.h"
#include "rate.h"
#include "rom.h"
#include "wowlan.h"

DATA_AT(iram_4c, 0x4c);
DATA_AT(iram_4e, 0x4e);
DATA_AT(iram_4f, 0x4f);
DATA_AT(iram_56, 0x56);
DATA_AT(iram_57, 0x57);
DATA_AT(iram_58, 0x58);
DATA_AT(iram_59, 0x59);

__sfr __at (0xe8) FW_EXTENDED_INTERRUPT_ENABLE;

/* Stock 0xccc9. The host can acknowledge the control event or request
 * that the MCU stop servicing interrupts before the driver resets it.
 */
static void handle_firmware_control_interrupt(void)
{
    unsigned char flags = XDATA(REG_HMTFR + 3);

    XDATA(0x9451) = flags;
    if (flags & 1)
        XDATA(REG_HMTFR + 3) &= 0xfe;
    if (flags & 0x20) {
        XDATA(REG_HMTFR + 3) &= 0xdf;
        XDATA(REG_FWISR) = 0x20;
        IE = 0;
        FW_EXTENDED_INTERRUPT_ENABLE = 0;
        rom_clear_interrupt_masks();
        rom_write_xdata_page_zero(0x0300u | (XDATA(3) & 0xfb));
        for (;;)
            ;
    }
}

/* Vector 0x8013, function 0xB527. */
void dispatch_firmware_interrupt(void)
{
    XDATA(TRACE_LOW) = 0x27;
    XDATA(TRACE_HIGH) = 0xb5;
    rom_snapshot_and_ack_fw_interrupts();
#ifdef FW_PROFILE_WOWLAN
    if (iram_4c & 0x08)
        handle_wowlan_receive_interrupt();
#else
    if (iram_4c & 0x02)
        handle_tx_report_interrupt();
#endif
    if (iram_4c & 0x10)
        handle_host_mailbox_interrupt();
    if (iram_4c & 0x20)
        handle_firmware_control_interrupt();
    if (iram_4c & 0x40)
        clear_xdata_pair_if_flagged();
    if (iram_4e & 0x01)
        handle_beacon_receive_interrupt();
    if (iram_4e & 0x02)
        handle_beacon_timer_interrupt();
    if (iram_4e & 0x04)
        handle_beacon_missed_interrupt();
    if (iram_4e & 0x08)
        handle_beacon_timeout_interrupt();
    if (iram_4e & 0x10)
        handle_beacon_timeout_clear_interrupt();
    if (iram_4e & 0x20)
        handle_beacon_power_service_interrupt();
    if (iram_4e & 0x40)
        handle_beacon_power_release_interrupt();
    if (iram_4f & 0x02)
        handle_beacon_window_interrupt();
#ifndef FW_PROFILE_WOWLAN
    if (iram_4f & 0x10)
        rom_process_primary_work();
    if (iram_4f & 0x20)
        handle_rate_feedback_interrupt();
#endif
    XDATA(TRACE_LOW) = 0x28;
    XDATA(TRACE_HIGH) = 0xb5;
}

/* Vector 0x804B, function 0xC221. */
void dispatch_extended_firmware_interrupt(void)
{
    XDATA(TRACE_LOW) = 0x21;
    XDATA(TRACE_HIGH) = 0xc2;
    rom_snapshot_and_ack_extended_fw_interrupts();
#ifndef FW_PROFILE_WOWLAN
    if (iram_56 & 0x01)
        handle_beacon_template_event_interrupt();
#endif
    if (iram_56 & 0x02)
        handle_beacon_watchdog_interrupt();
    if (iram_56 & 0x04)
        handle_beacon_notification_interrupt();
#ifndef FW_PROFILE_WOWLAN
    if (iram_56 & 0x20)
        handle_beacon_template_window();
#endif
    if (iram_57 & 0x01)
        handle_host_power_request_interrupt();
    if (iram_58 & 0x02)
        handle_beacon_power_enter_interrupt();
    if (iram_58 & 0x01)
        handle_beacon_power_exit_interrupt();
    /* Stock 0xc69c for IDATA 0x58 bit 4 is a single RET. */
    if (iram_59 & 0x02)
        queue_firmware_work(0x04);
    if (iram_59 & 0x10)
        handle_beacon_countdown_interrupt();
    if (iram_59 & 0x20)
        handle_state_6_completion_interrupt();
    if (iram_59 & 0x40)
        handle_state_14_completion_interrupt();
    XDATA(TRACE_LOW) = 0x22;
    XDATA(TRACE_HIGH) = 0xc2;
}

/* Vector 0x8023, function 0xC8A7.
 * Writes 0xA7 then 0xA8 to 0x01C4; 0x01C5 stays 0xC8.
 */
void trace_interrupt_8023(void)
{
    XDATA(TRACE_LOW) = 0xa7;
    XDATA(TRACE_HIGH) = 0xc8;
    XDATA(TRACE_LOW) = 0xa8;
    XDATA(TRACE_HIGH) = 0xc8;
}

/* Vector 0x8043, function 0xC856. */
void trace_and_ack_system_interrupt(void)
{
    XDATA(TRACE_LOW) = 0x56;
    XDATA(TRACE_HIGH) = 0xc8;
    rom_snapshot_and_ack_system_interrupts();
    XDATA(TRACE_LOW) = 0x57;
    XDATA(TRACE_HIGH) = 0xc8;
}
