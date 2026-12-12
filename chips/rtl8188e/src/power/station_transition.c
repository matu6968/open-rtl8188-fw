#include "mcs51_access.h"
#include "regs.h"
#include "runtime.h"
#include "station.h"

#define TRANSITION_FLAGS 0x8146u
#define TRANSITION_STATE_FLAGS 0x8147u
#define TRANSITION_PENDING 0x814du
#define TRANSITION_CURRENT 0x814eu
#define TRANSITION_INHIBIT 0x814fu
#define TRANSITION_OPTION 0x82aeu
#define TEMPLATE_CONTROL 0x81afu
#define TX_COMPLETION_STATUS 0x04e0u

DATA_AT(SHALLOW_REJECTED_REASON, 0x0d);
DATA_AT(SHALLOW_HELPER_RESULT, 0x0e);
DATA_AT(DEEP_REJECTED_REASON, 0x1f);
DATA_AT(SHALLOW_REQUEST_REASON, 0x58);

unsigned char tx_queues_empty(void)
{
    if (XDATA(REG_TXPKT_EMPTY) == 0xff && (XDATA(REG_TXPKT_EMPTY + 1) & 7) == 7)
        return 1;
    return 0;
}

/* Stock 0x4c6e. A rejected transition still updates host telemetry. */
static unsigned char allow_deep_transition(void)
{
    if (!tx_queues_empty())
        DEEP_REJECTED_REASON = 1;
    else if (XDATA(TRANSITION_FLAGS) & 8)
        DEEP_REJECTED_REASON = 2;
    else if (XDATA(TRANSITION_PENDING) > 4)
        DEEP_REJECTED_REASON = 8;
    else if ((XDATA(TEMPLATE_CONTROL) & 1) && (XDATA(TEMPLATE_CONTROL) & 0x10))
        DEEP_REJECTED_REASON = 0x11;
    else {
        XDATA(0x01b8) = 0;
        return 1;
    }

    XDATA(0x01b9) = 2;
    XDATA(0x01b8) = DEEP_REJECTED_REASON;
    return 0;
}

/* Stock 0x7609 and 0x767a. 0xff is the stock host-visible result when
 * either request constraint rejects an otherwise idle MAC.
 */
static unsigned char allow_station_stop(void)
{
    if (!tx_queues_empty())
        SHALLOW_REJECTED_REASON = 1;
    else if (XDATA(TRANSITION_INHIBIT) & 3)
        SHALLOW_REJECTED_REASON = 2;
    else if (XDATA(TRANSITION_INHIBIT) & 4)
        SHALLOW_REJECTED_REASON = 8;
    else if (XDATA(TRANSITION_INHIBIT) & 0x10)
        SHALLOW_REJECTED_REASON = 0x10;
    else if (!(XDATA(TRANSITION_STATE_FLAGS) & 4))
        SHALLOW_REJECTED_REASON = 0x20;
    else {
        SHALLOW_HELPER_RESULT = 1;
        if (XDATA(TRANSITION_PENDING)) {
            SHALLOW_REQUEST_REASON = 4;
            SHALLOW_HELPER_RESULT = 0xff;
        } else if (XDATA(0x81ae)) {
            SHALLOW_REQUEST_REASON = 0x80;
            SHALLOW_HELPER_RESULT = 0xff;
        }
        if (SHALLOW_HELPER_RESULT == 1) {
            XDATA(0x01b8) = 0;
            return 1;
        }
        SHALLOW_REJECTED_REASON = SHALLOW_HELPER_RESULT;
    }

    XDATA(0x01b9) = 4;
    XDATA(0x01b8) = SHALLOW_REJECTED_REASON;
    return 0;
}

/* Stock 0x4b07, with the transition option supplied by the dispatcher. */
static void resume_state_zero(void)
{
    XDATA(0x82ad) = 1;
    reset_station_mac();
    set_transmit_pause(0);
    set_station_timing(1, 4);
    XDATA(STATION_TX_STATE) = 4;
}

static void resume_state_six(void)
{
    if (XDATA(TRANSITION_STATE_FLAGS) & 1) {
        XDATA(REG_TCR) &= 0x7f;
        set_station_timing(1, 0x0c);
        XDATA(0x0527) &= 0x7f;
        XDATA(STATION_TX_STATE) = 0x0c;
    } else {
        XDATA(REG_TCR) |= 0x40;
        set_station_timing(1, 4);
    }
    set_transmit_pause(0);
}

static void resume_state_fourteen(void)
{
    if (XDATA(TRANSITION_STATE_FLAGS) & 2) {
        XDATA(REG_TCR) |= 0x40;
        XDATA(REG_TCR) |= 0x80;
        set_station_timing(1, 4);
        XDATA(0x0527) |= 0x80;
        XDATA(STATION_TX_STATE) = 4;
    } else {
        set_station_timing(1, 0x0c);
    }
    set_transmit_pause(0);
}

/* Stock 0x4d32 only constructs a transmit template when MACID 0 is active. */
static void prepare_state_fourteen(void)
{
    if (!(XDATA(0x8138) & 1))
        return;
    XDATA(TRANSITION_STATE_FLAGS) &= 0xfd;
    set_transmit_pause(0x2c6f);
    send_station_power_template(1);
    XDATA(TRANSITION_FLAGS) |= 0x80;
    set_station_timing(1, 14);
    XDATA(STATION_TX_STATE) = 14;
}

/* Stock 0x4df6. The caller has already checked the transition option. */
static void prepare_state_six(void)
{
    if (!(XDATA(0x8138) & 1))
        return;
    XDATA(TRANSITION_STATE_FLAGS) &= 0xfe;
    set_transmit_pause(0x2b0f);
    XDATA(REG_TCR) &= 0xbf;
    send_station_power_template(0);
    XDATA(TRANSITION_FLAGS) |= 0x40;
    set_station_timing(1, 6);
    XDATA(STATION_TX_STATE) = 6;
}

static void leave_deep_states(void)
{
    if (XDATA(TRANSITION_CURRENT) == 14 && allow_deep_transition())
        resume_state_fourteen();
    if (XDATA(TRANSITION_CURRENT) == 6)
        resume_state_six();
    if (XDATA(TRANSITION_CURRENT) == 12 && allow_deep_transition())
        prepare_state_fourteen();
}

/* Stock 0x4d6c. Restore the normal receive state after a template interval. */
void resume_station_state_twelve(void)
{
    reset_station_mac();
    set_transmit_pause(0);
    set_station_timing(1, 0x0c);
    XDATA(STATION_TX_STATE) = 0x0c;
}

static void transition_to_state_twelve(void)
{
    if (XDATA(TRANSITION_CURRENT) == 14)
        resume_state_fourteen();
    if (XDATA(TRANSITION_CURRENT) == 0)
        resume_state_zero();
    if (XDATA(TRANSITION_CURRENT) == 6)
        resume_state_six();
    if (XDATA(TRANSITION_CURRENT) == 4) {
        if (!XDATA(TRANSITION_OPTION)) {
            XDATA(REG_TCR) &= 0x7f;
            set_transmit_pause(0);
            set_station_timing(1, 0x0c);
        } else {
            prepare_state_six();
        }
    }
    if (XDATA(TRANSITION_CURRENT) == 8)
        resume_station_state_twelve();
}

static void prepare_state_zero(void)
{
    set_transmit_pause(0x2dff);
    drain_station_tx_queues();
    XDATA(REG_FWISR + 3) = 2;
    enable_fw_irq_bits(3, 2);
    quiesce_station_mac();
    set_station_timing(1, 0);
    XDATA(STATION_TX_STATE) = 0;
}

void enter_station_state_eight(void)
{
    set_transmit_pause(0x2fff);
    quiesce_station_mac();
    set_station_timing(1, 8);
    XDATA(STATION_TX_STATE) = 8;
}

/* Stock 0x4b21. Sequence the state changes before publishing status. */
void request_station_transition(unsigned int target_option) __critical
{
    unsigned char target = (unsigned char)(target_option >> 8);

    XDATA(TRANSITION_OPTION) = (unsigned char)target_option;
    if (!(XDATA(TRANSITION_FLAGS) & 0xc0) && XDATA(TRANSITION_CURRENT) != target) {
        switch (target) {
        case 0:
            leave_deep_states();
            if (XDATA(TRANSITION_CURRENT) == 4 && allow_station_stop())
                prepare_state_zero();
            break;
        case 2:
            leave_deep_states();
            if (XDATA(TRANSITION_CURRENT) == 0)
                resume_state_zero();
            if (XDATA(TRANSITION_CURRENT) == 4) {
                set_transmit_pause(0x2e6f);
                set_station_timing(1, 2);
                XDATA(0x0527) &= 0xbf;
                XDATA(STATION_TX_STATE) = 2;
            }
            break;
        case 4:
            if (XDATA(TRANSITION_CURRENT) == 0)
                resume_state_zero();
            leave_deep_states();
            break;
        case 8:
            if (XDATA(TRANSITION_CURRENT) == 12 && (XDATA(TRANSITION_STATE_FLAGS) & 4))
                enter_station_state_eight();
            break;
        case 12:
            transition_to_state_twelve();
            break;
        }
        XDATA(0x01ba) = XDATA(TRANSITION_CURRENT);
        XDATA(0x01bb) = XDATA(TRANSITION_PENDING);
    }
}

/* Stock 0x6168. Media-controlled stations defer the request until TBTT. */
void service_deferred_transition(void)
{
    unsigned char target = XDATA(TRANSITION_PENDING);

    if ((XDATA(P2P_FLAGS) & P2P_ENABLE) &&
        (!(XDATA(REG_TBTT_PROHIBIT + 3) & TBTT_ACTIVE) || (XDATA(P2P_FLAGS) & P2P_DISCOVERY)))
        return;
    request_station_transition(((unsigned int)target << 8) | 1);
}

/* Stock 0x626e. Clear the transition bit before reconsidering the request. */
void handle_state_six_completion(void)
{
    unsigned char flags = XDATA(TRANSITION_FLAGS);

    if (!(flags & 0x40))
        return;
    XDATA(TRANSITION_FLAGS) = flags & 0xbf;
    if (XDATA(TX_COMPLETION_STATUS) & 1) {
        XDATA(TRANSITION_STATE_FLAGS) |= 1;
    } else {
        XDATA(TRANSITION_STATE_FLAGS) &= 0xfe;
        XDATA(0x01b9) = 1;
        XDATA(0x01b8) = 4;
    }
    service_deferred_transition();
}

/* Stock 0x6296. This completion only reapplies the request in power mode. */
void handle_state_fourteen_completion(void)
{
    unsigned char flags = XDATA(TRANSITION_FLAGS);

    if (!(flags & 0x80))
        return;
    XDATA(TRANSITION_FLAGS) = flags & 0x7f;
    if (XDATA(TX_COMPLETION_STATUS) & 2) {
        XDATA(TRANSITION_STATE_FLAGS) |= 2;
    } else {
        XDATA(TRANSITION_STATE_FLAGS) &= 0xfd;
        XDATA(0x01b9) = 1;
        XDATA(0x01b8) = 2;
    }
    if (XDATA(STATION_POWER_MODE))
        service_deferred_transition();
}
