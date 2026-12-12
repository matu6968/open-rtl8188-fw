#include "mcs51_access.h"
#include "mailboxes.h"
#include "regs.h"
#include "rom.h"
#include "runtime.h"
#include "station.h"

#define BEACON_TIMER 0x0154u
#define BEACON_TIMER_TIMEOUT 0x0157u
#define BEACON_WINDOW_TIMER 0x0158u
#define BEACON_INTERVAL 0x8153u
#define BEACON_RETRIES 0x8154u
#define TEMPLATE_FLAGS 0x81afu
#define TEMPLATE_SCHEDULE_FLAGS 0x81b7u
#define TEMPLATE_PERIOD 0x81b8u
#define TEMPLATE_SCHEDULE_CONTROL 0x81b9u
#define TEMPLATE_COUNTDOWN 0x81bau

DATA_AT(BEACON_TIMER_HIGH, 0x19);
DATA_AT(BEACON_TIMER_LOW, 0x1a);
DATA_AT(BEACON_INTERVAL_HIGH, 0x1d);
DATA_AT(BEACON_INTERVAL_LOW, 0x1e);
DATA_AT(BEACON_WINDOW_PENDING, 0x4e);

/* Stock 0x490c. Each timer register byte straddles the interval or reload
 * fields. The final control write starts the timer.
 */
static void program_beacon_timer(unsigned int address) __critical
{
    BEACON_TIMER_HIGH = (unsigned char)(address >> 8);
    BEACON_TIMER_LOW = (unsigned char)address;
    XDATA(address) = BEACON_INTERVAL_LOW << 5;
    XDATA(address + 1) = (BEACON_INTERVAL_HIGH << 5) | (BEACON_INTERVAL_LOW >> 3);
    XDATA(address + 2) = BEACON_INTERVAL_HIGH >> 3;
    XDATA(address + 3) = 1;
    XDATA(address + 3) = 5;
}

/* Stock samples bytes 1, 0, 2 and 3 of the little-endian TSF register,
 * then stores the result big-endian in the firmware's beacon timestamps.
 */
void capture_beacon_timestamp(unsigned int destination)
{
    unsigned char second = XDATA(REG_TSFTR + 1);
    unsigned char first = XDATA(REG_TSFTR);
    unsigned char third = XDATA(REG_TSFTR + 2);
    unsigned char fourth = XDATA(REG_TSFTR + 3);

    XDATA(destination) = fourth;
    XDATA(destination + 1) = third;
    XDATA(destination + 2) = second;
    XDATA(destination + 3) = first;
}

static void mask_beacon_timer_interrupts(void)
{
    IDATA(0x3f) &= 0xfd;
    XDATA(REG_FWIMR + 2) = IDATA(0x3f);
    IDATA(0x3f) &= 0xfe;
    XDATA(REG_FWIMR + 2) = IDATA(0x3f);
}

/* Stock 0x79d9. Reload the reserved template timer and track its USB
 * watchdog independently of station power saving.
 */
static void service_beacon_template_timer(void)
{
    if (XDATA(TEMPLATE_FLAGS) & 1) {
        BEACON_INTERVAL_HIGH = 0;
        BEACON_INTERVAL_LOW = XDATA(0x81b1);
        program_beacon_timer(BEACON_TIMER);
        XDATA(TEMPLATE_FLAGS) |= 0x10;
    }

    if (XDATA(0x8042) == 1 && (XDATA(TEMPLATE_FLAGS) & 0x29) == 0x21) {
        if (++XDATA(0x82b0) > 200) {
            XDATA(TEMPLATE_FLAGS) &= 0xdf;
            XDATA(0x82b0) = 0;
            if (XDATA(TEMPLATE_FLAGS) & 2) {
                XDATA(0x8146) |= 1;
                XDATA(0x8156) = 0xd0;
            }
        }
    }
}

/* Stock 0x55c7, primary IRQ flag 0x43 bit 1. */
void handle_beacon_timer_interrupt(void)
{
    if (XDATA(P2P_FLAGS) & P2P_ENABLE)
        XDATA(P2P_BEACON_TIMER_FIRED) = 1;
    if (XDATA(STATION_POWER_MODE)) {
        ++XDATA(0x8162);
        capture_beacon_timestamp(0x8196);
        XDATA(0x8147) &= 0x7f;
        if (XDATA(0x8148) & 1) {
            XDATA(0x829d) = 5;
            update_station_interrupt_window();
            XDATA(0x8148) &= 0xfe;
        }
        if ((XDATA(0x8147) & 8) && (XDATA(REG_FTIMR + 3) & 0x10))
            mask_beacon_timer_interrupts();
        if (++XDATA(0x82ab) >= 0x80) {
            XDATA(0x0198) &= 0xfe;
            XDATA(0x0198) |= 1;
        }
    }

    service_beacon_template_timer();
    if ((XDATA(0x81b7) & 1) && (XDATA(REG_FTIMR + 3) & 0x10))
        mask_beacon_timer_interrupts();
}

/* Stock 0x4971. The first retry uses a single tick; later retries back off. */
static unsigned char beacon_retry_delay(void)
{
    unsigned char retries = XDATA(BEACON_RETRIES);

    if (retries > 1)
        retries = retries * 3 - 2;
    return XDATA(BEACON_INTERVAL) + retries;
}

static void reopen_beacon_window(void)
{
    XDATA(0x814f) |= 0x10;
    BEACON_INTERVAL_HIGH = 0;
    BEACON_INTERVAL_LOW = beacon_retry_delay();
    program_beacon_timer(BEACON_TIMER);
    XDATA(0x8164) = beacon_retry_delay();
    if (!(XDATA(0x814e) & 4))
        request_station_transition(0x0401);
}

/* Stock 0x54a7. Capture the receive timestamp before opening the window. */
static void capture_beacon_receive(void)
{
    BEACON_WINDOW_PENDING = 0;
    if (!XDATA(STATION_POWER_MODE) || !(XDATA(0x8138) & 1))
        return;

    capture_beacon_timestamp(0x819e);
    XDATA(0x8147) |= 0x80;
    if (!(XDATA(0x8149) & 0xf0) || !(XDATA(0x8147) & 0x40))
        BEACON_WINDOW_PENDING = 1;
    if ((XDATA(P2P_FLAGS) & P2P_ENABLE) &&
        (XDATA(STATION_TX_STATE) == 2 || !(XDATA(REG_TBTT_PROHIBIT + 3) & TBTT_ACTIVE)))
        BEACON_WINDOW_PENDING = 0;
    if (BEACON_WINDOW_PENDING)
        reopen_beacon_window();
}

/* Stock 0x6b38. Report the beacon event only when its notification is armed. */
static void report_beacon_event(unsigned char reason) __critical
{
    if (XDATA(0x8148) & 2) {
        XDATA(0x8264) = 0x1e;
        XDATA(0x8272) = 1;
        XDATA(0x8266) = reason;
        queue_controller_event((const volatile __xdata unsigned char *)0x8264);
        queue_host_work(HOST_WORK_C2H);
    }
}

/* Stock 0x6b93, primary IRQ flag 0x43 bit 0. */
void handle_beacon_receive_interrupt(void)
{
    if (XDATA(0x81bd)) {
        XDATA(0x81bd) = 0;
        XDATA(REG_DUAL_TSF_RST) |= 2;
        ++XDATA(REG_FW_RESET_TSF_CNT_1);
    }

    if (XDATA(P2P_FLAGS) & P2P_ENABLE) {
        XDATA(P2P_BEACON_RECEIVED) = 1;
        if (XDATA(P2P_FLAGS) & P2P_OWNER)
            service_p2p_media_event();
    }
    capture_beacon_receive();
    report_beacon_event(0);
    if (XDATA(TEMPLATE_FLAGS) & 1) {
        XDATA(BEACON_TIMER_TIMEOUT) = 0;
        reset_station_mac();
        set_transmit_pause(0);
        if (XDATA(TEMPLATE_FLAGS) & 2)
            set_station_timing(1, 0x0c);
        XDATA(TEMPLATE_FLAGS) |= 0x10;
    }
}

static unsigned char beacon_timeout_is_enabled(void)
{
    if ((XDATA(0x8138) & 1) && XDATA(STATION_POWER_MODE) && !(XDATA(0x814f) & 0x10))
        return 1;
    return 0;
}

void acknowledge_beacon_timeout(void)
{
    XDATA(BEACON_TIMER_TIMEOUT) = 0;
    XDATA(REG_FTISR) = 2;
}

/* Stock 0x6796 and 0x6ca2, used by the watchdog and P2P window handler. */
void clear_beacon_timeout_inhibitor(void)
{
    XDATA(0x8146) &= 0xfb;
    XDATA(0x814f) &= 0xfd;
}

/* Stock 0x48f8 and 0x6785. Keep the station awake for buffered multicast. */
void arm_beacon_timeout_inhibitor(void)
{
    XDATA(0x814f) |= 2;
    BEACON_INTERVAL_HIGH = 0;
    BEACON_INTERVAL_LOW = XDATA(0x81a9);
    program_beacon_timer(BEACON_TIMER);
    XDATA(0x8146) |= 4;
}

unsigned char beacon_retry_limit_exceeded(void)
{
    ++XDATA(BEACON_RETRIES);
    XDATA(0x814f) &= 0xef;
    if (XDATA(BEACON_RETRIES) > XDATA(0x81a8))
        return 1;
    return 0;
}

/* Stock 0x476d and 0x47b0. Timeout and timeout-clear use the same gate. */
void handle_beacon_timeout_interrupt(void)
{
    if (beacon_timeout_is_enabled()) {
        acknowledge_beacon_timeout();
        BEACON_INTERVAL_HIGH = 0;
        BEACON_INTERVAL_LOW = XDATA(0x81a9);
        program_beacon_timer(BEACON_TIMER);
    }
}

void handle_beacon_timeout_clear(void)
{
    if (beacon_timeout_is_enabled()) {
        acknowledge_beacon_timeout();
        clear_beacon_timeout_inhibitor();
        if (!(XDATA(0x814f) & 7))
            service_deferred_transition();
    }
}

/* Stock 0x47de. Release the beacon inhibitor and retry the pending state. */
void handle_beacon_power_release(void)
{
    if ((XDATA(0x8138) & 1) && XDATA(STATION_POWER_MODE)) {
        XDATA(0x814f) &= 0xfe;
        if (!(XDATA(0x814f) & 7))
            service_deferred_transition();
    }
}

/* Stock 0x62cf. Arm the second timer and mark a pending beacon window. */
void rearm_station_beacon(void)
{
    if (XDATA(0x8146) & 8)
        XDATA(BEACON_WINDOW_TIMER + 3) = 0;
    XDATA(0x0692) = 2;
    XDATA(REG_FTISR) = 4;
    BEACON_INTERVAL_HIGH = 0;
    BEACON_INTERVAL_LOW = XDATA(0x81aa) >> 1;
    program_beacon_timer(BEACON_WINDOW_TIMER);
    XDATA(0x8146) |= 8;
}

/* Stock 0x4f80. Reopen the receive window and send an awake null frame. */
void resume_beacon_receive(void)
{
    rearm_station_beacon();
    if (XDATA(0x814e) != 0x0c) {
        request_station_transition(0x0c00);
        set_transmit_pause(0);
        send_station_power_template(0);
    }
}

/* Stock 0x759e, primary interrupt byte 2 bit 5. */
void handle_beacon_power_interrupt(void)
{
    if (!(XDATA(0x8138) & 1) || !XDATA(STATION_POWER_MODE))
        return;
    if ((XDATA(0x8149) & 0x0f) == 2)
        resume_beacon_receive();
    else
        send_station_pspoll();
}

/* Stock 0x63f2. Consecutive misses can enlarge the beacon window or
 * release the timing constraint when a station has stopped receiving.
 */
static void service_station_beacon_watchdog(void)
{
    if ((XDATA(0x8147) & 0x48) == 0x48) {
        IDATA(0x3f) &= 0xfd;
        XDATA(REG_FWIMR + 2) = IDATA(0x3f);
    }

    if (XDATA(0x8146) & 4) {
        clear_beacon_timeout_inhibitor();
        if (!(XDATA(0x814f) & 7))
            service_deferred_transition();
    } else if (!beacon_retry_limit_exceeded()) {
        service_deferred_transition();
    } else if (XDATA(0x8138) & 1) {
        if (++XDATA(0x8165) <= XDATA(0x81a7)) {
            ++XDATA(0x815d);
            XDATA(0x8164) = beacon_retry_delay();
            XDATA(0x829d) = 4;
            update_station_interrupt_window();
        }
        if (!(XDATA(0x8149) & 0x0f)) {
            XDATA(0x8147) &= 0xfb;
            return;
        }
        if (++XDATA(0x8155) > 2) {
            XDATA(0x8147) &= 0xfb;
            XDATA(0x8155) = 0;
        } else {
            resume_beacon_receive();
        }
        XDATA(BEACON_RETRIES) = 0;
    }
}

/* Stock 0x489e, extended interrupt byte 0 bit 1. */
void handle_beacon_watchdog_interrupt(void)
{
    if (XDATA(STATION_POWER_MODE))
        service_station_beacon_watchdog();
    if (!(XDATA(TEMPLATE_FLAGS) & 1))
        return;

    BEACON_INTERVAL_HIGH = 0;
    if (XDATA(TEMPLATE_FLAGS) & 0x10) {
        BEACON_INTERVAL_LOW = XDATA(0x81b2);
        program_beacon_timer(BEACON_TIMER);
        XDATA(TEMPLATE_FLAGS) &= 0xef;
        if (XDATA(TEMPLATE_FLAGS) & 2) {
            set_station_timing(1, 4);
        } else {
            set_transmit_pause(0x31ff);
            quiesce_station_mac();
        }
    } else {
        BEACON_INTERVAL_LOW = XDATA(0x81b1);
        program_beacon_timer(BEACON_TIMER);
        reset_station_mac();
        set_transmit_pause(0);
        if (XDATA(TEMPLATE_FLAGS) & 2)
            set_station_timing(1, 0x0c);
        XDATA(TEMPLATE_FLAGS) |= 0x10;
    }
}

/* Stock 0x617d. A pending notification arms the second timer. */
void handle_beacon_window_interrupt(void)
{
    if (!XDATA(STATION_POWER_MODE))
        return;
    if (XDATA(0x0692) & 2) {
        rearm_station_beacon();
    } else {
        XDATA(0x8146) &= 0xf7;
        service_deferred_transition();
    }
}

/* Stock 0x56b2. The timed template moves the MAC into and out of state 8. */
static void apply_template_schedule(unsigned char enabled) __critical
{
    unsigned char control;

    XDATA(REG_FTISR + 3) = 0x10;
    control = XDATA(TEMPLATE_SCHEDULE_CONTROL);
    if (control)
        IDATA(0x48) |= 0x10;
    else
        IDATA(0x48) &= 0xef;
    XDATA(REG_FTIMR + 3) = IDATA(0x48);

    if (enabled) {
        if (control)
            XDATA(0x0573) = XDATA(TEMPLATE_SCHEDULE_CONTROL);
        else
            mask_beacon_timer_interrupts();
        enter_station_state_eight();
    } else {
        enable_fw_irq_bits(2, 2);
        enable_fw_irq_bits(2, 1);
        resume_station_state_twelve();
    }
}

/* H2C 0x27, stock 0x6bdb. Set up the transmit interval and its countdown. */
void configure_template_schedule(const volatile __xdata unsigned char *parameters)
{
    unsigned char flags = parameters[0];

    XDATA(TEMPLATE_SCHEDULE_FLAGS) = (XDATA(TEMPLATE_SCHEDULE_FLAGS) & 0xfe) | (flags & 1);
    XDATA(TEMPLATE_SCHEDULE_FLAGS) = (XDATA(TEMPLATE_SCHEDULE_FLAGS) & 0xfd) | (flags & 2);
    XDATA(TEMPLATE_PERIOD) = parameters[1];
    XDATA(TEMPLATE_SCHEDULE_CONTROL) = parameters[2];
    XDATA(TEMPLATE_COUNTDOWN) = XDATA(TEMPLATE_PERIOD) - 1;
    apply_template_schedule(XDATA(TEMPLATE_SCHEDULE_FLAGS) & 1);
}

/* Stock 0x5547. This companion to beacon receive uses the scheduled
 * template's interval and stores its result even when the window stays shut.
 */
static void capture_template_timestamp(void)
{
    XDATA(0x81c4) = 0;
    if (!XDATA(STATION_POWER_MODE) || !(XDATA(0x8138) & 1))
        return;

    XDATA(0x0573) = XDATA(0x8151);
    capture_beacon_timestamp(0x819e);
    XDATA(0x8147) |= 0x80;
    XDATA(0x81c4) = 1;
    XDATA(0x8152) = 0;
    if ((XDATA(P2P_FLAGS) & P2P_ENABLE) &&
        (XDATA(STATION_TX_STATE) == 2 || !(XDATA(REG_TBTT_PROHIBIT + 3) & TBTT_ACTIVE)))
        XDATA(0x81c4) = 0;
    if (XDATA(0x81c4))
        reopen_beacon_window();
}

/* Stock 0x6b6c, extended IRQ flag 0x4c bit 4. */
void handle_template_timer_interrupt(void)
{
    capture_template_timestamp();
    enable_fw_irq_bits(2, 2);
    report_beacon_event(1);
    if (XDATA(TEMPLATE_SCHEDULE_FLAGS) & 1) {
        XDATA(0x0573) = XDATA(TEMPLATE_SCHEDULE_CONTROL);
        if (XDATA(TEMPLATE_COUNTDOWN)) {
            --XDATA(TEMPLATE_COUNTDOWN);
            enter_station_state_eight();
        } else {
            XDATA(TEMPLATE_COUNTDOWN) = XDATA(TEMPLATE_PERIOD) - 1;
            apply_template_schedule(0);
        }
    }
}

/* H2C 0x26, stock 0x65d7. Set template timing using the hardware's active
 * beacon interval format, then apply the associated station power mode.
 */
void configure_beacon_template(const volatile __xdata unsigned char *parameters)
{
    unsigned int address = (unsigned int)parameters;
    unsigned char flags = parameters[0];
    unsigned char offset = parameters[1];

    XDATA(0x823b) = 1;
    XDATA(0x823c) = (unsigned char)(address >> 8);
    XDATA(0x823d) = (unsigned char)address;
    XDATA(TEMPLATE_FLAGS) = (XDATA(TEMPLATE_FLAGS) & 0xfe) | (flags & 1);
    XDATA(TEMPLATE_FLAGS) = (XDATA(TEMPLATE_FLAGS) & 0xfd) | (flags & 2);
    XDATA(TEMPLATE_FLAGS) = (XDATA(TEMPLATE_FLAGS) & 0xfb) | (flags & 4);
    XDATA(TEMPLATE_FLAGS) = (XDATA(TEMPLATE_FLAGS) & 0xf7) | (flags & 8);
    XDATA(TEMPLATE_FLAGS) = (XDATA(TEMPLATE_FLAGS) & 0xbf) | ((flags & 0x10) << 2);

    if (XDATA(REG_MBID_NUM) & 7) {
        XDATA(0x81b1) = XDATA(0x0556) - offset;
        XDATA(0x81b2) = offset;
    } else {
        unsigned int interval = (unsigned int)XDATA(0x0554) - offset;
        XDATA(0x81b1) = rom_divide_by_five(interval);
        XDATA(0x81b2) = offset / 5u;
    }

    if (parameters[0] & 1) {
        set_station_timing(1, 0x0c);
        XDATA(TEMPLATE_FLAGS) |= 0x10;
    } else {
        reset_station_mac();
        set_transmit_pause(0);
        XDATA(BEACON_TIMER_TIMEOUT) = 0;
    }
    if (!(XDATA(TEMPLATE_FLAGS) & 8))
        XDATA(TEMPLATE_FLAGS) |= 0x20;
    if (XDATA(TEMPLATE_FLAGS) & 2) {
        XDATA(STATION_POWER_MODE) = 1;
        XDATA(0x814d) = 0;
        XDATA(0x8147) |= 4;
        XDATA(0x829d) = 6;
        update_station_interrupt_window();
    } else {
        XDATA(STATION_POWER_MODE) = 0;
        XDATA(0x814d) = 0x0c;
        XDATA(0x8146) &= 0xfe;
        XDATA(0x8147) &= 0xfb;
    }
}
