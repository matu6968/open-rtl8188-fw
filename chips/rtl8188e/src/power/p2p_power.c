#include "mcs51_access.h"
#include "regs.h"
#include "rom.h"
#include "runtime.h"
#include "station.h"

#define P2P_CTWINDOW 4
#define P2P_NOA0 8
#define P2P_NOA1 0x10
#define P2P_ALL_ASLEEP 0x20
#define RECEIVE_CONTROL (REG_RD_CTRL + 3)
#define BEACON_TIMER_STATUS 0x0157u

DATA_AT(P2P_PARAM_SPACE, 0x54);
DATA_AT(P2P_PARAM_HIGH, 0x55);
DATA_AT(P2P_PARAM_LOW, 0x56);
DATA_AT(P2P_SAVED_RX_CONTROL, 0x57);
DATA_AT(P2P_PREV_STATE, 0x5a);

void reset_p2p_offload(void)
{
    XDATA(P2P_FLAGS) = 0;
    XDATA(P2P_BEACON_RECEIVED) = 0;
    XDATA(P2P_BEACON_TIMER_FIRED) = 0;
    XDATA(P2P_STATE) = 0;
    XDATA(STATION_TX_STATE) = 0x0c;
}

static void resume_p2p_state_one(void)
{
    if (P2P_PREV_STATE == 2)
        reset_station_mac();
    if (P2P_PREV_STATE != 0)
        set_transmit_pause(0);
    if (P2P_PREV_STATE == 4)
        XDATA(RECEIVE_CONTROL) |= 0x40;
    XDATA(P2P_STATE) = 1;
}

/* Stock 0x53a5. This state machine advances the group owner's CTWindow
 * and NoA state. Keep its temporary state-one writes on transitions from 0.
 * The callers already hold EA clear.
 */
static void set_p2p_state(unsigned char target)
{
    unsigned char previous;

    previous = XDATA(P2P_STATE);
    P2P_PREV_STATE = previous;
    if (previous != target && previous < 5) {
        if (target >= 2 && target < 5) {
            if (!previous)
                XDATA(P2P_STATE) = 1;
        }
        switch (target) {
        case 0:
            if (previous > 1)
                resume_p2p_state_one();
            XDATA(RECEIVE_CONTROL) &= 0xbf;
            break;
        case 1:
            resume_p2p_state_one();
            return;
        case 2:
            if (previous == 4) {
                XDATA(RECEIVE_CONTROL) |= 0x40;
                set_transmit_pause(0x23ff);
            } else if (previous != 3) {
                set_transmit_pause(0x20ff);
            }
            quiesce_station_mac();
            break;
        case 3:
            if (previous == 4) {
                set_transmit_pause(0x22ff);
                XDATA(RECEIVE_CONTROL) |= 0x40;
            } else if (previous == 2) {
                reset_station_mac();
            } else {
                set_transmit_pause(0x21ff);
            }
            break;
        case 4:
            if (previous == 2) {
                reset_station_mac();
                set_transmit_pause(0x246f);
            } else if (previous == 3) {
                set_transmit_pause(0x256f);
            } else {
                set_transmit_pause(0x1f6f);
            }
            XDATA(RECEIVE_CONTROL) &= 0xbf;
            break;
        default:
            return;
        }
        XDATA(P2P_STATE) = target;
    }
}

static void set_p2p_tbtt_state(void)
{
    set_p2p_state((XDATA(REG_TBTT_PROHIBIT + 3) & TBTT_ACTIVE) ? 1 : 2);
}

/* Stock 0x6c13. The owner opens its window at TBTT and sleeps outside it. */
void service_p2p_media_event(void) __critical
{
    set_p2p_tbtt_state();
}

static void configure_p2p_interrupt_mask(unsigned int flags_noa_mask)
{
    unsigned char flags = (unsigned char)(flags_noa_mask >> 8);
    unsigned char owner_noa_mask = (unsigned char)flags_noa_mask;
    unsigned char noa = (flags & (P2P_NOA0 | P2P_NOA1)) >> 2;

    IDATA(0x47) |= 3;
    XDATA(REG_FTIMR + 2) = IDATA(0x47);
    if (flags & P2P_CTWINDOW) {
        XDATA(REG_FWISR) = 0x40;
        enable_fw_irq_bits(0, 0x40);
        P2P_SAVED_RX_CONTROL |= 8;
    } else {
        if (owner_noa_mask) {
            XDATA(P2P_BEACON_RECEIVED) = 0;
            XDATA(P2P_BEACON_TIMER_FIRED) = 0;
        }
        IDATA(0x3d) &= 0xbf;
        XDATA(REG_FWIMR) = IDATA(0x3d);
    }
    if (noa)
        P2P_SAVED_RX_CONTROL |= noa | owner_noa_mask;
}

static void configure_p2p_owner(unsigned char flags)
{
    P2P_SAVED_RX_CONTROL = 0x21;
    configure_p2p_interrupt_mask(((unsigned int)flags << 8) | 0x10);
    if (flags & P2P_ALL_ASLEEP)
        P2P_SAVED_RX_CONTROL |= 0x80;
    if (!(flags & P2P_DISCOVERY))
        P2P_SAVED_RX_CONTROL |= 0x40;
    XDATA(RECEIVE_CONTROL) = P2P_SAVED_RX_CONTROL;

    if (!XDATA(P2P_STATE))
        set_p2p_state(1);
    if (flags & P2P_DISCOVERY)
        set_p2p_state(4);
    else
        set_p2p_tbtt_state();
}

static void configure_p2p_client(unsigned char flags)
{
    P2P_SAVED_RX_CONTROL |= 0x31;
    configure_p2p_interrupt_mask((unsigned int)flags << 8);
    XDATA(RECEIVE_CONTROL) = P2P_SAVED_RX_CONTROL;

    if (flags & P2P_DISCOVERY) {
        if (XDATA(STATION_TX_STATE) != 2)
            request_station_transition(0x0200);
    } else {
        XDATA(RECEIVE_CONTROL) |= 0x40;
        if (XDATA(STATION_TX_STATE) == 2) {
            set_transmit_pause(0);
            set_station_timing(1, 4);
            XDATA(RECEIVE_CONTROL) |= 0x40;
            XDATA(STATION_TX_STATE) = 4;
            if (XDATA(REG_TBTT_PROHIBIT + 3) & TBTT_ACTIVE)
                request_station_transition(((unsigned int)XDATA(0x814d) << 8) | 1);
            else
                request_station_transition(0);
        } else {
            XDATA(STATION_TX_STATE) = XDATA(0x814e);
        }
    }
}

/* Stock 0x6305. Some receive-window events need to restore station timing. */
static void retry_station_beacon_power(void)
{
    if (XDATA(STATION_POWER_MODE) != 1)
        return;
    if (XDATA(0x8149) & 0x0f) {
        request_station_transition(0x0c00);
        set_transmit_pause(0);
        rearm_station_beacon();
    } else if (XDATA(0x814e) == 0) {
        request_station_transition(0x0401);
    }
}

static void disable_p2p_offload(unsigned char flags)
{
    P2P_SAVED_RX_CONTROL = 1;
    XDATA(RECEIVE_CONTROL) = 1;
    if (flags & P2P_OWNER) {
        if (XDATA(P2P_STATE) == 4)
            set_p2p_state(0);
    } else {
        if (XDATA(STATION_TX_STATE) == 2)
            request_station_transition(0x0401);
        else if (XDATA(STATION_TX_STATE) == 8)
            request_station_transition(0x0c01);
        if (!tx_queues_empty())
            retry_station_beacon_power();
        request_station_transition(((unsigned int)XDATA(0x814d) << 8) | 1);
        reset_p2p_offload();
    }
}

/* Stock 0x5235. The host writes the NoA descriptor registers separately;
 * this command applies the single P2P offload control byte.
 */
void configure_p2p_offload(const volatile __xdata unsigned char *parameters) __critical
{
    unsigned int address = (unsigned int)parameters;
    unsigned char flags;

    P2P_PARAM_SPACE = 1;
    P2P_PARAM_HIGH = (unsigned char)(address >> 8);
    P2P_PARAM_LOW = (unsigned char)address;
    P2P_SAVED_RX_CONTROL = XDATA(RECEIVE_CONTROL);
    rom_copy_p2p_control(address);
    flags = parameters[0];
    if (!(flags & P2P_ENABLE)) {
        disable_p2p_offload(flags);
    } else {
        if (flags & P2P_OWNER)
            configure_p2p_owner(flags);
        else
            configure_p2p_client(flags);
        XDATA(REG_TBTT_PROHIBIT) = 0x22;
    }
}

static void retry_busy_station(void)
{
    if (XDATA(STATION_POWER_MODE) != 2 && (XDATA(0x8149) & 0x0f) && !tx_queues_empty())
        request_station_transition(0x0c00);
}

/* Stock 0x75ba, primary interrupt byte 3 bit 1. */
void handle_tx_queue_power_interrupt(void)
{
    if (XDATA(P2P_FLAGS) & P2P_ENABLE) {
        if (XDATA(REG_TBTT_PROHIBIT + 3) & TBTT_ACTIVE)
            retry_busy_station();
    } else {
        retry_station_beacon_power();
    }
}

static unsigned char p2p_window_enabled(unsigned char flags)
{
    if ((flags & P2P_ENABLE) && XDATA(STATION_TX_STATE) != 2 && XDATA(P2P_STATE) != 4)
        return 1;
    return 0;
}

static void acknowledge_client_beacon_timer(void)
{
    if (!XDATA(BEACON_TIMER_STATUS))
        return;
    acknowledge_beacon_timeout();
    if (XDATA(0x8146) & 4) {
        clear_beacon_timeout_inhibitor();
    } else if (beacon_retry_limit_exceeded() && (XDATA(0x8138) & 1)) {
        XDATA(0x8147) &= 0xfb;
    }
}

/* Stock 0x6c2e, extended interrupt byte 2 bit 1. */
void handle_p2p_window_end(void)
{
    unsigned char flags = XDATA(P2P_FLAGS);

    if (!p2p_window_enabled(flags))
        return;
    if (flags & P2P_OWNER) {
        service_p2p_media_event();
    } else {
        acknowledge_client_beacon_timer();
        if (XDATA(STATION_TX_STATE) == 0x0c)
            request_station_transition(0x0800);
        else if (XDATA(STATION_TX_STATE) == 4)
            request_station_transition(0);
    }
}

/* Stock 0x6e60, extended interrupt byte 2 bit 0. */
void handle_p2p_window_start(void)
{
    unsigned char flags = XDATA(P2P_FLAGS);

    if (!p2p_window_enabled(flags))
        return;
    if (flags & P2P_OWNER) {
        service_p2p_media_event();
    } else {
        if (flags & P2P_DISCOVERY)
            request_station_transition(0x0201);
        if (XDATA(STATION_TX_STATE) != 2)
            retry_busy_station();
        if (XDATA(STATION_TX_STATE) == 8)
            request_station_transition(0x0c00);
        else if (!XDATA(STATION_TX_STATE))
            request_station_transition(0x0400);
    }
}
