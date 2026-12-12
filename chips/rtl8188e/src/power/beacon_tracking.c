#include "mcs51_access.h"
#include "regs.h"
#include "runtime.h"
#include "station.h"

#define BEACON_DELAY_HISTOGRAM 0x8169u
#define BEACON_DELAY_BIN_COUNT 45
#define BEACON_SAMPLE_COUNT 0x8161u
#define BEACON_DELAY_SAMPLE 0x81c1u
#define BEACON_TSF_SAMPLE 0x819au
#define BEACON_TSF_RECEIVE 0x819eu
#define BEACON_DELAY_BIN_FIRST 0x81c2u
#define BEACON_DELAY_BIN_LAST 0x81c3u
#define BEACON_SLEEP_FLAG 0x8147u
#define BEACON_INHIBITORS 0x814fu
#define BEACON_TIM_SHIFT 0x81bfu
#define BEACON_TIM_STATUS 0x06a9u
#define BEACON_TIM_DTIM_COUNT 0x06aau
#define BEACON_TIM_DTIM_PERIOD 0x06abu
#define BEACON_DTIM_COUNT 0x8151u
#define BEACON_DTIM_PERIOD 0x8152u
#define BEACON_DTIM_TRACK 0x0573u

static void reset_beacon_delay_samples(void) __critical
{
    unsigned char bin;

    XDATA(0x82af) = 0;
    for (bin = 0; bin < BEACON_DELAY_BIN_COUNT; ++bin)
        XDATA(BEACON_DELAY_HISTOGRAM + bin) = 0;
    XDATA(0x8162) = 0;
    XDATA(BEACON_SAMPLE_COUNT) = 0;
    XDATA(0x8165) = 0;
}

/* Stock 0x78a6. The thresholds are cumulative counts of received beacons. */
static void update_beacon_delay_window(unsigned int sample_limit)
{
    unsigned char count = 0;
    unsigned char bin;
    unsigned char early = XDATA(0x81a6);
    unsigned int late = sample_limit - early;

    for (bin = 0; bin < BEACON_DELAY_BIN_COUNT; ++bin) {
        count += XDATA(BEACON_DELAY_HISTOGRAM + bin);
        if (count > early) {
            XDATA(BEACON_DELAY_BIN_FIRST) = bin;
            break;
        }
    }
    count = 0;
    for (bin = 0; bin < BEACON_DELAY_BIN_COUNT; ++bin) {
        count += XDATA(BEACON_DELAY_HISTOGRAM + bin);
        if (count > late) {
            XDATA(BEACON_DELAY_BIN_LAST) = bin;
            break;
        }
    }

    XDATA(0x8166) = XDATA(BEACON_DELAY_BIN_FIRST);
    XDATA(0x8167) = XDATA(BEACON_DELAY_BIN_LAST);
    bin = XDATA(0x8166);
    if (bin >= 10) {
        XDATA(0x815e) = bin - 10;
        XDATA(0x815d) = 0;
    } else {
        XDATA(0x815e) = 0;
        XDATA(0x815d) = 10 - bin;
    }
    count = XDATA(0x8167) - bin + XDATA(0x8146) + 1;
    if (count < 16)
        count = 16;
    XDATA(0x8164) = count + 2;
    XDATA(0x829d) = 3;
    update_station_interrupt_window();
    reset_beacon_delay_samples();
}

/* Stock 0x77f5. Record a histogram of TSF deltas in 1024-us units. */
static void track_beacon_delay(void)
{
    unsigned char i = 4;
    unsigned char delta = 0;
    unsigned int difference = 0;
    unsigned int sample_limit;

    capture_beacon_timestamp(BEACON_TSF_SAMPLE);
    /* Keep bits 10 through 17 of the four-byte difference. The final
     * borrow detects a TSF sample older than the receive timestamp.
     */
    while (i--) {
        difference = (unsigned int)XDATA(BEACON_TSF_SAMPLE + i) -
                     XDATA(BEACON_TSF_RECEIVE + i) - (difference >> 15);
        if (i == 2)
            delta = (unsigned char)difference >> 2;
        if (i == 1)
            delta |= (unsigned char)difference << 6;
    }
    if (!(difference & 0x8000)) {
        delta += 10 - XDATA(0x8163);
        if (XDATA(0x8146) & 1)
            delta += XDATA(0x8168) + 4 - XDATA(0x81a2);
        else
            delta -= XDATA(0x81a3);
        XDATA(BEACON_DELAY_SAMPLE) = delta;
        if (delta < BEACON_DELAY_BIN_COUNT) {
            ++XDATA(BEACON_DELAY_HISTOGRAM + delta);
            ++XDATA(BEACON_SAMPLE_COUNT);
        }
    }
    sample_limit = XDATA(0x81a5);
    sample_limit |= (unsigned int)XDATA(0x81a4) << 8;
    if (XDATA(BEACON_SAMPLE_COUNT) > sample_limit)
        update_beacon_delay_window(sample_limit);
}

/* Stock 0x633d and 0x6387. Service the buffered traffic flags from TIM. */
static void service_beacon_traffic(unsigned char p2p)
{
    unsigned char tim = XDATA(BEACON_TIM_STATUS);

    if (p2p)
        XDATA(BEACON_DELAY_SAMPLE) = tim;
    else
        IDATA(0x4e) = tim;

    if (!(tim & 0xc0)) {
        XDATA(BEACON_INHIBITORS) &= 0xfe;
        XDATA(BEACON_INHIBITORS) &= 0xfd;
        if (!p2p)
            service_deferred_transition();
        return;
    }

    if (!(tim & 0x40)) {
        XDATA(BEACON_INHIBITORS) &= 0xfe;
    } else if (p2p && XDATA(STATION_POWER_MODE) == 2) {
        if (!(XDATA(0x8146) & 2)) {
            XDATA(BEACON_INHIBITORS) |= 1;
            send_station_pspoll();
        } else if ((XDATA(0x8149) & 0x0f) == 1) {
            XDATA(BEACON_INHIBITORS) |= 4;
            send_station_qos_null();
        }
    } else if (p2p || XDATA(STATION_POWER_MODE) == 1) {
        XDATA(BEACON_INHIBITORS) |= 1;
        if ((XDATA(0x8149) & 0x0f) == 2)
            resume_beacon_receive();
        else
            send_station_pspoll();
    }

    if (tim & 0x80)
        arm_beacon_timeout_inhibitor();
    else
        XDATA(BEACON_INHIBITORS) &= 0xfd;
}

/* Stock 0x6540. Reprogram the beacon/DTIM interrupt gates at a DTIM boundary. */
static void update_dtim_interrupts(void)
{
    if (!(XDATA(BEACON_SLEEP_FLAG) & 8))
        return;
    if (!(XDATA(BEACON_SLEEP_FLAG) & 0x40)) {
        if (XDATA(BEACON_DTIM_PERIOD) == XDATA(BEACON_DTIM_COUNT)) {
            XDATA(BEACON_SLEEP_FLAG) |= 0x40;
            XDATA(BEACON_DTIM_TRACK) = XDATA(BEACON_DTIM_COUNT);
            XDATA(REG_FTISR + 3) = 0x10;
            IDATA(0x48) |= 0x10;
            XDATA(REG_FTIMR + 3) = IDATA(0x48);
            IDATA(0x3f) &= 0xfe;
            XDATA(REG_FWIMR + 2) = IDATA(0x3f);
            IDATA(0x3f) &= 0xfd;
            XDATA(REG_FWIMR + 2) = IDATA(0x3f);
            --XDATA(BEACON_DTIM_PERIOD);
        }
    } else if ((XDATA(0x8149) >> 4) == 1) {
        unsigned char period = XDATA(BEACON_DTIM_PERIOD);

        if (period != XDATA(BEACON_DTIM_COUNT) && period != XDATA(BEACON_DTIM_TRACK) &&
            (XDATA(BEACON_SLEEP_FLAG) & 4)) {
            XDATA(BEACON_SLEEP_FLAG) &= 0xbf;
            XDATA(REG_FTISR + 3) = 0x10;
            IDATA(0x48) &= 0xef;
            XDATA(REG_FTIMR + 3) = IDATA(0x48);
            enable_fw_irq_bits(2, 1);
            enable_fw_irq_bits(2, 2);
        }
    }
}

/* Stock 0x757b and 0x64c5, primary interrupt byte 2 bit 2. */
void handle_beacon_timing_interrupt(void)
{
    unsigned char p2p = XDATA(P2P_FLAGS) & P2P_ENABLE;
    unsigned int timing;

    if ((p2p && XDATA(STATION_TX_STATE) == 2) || (!p2p && !XDATA(STATION_POWER_MODE)) || XDATA(0x814e) == 2)
        return;
    timing = (unsigned int)XDATA(REG_TSFTR + 2) << 8;
    timing |= XDATA(REG_TSFTR + 1);
    timing >>= 2;
    XDATA(BEACON_TIM_SHIFT) = timing >> 8;
    XDATA(BEACON_TIM_SHIFT + 1) = (unsigned char)timing;

    if ((XDATA(0x8138) & 1) && XDATA(STATION_POWER_MODE)) {
        if ((XDATA(0x8149) >> 4) == 1) {
            XDATA(BEACON_DTIM_PERIOD) = XDATA(BEACON_TIM_DTIM_PERIOD);
            XDATA(BEACON_DTIM_COUNT) = XDATA(BEACON_TIM_DTIM_COUNT);
            if (!XDATA(BEACON_DTIM_PERIOD))
                XDATA(BEACON_DTIM_PERIOD) = XDATA(BEACON_DTIM_COUNT);
        }
        track_beacon_delay();
        XDATA(0x8154) = 0;
        XDATA(0x8155) = 0;
        XDATA(REG_DRVERLYINT) = XDATA(0x8158);
        acknowledge_beacon_timeout();
        XDATA(BEACON_INHIBITORS) &= 0xed;
        service_beacon_traffic(p2p);
        update_dtim_interrupts();
        XDATA(BEACON_SLEEP_FLAG) |= 4;
    } else if (!p2p) {
        XDATA(BEACON_SLEEP_FLAG) |= 4;
    }
}
