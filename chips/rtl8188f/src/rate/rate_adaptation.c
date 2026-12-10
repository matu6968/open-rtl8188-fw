#include "mcs51_access.h"

#include "rate.h"
#include "rom.h"

DATA_AT(iram_66, 0x66);
DATA_AT(iram_67, 0x67);
DATA_AT(iram_6e, 0x6e);
DATA_AT(iram_6f, 0x6f);
DATA_AT(iram_70, 0x70);
DATA_AT(iram_71, 0x71);
DATA_AT(iram_72, 0x72);
DATA_AT(iram_73, 0x73);
DATA_AT(iram_74, 0x74);

DATA_AT(MACID, 0x63);
DATA_AT(CURRENT_RATE, 0x64);
DATA_AT(RATE_INDEX, 0x65);
DATA_AT(TX_TOTAL_HIGH, 0x68);
DATA_AT(TX_TOTAL_LOW, 0x69);
DATA_AT(WEIGHT_ROW, 0x6a);
DATA_AT(RETRY_COUNT_LOW, 0x6c);
#define RATE_WEIGHT_POINTER 0x8921
#define SAVED_WEIGHT_POINTER 0x944e
#define COUNTER_POINTER 0x9440
#define MISS_COUNT 0x9443

#define CODE_BYTE(address) (*(const __code unsigned char *)(unsigned int)(address))

static unsigned int descriptor_for(unsigned char macid)
{
    return 0x893eu + ((unsigned int)macid << 4) + ((unsigned int)macid << 1);
}

static unsigned int station_registers(unsigned char macid)
{
    return 0x8100u + ((macid & 0x0f) << 4);
}

static unsigned int score_address(unsigned char macid)
{
    return 0x8f7bu + (unsigned char)(macid << 1);
}

#pragma callee_saves read_counter
static unsigned int read_counter(unsigned int address)
{
    unsigned char high = XDATA(address);
    return ((unsigned int)high << 8) | XDATA(address + 1);
}

static void write_score(unsigned int value)
{
    unsigned int address = score_address(MACID);
    XDATA(address) = value >> 8;
    XDATA(address + 1) = value;
}

static unsigned int upper_score(unsigned char rate)
{
    unsigned int address = 0x82f5u + (unsigned char)(rate << 1);
    return ((unsigned int)CODE_BYTE(address) << 8) | CODE_BYTE(address + 1);
}

/* Stock 0x9f6f clears selected counters and releases the hardware report. */
static void clear_rate_counters(unsigned char mask)
{
    unsigned int descriptor = descriptor_for(MACID);
    unsigned char index;

    if (mask & 1) {
        for (index = 6; index < 16; ++index)
            XDATA(descriptor + index) = 0;
    }
    if (mask & 2) {
        XDATA(descriptor + 2) = 0;
        XDATA(descriptor + 3) = 0;
    }
    if (mask & 4)
        XDATA(descriptor + 4) = 0;
    XDATA(station_registers(MACID) + 3) =
        (XDATA(station_registers(MACID) + 3) & 0xbf) | 0x80;
}

/* Stock 0xcb6f. Accumulate scaled TX counts using five retry weights,
 * subtract the total-TX penalty and floor the score at zero.
 */
static unsigned int update_weighted_score(void) __reentrant
{
    unsigned int address = score_address(MACID);
    unsigned int retries = descriptor_for(MACID) + 6;
    unsigned int score = read_counter(address);
    unsigned int weight_pointer = read_counter(RATE_WEIGHT_POINTER + 1);
    unsigned int penalty;
    unsigned char row = WEIGHT_ROW;

    XDATA(0x9446) = TX_TOTAL_HIGH;
    XDATA(0x9447) = TX_TOTAL_LOW;
    XDATA(0x9448) = MACID;
    weight_pointer += ((unsigned int)row << 2) + ((unsigned int)row << 1);
    XDATA(SAVED_WEIGHT_POINTER) = XDATA(RATE_WEIGHT_POINTER);
    XDATA(SAVED_WEIGHT_POINTER + 1) = weight_pointer >> 8;
    XDATA(SAVED_WEIGHT_POINTER + 2) = weight_pointer;
    XDATA(0x944b) = score >> 8;
    XDATA(0x944c) = score;
    for (XDATA(0x944d) = 0; XDATA(0x944d) < 5; ++XDATA(0x944d)) {
        unsigned char weight = read_saved_rate_weight(XDATA(0x944d));
        unsigned int count = read_counter(retries + (XDATA(0x944d) << 1));
        count >>= XDATA(0x944a);
        score += rom_multiply_rate_weight(((unsigned long)weight << 16) | count);
        XDATA(0x944c) = score;
        XDATA(0x944b) = score >> 8;
    }
    penalty = ((unsigned int)TX_TOTAL_HIGH << 8) | TX_TOTAL_LOW;
    penalty >>= XDATA(0x944a);
    penalty = rom_multiply_rate_weight(((unsigned long)read_saved_rate_weight(5) << 16) | penalty);
    score = score > penalty ? score - penalty : 0;
    XDATA(0x944b) = score >> 8;
    XDATA(0x944c) = score;
    write_score(score);
    return score;
}

/* The two rate steps keep their variables in the internal RAM cells that
 * stock used, which is smaller than a stack frame. Nothing else writes them.
 */
#define STEP_MACID     iram_6e     /* increase */
#define STEP_MODE      iram_6f
#define STEP_BASE_RATE iram_70
#define STEP_SGI       iram_71
#define STEP_POWER     iram_72
#define STEP_MAXIMUM   iram_73
#define DROP_RATE      iram_6e     /* decrease */
#define DROP_POWER     iram_6f
#define DROP_BASE_RATE iram_70
#define DROP_FOUND     iram_73
#define DROP_CANDIDATE iram_72

#define MACID_RATE_AND_MODE(macid, rate, mode) \
    (((unsigned long)(macid) << 16) | ((unsigned int)(rate) << 8) | (mode))

/* Stock 0x9e71. Advance one rate, trying short guard interval first when
 * the current rate and station capability permit it.
 */
static void increase_macid_rate(unsigned char mode)
{
    unsigned char next;

    STEP_MACID = MACID;
    STEP_MODE = mode;
    next = XDATA(station_registers(STEP_MACID));
    STEP_BASE_RATE = next & 0x7f;
    STEP_SGI = next & 0x80;
    STEP_MAXIMUM = XDATA(descriptor_for(STEP_MACID) - 2);
    iram_74 = (XDATA(descriptor_for(STEP_MACID) + 1) >> 4) & 3;
    XDATA(0x94a9u + STEP_MACID) = 0xff;
    write_score(upper_score(STEP_BASE_RATE));
    XDATA(0x90ccu + STEP_MACID) = STEP_SGI | STEP_BASE_RATE;
    STEP_POWER = XDATA(station_registers(STEP_MACID) + 5) & 3;
    XDATA(0x904cu + STEP_MACID) = STEP_POWER;

    if (STEP_BASE_RATE == STEP_MAXIMUM) {
        if (!(XDATA(descriptor_for(STEP_MACID)) & 0x20) || STEP_SGI) {
            write_score(upper_score(STEP_BASE_RATE));
            clear_rate_counters(7);
            return;
        }
        next = STEP_BASE_RATE | 0x80;
    } else if (STEP_BASE_RATE < STEP_MAXIMUM) {
        next = rom_find_next_rate();
        if (STEP_BASE_RATE >= 12 && (XDATA(descriptor_for(STEP_MACID)) & 0x20) &&
            STEP_MODE && !STEP_SGI) {
            XDATA(0x94a9u + STEP_MACID) = next;
            next = STEP_BASE_RATE | 0x80;
        }
    } else {
        XDATA(0x90ccu + STEP_MACID) = STEP_MAXIMUM;
        next = STEP_MAXIMUM;
    }
    XDATA(0x910b) = STEP_POWER;
    rom_apply_sample_rate(MACID_RATE_AND_MODE(STEP_MACID, next, STEP_MODE));
}

/* Stock 0xb458 with a one-rate decrement, as requested by 0x9e01. */
static void decrease_macid_rate(void)
{
    unsigned char minimum;
    unsigned char maximum;
    unsigned char next;

    DROP_RATE = XDATA(station_registers(MACID));
    DROP_BASE_RATE = DROP_RATE & 0x7f;
    minimum = XDATA(descriptor_for(MACID) - 1);
    maximum = XDATA(descriptor_for(MACID) - 2);
    XDATA(0x9447) = minimum;
    DROP_POWER = XDATA(station_registers(MACID) + 5) & 3;
    write_score(CODE_BYTE(0x831du + DROP_BASE_RATE));
    XDATA(0x9446) = (XDATA(descriptor_for(MACID) + 1) >> 4) & 3;
    XDATA(0x90ccu + MACID) = DROP_BASE_RATE;
    XDATA(0x904cu + MACID) = DROP_POWER;
    if (DROP_BASE_RATE > maximum) {
        DROP_RATE = maximum;
        DROP_BASE_RATE = maximum;
    }
    iram_71 = 1;
    if (DROP_RATE & 0x80) {
        next = DROP_BASE_RATE;
    } else if (DROP_BASE_RATE <= minimum) {
        next = minimum;
    } else {
        XDATA(0x944b) = 1;
        DROP_FOUND = 0;
        DROP_CANDIDATE = DROP_BASE_RATE - 1;
        while (!(DROP_CANDIDATE & 0x80) && DROP_CANDIDATE >= minimum) {
            if (XDATA(0x8200u + (unsigned char)(MACID << 3) + (DROP_CANDIDATE >> 3)) &
                (1u << (DROP_CANDIDATE & 7))) {
                iram_74 = DROP_CANDIDATE;
                DROP_FOUND = 1;
                break;
            }
            --DROP_CANDIDATE;
        }
        next = iram_74;
    }
    DROP_RATE = next;
    XDATA(0x910b) = DROP_POWER;
    rom_apply_sample_rate(MACID_RATE_AND_MODE(MACID, next, 0));
}

/* Stock 0x9c3d through 0x9e3d. Retry counters and rate state are shared
 * with the factory ROM, including the native big-endian score words.
 */
void adapt_macid_rate_from_samples(void) __reentrant
{
    unsigned int descriptor = descriptor_for(MACID);
    unsigned int retries = descriptor + 6;
    unsigned char rate = XDATA(station_registers(MACID));
    unsigned char maximum = XDATA(descriptor - 2);
    unsigned int total;
    unsigned char row;
    unsigned char index;
    unsigned char miss_limit;

    XDATA(COUNTER_POINTER) = 1;
    XDATA(COUNTER_POINTER + 1) = retries >> 8;
    XDATA(COUNTER_POINTER + 2) = retries;
    RETRY_COUNT_LOW = 0;
    for (index = 0; index < 5; ++index)
        RETRY_COUNT_LOW += XDATA(retries + 1 + (index << 1));
    TX_TOTAL_HIGH = XDATA(descriptor + 2);
    TX_TOTAL_LOW = XDATA(descriptor + 3);
    XDATA(MISS_COUNT) = 0;
    XDATA(MISS_COUNT + 1) = XDATA(descriptor + 4);
    CURRENT_RATE = rate;
    RATE_INDEX = rate & 0x7f;
    if (RATE_INDEX > maximum) {
        RATE_INDEX = maximum;
        CURRENT_RATE = maximum | (rate & 0x80);
    }
    if (XDATA(0x907cu + MACID) >= 5)
        goto release_sample;

    row = CODE_BYTE(0x82e1u + RATE_INDEX);
    if (rate & 0x80)
        row += 2;
    if (RATE_INDEX >= 12) {
        unsigned char adjustment = XDATA(0x9498u + MACID);
        if (adjustment & 0x80)
            row += adjustment & 0x7f;
        else
            row -= adjustment;
    }
    if (row > 26)
        row = 26;
    WEIGHT_ROW = row;
    /* Stock's SGI indices land in zero padding after the rate tables. */
    miss_limit = CURRENT_RATE & 0x80 ? 0 : CODE_BYTE(0x8359u + CURRENT_RATE);
    if (XDATA(MISS_COUNT + 1) > miss_limit)
        goto lower_rate;

    total = ((unsigned int)TX_TOTAL_HIGH << 8) | TX_TOTAL_LOW;
    if (total < 10) {
        unsigned int late_retries;

        if (XDATA(0x94b9u + MACID))
            --XDATA(0x94b9u + MACID);
        late_retries = read_counter(MISS_COUNT) + read_counter(retries + 8) +
                       read_counter(retries + 6) + read_counter(retries + 4);
        if (late_retries > (total >> 1)) {
            if (MACID < 5)
                XDATA(0x94b9u + MACID) = 3;
            goto lower_rate;
        }
        if (read_counter(retries) != RETRY_COUNT_LOW)
            rom_release_macid_sample(MACID);
        else if ((MACID < 5 && XDATA(0x94b9u + MACID)) || RETRY_COUNT_LOW < 3) {
            clear_rate_counters(6);
            return;
        } else {
            increase_macid_rate(0);
            clear_rate_counters(7);
        }
    } else {
        unsigned int score;
        unsigned int high_limit = upper_score(RATE_INDEX);
        unsigned char low_limit = CODE_BYTE(0x831du + RATE_INDEX);

        XDATA(0x94b9u + MACID) = 0;
        XDATA(0x944a) = 2;
        score = update_weighted_score();
        iram_66 = score >> 8;
        iram_67 = score;
        if (score > high_limit) {
            XDATA(0x8facu + MACID) = 0;
            increase_macid_rate(1);
        } else if (score < low_limit) {
            XDATA(0x8facu + MACID) = 0;
            goto lower_rate;
        } else {
            clear_rate_counters(7);
            if (++XDATA(0x8facu + MACID) >= CODE_BYTE(0x836du + RATE_INDEX)) {
                XDATA(0x8facu + MACID) = 0;
                write_score((unsigned int)(high_limit + low_limit) >> 1);
            }
        }
    }
    goto release_sample;

lower_rate:
    decrease_macid_rate();
release_sample:
    rom_release_macid_sample(MACID);
}
