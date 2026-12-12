/* Beacon window, receive and countdown interrupts. */
#include "mcs51_access.h"
#include "regs.h"
#include "xram.h"

#include "beacon.h"
#include "kernel.h"
#include "power.h"
#include "rom.h"
#include "station.h"
#include "beacon_irq.h"

DATA_AT(iram_75, 0x75);

/* Stock 0xa773. An expired beacon window may take the controller out of
 * the current power state while a TX report is still outstanding.
 */
void check_media_beacon_window(void)
{
    if (XDATA(POWER_MODE) != 2 && (XDATA(0x85c3) & 0x0f) && !tx_reports_are_idle())
        request_radio_power_transition(0x0c00);
}

/* Stock 0xa7ae. Handle the beacon window for media-controlled and
 * ordinary station power operation.
 */
void handle_beacon_window_interrupt(void)
{
    if (XDATA(MEDIA_CONTROL) & 1) {
        if (XDATA(REG_TBTT_PROHIBIT + 3) & 0x80)
            check_media_beacon_window();
    } else if (XDATA(POWER_MODE) == 1) {
        if (XDATA(0x85c3) & 0x0f) {
            request_radio_power_transition(0x0c00);
            set_tx_pause_state(0);
            rom_rearm_beacon_window();
        } else if (XDATA(POWER_CURRENT) == 0) {
            request_radio_power_transition(0x0401);
        }
    }
}

/* Stock 0xaeae and 0xaec9. Media-mode power changes and the beacon event
 * queue retain their separate interrupt-enable state.
 */
void update_media_beacon_state(void)
{
    unsigned char interrupts_enabled = EA;

    EA = 0;
    update_media_power_state((XDATA(REG_TBTT_PROHIBIT + 3) & 0x80) ? 1 : 2);
    EA = interrupts_enabled;
}

static void queue_beacon_receive_event(unsigned char reason)
{
    unsigned char interrupts_enabled = EA;

    EA = 0;
    if (XDATA(BEACON_TIMING_FLAGS) & 4) {
        XDATA(0x94e3) = 0x1e;
        XDATA(0x94f1) = 1;
        XDATA(0x94e5) = reason;
        rom_enqueue_firmware_event(0x94e3);
        queue_firmware_work(4);
    }
    EA = interrupts_enabled;
}

static void capture_beacon_timer(void)
{
    XDATA(0x92d2) = XDATA(BEACON_TSF_TIMER + 3);
    XDATA(0x92d3) = XDATA(BEACON_TSF_TIMER + 2);
    XDATA(0x92d4) = XDATA(BEACON_TSF_TIMER + 1);
    XDATA(0x92d5) = XDATA(BEACON_TSF_TIMER);
    XDATA(BEACON_TIMING_FLAGS) |= 1;
}

unsigned char beacon_retry_interval(void)
{
    unsigned char retry = XDATA(0x85ce);
    if (retry > 1)
        retry = (retry << 1) + retry - 2;
    return XDATA(0x85cd) + retry;
}

/* Stock 0xa699. Capture the received beacon's timer and arm the next
 * window when the current request permits it.
 */
static void track_received_beacon(void)
{
    iram_75 = 0;
    if (!XDATA(POWER_MODE) || rom_macid_is_enabled(0) != 1)
        return;

    capture_beacon_timer();
    iram_75 = 1;
    if ((XDATA(MEDIA_CONTROL) & 1) &&
        (XDATA(0x85c0) == 2 || !(XDATA(REG_TBTT_PROHIBIT + 3) & 0x80))) {
        iram_75 = 0;
        return;
    }
    if (!(XDATA(POWER_CURRENT) & 4))
        request_radio_power_transition(0x0401);
    XDATA(POWER_INHIBIT) |= 0x10;
    XDATA(0x916e) = 0;
    XDATA(0x916f) = beacon_retry_interval();
    rom_reload_beacon_timeout();
    XDATA(0x85de) = beacon_retry_interval();
}

/* Stock 0xae8e. The extended beacon sequencer is enabled separately. */
void handle_beacon_receive_interrupt(void)
{
    if (XDATA(MEDIA_CONTROL) & 1) {
        XDATA(IRQ_STATE_PENDING) = 1;
        if (XDATA(MEDIA_CONTROL) & 2)
            update_media_beacon_state();
    }
    track_received_beacon();
    queue_beacon_receive_event(0);
#ifndef FW_PROFILE_WOWLAN
    if (XDATA(TEMPLATE_RX_MODE) & 1)
        service_extended_beacon();
#endif
}

/* Stock 0xc58a. Enter the beacon window and load its receive timeout. */
static void load_beacon_countdown(void)
{
    XDATA(0x946f) = 0;
    if (!XDATA(POWER_MODE) || rom_macid_is_enabled(0) != 1)
        return;

    XDATA(0x0573) = XDATA(0x85cb);
    capture_beacon_timer();
    XDATA(0x946f) = 1;
    XDATA(0x85cc) = 0;
    if ((XDATA(MEDIA_CONTROL) & 1) &&
        (XDATA(0x85c0) == 2 || !(XDATA(REG_TBTT_PROHIBIT + 3) & 0x80))) {
        XDATA(0x946f) = 0;
        return;
    }

    if (!(XDATA(POWER_CURRENT) & 4))
        request_radio_power_transition(0x0401);
    XDATA(POWER_INHIBIT) |= 0x10;
    XDATA(0x916e) = 0;
    XDATA(0x916f) = XDATA(0x85cd);
    rom_reload_beacon_timeout();
}

/* Stock 0xaf25 in countdown-expired mode. */
static void restart_beacon_countdown(void)
{
    unsigned char interrupts_enabled = EA;

    EA = 0;
    if (XDATA(0x9206)) {
        XDATA(REG_FTISR + 3) = 0x10;
        rom_enable_extended_interrupt_bits(0x0310);
    } else {
        XDATA(REG_FTISR + 3) = 0x10;
        rom_disable_extended_interrupt_bits(0x0310);
    }
    rom_enable_fw_interrupt_bits(0x0202);
    rom_enable_fw_interrupt_bits(0x0201);
    rom_resume_state_8();
    EA = interrupts_enabled;
}

/* Stock 0xaf00. Continue or restart the configured beacon countdown. */
void handle_beacon_countdown_interrupt(void)
{
    load_beacon_countdown();
    rom_enable_fw_interrupt_bits(0x0202);
    queue_beacon_receive_event(1);
    if (XDATA(0x9204) & 1) {
        XDATA(0x0573) = XDATA(0x9206);
        if (XDATA(0x9207)) {
            --XDATA(0x9207);
            rom_prepare_state_8();
        } else {
            XDATA(0x9207) = XDATA(0x9205) - 1;
            restart_beacon_countdown();
        }
    }
}
